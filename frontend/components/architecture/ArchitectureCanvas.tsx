"use client";

import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
  type Edge,
  type NodeTypes,
} from "@xyflow/react";
import { useEffect, useMemo, useRef } from "react";

import { ArchitectureNode, type ConceptFlowNode } from "@/components/architecture/ArchitectureNode";
import { useArchitecture } from "@/components/architecture/ArchitectureState";
import { NODE_HEIGHT, NODE_WIDTH, connectedIds, layoutArchitecture } from "@/lib/architecture";

import "@xyflow/react/dist/style.css";

const nodeTypes: NodeTypes = { concept: ArchitectureNode };

function EdgeLabel({ text }: { text: string }) {
  return (
    <span
      title={text}
      className="block whitespace-nowrap rounded border border-line bg-white px-1.5 py-px text-[11px] leading-4 text-secondary"
    >
      {text}
    </span>
  );
}

export function ArchitectureCanvas() {
  return (
    <ReactFlowProvider>
      <Canvas />
    </ReactFlowProvider>
  );
}

function Canvas() {
  const { graph, selectedNodeId, selectNode, registerFit } = useArchitecture();
  const [nodes, setNodes, onNodesChange] = useNodesState<ConceptFlowNode>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const { fitView, setCenter, getZoom } = useReactFlow();

  const laidOut = useMemo(() => (graph ? layoutArchitecture(graph) : { nodes: [], edges: [] }), [graph]);
  const active = useMemo(
    () => connectedIds(laidOut.edges, selectedNodeId),
    [laidOut.edges, selectedNodeId],
  );

  useEffect(() => {
    setNodes((current) => {
      const positions = new Map(current.map((node) => [node.id, node.position]));
      return laidOut.nodes.map((node) => ({
        id: node.id,
        type: "concept" as const,
        position: positions.get(node.id) ?? node.position,
        width: NODE_WIDTH,
        selected: node.id === selectedNodeId,
        data: {
          ...node.data,
          dimmed: active.nodes !== null && !active.nodes.has(node.id),
        },
      }));
    });
    setEdges(
      laidOut.edges.map((edge) => {
        const highlighted = active.edges?.has(edge.id) ?? false;
        const dimmed = active.edges !== null && !highlighted;
        return {
          id: edge.id,
          source: edge.source,
          target: edge.target,
          label: edge.label ? <EdgeLabel text={edge.label} /> : undefined,
          type: "smoothstep",
          style: { stroke: highlighted ? "#171717" : "#d4d4d4", strokeWidth: highlighted ? 1.5 : 1, opacity: dimmed ? 0.35 : 1 },
          labelShowBg: false,
        };
      }),
    );
  }, [active.edges, active.nodes, laidOut, selectedNodeId, setEdges, setNodes]);

  useEffect(() => {
    registerFit(() => {
      void fitView({ padding: 0.2, duration: 200 });
    });
    return () => registerFit(null);
  }, [fitView, registerFit]);

  useEffect(() => {
    if (nodes.length === 0) return;
    const frame = window.requestAnimationFrame(() => {
      void fitView({ padding: 0.2 });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [fitView, nodes.length]);

  const nodesRef = useRef(nodes);
  nodesRef.current = nodes;

  useEffect(() => {
    if (!selectedNodeId) return;
    const node = nodesRef.current.find((item) => item.id === selectedNodeId) ?? laidOut.nodes.find((item) => item.id === selectedNodeId);
    if (!node) return;
    const height = laidOut.nodes.find((item) => item.id === selectedNodeId)?.height ?? NODE_HEIGHT;
    void setCenter(node.position.x + NODE_WIDTH / 2, node.position.y + height / 2, { zoom: getZoom(), duration: 200 });
  }, [getZoom, laidOut.nodes, selectedNodeId, setCenter]);

  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      onNodesChange={onNodesChange}
      onEdgesChange={onEdgesChange}
      nodeTypes={nodeTypes}
      onNodeClick={(_, node) => selectNode(node.id)}
      onPaneClick={() => selectNode(null)}
      nodesConnectable={false}
      nodesDraggable
      elementsSelectable
      fitView
      minZoom={0.3}
      maxZoom={1.8}
      className="bg-white"
    >
      <Background color="#e5e5e5" gap={18} size={1} />
      <Controls showInteractive={false} />
      <MiniMap pannable zoomable nodeColor={() => "#e5e5e5"} maskColor="rgba(255,255,255,0.7)" bgColor="#ffffff" />
    </ReactFlow>
  );
}
