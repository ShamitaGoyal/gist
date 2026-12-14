"use client";

import { useEffect, useRef, useState } from "react";

import { SelectionToolbar } from "@/components/pdf/SelectionToolbar";
import { hasSelectableText, placeToolbar, rectToFraction, selectionText, unionBox, type PageFraction } from "@/lib/selection";

type PdfViewport = { width: number; height: number; scale: number };

type PdfPage = {
  getViewport: (params: { scale: number }) => PdfViewport;
  render: (params: {
    canvas: HTMLCanvasElement;
    viewport: PdfViewport;
    transform?: number[];
  }) => { promise: Promise<void>; cancel: () => void };
  streamTextContent: () => ReadableStream;
};

type PdfDocument = {
  numPages: number;
  getPage: (pageNumber: number) => Promise<PdfPage>;
  destroy: () => Promise<void> | void;
};

type TextLayerHandle = { render: () => Promise<void>; cancel: () => void };

type PdfjsModule = {
  getDocument: (source: string) => { promise: Promise<PdfDocument>; destroy: () => void };
  GlobalWorkerOptions: { workerSrc: string };
  TextLayer: new (params: {
    textContentSource: ReadableStream;
    container: HTMLElement;
    viewport: PdfViewport;
  }) => TextLayerHandle;
};

type Mark = {
  id: string;
  kind: "highlight" | "underline" | "bold" | "reaction";
  color?: string;
  emoji?: string;
  rects: PageFraction[];
};

type Snapshot = {
  text: string;
  pageNumber: number;
  context: string;
  anchor: { left: number; top: number; width: number; height: number };
  rects: PageFraction[];
};

const TOOLBAR_SIZE = { width: 196, height: 42 };

let pdfjsModule: Promise<PdfjsModule> | null = null;

function loadPdfjs() {
  if (!pdfjsModule) {
    const load = new Function("url", "return import(url)") as (url: string) => Promise<PdfjsModule>;
    pdfjsModule = load("/pdf.min.mjs").then((mod) => {
      const pdfjs = mod as PdfjsModule;
      pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";
      return pdfjs;
    });
  }
  return pdfjsModule;
}

type PdfViewerProps = {
  fileUrl: string;
  documentId: string;
  page: number;
  scrollToken: number;
  fitWidth: boolean;
  scale: number;
  highlightedPage: number | null;
  onVisiblePage: (page: number) => void;
  onPageCount: (count: number) => void;
  onError: (message: string) => void;
  onExplain: (payload: { selectedText: string; pageNumber: number; surroundingContext: string }) => void;
};

