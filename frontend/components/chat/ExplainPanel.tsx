"use client";

import { ExploreVisually } from "@/components/chat/ExploreVisually";
import { useWorkspace } from "@/hooks/useWorkspace";
import { groundingLabel } from "@/lib/sources";
import { sessionForDocument } from "@/lib/explainSession";
import type { SourceCitation } from "@/lib/types";

export function ExplainPanel() {
  const { selected, explainSession, retryExplanation, openSource, selectedSource } = useWorkspace();
  const session = sessionForDocument(explainSession, selected?.document_id ?? null);

  if (!session) {
    return (
      <div data-explain-panel className="flex flex-col gap-4">
        <p className="text-sm leading-6 text-secondary">
          Select a passage in the PDF, then choose Explain.
        </p>
        <ExploreVisually passage="" />
      </div>
    );
  }

  return (
    <div data-explain-panel className="flex flex-col gap-4">
      <div>
        <p className="mb-2 text-xs text-muted">Page {session.pageNumber}</p>
        <blockquote className="border-l-2 border-ink bg-white px-3 py-2 text-sm leading-6 text-ink">
          {session.selectedText}
        </blockquote>
      </div>
      {session.status === "loading" ? <p className="gist-gleam w-fit text-sm font-medium">Explaining</p> : null}
      {session.status === "error" ? (
        <div className="flex flex-col items-start gap-2">
          <p className="text-sm leading-6 text-danger">{session.error}</p>
          <button
            type="button"
            onClick={() => void retryExplanation()}
            className="h-8 rounded-lg border border-line bg-white px-3 text-sm text-ink hover:bg-selected"
          >
            Try again
          </button>
        </div>
      ) : null}
      {session.status === "ready" ? (
        <div>
          <p className="whitespace-pre-wrap text-[15px] leading-7 text-ink">{session.explanation}</p>
          {session.sources.length > 0 ? (
            <div className="mt-3 flex flex-wrap items-center gap-1">
              <span className="mr-1 text-xs text-muted">{session.sources.length === 1 ? "Page" : "Pages"}</span>
              {session.sources.map((source) => (
                <SourceButton
                  key={`${source.chunk_id}-${source.page_number}`}
                  source={source}
                  pressed={
                    selectedSource?.documentId === source.document_id &&
                    selectedSource.chunkId === source.chunk_id
                  }
                  onOpen={openSource}
                />
              ))}
            </div>
          ) : null}
          {session.groundingStatus ? (
            <p className="mt-2 text-xs text-muted">{groundingLabel(session.groundingStatus)}</p>
          ) : null}
        </div>
      ) : null}
      <ExploreVisually passage={session.selectedText} />
    </div>
  );
}

function SourceButton({
  source,
  pressed,
  onOpen,
}: {
  source: SourceCitation;
  pressed: boolean;
  onOpen: (source: SourceCitation) => void;
}) {
  const label = source.page_number ? String(source.page_number) : "Source";
  return (
    <button
      type="button"
      aria-label={source.page_number ? `Go to page ${source.page_number}` : "Open source"}
      aria-pressed={pressed}
      onClick={() => onOpen(source)}
      className={`inline-flex h-6 min-w-6 items-center justify-center rounded-md px-1.5 text-xs tabular-nums ${pressed ? "bg-ink text-white" : "bg-hover text-ink hover:bg-selected"}`}
    >
      {label}
    </button>
  );
}
