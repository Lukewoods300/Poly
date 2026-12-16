"""Browser and logic tests for class filtering, coverage status, windows and slate order.

The browser tests are skipped when Playwright is not installed. To enable them:
    ./venv/bin/pip install playwright && ./venv/bin/playwright install chromium
"""
import json
import pathlib
import sys
import threading
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import app as poly  # noqa: E402
from werkzeug.serving import WSGIRequestHandler, make_server  # noqa: E402

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None


class TestSlateOrder(unittest.TestCase):
    def test_slate_stays_score_ordered_after_relaxed_pass(self):
        now = datetime.now(timezone.utc)

        def row(i, score, sport):
            return {"id": str(i), "game_id": str(i), "cls": "winner", "subject": "winner",
                    "score": score, "liquidity": 1.0, "start_dt": now, "sport": sport}

        rows = [row(i, 0.90 - i / 100, "NBA") for i in range(8)] + [row(99, 0.10, "NHL")]
        slate, _ = poly.select_slate(rows, limit=8)
        scores = [c["score"] for c in slate]
        self.assertEqual(scores, sorted(scores, reverse=True))


class TestSixHourWindow(unittest.TestCase):
    def test_resolve_window(self):
        now = datetime.now(timezone.utc)
        self.assertEqual(poly.resolve_window(now, "6h", None), (now + timedelta(hours=6), "6h"))


class _QuietHandler(WSGIRequestHandler):
    def log(self, *args):
        pass


def _market(mid, question, market_type, outcomes, price, start):
    return {"id": str(mid), "question": question, "sportsMarketType": market_type,
            "outcomes": json.dumps(outcomes),
            "outcomePrices": json.dumps([str(price), str(round(1 - price, 2))]),
            "bestBid": price - 0.01, "bestAsk": price + 0.005,
            "liquidityNum": 50000, "volume24hr": 1000, "gameStartTime": start}


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class TestUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        start = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
        event = {"id": "10", "title": "Lakers vs. Celtics", "slug": "x", "tags": [{"id": "1"}],
                 "markets": [
                     _market(1, "Lakers vs. Celtics", "moneyline", ["Lakers", "Celtics"], 0.70, start),
                     _market(2, "LeBron James: Points O/U 24.5", "points", ["Over", "Under"], 0.72, start),
                 ]}
        cls.fail_slices = False

        def fake_pages(path, params, max_pages=400):
            later = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
            if cls.fail_slices and params.get("start_time_min", "") > later:
                raise RuntimeError("timeout")
            return [event]

        cls.patches = [patch.object(poly, "_gamma_pages", side_effect=fake_pages),
                       patch.object(poly, "_sports_metadata", return_value=[])]
        for p in cls.patches:
            p.start()
        cls.server = make_server("127.0.0.1", 0, poly.app, threaded=True,
                                 request_handler=_QuietHandler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.playwright = sync_playwright().start()
        try:
            cls.browser = cls.playwright.chromium.launch()
        except Exception as exc:
            cls._stop()
            raise unittest.SkipTest(f"Chromium is not installed: {exc}")

    @classmethod
    def _stop(cls):
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()
        for p in cls.patches:
            p.stop()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._stop()

    def setUp(self):
        type(self).fail_slices = False
        poly._CACHE.clear()
        self.page = self.browser.new_page()
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}")

    def tearDown(self):
        self.page.close()

    def fetch(self):
        with self.page.expect_response(lambda r: "/api/games" in r.url):
            self.page.click("#fetchBtn")
        expect(self.page.locator("#fetchBtn")).to_be_enabled()

    def test_hidden_class_stays_out_of_prompt_after_refetch(self):
        self.fetch()
        prompt = self.page.locator("#llmTextArea")
        self.assertIn("LeBron", prompt.input_value())
        self.page.click("#classChips .chip:has-text('Prop')")
        self.assertNotIn("LeBron", prompt.input_value())
        self.fetch()
        self.assertNotIn("LeBron", prompt.input_value())
        expect(self.page.locator("#selectedCountLabel")).to_have_text("1 selected for LLM")

    def test_partial_failure_is_shown_in_status(self):
        type(self).fail_slices = True
        self.fetch()
        expect(self.page.locator("#statusText")).to_contain_text("INCOMPLETE DATA")

    def test_six_hour_button_is_sent_to_the_api(self):
        self.page.click("#windowSeg >> text=Next 6h")
        with self.page.expect_response(lambda r: "window=6h" in r.url) as info:
            self.page.click("#fetchBtn")
        self.assertEqual(info.value.json()["params"]["window"], "6h")


if __name__ == "__main__":
    unittest.main()
