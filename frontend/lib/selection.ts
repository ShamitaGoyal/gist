export type Box = { left: number; top: number; width: number; height: number };

export type PageFraction = Box & { page: number };

export function selectionText(value: string | null | undefined) {
  return (value ?? "").replace(/\s+/g, " ").trim();
}

export function hasSelectableText(value: string | null | undefined) {
  return selectionText(value).length > 0;
}

export function placeToolbar(
  anchor: Box,
  size: { width: number; height: number },
  viewport: { width: number; height: number },
  margin = 8,
) {
  let left = anchor.left + anchor.width / 2 - size.width / 2;
  let top = anchor.top - size.height - margin;
  if (top < margin) top = anchor.top + anchor.height + margin;
  const maxLeft = Math.max(margin, viewport.width - size.width - margin);
  const maxTop = Math.max(margin, viewport.height - size.height - margin);
  left = Math.min(Math.max(left, margin), maxLeft);
  top = Math.min(Math.max(top, margin), maxTop);
  return { left, top };
}

export function rectToFraction(rect: Box, frame: Box): Box {
  return {
    left: (rect.left - frame.left) / frame.width,
    top: (rect.top - frame.top) / frame.height,
    width: rect.width / frame.width,
    height: rect.height / frame.height,
  };
}

export function unionBox(rects: Box[]): Box | null {
  if (rects.length === 0) return null;
  const left = Math.min(...rects.map((rect) => rect.left));
  const top = Math.min(...rects.map((rect) => rect.top));
  const right = Math.max(...rects.map((rect) => rect.left + rect.width));
  const bottom = Math.max(...rects.map((rect) => rect.top + rect.height));
  return { left, top, width: right - left, height: bottom - top };
}
