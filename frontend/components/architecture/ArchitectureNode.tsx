"use client";

import { Handle, Position, type Node, type NodeProps } from "@xyflow/react";

import { NODE_WIDTH, noteLines } from "@/lib/architecture";

export type ConceptNodeData = {
  label: string;
  conceptType: string;
  description: string;
  dimmed: boolean;
};

export type ConceptFlowNode = Node<ConceptNodeData, "concept">;

const ACCENT: Record<string, string> = {
  topic: "bg-ink",
  system: "bg-[#404040]",
  component: "bg-[#737373]",
  technology: "bg-[#a3a3a3]",
  method: "bg-[#c4c4c4]",
  process: "bg-[#d4d4d4]",
  concept: "bg-[#e5e5e5]",
};

export function ArchitectureNode({ data, selected }: NodeProps<ConceptFlowNode>) {
  const accent = ACCENT[data.conceptType] ?? ACCENT.concept;
  const notes = noteLines(data.description);
  return (
    <div
      style={{ width: NODE_WIDTH }}
      className={`flex items-stretch gap-2.5 rounded-lg border bg-white px-3 py-2 text-left ${selected ? "border-ink" : "border-line"} ${data.dimmed ? "opacity-40" : ""}`}
    >
      <Handle type="target" position={Position.Top} className="!h-1.5 !w-1.5 !border-0 !bg-[#d4d4d4]" />
      <span className={`my-0.5 w-0.5 shrink-0 rounded-full ${accent}`} />
      <span className="min-w-0 flex-1">
        <span className="block text-[10px] uppercase leading-3 tracking-wide text-muted">{data.conceptType}</span>
        <span className="mt-1 block text-sm font-medium leading-5 text-ink [overflow-wrap:anywhere]">{data.label}</span>
        {notes.length > 0 ? (
          <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs leading-4 text-secondary">
            {notes.map((note, index) => (
              <li key={`${index}-${note.slice(0, 24)}`} className="[overflow-wrap:anywhere]">
                {note}
              </li>
            ))}
          </ul>
        ) : null}
      </span>
      <Handle type="source" position={Position.Bottom} className="!h-1.5 !w-1.5 !border-0 !bg-[#d4d4d4]" />
    </div>
  );
}
