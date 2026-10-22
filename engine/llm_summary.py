import os
import time
import base64
import logging
import urllib.request
import json
import re
from PIL import Image

logger = logging.getLogger(__name__)

# Load all keywords from rules for context matching
# Load keywords separated by category
def get_forensic_keywords_by_category():
    transaction_keywords = set()
    betting_keywords = set()
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    
    try:
        with open(os.path.join(base_dir, "rules", "transactionSignals.json"), "r") as f:
            ts = json.load(f)
            for role, words in ts.get("roles", {}).items():
                if isinstance(words, list):
                    transaction_keywords.update(words)
    except:
        pass
        
    try:
        with open(os.path.join(base_dir, "rules", "bettingSignals.json"), "r") as f:
            bs = json.load(f)
            for item in bs.get("brand_rules", []):
                betting_keywords.add(item.get("term", ""))
            for list_name in ["betting_phrases", "casino_phrases", "sportsbook_ui_phrases", "fantasy_ui_phrases", "wallet_phrases"]:
                for item in bs.get(list_name, []):
                    betting_keywords.add(item.get("phrase", ""))
    except:
        pass
        
    return {
        "transaction": {k.lower() for k in transaction_keywords if k},
        "betting": {k.lower() for k in betting_keywords if k}
    }

FORENSIC_CATEGORIES = get_forensic_keywords_by_category()

def extract_categorized_keywords(ocr_text):
    text_lower = ocr_text.lower()
    results = {"transaction": [], "betting": []}
    
    for kw in FORENSIC_CATEGORIES["transaction"]:
        if re.search(r'\b' + re.escape(kw) + r'\b', text_lower):
            results["transaction"].append(kw)
            
    for kw in FORENSIC_CATEGORIES["betting"]:
        if re.search(r'\b' + re.escape(kw) + r'\b', text_lower):
            results["betting"].append(kw)
            
    return {
        "transaction": list(set(results["transaction"])),
        "betting": list(set(results["betting"]))
    }



# Auto-load .env if present
if os.path.exists(".env"):
    try:
        with open(".env", "r", encoding="utf-8") as _env_f:
            for _line in _env_f:
                _line = _line.strip()
                if _line and not _line.startswith("#") and "=" in _line:
                    _k, _v = _line.split("=", 1)
                    os.environ.setdefault(_k.strip(), _v.strip().strip("'\""))
    except Exception:
        pass

LM_STUDIO_URL = os.environ.get("LM_STUDIO_URL", "http://127.0.0.1:1234/v1")
FALLBACK_LM_STUDIO_URL = "http://10.244.1.54:1234/v1"


def get_lm_studio_active_model(base_url: str = None) -> str:
    """Fetches the currently loaded model ID from LM Studio with fast multi-URL failover."""
    env_url = os.environ.get("LM_STUDIO_URL", "http://127.0.0.1:1234/v1").rstrip("/")
    candidate_urls = [base_url.rstrip("/")] if base_url else [env_url]
    if env_url not in candidate_urls:
        candidate_urls.append(env_url)

    for url in candidate_urls:
        try:
            req = urllib.request.Request(f"{url}/models", headers={"User-Agent": "Python"})
            with urllib.request.urlopen(req, timeout=1.2) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                models = data.get("data", [])
                for m in models:
                    m_id = m.get("id", "")
                    if "embed" not in m_id:
                        return m_id
                if models:
                    return models[0].get("id")
        except Exception:
            continue
    return None


_LM_STUDIO_VISION_DISABLED_UNTIL = 0


