"use client";

import { useArchitecture } from "@/components/architecture/ArchitectureState";
import { useWorkspace } from "@/hooks/useWorkspace";
import type { ArchitectureConcept, ArchitectureRelationship } from "@/lib/types";

export function ConceptDetails() {
  const { selected } = useWorkspace();
  const { graph, status, error, selectedNodeId, selectNode, openSourcePage, refresh } = useArchitecture();
  const ready = selected?.ingestion_status === "success";
  const concept = graph?.nodes.find((node) => node.id === selectedNodeId) ?? null;

  if (!selected) {
    return <p className="text-sm leading-6 text-secondary">Choose a document to see its architecture.</p>;
  }
  if (!ready) {
    return (
      <p className="text-sm leading-6 text-secondary">
        {selected.ingestion_status === "failed" ? "This document could not be read." : "This document is still processing."}
      </p>
    );
  }
  if (status === "loading") return <p className="gist-gleam w-fit text-sm font-medium">Building the graph</p>;
  if (status === "error") {
    return (
      <div className="flex flex-col items-start gap-3">
        <p className="text-sm leading-6 text-secondary">{error}</p>
        <button type="button" onClick={refresh} className="h-8 rounded-lg border border-line bg-white px-3 text-sm text-ink hover:bg-selected">
          Try again
        </button>
      </div>
    );
  }
  if (!graph || graph.nodes.length === 0) {
    return <p className="text-sm leading-6 text-secondary">Not enough concepts were found in this document.</p>;
  }
  if (!concept) {
    return <p className="text-sm leading-6 text-secondary">Select a concept to see how it connects.</p>;
  }

  const links = connections(graph.nodes, graph.edges, concept.id);

  return (
    <article className="flex flex-col gap-4">
      <header>
        <p className="text-[10px] uppercase tracking-wide text-muted">{concept.type}</p>
        <h3 className="mt-1 text-[22px] font-medium leading-7 text-ink">{concept.label}</h3>
        {concept.importance !== null ? <p className="mt-1 text-xs text-muted">Importance {concept.importance.toFixed(1)}</p> : null}
      </header>
      <p className="text-sm leading-6 text-secondary">{concept.description}</p>
      {concept.sources.length > 0 ? (
        <section className="flex flex-col gap-2">
          <h4 className="text-xs text-muted">Sources</h4>
          {concept.sources.map((source) => (
            <button
              key={`${source.chunk_id}-${source.page_number}`}
              type="button"
              onClick={() => openSourcePage(source.page_number)}
              className="rounded-lg border border-line bg-white px-3 py-2 text-left hover:bg-selected"
            >
              <span className="block text-xs text-ink">Page {source.page_number}</span>
              <span className="mt-1 block text-sm leading-6 text-secondary">{source.supporting_text}</span>
            </button>
          ))}
        </section>
      ) : null}
      {links.length > 0 ? (
        <section className="flex flex-col gap-2">
          <h4 className="text-xs text-muted">Connections</h4>
          {links.map((link) => (
            <button
              key={link.id}
              type="button"
              onClick={() => selectNode(link.nodeId)}
              className="rounded-lg border border-line bg-white px-3 py-2 text-left hover:bg-selected"
            >
              <span className="block text-xs text-muted">{link.relationship}</span>
              <span className="mt-0.5 block text-sm text-ink">{link.label}</span>
            </button>
          ))}
        </section>
      ) : null}
    </article>
  );
}

function connections(nodes: ArchitectureConcept[], edges: ArchitectureRelationship[], nodeId: string) {
  const byId = new Map(nodes.map((node) => [node.id, node]));
  return edges.flatMap((edge) => {
    const outgoing = edge.source === nodeId;
    const incoming = edge.target === nodeId;
    if (!outgoing && !incoming) return [];
    const other = byId.get(outgoing ? edge.target : edge.source);
    if (!other) return [];
    return [
      {
        id: edge.id,
        nodeId: other.id,
        label: other.label,
        relationship: outgoing ? edge.relationship : `Incoming · ${edge.relationship}`,
      },
    ];
  });
}