export function PdfViewer({
  fileUrl,
  documentId,
  page,
  scrollToken,
  fitWidth,
  scale,
  highlightedPage,
  onVisiblePage,
  onPageCount,
  onError,
  onExplain,
}: PdfViewerProps) {
  const scrollerRef = useRef<HTMLDivElement>(null);
  const pageNodes = useRef(new Map<number, HTMLDivElement>());
  const frameNodes = useRef(new Map<number, HTMLDivElement>());
  const canvasNodes = useRef(new Map<number, HTMLCanvasElement>());
  const textNodes = useRef(new Map<number, HTMLDivElement>());
  const programmatic = useRef(false);
  const pageRef = useRef(page);
  const onVisiblePageRef = useRef(onVisiblePage);
  const onPageCountRef = useRef(onPageCount);
  const onErrorRef = useRef(onError);
  const onExplainRef = useRef(onExplain);
  pageRef.current = page;
  onVisiblePageRef.current = onVisiblePage;
  onPageCountRef.current = onPageCount;
  onErrorRef.current = onError;
  onExplainRef.current = onExplain;

  const [pdf, setPdf] = useState<PdfDocument | null>(null);
  const [frameWidth, setFrameWidth] = useState(640);
  const [slotHeight, setSlotHeight] = useState(900);
  const [pixelRatio, setPixelRatio] = useState(() =>
    Math.min(typeof window === "undefined" ? 1 : window.devicePixelRatio || 1, 2),
  );
  const [textEpoch, setTextEpoch] = useState(0);
  const [marks, setMarks] = useState<Mark[]>([]);
  const [selection, setSelection] = useState<Snapshot | null>(null);

  useEffect(() => {
    const update = () => setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    update();
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, []);

  useEffect(() => {
    setMarks([]);
    setSelection(null);
  }, [documentId, fileUrl]);

  useEffect(() => {
    const node = scrollerRef.current;
    if (!node) return;
    const observer = new ResizeObserver(() => {
      setFrameWidth(Math.max(240, node.clientWidth - 48));
    });
    observer.observe(node);
    setFrameWidth(Math.max(240, node.clientWidth - 48));
    return () => observer.disconnect();
  }, [pdf]);

  useEffect(() => {
    let cancelled = false;
    let active: PdfDocument | null = null;
    let task: { destroy: () => void; promise: Promise<PdfDocument> } | null = null;
    loadPdfjs()
      .then((pdfjs) => {
        if (cancelled) return null;
        task = pdfjs.getDocument(fileUrl);
        return task.promise;
      })
      .then((document) => {
        if (!document || cancelled) {
          void document?.destroy();
          return;
        }
        active = document;
        setPdf(document);
        onPageCountRef.current(document.numPages);
      })
      .catch(() => {
        if (!cancelled) onErrorRef.current("The PDF could not be rendered.");
      });
    return () => {
      cancelled = true;
      task?.destroy();
      void active?.destroy();
      setPdf(null);
    };
  }, [fileUrl]);

  useEffect(() => {
    if (!pdf) return;
    let cancelled = false;
    const tasks: Array<{ cancel: () => void }> = [];
    const textLayers: TextLayerHandle[] = [];
    const numbers = [page - 1, page, page + 1].filter(
      (number) => number >= 1 && number <= pdf.numPages,
    );
    void loadPdfjs().then((pdfjs) => {
      if (cancelled) return;
      numbers.forEach((number) => {
        void pdf.getPage(number).then((pdfPage) => {
          if (cancelled) return;
          const canvas = canvasNodes.current.get(number);
          const textNode = textNodes.current.get(number);
          const frame = frameNodes.current.get(number);
          if (!canvas || !textNode || !frame) return;
          const base = pdfPage.getViewport({ scale: 1 });
          const renderedWidth = fitWidth ? frameWidth : base.width * scale;
          const viewport = pdfPage.getViewport({ scale: renderedWidth / base.width });
          const width = Math.max(1, Math.ceil(viewport.width));
          const height = Math.max(1, Math.ceil(viewport.height));
          canvas.width = Math.floor(width * pixelRatio);
          canvas.height = Math.floor(height * pixelRatio);
          canvas.style.width = `${width}px`;
          canvas.style.height = `${height}px`;
          frame.style.width = `${width}px`;
          frame.style.height = `${height}px`;
          frame.style.setProperty("--total-scale-factor", String(viewport.scale));
          frame.style.setProperty("--scale-round-x", "1px");
          frame.style.setProperty("--scale-round-y", "1px");
          setSlotHeight(height);
          const transform = pixelRatio === 1 ? undefined : [pixelRatio, 0, 0, pixelRatio, 0, 0];
          const task = pdfPage.render({ canvas, viewport, transform });
          tasks.push(task);
          textNode.replaceChildren();
          const textLayer = new pdfjs.TextLayer({
            textContentSource: pdfPage.streamTextContent(),
            container: textNode,
            viewport,
          });
          textLayers.push(textLayer);
          void task.promise
            .then(() => textLayer.render())
            .then(() => {
              if (!cancelled) setTextEpoch((value) => value + 1);
            })
            .catch((error: unknown) => {
              if (!cancelled) console.error("PDF text layer failed", error);
            });
        });
      });
    });
    return () => {
      cancelled = true;
      tasks.forEach((task) => task.cancel());
      textLayers.forEach((layer) => layer.cancel());
    };
  }, [pdf, page, fitWidth, scale, frameWidth, pixelRatio]);

  useEffect(() => {
    const root = scrollerRef.current;
    if (!root) return;
    const bold = marks.filter((mark) => mark.kind === "bold").flatMap((mark) => mark.rects);
    root.querySelectorAll<HTMLElement>("[data-page-frame]").forEach((frame) => {
      const pageNumber = Number(frame.closest("[data-page]")?.getAttribute("data-page"));
      const box = frame.getBoundingClientRect();
      if (box.width === 0 || box.height === 0) return;
      frame.querySelectorAll<HTMLElement>(".gist-text-layer span").forEach((span) => {
        const spanBox = span.getBoundingClientRect();
        const centerX = (spanBox.left + spanBox.width / 2 - box.left) / box.width;
        const centerY = (spanBox.top + spanBox.height / 2 - box.top) / box.height;
        const hit = bold.some(
          (rect) =>
            rect.page === pageNumber &&
            centerX >= rect.left &&
            centerX <= rect.left + rect.width &&
            centerY >= rect.top &&
            centerY <= rect.top + rect.height,
        );
        span.classList.toggle("gist-bold-glyph", hit);
      });
    });
  }, [marks, textEpoch, page, frameWidth, scale, fitWidth]);

  useEffect(() => {
    const root = scrollerRef.current;
    if (!root || !pdf) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (programmatic.current) return;
        const best = entries
          .filter((entry) => entry.isIntersecting)
          .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
        if (!best) return;
        const next = Number((best.target as HTMLElement).dataset.page);
        if (next) onVisiblePageRef.current(next);
      },
      { root, threshold: [0.35, 0.6] },
    );
    pageNodes.current.forEach((node) => observer.observe(node));
    return () => observer.disconnect();
  }, [pdf]);

  useEffect(() => {
    const root = scrollerRef.current;
    if (!root || !pdf) return;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const align = (behavior: ScrollBehavior, minimum: number) => {
      const node = pageNodes.current.get(pageRef.current);
      if (!node) return;
      const delta = node.getBoundingClientRect().top - root.getBoundingClientRect().top;
      if (Math.abs(delta) < minimum) return;
      root.scrollTo({ top: Math.max(0, root.scrollTop + delta), behavior });
    };
    programmatic.current = true;
    align(reduced ? "auto" : "smooth", 2);
    const retry = window.setTimeout(() => align(reduced ? "auto" : "smooth", 48), 420);
    const release = window.setTimeout(() => {
      programmatic.current = false;
    }, reduced ? 280 : 900);
    return () => {
      window.clearTimeout(retry);
      window.clearTimeout(release);
      programmatic.current = false;
    };
  }, [scrollToken, pdf]);

  useEffect(() => {
    const root = scrollerRef.current;
    if (!root) return;
    const capture = () => {
      const snapshot = readSnapshot(root);
      setSelection(snapshot && hasSelectableText(snapshot.text) ? snapshot : null);
    };
    const hideIfCleared = () => {
      const selected = window.getSelection();
      if (!selected || selected.isCollapsed || !hasSelectableText(selected.toString())) {
        setSelection(null);
      }
    };
    const hideOnScroll = () => setSelection(null);
    root.addEventListener("pointerup", capture);
    root.addEventListener("scroll", hideOnScroll);
    document.addEventListener("selectionchange", hideIfCleared);
    return () => {
      root.removeEventListener("pointerup", capture);
      root.removeEventListener("scroll", hideOnScroll);
      document.removeEventListener("selectionchange", hideIfCleared);
    };
  }, [pdf]);

  function addMark(kind: Mark["kind"], extra: Partial<Mark> = {}) {
    if (!selection || selection.rects.length === 0) return;
    setMarks((current) => [
      ...current,
      { id: crypto.randomUUID(), kind, rects: selection.rects, ...extra },
    ]);
    window.getSelection()?.removeAllRanges();
    setSelection(null);
  }

  const toolbar = selection
    ? placeToolbar(selection.anchor, TOOLBAR_SIZE, {
        width: window.innerWidth,
        height: window.innerHeight,
      })
    : null;

  if (!pdf) {
    return <p className="px-6 py-6 text-sm text-muted">Opening document…</p>;
  }

  return (
    <div ref={scrollerRef} className="min-h-0 flex-1 overflow-auto bg-canvas">
      {toolbar && selection ? (
        <SelectionToolbar
          left={toolbar.left}
          top={toolbar.top}
          onExplain={() => {
            onExplainRef.current({
              selectedText: selection.text,
              pageNumber: selection.pageNumber,
              surroundingContext: selection.context,
            });
            window.getSelection()?.removeAllRanges();
            setSelection(null);
          }}
          onHighlight={(color) => addMark("highlight", { color })}
          onBold={() => addMark("bold")}
          onUnderline={() => addMark("underline")}
          onReaction={(emoji) => addMark("reaction", { emoji })}
        />
      ) : null}
      {Array.from({ length: pdf.numPages }, (_, index) => {
        const number = index + 1;
        const near = Math.abs(number - page) <= 1;
        const highlighted = highlightedPage === number;
        const pageMarks = marks.flatMap((mark) =>
          mark.rects
            .filter((rect) => rect.page === number)
            .map((rect) => ({ mark, rect })),
        );
        return (
          <div
            key={number}
            data-page={number}
            ref={(node) => {
              if (node) pageNodes.current.set(number, node);
              else pageNodes.current.delete(number);
            }}
            className="mx-auto mb-4 flex justify-center px-6 pt-4"
          >
            {near ? (
              <div
                data-page-frame
                ref={(node) => {
                  if (node) frameNodes.current.set(number, node);
                  else frameNodes.current.delete(number);
                }}
                className={`relative ${highlighted ? "outline outline-1 outline-line-strong" : ""}`}
              >
                <canvas
                  ref={(node) => {
                    if (node) canvasNodes.current.set(number, node);
                    else canvasNodes.current.delete(number);
                  }}
                />
                <div className="pointer-events-none absolute inset-0">
                  {pageMarks.map(({ mark, rect }) => (
                    <MarkOverlay key={`${mark.id}-${rect.left}-${rect.top}`} mark={mark} rect={rect} />
                  ))}
                </div>
                <div
                  ref={(node) => {
                    if (node) textNodes.current.set(number, node);
                    else textNodes.current.delete(number);
                  }}
                  className="textLayer gist-text-layer"
                />
              </div>
            ) : (
              <div style={{ width: frameWidth, height: slotHeight }} />
            )}
          </div>
        );
      })}
    </div>
  );
}

