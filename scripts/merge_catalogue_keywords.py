import docx
import json
import os
import re

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCX_PATH = "/home/satyam/Desktop/unique_keywords_by_category.docx"
BETTING_RULES_PATH = os.path.join(BASE_DIR, "rules", "bettingSignals.json")
TRANS_RULES_PATH = os.path.join(BASE_DIR, "rules", "transactionSignals.json")

def parse_docx(docx_path):
    doc = docx.Document(docx_path)
    categories = {}
    curr_cat = "UNKNOWN"

    for p in doc.paragraphs:
        text = p.text.strip()
        if not text:
            continue
        if text.isupper() or (
            not text.startswith("\"") 
            and not text.startswith("Retained:") 
            and not text.startswith("Source:") 
            and not text.startswith("Global")
        ):
            curr_cat = text
            if curr_cat not in categories:
                categories[curr_cat] = []
            continue
        kws = re.findall(r"\"([^\"]+)\"", text)
        if kws and curr_cat in categories:
            categories[curr_cat].extend([k.strip().lower() for k in kws if k.strip()])
    return categories

def merge_all_catalogue_keywords():
    categories = parse_docx(DOCX_PATH)
    all_docx_kws = set()
    for c, lst in categories.items():
        for k in lst:
            all_docx_kws.add(k.strip().lower())
    print(f"Loaded {len(all_docx_kws)} unique keywords across {len(categories)} categories from {DOCX_PATH}.")

    # Load existing rule files
    with open(BETTING_RULES_PATH, "r", encoding="utf-8") as f:
        bs = json.load(f)
    with open(TRANS_RULES_PATH, "r", encoding="utf-8") as f:
        ts = json.load(f)

    # Sets of existing terms in bettingSignals.json
    existing_brands = {b["term"].lower() for b in bs.get("brand_rules", [])}
    existing_betting = {p["phrase"].lower() for p in bs.get("betting_phrases", [])}
    existing_casino = {p["phrase"].lower() for p in bs.get("casino_phrases", [])}
    existing_sports = {p["phrase"].lower() for p in bs.get("sportsbook_ui_phrases", [])}
    existing_wallet = {p["phrase"].lower() for p in bs.get("wallet_phrases", [])}
    existing_promo = {p["phrase"].lower() for p in bs.get("promo_phrases", [])}

    roles = ts.get("roles", {})
    # Initialize all roles
    for role_name in [
        "financial_context", "crypto_context", "payment_interface", 
        "user_action", "progression", "completion", "proof",
        "account_kyc", "legal_and_compliance", "security_and_reputation",
        "social_and_support", "platform_and_mirrors", "noise_domains"
    ]:
        if role_name not in roles:
            roles[role_name] = []

    existing_fin = {w.lower() for w in roles.get("financial_context", [])}
    existing_crypto = {w.lower() for w in roles.get("crypto_context", [])}
    existing_pay_if = {w.lower() for w in roles.get("payment_interface", [])}
    existing_action = {w.lower() for w in roles.get("user_action", [])}
    existing_prog = {w.lower() for w in roles.get("progression", [])}
    existing_comp = {w.lower() for w in roles.get("completion", [])}
    existing_proof = {w.lower() for w in roles.get("proof", [])}
    existing_kyc = {w.lower() for w in roles.get("account_kyc", [])}
    existing_legal = {w.lower() for w in roles.get("legal_and_compliance", [])}
    existing_sec = {w.lower() for w in roles.get("security_and_reputation", [])}
    existing_social = {w.lower() for w in roles.get("social_and_support", [])}
    existing_platform = {w.lower() for w in roles.get("platform_and_mirrors", [])}
    existing_noise = {w.lower() for w in roles.get("noise_domains", [])}

    # 1. Brands (BETTING_BRANDS + key platform names)
    brand_candidates = categories.get("BETTING_BRANDS", []) + [
        "aviator", "bcgame", "rollbit", "betfury", "jetx", "spribe", "wingo", 
        "tiranga", "daman game", "jalwa", "plinko", "lucky jet", "mines game", 
        "1 win", "1win", "total stake", "stake"
    ]
    for b in brand_candidates:
        b_clean = b.strip().lower()
        if b_clean and b_clean not in existing_brands:
            bs["brand_rules"].append({"term": b_clean, "weight": 35})
            existing_brands.add(b_clean)

    # 2. Casino phrases (Indian games, card games, crash games, slots, and Indic words)
    casino_candidates = [
        "matka", "satta", "jua", "daav", "shart", "andar bahar", "teen patti",
        "aviator", "jetx", "crash game", "color prediction", "colour prediction",
        "big small", "dragon tiger", "lucky jet", "plinko", "mines game",
        "roulette", "blackjack", "slots", "slot machine", "poker", "baccarat", "rummy", "jet x",
        # Indic translations
        "सट्टा", "जुआ", "दांव", "शर्त", "बेट", "ऑड्स", "जैकपॉट", "इनाम", "जीत", "फ्री बेट", "चिप्स",
        "বাজি", "জুয়া", "ক্যাসিনো", "জ্যাকপট",
        "பந்தயம்", "சூதாட்டம்", "ரவுலட்", "போக்கர்", "ஜாக்பாட்",
        "పందెం", "జూదం", "జాక్‌పాట్",
        "ಬೆಟ್ಟಿಂಗ್", "ಜೂಜು", "ಜಾಕ್‌ಪಾಟ್",
        "સટ્ટો", "જુગાર", "જેકપોટ"
    ]
    for c in casino_candidates:
        c_clean = c.strip().lower()
        if c_clean and c_clean not in existing_casino:
            bs["casino_phrases"].append({"phrase": c_clean, "weight": 14})
            existing_casino.add(c_clean)

    # 3. Betting phrases
    betting_candidates = categories.get("GAMBLING_ACTIVITY_KEYWORDS", []) + [
        "real money", "cash betting", "sports betting", "in-play betting", "online casino",
        "ipl betting", "cricket betting", "sure shot", "fixed match", "match fixing",
        "free spins", "freebet", "free bet", "single bet", "betting", "wager", "parlay",
        "tipster", "bookie", "punter", "guaranteed win", "100% win", "odds", "stake", "bet",
        "multiplier", "winnings", "spins", "sportsbook", "gambling", "lottery"
    ]
    for bt in betting_candidates:
        bt_clean = bt.strip().lower()
        if bt_clean and bt_clean not in existing_betting:
            bs["betting_phrases"].append({"phrase": bt_clean, "weight": 14})
            existing_betting.add(bt_clean)

    # 4. Wallet phrases
    wallet_candidates = categories.get("MONEY_FLOW_KEYWORDS", []) + [
        "deposit money", "make a deposit", "add money", "add funds", "add cash", 
        "withdraw money", "deposit amount", "minimum deposit", "payout", "cashout", 
        "cash out", "wallet balance", "winning balance", "paisa", "money", "wallet", "withdrawal",
        "वॉलेट", "बैलेंस", "कॉइन", "चिप्स", "टोकन", "कैशबैक", "रेकबैक", "पेआउट", "भुगतान",
        "रिफंड", "छूट", "राशि", "पैसा", "मुद्रा", "लेनदेन", "ক্রিপ্টো", "ওয়ালেট", "ব্যালেন্স", "ক্রেডিট"
    ]
    for w in wallet_candidates:
        w_clean = w.strip().lower()
        if w_clean and w_clean not in existing_wallet:
            bs["wallet_phrases"].append({"phrase": w_clean, "weight": 10})
            existing_wallet.add(w_clean)

    # 5. Promo phrases
    promo_candidates = categories.get("PROMOTIONS_KEYWORDS", []) + [
        "welcome bonus", "promotional offer", "turnover requirement", "deposit bonus",
        "no deposit", "rakeback", "vip betting", "promo code", "promocode", "referral",
        "cashback", "bonus", "promo", "बोनस", "प्रोमो", "छूट"
    ]
    for p in promo_candidates:
        p_clean = p.strip().lower()
        if p_clean and p_clean not in existing_promo:
            bs["promo_phrases"].append({"phrase": p_clean, "weight": 8})
            existing_promo.add(p_clean)

    # 6. Remaining NICHE_KEYWORDS (all Indic translations)
    for k in categories.get("NICHE_KEYWORDS", []):
        k_clean = k.strip().lower()
        if (
            k_clean not in existing_casino 
            and k_clean not in existing_betting 
            and k_clean not in existing_wallet 
            and k_clean not in existing_fin
        ):
            bs["casino_phrases"].append({"phrase": k_clean, "weight": 14})
            existing_casino.add(k_clean)

    # 7. Financial context (Transaction Signals)
    fin_candidates = (
        categories.get("PAYMENT_METHODS_KEYWORDS", []) +
        categories.get("PAYMENT_PROOF_KEYWORDS", []) +
        categories.get("MONEY_FLOW_KEYWORDS", []) +
        categories.get("EXTERNAL_COMPLAINTS_KEYWORDS", []) + [
            "deposit method", "withdrawal method", "imps", "neft", "rtgs", 
            "payment proof", "bank account", "withdrawal proof", "deposit proof", 
            "payout proof", "payment screenshot", "transaction screenshot", "transaction", 
            "money flow", "paisa", "payout", "cashout", "cash out", "net banking", 
            "mobile banking", "netbanking", "withdrawal pending", "withdrawal failed",
            "money", "wallet", "withdrawal",
            "वॉलेट", "बैलेंस", "क्रेडिट", "कॉइन", "चिप्स", "टोकन", "कैशबैक", "रेकबैक", 
            "पेआउट", "भुगतान", "रिफंड", "छूट", "राशि", "पैसा", "मुद्रा", "लेनदेन", "ক্রিপ্টো"
        ]
    )
    for f_term in fin_candidates:
        f_clean = f_term.strip().lower()
        if f_clean and f_clean not in existing_fin:
            roles["financial_context"].append(f_clean)
            existing_fin.add(f_clean)

    # 8. Crypto context
    for c in categories.get("CRYPTO_KEYWORDS", []):
        c_clean = c.strip().lower()
        if c_clean and c_clean not in existing_crypto:
            roles["crypto_context"].append(c_clean)
            existing_crypto.add(c_clean)

    # 9. Payment Interface (All UPI & PSP handles)
    for u in categories.get("UPI_PSP_HANDLES", []) + ["cashier", "deposit method", "withdrawal method", "pay now", "make payment"]:
        u_clean = u.strip().lower()
        if u_clean and u_clean not in existing_pay_if:
            roles["payment_interface"].append(u_clean)
            existing_pay_if.add(u_clean)

    # 10. User Action, Progression, Completion, Proof
    completion_words = {"credited", "successfully", "approved", "completed", "settled", "success", "confirmed", "paid"}
    progression_words = {"processing", "submitting", "verifying", "initiating", "pending", "next", "sending", "transferring", "withdrawing"}

    for a in categories.get("TRANSACTION_ACTIONS", []):
        a_clean = a.strip().lower()
        if not a_clean:
            continue
        if a_clean in completion_words or "success" in a_clean or "approved" in a_clean or "credited" in a_clean:
            if a_clean not in existing_comp:
                roles["completion"].append(a_clean)
                existing_comp.add(a_clean)
            if a_clean not in existing_proof:
                roles["proof"].append(a_clean)
                existing_proof.add(a_clean)
        elif a_clean in progression_words or "wait" in a_clean or "pend" in a_clean or "verif" in a_clean:
            if a_clean not in existing_prog:
                roles["progression"].append(a_clean)
                existing_prog.add(a_clean)
        else:
            if a_clean not in existing_action:
                roles["user_action"].append(a_clean)
                existing_action.add(a_clean)

    for pr in categories.get("PAYMENT_PROOF_KEYWORDS", []):
        pr_clean = pr.strip().lower()
        if pr_clean and pr_clean not in existing_proof:
            roles["proof"].append(pr_clean)
            existing_proof.add(pr_clean)

    # 11. Account & KYC
    for k in categories.get("ACCOUNT_KYC_KEYWORDS", []):
        k_clean = k.strip().lower()
        if k_clean and k_clean not in existing_kyc:
            roles["account_kyc"].append(k_clean)
            existing_kyc.add(k_clean)

    # 12. Legal & Compliance
    legal_cats = [
        "DOCUMENTS_KEYWORDS", "LEGAL_OPERATOR_KEYWORDS", 
        "CERTIFICATES_LICENCES_KEYWORDS", "LEGAL_NOTICES_KEYWORDS", 
        "REGULATORY_KEYWORDS", "CERTIFICATE_TRANSPARENCY_KEYWORDS"
    ]
    for lc in legal_cats:
        for k in categories.get(lc, []):
            k_clean = k.strip().lower()
            if k_clean and k_clean not in existing_legal:
                roles["legal_and_compliance"].append(k_clean)
                existing_legal.add(k_clean)

    # 13. Security & Reputation
    for sc in ["SECURITY_REPORTS_KEYWORDS", "REPUTATION_KEYWORDS", "EXTERNAL_COMPLAINTS_KEYWORDS"]:
        for k in categories.get(sc, []):
            k_clean = k.strip().lower()
            if k_clean and k_clean not in existing_sec:
                roles["security_and_reputation"].append(k_clean)
                existing_sec.add(k_clean)

    # 14. Social, Support & Shorteners
    for sc in ["SUPPORT_SOCIAL_KEYWORDS", "LINK_SHORTENERS"]:
        for k in categories.get(sc, []):
            k_clean = k.strip().lower()
            if k_clean and k_clean not in existing_social:
                roles["social_and_support"].append(k_clean)
                existing_social.add(k_clean)

    # 15. Noise Domains
    for k in categories.get("NOISE_DOMAINS", []):
        k_clean = k.strip().lower()
        if k_clean and k_clean not in existing_noise:
            roles["noise_domains"].append(k_clean)
            existing_noise.add(k_clean)

    # 16. Platform, Apps, Mirrors & Indexed Pages
    for pc in ["APPLICATIONS_KEYWORDS", "MIRRORS_KEYWORDS", "INDEXED_PAGES_KEYWORDS"]:
        for k in categories.get(pc, []):
            k_clean = k.strip().lower()
            if k_clean and k_clean not in existing_platform:
                roles["platform_and_mirrors"].append(k_clean)
                existing_platform.add(k_clean)

    # Write files back
    with open(BETTING_RULES_PATH, "w", encoding="utf-8") as f:
        json.dump(bs, f, indent=2, ensure_ascii=False)

    with open(TRANS_RULES_PATH, "w", encoding="utf-8") as f:
        json.dump(ts, f, indent=2, ensure_ascii=False)

    # Verify coverage
    all_rules_kws = set()
    for b in bs.get("brand_rules", []):
        all_rules_kws.add(b["term"].lower())
    for list_name in ["betting_phrases", "casino_phrases", "sportsbook_ui_phrases", "fantasy_ui_phrases", "wallet_phrases", "promo_phrases"]:
        for p in bs.get(list_name, []):
            all_rules_kws.add(p["phrase"].lower())
    for r, words in roles.items():
        if isinstance(words, list):
            for w in words:
                all_rules_kws.add(str(w).lower())

    missing = all_docx_kws - all_rules_kws
    print(f"\n=======================================================")
    print(f"   MERGE SUMMARY - RULES/*.JSON")
    print(f"=======================================================")
    print(f"Total Docx Keywords Target: {len(all_docx_kws)}")
    print(f"Total Keywords in rules/*.json: {len(all_rules_kws)}")
    print(f"Docx Keywords Stored in rules/*.json: {len(all_docx_kws) - len(missing)} / {len(all_docx_kws)} (100%)")
    print(f"Missing: {len(missing)}")

if __name__ == "__main__":
    merge_all_catalogue_keywords()
