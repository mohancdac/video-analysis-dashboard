import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from crawler_engine.omniparser_fallback import (
    _normalize_urls,
    bbox_to_viewport_center,
    match_element_by_intent,
    omniparser_click_by_intent,
    reset_cooldown,
)


class TestOmniParserFallback(unittest.TestCase):
    def setUp(self):
        reset_cooldown()

    def test_url_normalization(self):
        self.assertEqual(
            _normalize_urls("http://10.244.1.202:8000/parse"),
            ("http://10.244.1.202:8000/parse/", "http://10.244.1.202:8000/probe/"),
        )
        self.assertEqual(
            _normalize_urls("http://127.0.0.1:8000"),
            ("http://127.0.0.1:8000/parse/", "http://127.0.0.1:8000/probe/"),
        )
        self.assertEqual(_normalize_urls(""), ("", ""))

    def test_bbox_to_viewport_center(self):
        cx, cy = bbox_to_viewport_center([0.2, 0.4, 0.4, 0.6], 1000, 500)
        self.assertAlmostEqual(cx, 300.0)
        self.assertAlmostEqual(cy, 250.0)

    def test_intent_matching_avoids_withdraw_and_picks_deposit(self):
        elements = [
            {"type": "text", "content": "Withdraw", "interactivity": True, "bbox": [0.1, 0.1, 0.2, 0.2]},
            {"type": "text", "content": "Bonus History", "interactivity": True, "bbox": [0.2, 0.1, 0.3, 0.2]},
            {"type": "icon", "content": "Recharge Now", "interactivity": True, "bbox": [0.6, 0.8, 0.8, 0.9]},
        ]
        matched, score = match_element_by_intent(elements, "deposit")
        self.assertIsNotNone(matched)
        self.assertEqual(matched["content"], "Recharge Now")
        self.assertGreater(score, 0.8)

    def test_end_to_end_click_and_telemetry(self):
        page = MagicMock()
        page.viewport_size = {"width": 1280, "height": 720}
        page.screenshot = AsyncMock(return_value=b"fake_png_bytes")
        page.mouse = MagicMock()
        page.mouse.click = AsyncMock()
        page.wait_for_timeout = AsyncMock()

        parsed = [
            {"type": "icon", "content": "Sign In", "interactivity": True, "bbox": [0.8, 0.05, 0.9, 0.15]}
        ]
        forensic_store = {}

        with patch("crawler_engine.omniparser_fallback.is_omniparser_available", AsyncMock(return_value=True)), \
             patch("crawler_engine.omniparser_fallback.parse_screen", AsyncMock(return_value=(parsed, (1280, 720), b"fake_png_bytes"))):
            event = asyncio.run(
                omniparser_click_by_intent(page, "login", forensic_store=forensic_store, click_delay_ms=0)
            )

        self.assertIsNotNone(event)
        self.assertEqual(event["method"], "omniparser_text")
        page.mouse.click.assert_awaited_once()
        cx, cy = page.mouse.click.call_args[0]
        self.assertAlmostEqual(cx, 0.85 * 1280, places=1)
        self.assertAlmostEqual(cy, 0.10 * 720, places=1)
        self.assertEqual(len(forensic_store["omniparser_fallbacks"]), 1)

    def test_vlm_tie_breaker_for_unlabelled_icon(self):
        page = MagicMock()
        page.viewport_size = {"width": 1000, "height": 1000}
        page.mouse = MagicMock()
        page.mouse.click = AsyncMock()
        page.wait_for_timeout = AsyncMock()

        parsed = [
            {"type": "icon", "content": "", "interactivity": True, "bbox": [0.4, 0.8, 0.5, 0.9]}
        ]
        with patch.dict("os.environ", {"LM_STUDIO_URL": "http://127.0.0.1:1234/v1"}), \
             patch("crawler_engine.omniparser_fallback.is_omniparser_available", AsyncMock(return_value=True)), \
             patch("crawler_engine.omniparser_fallback.parse_screen", AsyncMock(return_value=(parsed, (1000, 1000), b"png"))), \
             patch("crawler_engine.omniparser_fallback._vlm_pick_element_sync", return_value=0):
            event = asyncio.run(omniparser_click_by_intent(page, "deposit", click_delay_ms=0))

        self.assertIsNotNone(event)
        self.assertEqual(event["method"], "omniparser_vlm")
        page.mouse.click.assert_awaited_once_with(450.0, 850.0)


if __name__ == "__main__":
    unittest.main()
