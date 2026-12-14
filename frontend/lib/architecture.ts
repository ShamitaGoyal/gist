import { Graph, layout } from "@dagrejs/dagre";

import type { ArchitectureGraph, ArchitectureRelationship } from "./types";

export const NODE_WIDTH = 260;
export const NODE_HEIGHT = 84;

const TITLE_CHARS = 28;
const NOTE_CHARS = 32;

export type LaidOutNode = {
  id: string;
  position: { x: number; y: number };
  height: number;
  data: {
    label: string;
    conceptType: string;
    description: string;
  };
};

export type LaidOutEdge = {
  id: string;
  source: string;
  target: string;
  label: string;
};

export function architectureErrorMessage(error: unknown) {
  const status = typeof error === "object" && error !== null && "status" in error ? Number(error.status) : 0;
  if (status === 404) return "This document could not be found.";
  if (status === 409) return "This document is still processing.";
  if (status === 429) return "The model request limit was reached. Try again later.";
  if (status === 500) return "The architecture graph could not be generated.";
  if (error instanceof Error && error.message.trim()) return error.message;
  return "The architecture graph could not be generated.";
}

export function rootConceptId(graph: ArchitectureGraph) {
  if (graph.nodes.length === 0) return null;
  const degree = new Map<string, number>();
  for (const node of graph.nodes) degree.set(node.id, 0);
  for (const edge of knownEdges(graph)) {
    degree.set(edge.source, (degree.get(edge.source) ?? 0) + 1);
    degree.set(edge.target, (degree.get(edge.target) ?? 0) + 1);
  }
  const ranked = [...graph.nodes].sort((left, right) => {
    const importance = (right.importance ?? -1) - (left.importance ?? -1);
    if (importance !== 0) return importance;
    const topic = Number(right.type === "topic") - Number(left.type === "topic");
    if (topic !== 0) return topic;
    return (degree.get(right.id) ?? 0) - (degree.get(left.id) ?? 0);
  });
  return ranked[0]?.id ?? null;
}

export function layoutArchitecture(graph: ArchitectureGraph): { nodes: LaidOutNode[]; edges: LaidOutEdge[] } {
  const edges = knownEdges(graph);
  if (graph.nodes.length === 0) return { nodes: [], edges: [] };
  const rootId = rootConceptId(graph);
  const model = new Graph({ multigraph: false });
  model.setDefaultEdgeLabel(() => ({}));
  model.setGraph({ rankdir: "TB", nodesep: 48, ranksep: 76, marginx: 24, marginy: 24 });
  const heights = new Map(graph.nodes.map((node) => [node.id, nodeBoxHeight(node.label, node.description)]));
  for (const node of graph.nodes) {
    model.setNode(node.id, { width: NODE_WIDTH, height: heights.get(node.id) ?? NODE_HEIGHT });
  }
  for (const edge of edges) {
    const pointsAtRoot = rootId !== null && edge.target === rootId && edge.source !== rootId;
    model.setEdge(pointsAtRoot ? edge.target : edge.source, pointsAtRoot ? edge.source : edge.target);
  }
  layout(model);
  return {
    nodes: graph.nodes.map((node) => {
      const placed = model.node(node.id) as { x: number; y: number };
      const height = heights.get(node.id) ?? NODE_HEIGHT;
      return {
        id: node.id,
        height,
        position: {
          x: placed.x - NODE_WIDTH / 2,
          y: placed.y - height / 2,
        },
        data: {
          label: node.label,
          conceptType: node.type,
          description: node.description,
        },
      };
    }),
    edges: edges.map((edge) => ({
      id: edge.id,
      source: edge.source,
      target: edge.target,
      label: edge.relationship,
    })),
  };
}

export function connectedIds(edges: Pick<ArchitectureRelationship, "id" | "source" | "target">[], selectedId: string | null) {
  if (!selectedId) return { nodes: null, edges: null };
  const nodes = new Set<string>([selectedId]);
  const activeEdges = new Set<string>();
  for (const edge of edges) {
    if (edge.source === selectedId || edge.target === selectedId) {
      nodes.add(edge.source);
      nodes.add(edge.target);
      activeEdges.add(edge.id);
    }
  }
  return { nodes, edges: activeEdges };
}

export function noteLines(description: string) {
  const plain = description.replace(/<[^>]*>/g, " ").replace(/\*\*/g, "").replace(/\s+/g, " ").trim();
  if (!plain) return [];
  const parts = plain
    .split(/(?<=[.!?])\s+/)
    .map((part) => part.trim())
    .filter(Boolean);
  return parts.length > 0 ? parts : [plain];
}

export function nodeBoxHeight(label: string, description: string) {
  const titleLines = wrappedLines(label, TITLE_CHARS);
  const notes = noteLines(description);
  let height = 18 + 12 + 4 + titleLines * 20;
  if (notes.length > 0) {
    height += 8;
    notes.forEach((note, index) => {
      height += wrappedLines(note, NOTE_CHARS) * 16;
      if (index > 0) height += 4;
    });
  }
  return height + 12;
}

export function boxesOverlap(
  left: { x: number; y: number },
  right: { x: number; y: number },
  width = NODE_WIDTH,
  height = NODE_HEIGHT,
  otherWidth = width,
  otherHeight = height,
) {
  const gap = 1;
  return (
    left.x < right.x + otherWidth - gap &&
    left.x + width - gap > right.x &&
    left.y < right.y + otherHeight - gap &&
    left.y + height - gap > right.y
  );
}

function wrappedLines(text: string, chars: number) {
  const words = text.split(/\s+/).filter(Boolean);
  if (words.length === 0) return 1;
  let lines = 1;
  let column = 0;
  for (const word of words) {
    if (word.length > chars) {
      if (column > 0) lines += 1;
      lines += Math.ceil(word.length / chars) - 1;
      column = word.length % chars || chars;
      continue;
    }
    const next = column === 0 ? word.length : column + 1 + word.length;
    if (next > chars) {
      lines += 1;
      column = word.length;
    } else {
      column = next;
    }
  }
  return lines;
}

function knownEdges(graph: ArchitectureGraph) {
  const ids = new Set(graph.nodes.map((node) => node.id));
  return graph.edges.filter((edge) => ids.has(edge.source) && ids.has(edge.target) && edge.source !== edge.target);
}
