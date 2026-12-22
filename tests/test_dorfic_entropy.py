"""Visual contract tests for the DORFIC layer (templates/index.html + static/)."""
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import app as poly  # noqa: E402


def read(*parts):
    return ROOT.joinpath(*parts).read_text()


class TestDorficLayer(unittest.TestCase):
    def test_static_assets_are_served(self):
        client = poly.app.test_client()
        for path in ("/static/style.css", "/static/art.js"):
            with client.get(path) as response:
                self.assertEqual(response.status_code, 200, path)

    def test_mac_build_bundles_static_assets(self):
        self.assertIn('--add-data "static:static"', read("build_mac_app.sh"))

    def test_decoration_is_pointer_transparent(self):
        css = read("static", "style.css")
        for rule in (r"\.optical-backdrop\{[^}]*pointer-events:none",
                     r"\.art-banner::before,\.art-banner::after\{[^}]*pointer-events:none",
                     r"\.margin-notes\{[^}]*pointer-events:none"):
            self.assertRegex(css, rule)

    def test_art_replaces_header_explanation(self):
        html = read("templates", "index.html")
        self.assertIn('id="artBanner" aria-hidden="true"', html)
        self.assertNotIn("One ranked view of the best-fit", html)
        self.assertNotIn("bandDisplay", html)
        self.assertIn("--banner", read("static", "art.js"))

    def test_search_in_progress_is_orange_and_pulsing(self):
        html, css = read("templates", "index.html"), read("static", "style.css")
        self.assertIn('classList.add("is-loading")', html)
        self.assertIn('classList.remove("is-loading")', html)
        rule = re.search(r"body\.is-loading \.status-plate\{([^}]*)\}", css).group(1)
        self.assertIn("background:var(--flare)", rule)
        self.assertIn("animation:search-pulse", rule)
        self.assertIn("@keyframes search-pulse", css)

    def test_interaction_plane_remains_present(self):
        html = read("templates", "index.html")
        for selector in ('id="fetchBtn"', 'id="refreshBtn"', 'id="resultsTable"', 'id="selectionBar"',
                         'id="llmTextArea"', 'id="tunablesToggleBtn"', 'id="leagueChips"',
                         'id="statusText"', 'id="searchInput"'):
            self.assertIn(selector, html)


if __name__ == "__main__":
    unittest.main()
