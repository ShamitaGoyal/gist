"""Checks for the metric helpers. These do not call a model or Chroma."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common
from app.services.grounding import INSUFFICIENT_MESSAGE


class MetricTests(unittest.TestCase):
    def test_passage_matches_when_whitespace_differs(self):
        chunk = "Hello  world. Next sentence."
        self.assertEqual(common.locate_passage(chunk, "Hello world."), "Hello  world.")

    def test_missing_passage_is_rejected(self):
        self.assertIsNone(common.locate_passage("The paper studies apps.", "The paper studies cars."))

    def test_rrf_prefers_a_chunk_found_by_both_lists(self):
        chosen, scores = common.rrf_fuse((["b", "c"], ["a", "b"]))
        self.assertEqual(chosen[0], "b")
        self.assertGreater(scores[0], scores[1])

    def test_hit_requires_the_gold_chunk_inside_the_top_k(self):
        self.assertEqual(common.is_hit(["gold"], ["other", "gold", "x", "y", "z"]), 1)
        self.assertEqual(common.is_hit(["gold"], ["a", "b", "c", "d", "e"]), 0)

    def test_decline_detects_the_insufficient_sentence(self):
        self.assertTrue(common.auto_declined(INSUFFICIENT_MESSAGE))
        self.assertTrue(common.auto_declined("The paper does not contain that number."))
        self.assertFalse(common.auto_declined("Meridian separates data binding from views."))


if __name__ == "__main__":
    unittest.main()
