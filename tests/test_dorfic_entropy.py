"""Visual contract tests for the DORFIC entropy layer."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


class TestDorficEntropyLayer(unittest.TestCase):
    def test_weathering_is_pointer_transparent(self):
        html = (ROOT / "templates" / "index.html").read_text()
        self.assertIn("body::before", html)
        self.assertIn("pointer-events: none", html)
        self.assertIn("mix-blend-mode: multiply", html)

    def test_geological_hero_artifact_and_single_accent(self):
        html = (ROOT / "templates" / "index.html").read_text()
        self.assertIn("header::after", html)
        self.assertIn("00e5df", html.lower())
        self.assertIn("stroke='%23fff4df'", html)

    def test_existing_interaction_plane_remains_present(self):
        html = (ROOT / "templates" / "index.html").read_text()
        for selector in ('id="fetchBtn"', 'id="resultsTable"', 'id="selectionBar"', 'id="llmTextArea"',
                         'id="settingsBtn"', 'id="leagueChips"'):
            self.assertIn(selector, html)


if __name__ == "__main__":
    unittest.main()
