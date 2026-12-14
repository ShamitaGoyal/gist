import assert from "node:assert/strict";
import test from "node:test";

import { applyExplainResult, sessionForDocument } from "../lib/explainSession.ts";
import { hasSelectableText, placeToolbar, rectToFraction, selectionText, unionBox } from "../lib/selection.ts";
import { recommendationSentence, recommendVisual } from "../lib/visualRecommendation.ts";

test("toolbar is withheld for an empty selection", () => {
  assert.equal(hasSelectableText(""), false);
  assert.equal(hasSelectableText("   \n"), false);
  assert.equal(hasSelectableText("Meridian maps attributes"), true);
  assert.equal(selectionText("  dotted   prefix  "), "dotted prefix");
});

test("toolbar stays inside the viewport", () => {
  const above = placeToolbar(
    { left: 40, top: 80, width: 120, height: 20 },
    { width: 196, height: 42 },
    { width: 800, height: 600 },
  );
  assert.ok(above.top >= 8);
  assert.ok(above.left >= 8);
  assert.ok(above.left + 196 <= 792);

  const flipped = placeToolbar(
    { left: 20, top: 4, width: 80, height: 16 },
    { width: 196, height: 42 },
    { width: 800, height: 600 },
  );
  assert.ok(flipped.top >= 4 + 16);
});

test("selection rectangles become page fractions", () => {
  const fraction = rectToFraction(
    { left: 110, top: 220, width: 50, height: 10 },
    { left: 100, top: 200, width: 200, height: 400 },
  );
  assert.equal(fraction.left, 0.05);
  assert.equal(fraction.top, 0.05);
  assert.equal(fraction.width, 0.25);
  assert.equal(fraction.height, 0.025);
  const union = unionBox([
    { left: 10, top: 10, width: 20, height: 8 },
    { left: 12, top: 30, width: 40, height: 8 },
  ]);
  assert.deepEqual(union, { left: 10, top: 10, width: 42, height: 28 });
});

test("a cleared selection and a document switch drop the explain session", () => {
  const session = {
    requestId: 2,
    documentId: "meridian",
    selectedText: "prefix",
  };
  assert.equal(sessionForDocument(session, "meridian")?.selectedText, "prefix");
  assert.equal(sessionForDocument(session, "other"), null);
  assert.equal(sessionForDocument(null, "meridian"), null);
  assert.equal(hasSelectableText(""), false);
});

test("visual recommendations follow the passage", () => {
  assert.equal(recommendVisual("The process has three steps. First collect data, then train."), "process_flow");
  assert.equal(recommendVisual("In 2021 the study reported a 40% increase."), "data_chart");
  assert.equal(recommendVisual("The framework relates concepts in the model."), "concept_map");
  assert.equal(recommendVisual("A short note."), "concept_map");
  assert.equal(recommendationSentence("process_flow"), "Process flow recommended for this passage");
});

test("a newer passage ignores an older explanation", () => {
  const current = { requestId: 2, selectedText: "second", status: "loading" };
  const stale = applyExplainResult(current, 1, { status: "ready", selectedText: "first" });
  assert.equal(stale?.selectedText, "second");
  assert.equal(stale?.status, "loading");
  const fresh = applyExplainResult(current, 2, { status: "ready", explanation: "plain words" });
  assert.equal(fresh?.status, "ready");
  assert.equal(fresh?.explanation, "plain words");
  assert.equal(applyExplainResult(null, 2, { status: "ready" }), null);
});
