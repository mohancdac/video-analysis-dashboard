"""
crawler_engine/omniparser_fallback.py

Visual AI fallback adapter for Microsoft OmniParser (omnitool/omniparserserver)
with optional local VLM icon-ID disambiguation via LM Studio.

Designed strictly as a fallback when primary Playwright DOM/CSS selectors fail
on Canvas/WebGL UIs, obfuscated SPAs, shadow/icon-only controls, or WebViews.
Degrades gracefully with a cooldown circuit-breaker when OMNIPARSER_URL is unset
or unreachable so normal DOM crawls experience zero blocking.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import time
import urllib.request
from difflib import SequenceMatcher
from typing import Any, Optional
from urllib.parse import urlparse

import httpx
from playwright.async_api import Page

logger = logging.getLogger("crawler_engine.omniparser_fallback")

# Cooldown circuit breaker when OmniParser endpoint is unreachable
_COOLDOWN_SECONDS = 120.0
_UNAVAILABLE_UNTIL = 0.0

INTENT_RULES: dict[str, dict[str, Any]] = {
    "login": {
        "keywords": (
            "login", "log in", "sign in", "signin", "member login",
            "account", "लॉगिन", "प्रवेश", "登录", "đăng nhập", "войти",
        ),
        "avoid": ("register", "sign up", "signup", "forgot", "logout", "sign out", "download"),
        "vlm_goal": "Click the Login or Sign In button to open the authentication form.",
    },
    "login_submit": {
        "keywords": (
            "login", "log in", "sign in", "submit", "enter", "continue",
            "confirm", "लॉगिन", "登录", "确认", "войти",
        ),
        "avoid": ("password login", "code login", "quick login", "register", "sign up", "forgot"),
        "vlm_goal": "Click the primary Login submit button inside the authentication form.",
    },
    "deposit": {
        "keywords": (
            "deposit", "recharge", "add money", "add cash", "add funds",
            "top up", "cashier", "wallet", "जमा", "पैसे जोड़ें", "रिचार्ज",
            "कैशियर", "充值", "存款", "nạp tiền", "пополнить", "depositar",
        ),
        "avoid": (
            "withdraw", "withdrawal", "history", "record", "statement",
            "turnover", "bonus", "reward", "gift", "vip", "promotion",
            "रिकॉर्ड", "इतिहास", "विवरण", "记录", "明细",
        ),
        "vlm_goal": "Click the Deposit, Recharge, Cashier, or Wallet button to open payment channels.",
    },
    "close_popup": {
        "keywords": (
            "close", "skip", "dismiss", "cancel", "no thanks", "i know",
            "got it", "ok", "agree", "accept", "✕", "✖", "×", "x",
        ),
        "avoid": ("login", "register", "deposit", "recharge", "download"),
        "vlm_goal": "Click the close (X), Skip, Dismiss, or OK button on the blocking overlay popup.",
    },
}


def _get_setting(key: str) -> str:
    """Read env var, falling back to repo-root .env if not already exported."""
    val = os.environ.get(key, "").strip()
    if val:
        return val
    env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
    if os.path.exists(env_path):
        try:
            with open(env_path, "r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, v = line.split("=", 1)
                        if k.strip() == key:
                            return v.strip().strip("'\"")
        except Exception:
            pass
    return ""


def _normalize_urls(raw_url: str | None = None) -> tuple[str, str]:
    """Return (parse_url, probe_url) from OMNIPARSER_URL or explicit URL."""
    raw = (raw_url if raw_url is not None else _get_setting("OMNIPARSER_URL")).strip()
    if not raw:
        return "", ""
    parsed = urlparse(raw if "://" in raw else f"http://{raw}")
    root = f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
    path = parsed.path.rstrip("/")
    if path.endswith("/parse"):
        parse_url = f"{root}{path}/"
    elif path:
        parse_url = f"{root}{path}/parse/"
    else:
        parse_url = f"{root}/parse/"
    probe_url = f"{root}/probe/"
    return parse_url, probe_url


def reset_cooldown() -> None:
    """Reset the availability cooldown (useful for tests or manual recovery)."""
    global _UNAVAILABLE_UNTIL
    _UNAVAILABLE_UNTIL = 0.0


async def is_omniparser_available(raw_url: str | None = None, timeout: float = 2.0) -> bool:
    """Quickly checks OmniParser /probe/ with cooldown caching."""
    global _UNAVAILABLE_UNTIL
    parse_url, probe_url = _normalize_urls(raw_url)
    if not parse_url:
        return False
    if time.monotonic() < _UNAVAILABLE_UNTIL:
        return False
    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            resp = await client.get(probe_url)
            if resp.status_code == 200:
                return True
    except Exception as exc:
        logger.debug("OmniParser probe failed (%s): %s", probe_url, exc)
    _UNAVAILABLE_UNTIL = time.monotonic() + _COOLDOWN_SECONDS
    return False


async def parse_screen(
    page: Page,
    *,
    raw_url: str | None = None,
    timeout: float = 25.0,
) -> tuple[list[dict[str, Any]], tuple[int, int], bytes]:
    """Capture viewport PNG and query OmniParser /parse/."""
    global _UNAVAILABLE_UNTIL
    parse_url, _ = _normalize_urls(raw_url)
    if not parse_url:
        return [], (0, 0), b""

    vp = page.viewport_size
    if not vp:
        try:
            vp = await page.evaluate("() => ({ width: window.innerWidth, height: window.innerHeight })")
        except Exception:
            vp = {"width": 1280, "height": 720}
    vw, vh = int(vp.get("width", 1280)), int(vp.get("height", 720))

    screenshot_bytes = await page.screenshot(type="png")
    payload = {"base64_image": base64.b64encode(screenshot_bytes).decode("utf-8")}

    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            resp = await client.post(parse_url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            elements = data.get("parsed_content_list") or []
            return elements, (vw, vh), screenshot_bytes
    except Exception as exc:
        logger.warning("OmniParser /parse/ call failed (%s): %s", parse_url, exc)
        _UNAVAILABLE_UNTIL = time.monotonic() + _COOLDOWN_SECONDS
        return [], (vw, vh), screenshot_bytes


def _valid_bbox(bbox: Any) -> bool:
    return (
        isinstance(bbox, (list, tuple))
        and len(bbox) == 4
        and all(isinstance(v, (int, float)) for v in bbox)
        and 0.0 <= bbox[0] < bbox[2] <= 1.05
        and 0.0 <= bbox[1] < bbox[3] <= 1.05
    )


def bbox_to_viewport_center(bbox: list[float] | tuple[float, ...], vw: int, vh: int) -> tuple[float, float]:
    """Convert normalized [x1, y1, x2, y2] OmniParser bbox to CSS pixel centre."""
    x1, y1, x2, y2 = bbox
    cx = round(max(1.0, min(float(vw - 1), ((x1 + x2) / 2.0) * vw)), 1)
    cy = round(max(1.0, min(float(vh - 1), ((y1 + y2) / 2.0) * vh)), 1)
    return cx, cy


def match_element_by_intent(
    elements: list[dict[str, Any]],
    intent: str,
) -> tuple[Optional[dict[str, Any]], float]:
    """Match the highest-scoring interactive UI element for a named intent."""
    rule = INTENT_RULES.get(intent)
    if not rule:
        return None, 0.0

    keywords = rule["keywords"]
    avoid = rule["avoid"]
    best_el: Optional[dict[str, Any]] = None
    best_score = 0.0

    for el in elements:
        if not _valid_bbox(el.get("bbox")):
            continue
        raw_text = str(el.get("content") or "").strip()
        if not raw_text:
            continue
        low = re.sub(r"\s+", " ", raw_text.lower())

        if any(bad in low for bad in avoid):
            continue

        # Single-char 'x' only matches close_popup when exact
        score = 0.0
        for kw in keywords:
            if kw == "x":
                if low == "x":
                    score = max(score, 0.95)
                continue
            if low == kw:
                score = max(score, 1.0)
            elif kw in low and len(low) <= 40:
                score = max(score, 0.85)
            else:
                ratio = SequenceMatcher(None, low, kw).ratio()
                if ratio >= 0.78:
                    score = max(score, ratio * 0.82)

        if score <= 0.0:
            continue

        # Slight preference for elements OmniParser flagged as interactive
        if el.get("interactivity"):
            score += 0.05

        if score > best_score:
            best_score = score
            best_el = el

    return best_el, round(best_score, 3)


def _vlm_pick_element_sync(
    screenshot_bytes: bytes,
    elements: list[dict[str, Any]],
    goal: str,
    lm_studio_url: str,
    timeout: float = 15.0,
) -> Optional[int]:
    """Ask local LM Studio VLM to pick an element index when text labels are missing."""
    base = lm_studio_url.rstrip("/")
    try:
        req = urllib.request.Request(f"{base}/models", headers={"User-Agent": "Python"})
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            models = json.loads(resp.read().decode("utf-8")).get("data", [])
        model_id = next((m["id"] for m in models if "embed" not in m.get("id", "")), None)
        if not model_id:
            return None

        indexed_lines = []
        valid_ids = set()
        for idx, el in enumerate(elements[:45]):
            if not _valid_bbox(el.get("bbox")):
                continue
            valid_ids.add(idx)
            b = el["bbox"]
            indexed_lines.append(
                f"[{idx}] type={el.get('type', 'unknown')} interactive={bool(el.get('interactivity'))} "
                f"text={str(el.get('content') or '')[:60]!r} box=({b[0]:.2f},{b[1]:.2f},{b[2]:.2f},{b[3]:.2f})"
            )
        if not indexed_lines:
            return None

        b64_img = base64.b64encode(screenshot_bytes).decode("utf-8")
        prompt = (
            f"Goal: {goal}\n"
            "Select the single best element index from the OmniParser list below, or null if none fits.\n"
            "Return JSON only: {\"element_id\": <int or null>}\n\n"
            + "\n".join(indexed_lines)
        )
        payload = {
            "model": model_id,
            "messages": [
                {"role": "system", "content": "You are a UI automation assistant. Reply with JSON only."},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64_img}"}},
                    ],
                },
            ],
            "temperature": 0,
            "max_tokens": 40,
        }
        post_req = urllib.request.Request(
            f"{base}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "Python"},
        )
        with urllib.request.urlopen(post_req, timeout=timeout) as resp:
            raw_content = json.loads(resp.read().decode("utf-8"))["choices"][0]["message"]["content"]
        match = re.search(r"\{.*\}", raw_content, re.S)
        parsed = json.loads(match.group(0) if match else raw_content)
        chosen = parsed.get("element_id")
        if isinstance(chosen, int) and chosen in valid_ids:
            return chosen
    except Exception as exc:
        logger.debug("OmniParser VLM tie-breaker skipped: %s", exc)
    return None


async def omniparser_click_by_intent(
    page: Page,
    intent: str,
    *,
    forensic_store: dict[str, Any] | None = None,
    allow_vlm: bool = True,
    click_delay_ms: int = 1800,
    raw_url: str | None = None,
) -> Optional[dict[str, Any]]:
    """
    Visual AI fallback: parse screenshot via OmniParser, locate UI control for `intent`,
    click its bounding-box centre, and log telemetry into `forensic_store`.
    """
    if not await is_omniparser_available(raw_url=raw_url):
        return None

    elements, (vw, vh), screenshot_bytes = await parse_screen(page, raw_url=raw_url)
    if not elements or vw <= 0 or vh <= 0:
        return None

    matched, score = match_element_by_intent(elements, intent)
    method = "omniparser_text"

    if matched is None and allow_vlm and screenshot_bytes:
        lm_url = _get_setting("LM_STUDIO_URL")
        goal = INTENT_RULES.get(intent, {}).get("vlm_goal")
        if lm_url and goal:
            import asyncio
            chosen_idx = await asyncio.to_thread(
                _vlm_pick_element_sync, screenshot_bytes, elements, goal, lm_url
            )
            if chosen_idx is not None:
                matched = elements[chosen_idx]
                score = 0.75
                method = "omniparser_vlm"

    if matched is None:
        return None

    cx, cy = bbox_to_viewport_center(matched["bbox"], vw, vh)
    logger.info(
        "[OMNIPARSER-FALLBACK] intent=%s method=%s content=%r score=%.2f -> click(%.1f, %.1f)",
        intent, method, str(matched.get("content") or "")[:40], score, cx, cy,
    )
    await page.mouse.click(cx, cy)
    if click_delay_ms > 0:
        await page.wait_for_timeout(click_delay_ms)

    event = {
        "intent": intent,
        "method": method,
        "content": str(matched.get("content") or ""),
        "type": str(matched.get("type") or ""),
        "score": score,
        "click_xy": [round(cx, 1), round(cy, 1)],
        "bbox": matched["bbox"],
    }
    if forensic_store is not None:
        forensic_store.setdefault("omniparser_fallbacks", []).append(event)
    return event


_LOBBY_CATEGORY_KEYWORDS = (
    "lottery", "slots", "slot", "casino", "live casino", "sports", "sport",
    "rummy", "poker", "fishing", "fish", "crash", "mini game", "mini games",
    "original", "popular", "hot", "blockchain", "arcade", "table", "card",
    "esports", "cockfight", "pvc", "chess", "bingo",
)

_GAME_TITLE_KEYWORDS = (
    "aviator", "jetx", "spaceman", "win go", "wingo", "trx", "5d", "k3",
    "andar bahar", "teen patti", "dragon tiger", "roulette", "blackjack",
    "baccarat", "mines", "plinko", "limbo", "dice", "hilo", "keno",
    "cricket", "football", "777", "fortune", "super ace", "money coming",
)

_UI_CHROME_NOISE = {
    "home", "activity", "promotion", "promotions", "account", "login",
    "log in", "register", "sign up", "deposit", "withdraw", "wallet",
    "ok", "cancel", "close", "skip", "confirm", "submit", "back", "menu",
}


async def omniparser_extract_lobby_labels(
    page: Page,
    *,
    forensic_store: dict[str, Any] | None = None,
    raw_url: str | None = None,
) -> dict[str, list[str]]:
    """
    Visual AI secondary discovery: when DOM lobby scraping returns empty
    (e.g. Canvas/WebGL or icon-driven SPAs), extract lobby categories and
    game titles via OmniParser OCR/vision.
    """
    empty = {"lobby_categories": [], "sample_game_titles": []}
    if not await is_omniparser_available(raw_url=raw_url):
        return empty

    elements, (vw, vh), _ = await parse_screen(page, raw_url=raw_url)
    if not elements or vw <= 0 or vh <= 0:
        return empty

    lobby_categories: list[str] = []
    sample_game_titles: list[str] = []
    seen_cats: set[str] = set()
    seen_games: set[str] = set()

    for el in elements:
        raw_text = re.sub(r"\s+", " ", str(el.get("content") or "").strip())
        if not raw_text or len(raw_text) < 2 or len(raw_text) > 36:
            continue
        low = raw_text.lower()
        if low in _UI_CHROME_NOISE or re.fullmatch(r"[\d₹$.,+\-/%:\s]+", low):
            continue

        if any(kw in low for kw in _GAME_TITLE_KEYWORDS) and low not in seen_games:
            seen_games.add(low)
            sample_game_titles.append(raw_text)
        elif any(kw in low for kw in _LOBBY_CATEGORY_KEYWORDS) and low not in seen_cats:
            seen_cats.add(low)
            lobby_categories.append(raw_text)

    if (lobby_categories or sample_game_titles) and forensic_store is not None:
        forensic_store.setdefault("omniparser_fallbacks", []).append({
            "intent": "lobby_extract",
            "method": "omniparser_vision_ocr",
            "lobby_categories_count": len(lobby_categories),
            "sample_game_titles_count": len(sample_game_titles),
        })
        logger.info(
            "[OMNIPARSER-LOBBY] Extracted %d categories, %d game titles visually.",
            len(lobby_categories), len(sample_game_titles),
        )

    return {
        "lobby_categories": lobby_categories[:15],
        "sample_game_titles": sample_game_titles[:20],
    }


async def inspect_image_bytes(
    image_bytes: bytes,
    *,
    raw_url: str | None = None,
    timeout: float = 25.0,
) -> dict[str, Any]:
    """
    Run OmniParser /parse/ on raw image bytes and return structured UI elements,
    optional SoM annotated image, and classified lobby/game labels.
    """
    parse_url, _ = _normalize_urls(raw_url)
    if not parse_url:
        return {"status": "unavailable", "detail": "OMNIPARSER_URL is not configured.", "elements": []}

    payload = {"base64_image": base64.b64encode(image_bytes).decode("utf-8")}
    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            resp = await client.post(parse_url, json=payload)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        return {
            "status": "unavailable",
            "detail": f"OmniParser unreachable at {parse_url}: {exc}",
            "elements": [],
        }

    elements = data.get("parsed_content_list") or []
    lobby_categories: list[str] = []
    sample_game_titles: list[str] = []
    for el in elements:
        raw_text = re.sub(r"\s+", " ", str(el.get("content") or "").strip())
        if not raw_text or len(raw_text) < 2 or len(raw_text) > 36:
            continue
        low = raw_text.lower()
        if low in _UI_CHROME_NOISE or re.fullmatch(r"[\d₹$.,+\-/%:\s]+", low):
            continue
        if any(kw in low for kw in _GAME_TITLE_KEYWORDS) and raw_text not in sample_game_titles:
            sample_game_titles.append(raw_text)
        elif any(kw in low for kw in _LOBBY_CATEGORY_KEYWORDS) and raw_text not in lobby_categories:
            lobby_categories.append(raw_text)

    return {
        "status": "ok",
        "elements": elements,
        "som_image_base64": data.get("som_image_base64"),
        "lobby_categories": lobby_categories[:15],
        "sample_game_titles": sample_game_titles[:20],
    }
