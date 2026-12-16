"""Regression tests for Claude's 2026-12-15 code review (bugs #1 and #2)."""
import pathlib
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import app as poly  # noqa: E402


class TestDiscoveryFailure(unittest.TestCase):
    def test_live_only_success_raises(self):
        """Bug #2: every time slice fails, live succeeds -> must raise,
        not return an empty slate with HTTP 200."""
        def fake_pages(path, params):
            if params.get("live") == "true":
                return [{"id": "live-1"}]
            raise RuntimeError("gamma down")

        with patch.object(poly, "_gamma_pages", side_effect=fake_pages), \
             patch.object(poly, "_sports_metadata", return_value=[]):
            with self.assertRaises(RuntimeError):
                poly.discover_and_normalize()

    def test_one_bucket_success_is_enough(self):
        calls = {"bucket": 0}
        def fake_pages(path, params):
            if params.get("live") == "true":
                return []
            calls["bucket"] += 1
            if calls["bucket"] == 1:
                return []
            raise RuntimeError("gamma down")

        with patch.object(poly, "_gamma_pages", side_effect=fake_pages), \
             patch.object(poly, "_sports_metadata", return_value=[]):
            result = poly.discover_and_normalize()
        self.assertIn("cands", result)
        self.assertFalse(result["coverage"]["complete"])


class TestPromptSelectionFilter(unittest.TestCase):
    def test_prompt_excludes_class_filtered_rows(self):
        """Bug #1: rows hidden by a class chip must not stay in the LLM
        prompt or the selected counter."""
        html = (pathlib.Path(__file__).resolve().parent.parent
                / "templates" / "index.html").read_text()
        self.assertIn(
            "allGames.filter(g => selectedGameIds.has(g.id) && classFilter.has(g.cls))",
            html,
        )
        # Both the prompt builder and the counter must apply the filter.
        self.assertGreaterEqual(
            html.count("selectedGameIds.has(g.id) && classFilter.has(g.cls)"), 2)


if __name__ == "__main__":
    unittest.main()