function MarkOverlay({ mark, rect }: { mark: Mark; rect: PageFraction }) {
  const style = {
    left: `${rect.left * 100}%`,
    top: `${rect.top * 100}%`,
    width: `${rect.width * 100}%`,
    height: `${rect.height * 100}%`,
  };
  if (mark.kind === "highlight") {
    return <div className="absolute mix-blend-multiply" style={{ ...style, background: mark.color }} />;
  }
  if (mark.kind === "underline") {
    return <div className="absolute border-b-2 border-ink" style={style} />;
  }
  if (mark.kind === "bold") {
    return <div className="absolute bg-white" style={style} />;
  }
  return (
    <div className="absolute" style={style}>
      <span className="absolute -top-4 right-0 text-base leading-none">{mark.emoji}</span>
    </div>
  );
}

function readSnapshot(root: HTMLElement): Snapshot | null {
  const selected = window.getSelection();
  if (!selected || selected.rangeCount === 0 || selected.isCollapsed) return null;
  const text = selectionText(selected.toString()).slice(0, 4000);
  if (!text) return null;
  const range = selected.getRangeAt(0);
  const ancestor = range.commonAncestorContainer;
  if (!root.contains(ancestor.nodeType === Node.ELEMENT_NODE ? ancestor : ancestor.parentNode)) return null;
  const start = ancestorElement(range.startContainer);
  const pageNumber = Number(start?.closest("[data-page]")?.getAttribute("data-page"));
  if (!pageNumber) return null;
  const clientRects = Array.from(range.getClientRects())
    .filter((rect) => rect.width > 0.5 && rect.height > 0.5)
    .map((rect) => ({ left: rect.left, top: rect.top, width: rect.width, height: rect.height }));
  const anchor = unionBox(clientRects);
  if (!anchor) return null;
  const frames = Array.from(root.querySelectorAll<HTMLElement>("[data-page-frame]"));
  const rects = clientRects.flatMap((rect) => {
    const centerX = rect.left + rect.width / 2;
    const centerY = rect.top + rect.height / 2;
    const frame = frames.find((node) => {
      const box = node.getBoundingClientRect();
      return centerX >= box.left && centerX <= box.right && centerY >= box.top && centerY <= box.bottom;
    });
    if (!frame) return [];
    const box = frame.getBoundingClientRect();
    const page = Number(frame.closest("[data-page]")?.getAttribute("data-page"));
    if (!page || box.width === 0 || box.height === 0) return [];
    return [{ page, ...rectToFraction(rect, box) }];
  });
  const context = frames
    .map((frame) => frame.querySelector(".gist-text-layer")?.textContent ?? "")
    .join(" ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 4000);
  return { text, pageNumber, context, anchor, rects };
}

function ancestorElement(node: Node) {
  return node.nodeType === Node.ELEMENT_NODE ? (node as Element) : node.parentElement;
}
