import assert from "node:assert/strict";
import test from "node:test";

import { ApiError } from "../lib/api.ts";
import {
  architectureErrorMessage,
  boxesOverlap,
  connectedIds,
  layoutArchitecture,
  rootConceptId,
} from "../lib/architecture.ts";
import type { ArchitectureGraph } from "../lib/types.ts";

function graph(nodes: ArchitectureGraph["nodes"], edges: ArchitectureGraph["edges"] = []): ArchitectureGraph {
  return {
    document_id: "meridian",
    title: "Meridian",
    description: "A design framework.",
    nodes,
    edges,
    metadata: {
      provider: "ollama",
      status: nodes.length ? "ready" : "insufficient_concepts",
      batches: 1,
      concept_calls: 1,
      relationship_calls: 1,
      merged_concepts: 0,
      discarded_relationships: 0,
    },
  };
}

function concept(id: string, importance: number, type: ArchitectureGraph["nodes"][number]["type"] = "concept"): ArchitectureGraph["nodes"][number] {
  return {
    id,
    label: id,
    type,
    description: `${id} is discussed in the document.`,
    importance,
    sources: [{ page_number: 2, chunk_id: `${id}_0`, supporting_text: `${id} is discussed in the document.` }],
  };
}

test("architecture errors stay specific", () => {
  assert.equal(architectureErrorMessage(new ApiError(404, "hidden")), "This document could not be found.");
  assert.equal(architectureErrorMessage(new ApiError(409, "hidden")), "This document is still processing.");
  assert.equal(architectureErrorMessage(new ApiError(429, "hidden")), "The model request limit was reached. Try again later.");
  assert.equal(architectureErrorMessage(new ApiError(500, "hidden")), "The architecture graph could not be generated.");
  assert.equal(architectureErrorMessage(new TypeError("Could not reach the API at http://localhost:8000.")), "Could not reach the API at http://localhost:8000.");
});

test("an empty graph stays empty", () => {
  const laid = layoutArchitecture(graph([]));
  assert.deepEqual(laid, { nodes: [], edges: [] });
  assert.equal(rootConceptId(graph([])), null);
});

test("layout separates a chain and a disconnected concept", () => {
  const laid = layoutArchitecture(
    graph(
      [concept("root", 0.9, "topic"), concept("child", 0.5), concept("detail", 0.4), concept("aside", 0.1)],
      [
        { id: "e1", source: "root", target: "child", relationship: "uses", evidence: "root uses child", page_number: 2, chunk_id: "root_0" },
        { id: "e2", source: "child", target: "detail", relationship: "produces", evidence: "child produces detail", page_number: 3, chunk_id: "child_0" },
        { id: "missing", source: "root", target: "absent", relationship: "uses", evidence: "missing", page_number: 2, chunk_id: "root_0" },
      ],
    ),
  );
  const position = new Map(laid.nodes.map((node) => [node.id, node.position]));
  assert.deepEqual(laid.edges.map((edge) => edge.id), ["e1", "e2"]);
  assert.equal(laid.nodes.length, 4);
  const root = position.get("root");
  const child = position.get("child");
  const detail = position.get("detail");
  const aside = position.get("aside");
  assert.ok(root && child && detail && aside);
  assert.ok(root.y < child.y);
  assert.ok(child.y < detail.y);
  for (const left of laid.nodes) {
    for (const right of laid.nodes) {
      if (left.id >= right.id) continue;
      assert.equal(
        boxesOverlap(left.position, right.position, undefined, left.height, undefined, right.height),
        false,
        `${left.id} overlaps ${right.id}`,
      );
    }
  }
});

test("a second document keeps its own positions", () => {
  const first = layoutArchitecture(graph([concept("alpha", 0.8), concept("beta", 0.2)], [
    { id: "ab", source: "alpha", target: "beta", relationship: "enables", evidence: "alpha enables beta", page_number: 1, chunk_id: "alpha_0" },
  ]));
  const second = layoutArchitecture(graph([concept("gamma", 0.4), concept("delta", 0.3)]));
  assert.deepEqual(first.nodes.map((node) => node.id), ["alpha", "beta"]);
  assert.deepEqual(second.nodes.map((node) => node.id), ["gamma", "delta"]);
  assert.equal(
    boxesOverlap(second.nodes[0].position, second.nodes[1].position, undefined, second.nodes[0].height, undefined, second.nodes[1].height),
    false,
  );
});

test("selection highlights only direct connections", () => {
  const edges = [
    { id: "e1", source: "root", target: "child", relationship: "uses", evidence: "x", page_number: 1, chunk_id: "a" },
    { id: "e2", source: "child", target: "detail", relationship: "produces", evidence: "y", page_number: 1, chunk_id: "b" },
  ];
  assert.deepEqual(connectedIds(edges, null), { nodes: null, edges: null });
  const active = connectedIds(edges, "child");
  assert.deepEqual([...(active.nodes ?? [])].sort(), ["child", "detail", "root"]);
  assert.deepEqual([...(active.edges ?? [])].sort(), ["e1", "e2"]);
  const rootOnly = connectedIds(edges, "root");
  assert.equal(rootOnly.nodes?.has("detail"), false);
  assert.equal(rootOnly.edges?.has("e2"), false);
});