def call_lm_studio_vision(image_path: str, prompt_text: str, base_url: str = None, timeout: float = 100.0) -> str:
    """Calls LM Studio Vision API with fast failover and smart retry handling."""
    global _LM_STUDIO_VISION_DISABLED_UNTIL
    if time.time() < _LM_STUDIO_VISION_DISABLED_UNTIL:
        return None

    env_url = os.environ.get("LM_STUDIO_URL", "http://127.0.0.1:1234/v1").rstrip("/")
    candidate_urls = [base_url.rstrip("/")] if base_url else [env_url]
    if env_url not in candidate_urls:
        candidate_urls.append(env_url)
    
    for url in candidate_urls:
        try:
            model_id = get_lm_studio_active_model(url)
            if not model_id:
                continue

            # Optimize image payload: Resize high-res screenshots to max 600px to dramatically reduce vision-token decoding latency
            import io
            with Image.open(image_path) as im:
                im_copy = im.copy()
                if max(im_copy.size) > 600:
                    im_copy.thumbnail((600, 600), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                im_copy.convert("RGB").save(buf, format="JPEG", quality=80)
                base64_image = base64.b64encode(buf.getvalue()).decode("utf-8")

            payload = {
                "model": model_id,
                "messages": [
                    {
                        "role": "system",
                        "content": "You are a concise forensic analyst writing court evidence reports. Output ONLY the 2-3 sentence summary describing the screenshot directly. Do NOT output reasoning steps or constraint checks."
                    },
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt_text},
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:image/jpeg;base64,{base64_image}"}
                            }
                        ]
                    }
                ],
                # 800 tokens allows reasoning models (Gemma-4) to complete internal thinking and output full content
                "max_tokens": 800,
                "temperature": 0.1
            }

            req = urllib.request.Request(
                f"{url}/chat/completions",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"}
            )

            with urllib.request.urlopen(req, timeout=timeout) as resp:
                res_data = json.loads(resp.read().decode("utf-8"))
                if "choices" in res_data and len(res_data["choices"]) > 0:
                    choice = res_data["choices"][0]
                    msg = choice.get("message", {})
                    content = msg.get("content", "").strip()
                    
                    # Clean up any residual <think>...</think> blocks in content
                    if content and "<think>" in content:
                        content = re.sub(r'<think>.*?</think>', '', content, flags=re.DOTALL).strip()
                    
                    if not content and "reasoning_content" in msg:
                        rc = msg["reasoning_content"]
                        if "Final Polish:" in rc:
                            content = rc.split("Final Polish:")[-1].strip()
                        elif "Draft:" in rc:
                            content = rc.split("Draft:")[-1].strip()
                        else:
                            # Pick non-meta lines
                            candidate_lines = [
                                l.strip().lstrip("*#- 123456789.") 
                                for l in rc.split("\n") 
                                if len(l.strip()) > 20 and not any(h in l.lower() for h in ["constraint", "thinking", "step", "drafting"])
                            ]
                            if candidate_lines:
                                content = candidate_lines[-1].strip()

                    if content:
                        summary = content.replace("\n", " ").strip()
                        logger.info(f"LM Studio Vision ({model_id} on {url}) generated summary for {image_path}: {summary}")
                        return summary
        except Exception as e:
            err_msg = str(e).lower()
            logger.warning(f"LM Studio Vision request to {url} failed: {e}")
            # Only engage cooldown if service is completely offline/refused, NOT on a single timeout
            if "connection refused" in err_msg or "no route to host" in err_msg:
                _LM_STUDIO_VISION_DISABLED_UNTIL = time.time() + 60
            continue
    return None


def generate_gemma4b_screenshot_caption(image_path: str, ocr_text: str = "", target_name: str = "") -> str:
    """
    Generates a high-precision, bespoke 2-3 sentence legal narrative caption
    specifically for official court dossier screenshots using LM Studio's google/gemma-4-e4b model.
    """
    if not image_path or not os.path.exists(image_path):
        return ""

    brand_context = f" Target platform brand/domain: '{target_name}'." if target_name else ""
    ocr_context = f" Extracted OCR text context: '{ocr_text[:350]}'." if ocr_text else ""

    prompt = (
        "You are a senior forensic investigator writing an official court evidence report for MeitY and judicial authorities. "
        "Examine this screenshot from the target application."
        f"{brand_context}{ocr_context} "
        "Write a precise 2-3 sentence legal narrative caption for this screenshot. "
        "Describe the interface (e.g. login/authentication workflow, deposit cashier gateway, live betting market/sportsbook, casino lobby, or error screen), "
        "identify visible brand names, currencies (e.g. INR / ₹ / USDT), payment rails (e.g. UPI, NetBanking), or external channels (e.g. WhatsApp, APK download), "
        "and articulate the specific illegal gambling or financial transaction evidence shown. "
        "Output ONLY the 2-3 sentences directly. Do NOT output labels, headings, quotes, or markdown formatting."
    )

    raw = call_lm_studio_vision(image_path, prompt, timeout=100.0)
    if not raw:
        return ""

    clean = re.sub(r'<think>.*?</think>', '', raw, flags=re.DOTALL).strip()
    clean = clean.replace("**", "").replace('"', '').strip()
    clean = " ".join([l.strip() for l in clean.splitlines() if l.strip()])
    return clean


