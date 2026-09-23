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

LM_STUDIO_URL = os.environ.get("LM_STUDIO_URL", "http://10.244.1.54:1234/v1")
FALLBACK_LM_STUDIO_URL = "http://127.0.0.1:1234/v1"


def get_lm_studio_active_model(base_url: str = None) -> str:
    """Fetches the currently loaded model ID from LM Studio."""
    urls = [base_url] if base_url else [LM_STUDIO_URL, FALLBACK_LM_STUDIO_URL]
    for url in urls:
        if not url:
            continue
        try:
            req = urllib.request.Request(f"{url}/models", headers={"User-Agent": "Python"})
            with urllib.request.urlopen(req, timeout=2.0) as resp:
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


def call_lm_studio_vision(image_path: str, prompt_text: str, base_url: str = None) -> str:
    """Calls LM Studio Vision API (OpenAI compatible format) with automatic failover."""
    target_urls = [base_url] if base_url else [LM_STUDIO_URL, FALLBACK_LM_STUDIO_URL]
    
    for url in target_urls:
        if not url:
            continue
        try:
            model_id = get_lm_studio_active_model(url)
            if not model_id:
                continue

            # Optimize image payload: Resize high-res screenshots to max 1024px to dramatically reduce vision-token decoding latency
            import io
            with Image.open(image_path) as im:
                im_copy = im.copy()
                if max(im_copy.size) > 1024:
                    im_copy.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                im_copy.convert("RGB").save(buf, format="JPEG", quality=85)
                base64_image = base64.b64encode(buf.getvalue()).decode("utf-8")

            payload = {
                "model": model_id,
                "messages": [
                    {
                        "role": "system",
                        "content": "You are a concise analyst writing evidence reports. Output ONLY the 2-3 sentence summary describing the screenshot directly. Do NOT output reasoning steps or constraint checks."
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
                # 650 tokens allows reasoning models (Gemma-4) to complete internal thinking and output full content
                "max_tokens": 650,
                "temperature": 0.1
            }

            req = urllib.request.Request(
                f"{url}/chat/completions",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"}
            )

            # 90.0s socket timeout gives sufficient safety margin under multi-segment queuing
            with urllib.request.urlopen(req, timeout=90.0) as resp:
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
            logger.warning(f"LM Studio Vision request to {url} failed: {e}")
            continue
    return None


def generate_segment_summary(
    image_path: str = None, 
    ocr_text: str = "", 
    qr_detected: bool = False, 
    banking_score: float = 0.0, 
    crypto_score: float = 0.0, 
    betting_score: float = 0.0,
    timeout_seconds: float = 12.0
) -> str:
    """
    Generates a concise 1-2 sentence forensic summary of a segment proof-frame screenshot.
    Priority 1: Local LM Studio Vision API (http://127.0.0.1:1234) if active.
    Priority 2: Rule-based OCR fallback.
    """
    prompt_text = (
        "You are a digital forensics expert analyzing screenshots from a video recording of a suspected illegal betting or financial site. "
        "Provide a concise 1-2 sentence forensic summary of what this screenshot displays (e.g. login interface, UPI QR code deposit gateway, "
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

        local_prompt = (
            f"[OCR CONTEXT]: {ocr_text[:400]}\n"
            f"[BETTING SIGNALS]: {bet_str}\n"
            f"[TRANSACTION SIGNALS]: {tx_str}\n"
            f"[QR CODE DETECTED]: {'Yes' if qr_detected else 'No'}\n\n"
            f"[INSTRUCTION]: You are a senior forensic investigator building a legal evidence report on an illegal online betting and financial crime case. "
            f"Write exactly 3-4 sentences. "
            f"You MUST start your response with: '{screen_type}' "
            f"Then identify the platform name if visible, describe the specific financial or betting activity shown, "
            f"and state why this screenshot constitutes forensic evidence of illegal activity. "
            f"Focus ONLY on: account numbers, UPI IDs, bank names, UTR numbers, QR codes, deposit/withdrawal amounts, betting markets, and brand names. "
            f"Do NOT describe colors, layouts, or button designs. Do NOT use generic phrases like 'easy navigation'."
        )
        lm_raw_text = call_lm_studio_vision(image_path, local_prompt, LM_STUDIO_URL)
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
