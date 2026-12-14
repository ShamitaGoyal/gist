export type VisualKind = "concept_map" | "data_chart" | "timeline" | "process_flow";

export const VISUAL_LABELS: Record<VisualKind, string> = {
  concept_map: "Concept map",
  data_chart: "Data chart",
  timeline: "Timeline",
  process_flow: "Process flow",
};

const CHART_WORDS = ["percent", "percentage", "table", "average", "ratio", "chart", "graph", "dataset", "metric"];
const FLOW_WORDS = ["step", "process", "method", "pipeline", "workflow", "procedure", "algorithm", "first", "then"];
const CONCEPT_WORDS = ["framework", "concept", "relationship", "model", "theory", "between"];

export function recommendVisual(text: string): VisualKind {
  const folded = text.toLowerCase();
  const scores: Record<VisualKind, number> = {
    data_chart: countWords(folded, CHART_WORDS) + (folded.includes("%") ? 2 : 0),
    timeline: (folded.match(/\b(1[89]\d{2}|20\d{2})\b/g) || []).length + countWords(folded, ["timeline", "history", "century", "decade"]),
    process_flow: countWords(folded, FLOW_WORDS),
    concept_map: countWords(folded, CONCEPT_WORDS),
  };
  const ranked = (Object.keys(scores) as VisualKind[]).sort((left, right) => {
    if (scores[right] !== scores[left]) return scores[right] - scores[left];
    const order: VisualKind[] = ["process_flow", "timeline", "data_chart", "concept_map"];
    return order.indexOf(left) - order.indexOf(right);
  });
  if (scores[ranked[0]] === 0) return "concept_map";
  return ranked[0];
}

export function recommendationSentence(kind: VisualKind) {
  return `${VISUAL_LABELS[kind]} recommended for this passage`;
}

function countWords(text: string, words: string[]) {
  return words.reduce((total, word) => total + (text.includes(word) ? 1 : 0), 0);
}
