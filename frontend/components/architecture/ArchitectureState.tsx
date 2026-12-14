"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";

import { useWorkspace } from "@/hooks/useWorkspace";
import { fetchArchitecture } from "@/lib/api";
import { architectureErrorMessage } from "@/lib/architecture";
import type { ArchitectureGraph } from "@/lib/types";

type ArchitectureValue = {
  graph: ArchitectureGraph | null;
  status: "idle" | "loading" | "ready" | "error";
  error: string | null;
  selectedNodeId: string | null;
  selectNode: (nodeId: string | null) => void;
  showingPdf: boolean;
  openSourcePage: (pageNumber: number) => void;
  closePdf: () => void;
  refresh: () => void;
  registerFit: (fit: (() => void) | null) => void;
  fitGraph: () => void;
};

const ArchitectureContext = createContext<ArchitectureValue | null>(null);

export function ArchitectureProvider({ children }: { children: React.ReactNode }) {
  const { selected, readingMode, goToPage, setPanel, setChatOpen, setLibraryOpen } = useWorkspace();
  const documentId = selected?.ingestion_status === "success" ? selected.document_id : null;
  const [graph, setGraph] = useState<ArchitectureGraph | null>(null);
  const [status, setStatus] = useState<ArchitectureValue["status"]>("idle");
  const [error, setError] = useState<string | null>(null);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [showingPdf, setShowingPdf] = useState(false);
  const [refreshToken, setRefreshToken] = useState(0);
  const cache = useRef(new Map<string, ArchitectureGraph>());
  const fit = useRef<(() => void) | null>(null);

  useEffect(() => {
    setSelectedNodeId(null);
    setShowingPdf(false);
    setGraph(null);
    setError(null);
    setStatus("idle");
  }, [documentId]);

  useEffect(() => {
    if (readingMode !== "architectural" || !documentId) return;
    const cached = refreshToken === 0 ? cache.current.get(documentId) : undefined;
    if (cached) {
      setGraph(cached);
      setStatus("ready");
      setError(null);
      return;
    }
    let active = true;
    setStatus("loading");
    setError(null);
    fetchArchitecture(documentId)
      .then((next) => {
        if (!active) return;
        cache.current.set(documentId, next);
        setGraph(next);
        setStatus("ready");
      })
      .catch((reason: unknown) => {
        if (!active) return;
        setGraph(null);
        setStatus("error");
        setError(architectureErrorMessage(reason));
      });
    return () => {
      active = false;
    };
  }, [documentId, readingMode, refreshToken]);

  const selectNode = useCallback((nodeId: string | null) => {
    setSelectedNodeId(nodeId);
  }, []);

  const openSourcePage = useCallback(
    (pageNumber: number) => {
      goToPage(pageNumber);
      setShowingPdf(true);
      setPanel("reader");
      setLibraryOpen(false);
      setChatOpen(false);
    },
    [goToPage, setChatOpen, setLibraryOpen, setPanel],
  );

  const closePdf = useCallback(() => setShowingPdf(false), []);

  const refresh = useCallback(() => {
    if (!documentId) return;
    cache.current.delete(documentId);
    setRefreshToken((value) => value + 1);
  }, [documentId]);

  const registerFit = useCallback((next: (() => void) | null) => {
    fit.current = next;
  }, []);

  const fitGraph = useCallback(() => {
    fit.current?.();
  }, []);

  const value = useMemo(
    () => ({
      graph,
      status,
      error,
      selectedNodeId,
      selectNode,
      showingPdf,
      openSourcePage,
      closePdf,
      refresh,
      registerFit,
      fitGraph,
    }),
    [closePdf, error, fitGraph, graph, openSourcePage, refresh, registerFit, selectNode, selectedNodeId, showingPdf, status],
  );

  return <ArchitectureContext.Provider value={value}>{children}</ArchitectureContext.Provider>;
}

export function useArchitecture() {
  const value = useContext(ArchitectureContext);
  if (!value) throw new Error("Architecture view is unavailable.");
  return value;
}
