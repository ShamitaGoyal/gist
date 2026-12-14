"use client";

import { RefreshCw, Scan } from "lucide-react";

import { ArchitectureCanvas } from "@/components/architecture/ArchitectureCanvas";
import { useArchitecture } from "@/components/architecture/ArchitectureState";
import { PdfReader } from "@/components/pdf/PdfReader";
import { useWorkspace } from "@/hooks/useWorkspace";

export function ArchitectureView() {
  const { selected } = useWorkspace();
  const { graph, status, error, showingPdf, closePdf, refresh, fitGraph } = useArchitecture();
  const ready = selected?.ingestion_status === "success";
  const title = graph?.title || (selected ? selected.filename.replace(/\.pdf$/i, "") : "Architecture");
  const conceptCount = graph?.nodes.length ?? 0;
  const relationshipCount = graph?.edges.length ?? 0;

  if (showingPdf) {
    return (
      <section className="flex min-h-0 min-w-0 flex-1 flex-col bg-white">
        <div className="flex h-12 items-center border-b border-line-subtle px-4">
          <button type="button" onClick={closePdf} className="text-sm text-ink hover:text-ink-hover">
            Back to graph
          </button>
        </div>
        <PdfReader />
      </section>
    );
  }

  return (
    <section className="flex min-h-0 min-w-0 flex-1 flex-col bg-white">
      <header className="flex h-12 shrink-0 items-center gap-3 border-b border-line-subtle px-4">
        <h2 className="min-w-0 truncate text-sm text-ink">{title}</h2>
        <span className="shrink-0 text-xs text-muted">Architecture</span>
        <span className="shrink-0 text-xs text-secondary">{conceptCount} concepts</span>
        <span className="shrink-0 text-xs text-secondary">{relationshipCount} relationships</span>
        <div className="ml-auto flex items-center gap-1">
          <button
            type="button"
            aria-label="Refresh graph"
            onClick={refresh}
            disabled={!ready || status === "loading"}
            className="flex h-8 w-8 items-center justify-center rounded-lg text-secondary hover:bg-hover disabled:text-disabled"
          >
            <RefreshCw className="h-4 w-4" strokeWidth={1.5} />
          </button>
          <button
            type="button"
            aria-label="Fit graph"
            onClick={fitGraph}
            disabled={conceptCount === 0}
            className="flex h-8 w-8 items-center justify-center rounded-lg text-secondary hover:bg-hover disabled:text-disabled"
          >
            <Scan className="h-4 w-4" strokeWidth={1.5} />
          </button>
        </div>
      </header>
      <div className="relative min-h-0 flex-1">
        {!selected ? <Notice>Choose a document to see its architecture.</Notice> : null}
        {selected && !ready ? <Notice>{selected.ingestion_status === "failed" ? "This document could not be read." : "This document is still processing."}</Notice> : null}
        {ready && status === "loading" ? <Notice gleam>Building the graph</Notice> : null}
        {ready && status === "error" ? (
          <div className="flex h-full flex-col items-start justify-center gap-3 px-8">
            <p className="max-w-md text-sm leading-6 text-secondary">{error}</p>
            <button type="button" onClick={refresh} className="h-8 rounded-lg border border-line px-3 text-sm text-ink hover:bg-hover">
              Try again
            </button>
          </div>
        ) : null}
        {ready && status === "ready" && conceptCount === 0 ? (
          <Notice>Not enough concepts were found in this document.</Notice>
        ) : null}
        {ready && status === "ready" && conceptCount > 0 ? <ArchitectureCanvas /> : null}
      </div>
    </section>
  );
}

function Notice({ children, gleam = false }: { children: string; gleam?: boolean }) {
  return (
    <div className="flex h-full items-center px-8">
      <p className={`text-sm leading-6 text-secondary ${gleam ? "gist-gleam w-fit font-medium" : ""}`}>{children}</p>
    </div>
  );
}