def generate_segment_summary(
    image_path: str = None, 
    ocr_text: str = "", 
    qr_detected: bool = False, 
    banking_score: float = 0.0, 
    crypto_score: float = 0.0, 
    betting_score: float = 0.0,
    timeout_seconds: float = 100.0
) -> str:
    """
    Generates a concise 1-2 sentence forensic summary of a segment proof-frame screenshot.
    Priority 1: Local LM Studio Vision API (http://127.0.0.1:1234) if active.
    Priority 2: Rule-based OCR fallback.
    """
    prompt_text = (
        "You are an expert investigator analyzing screenshots from a video recording of a suspected illegal betting or financial site. "
        "Provide a concise 1-2 sentence summary of what this screenshot displays (e.g. login interface, UPI QR code deposit gateway, "
        f"betting odds slip, wallet balance, or error popup). Extracted OCR text context: '{ocr_text[:300]}'. Be objective and direct."
    )

    # Extract matched keywords by category
    categorized = extract_categorized_keywords(ocr_text) if ocr_text else {"transaction": [], "betting": []}
    bet_str = ", ".join(categorized["betting"]).title() if categorized["betting"] else "None detected"
    tx_str = ", ".join(categorized["transaction"]).title() if categorized["transaction"] else "None detected"

    # ── Priority 1: Check Local LM Studio Vision Server ──
    if image_path and os.path.exists(image_path):
        # Fast check: If image is pure white or unrendered solid background, do not send to LLM
        try:
            with Image.open(image_path) as im:
                small = im.resize((32, 32)).convert("L")
                import numpy as np
                arr = np.array(small)
                if float(np.std(arr)) < 3.0:
                    logger.info(f"Image {image_path} is solid/unrendered (std < 3.0). Bypassing LLM.")
                    return (
                        "**Extracted Keywords**\n\n"
                        "* **Betting Signals:** None detected\n"
                        "* **Transaction Signals:** None detected\n\n"
                        "**Screenshot Summary**\n"
                        "*(Automated detection)* Unrendered or blank frame captured during navigation."
                    )
        except Exception as e:
            logger.debug(f"Blank image check error: {e}")

        # Determine screen type from signals to guide the LLM opening line
        if "utr" in tx_str.lower() or "credited" in tx_str.lower() or "reference id" in tx_str.lower():
            screen_type = "This payment confirmation screen shows"
        elif "deposit" in tx_str.lower() or "upi" in tx_str.lower() or "bank" in tx_str.lower():
            screen_type = "This deposit gateway screen shows"
        elif "withdraw" in tx_str.lower():
            screen_type = "This withdrawal screen shows"
        elif "my bets" in bet_str.lower() or "odds" in bet_str.lower():
            screen_type = "This active betting slip / sportsbook screen shows"
        elif "casino" in bet_str.lower() or "slots" in bet_str.lower():
            screen_type = "This casino lobby screen shows"
        elif "login" in ocr_text.lower() or "sign in" in ocr_text.lower() or "register" in ocr_text.lower():
            screen_type = "This login / registration screen shows"
        elif "bonus" in bet_str.lower() or "welcome" in bet_str.lower() or "promo" in bet_str.lower():
            screen_type = "This promotional / affiliate marketing screen shows"
        elif qr_detected:
            screen_type = "This QR code payment gateway screen shows"
        else:
            screen_type = "This gambling platform screen shows"

        # Fast bypass: If segment has zero text, zero scores, and no QR code, skip LLM call
        if not ocr_text.strip() and not qr_detected and banking_score == 0 and crypto_score == 0 and betting_score == 0:
            return (
                "**Extracted Keywords**\n\n"
                "* **Betting Signals:** None detected\n"
                "* **Transaction Signals:** None detected\n\n"
                "**Screenshot Summary**\n"
                "*(Automated heuristic detection)* General navigation and UI interaction frame."
            )

        local_prompt = (
            f"[OCR CONTEXT]: {ocr_text[:400]}\n"
            f"[BETTING SIGNALS]: {bet_str}\n"
            f"[TRANSACTION SIGNALS]: {tx_str}\n"
            f"[QR CODE DETECTED]: {'Yes' if qr_detected else 'No'}\n\n"
            f"[INSTRUCTION]: You are a senior forensic investigator building an official evidence report for MeitY and the court on an illegal online betting enterprise. "
            f"Write a precise 2-3 sentence legal narrative caption describing this screenshot. "
            f"Start with: '{screen_type}' "
            f"Describe the interface, identify visible brand names, currencies (e.g. INR / ₹ / USDT), or payment methods (e.g. UPI, NetBanking), "
            f"and state the specific illegal gambling or financial transaction evidence shown. Output ONLY the 2-3 sentences directly."
        )
        lm_raw_text = call_lm_studio_vision(image_path, local_prompt, timeout=timeout_seconds)
        if lm_raw_text:
            # ── Hallucination Validator ──
            # Reject if the LLM went completely off-topic or fabricated details without OCR backing
            hallucination_triggers = [
                "pokemon", "netflix", "collage", "video game", 
                "man's hand", "man holding", "popular game", "entertainment",
                "anime", "movie", "cartoon", "youtube", "social media",
                "instagram", "twitter", "facebook"
            ]
            lm_lower = lm_raw_text.lower()
            is_hallucination = any(t in lm_lower for t in hallucination_triggers)
            
            # Reject fabricated transaction numbers if OCR has zero financial signals
            if not ocr_text or len(ocr_text.strip()) < 10:
                if any(k in lm_lower for k in ["apexbet", "987654321", "₹15,000", "utr number confirming"]):
                    is_hallucination = True
            
            if not is_hallucination:
                return (
                    "**Extracted Keywords**\n\n"
                    f"* **Betting Signals:** {bet_str}\n"
                    f"* **Transaction Signals:** {tx_str}\n\n"
                    "**Screenshot Summary**\n"
                    f"{lm_raw_text}"
                )
            else:
                logger.warning(f"LLM summary rejected (hallucination={is_hallucination}). Falling back to rule-based summary.")
                # Fall through to rule-based summary below



    # ── Priority 2: Fallback Rule-Based Summary ──
    parts = []
    if qr_detected:
        parts.append("A scannable QR code was identified on screen")
        
    if banking_score >= 50:
        parts.append("High-confidence banking or payment interface detected")
    elif banking_score >= 20:
        parts.append("General financial keywords present")
        
    if crypto_score >= 50:
        parts.append("High-confidence cryptocurrency wallet or deposit interface detected")
        
    if betting_score >= 50:
        parts.append("High-confidence betting odds or casino match interface observed")
    elif betting_score >= 20:
        parts.append("General sports or gaming keywords present")
        
    if not parts:
        parts.append("General navigation and UI interaction frame")
        
    fallback_summary = ". ".join(parts) + "."
    
    return (
        "**Extracted Keywords**\n\n"
        f"* **Betting Signals:** {bet_str}\n"
        f"* **Transaction Signals:** {tx_str}\n\n"
        "**Screenshot Summary**\n"
        f"*(Automated heuristic detection)* {fallback_summary}"
    )
