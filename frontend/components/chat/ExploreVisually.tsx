"use client";

import { Calendar, ChartColumn, Waypoints, Workflow, type LucideIcon } from "lucide-react";
import { useState } from "react";

import {
  recommendationSentence,
  recommendVisual,
  VISUAL_LABELS,
  type VisualKind,
} from "@/lib/visualRecommendation";

const OPTIONS: { id: VisualKind; Icon: LucideIcon }[] = [
  { id: "concept_map", Icon: Waypoints },
  { id: "data_chart", Icon: ChartColumn },
  { id: "timeline", Icon: Calendar },
  { id: "process_flow", Icon: Workflow },
];

export function ExploreVisually({ passage }: { passage: string }) {
  const recommended = passage.trim() ? recommendVisual(passage) : null;
  const [picked, setPicked] = useState<VisualKind | null>(null);
  const active = picked ?? recommended;

  return (
    <section className="mt-2 flex flex-col gap-3">
      <h3 className="text-[22px] font-medium leading-7 text-ink">Explore visually</h3>
      <div className="flex flex-col items-start gap-2">
        {OPTIONS.map(({ id, Icon }) => {
          const selected = active === id;
          return (
            <button
              key={id}
              type="button"
              aria-pressed={selected}
              onClick={() => setPicked(id)}
              className={`flex max-w-full items-center gap-2.5 rounded-2xl border px-3.5 py-2 text-left text-sm leading-6 text-ink ${selected ? "border-ink bg-white" : "border-line bg-white hover:bg-hover"}`}
            >
              <Icon className="h-4 w-4 shrink-0 text-ink" strokeWidth={1.75} />
              <span>{VISUAL_LABELS[id]}</span>
            </button>
          );
        })}
      </div>
      {recommended ? (
        <>
          <span className="w-fit rounded-full bg-white px-2.5 py-1 text-xs text-secondary">AI recommendation</span>
          <p className="text-sm text-secondary">{recommendationSentence(recommended)}</p>
        </>
      ) : (
        <p className="text-sm leading-6 text-secondary">Select a passage to see a recommendation.</p>
      )}
    </section>
  );
}
