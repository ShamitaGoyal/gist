"use client";

import { Bold, Highlighter, MessageSquare, Smile, Underline } from "lucide-react";
import { useState } from "react";

export const HIGHLIGHT_COLORS = [
  { id: "wheat", label: "Wheat", value: "#f3e2a0" },
  { id: "sage", label: "Sage", value: "#d7ebc8" },
  { id: "mist", label: "Mist", value: "#d5e3f5" },
  { id: "blush", label: "Blush", value: "#f3d4cf" },
] as const;

export const REACTION_EMOJI = ["👍", "❤️", "😮", "🎉", "🤔", "👀"] as const;

type SelectionToolbarProps = {
  left: number;
  top: number;
  onExplain: () => void;
  onHighlight: (color: string) => void;
  onBold: () => void;
  onUnderline: () => void;
  onReaction: (emoji: string) => void;
};

export function SelectionToolbar({
  left,
  top,
  onExplain,
  onHighlight,
  onBold,
  onUnderline,
  onReaction,
}: SelectionToolbarProps) {
  const [menu, setMenu] = useState<"highlight" | "reaction" | null>(null);

  return (
    <div
      data-selection-toolbar
      role="toolbar"
      aria-label="Selection"
      onMouseDown={(event) => event.preventDefault()}
      style={{ left, top }}
      className="fixed z-40 flex items-center gap-0.5 rounded-xl border border-line bg-white px-1 py-1 shadow-[0_4px_16px_rgba(23,23,23,0.12)]"
    >
      <ToolbarButton label="Explain" onClick={onExplain}>
        <MessageSquare className="h-4 w-4" strokeWidth={1.75} />
      </ToolbarButton>
      <span className="mx-0.5 h-4 w-px bg-line" />
      <div className="relative">
        <ToolbarButton
          label="Highlight"
          pressed={menu === "highlight"}
          onClick={() => setMenu((current) => (current === "highlight" ? null : "highlight"))}
        >
          <Highlighter className="h-4 w-4" strokeWidth={1.75} />
        </ToolbarButton>
        {menu === "highlight" ? (
          <div className="absolute left-0 top-9 flex gap-1 rounded-lg border border-line bg-white p-1.5 shadow-[0_4px_16px_rgba(23,23,23,0.12)]">
            {HIGHLIGHT_COLORS.map((color) => (
              <button
                key={color.id}
                type="button"
                aria-label={`Highlight ${color.label}`}
                onClick={() => {
                  onHighlight(color.value);
                  setMenu(null);
                }}
                className="h-5 w-5 rounded-full border border-line"
                style={{ background: color.value }}
              />
            ))}
          </div>
        ) : null}
      </div>
      <ToolbarButton label="Bold" onClick={onBold}>
        <Bold className="h-4 w-4" strokeWidth={1.75} />
      </ToolbarButton>
      <ToolbarButton label="Underline" onClick={onUnderline}>
        <Underline className="h-4 w-4" strokeWidth={1.75} />
      </ToolbarButton>
      <span className="mx-0.5 h-4 w-px bg-line" />
      <div className="relative">
        <ToolbarButton
          label="React"
          pressed={menu === "reaction"}
          onClick={() => setMenu((current) => (current === "reaction" ? null : "reaction"))}
        >
          <Smile className="h-4 w-4" strokeWidth={1.75} />
        </ToolbarButton>
        {menu === "reaction" ? (
          <div className="absolute right-0 top-9 grid grid-cols-3 gap-1 rounded-lg border border-line bg-white p-1.5 shadow-[0_4px_16px_rgba(23,23,23,0.12)]">
            {REACTION_EMOJI.map((emoji) => (
              <button
                key={emoji}
                type="button"
                aria-label={`React ${emoji}`}
                onClick={() => {
                  onReaction(emoji);
                  setMenu(null);
                }}
                className="flex h-7 w-7 items-center justify-center rounded-md text-base hover:bg-hover"
              >
                {emoji}
              </button>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  );
}

function ToolbarButton({
  label,
  pressed,
  onClick,
  children,
}: {
  label: string;
  pressed?: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      aria-pressed={pressed}
      onClick={onClick}
      className={`flex h-8 w-8 items-center justify-center rounded-lg text-ink hover:bg-hover ${pressed ? "bg-hover" : ""}`}
    >
      {children}
    </button>
  );
}
