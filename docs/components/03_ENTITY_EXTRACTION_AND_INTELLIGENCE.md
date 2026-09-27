# 🕵️ Component Guide: Entity Extraction & Intelligence (`engine/entity_extractor.py`)

## 📌 Component Overview
The **Entity Extraction & Forensic Intelligence Engine** aggregates, normalizes, deduplicates, and validates actionable investigative entities gathered during crawling and video analysis.

It is responsible for identifying:
1. **Financial Rails**: UPI VPAs, Bank Accounts, IFSC Codes, Crypto Wallet Addresses (TRC-20, BEP-20, BTC), and Payment Gateway endpoints.
2. **Social Intelligence**: Official Telegram channels, WhatsApp agent numbers, Instagram, YouTube, Facebook, and LiveChat widgets.
3. **Corporate & Regulatory Claims**: Offshore gambling licenses (Curaçao, Malta MGA, Isle of Man, Costa Rica), parent operating companies, and registered business addresses.
4. **Technical Infrastructure**: SSL certificate fingerprints (SHA-256), server IP/ASN geolocation, and CDN detection.

---

## 📂 File Structure & Responsibilities

```text
engine/
├── entity_extractor.py           # Core aggregation hub: parses text, frames, and network APIs into structured entities
├── transaction_attribution.py    # Matches extracted payment entities with on-screen deposit intents
├── scoring.py                    # Computes forensic confidence scores across extracted evidence
├── crypto_support.py             # Validates cryptocurrency addresses using checksums and regex
└── sheet_sync.py                 # (Optional) Syncs verified entities to investigator spreadsheets
```

---

## ⚙️ Core Extraction Capabilities

### 1. Banking & Payment Rail Extraction
The engine uses high-precision regular expressions, Luhn checksums, and IFSC bank validation:
* **UPI Virtual Payment Addresses (VPAs)**:
  - Matches patterns like `[a-zA-Z0-9.\-_]{2,256}@[a-zA-Z]{2,64}` against known banking handles (e.g. `@okhdfcbank`, `@paytm`, `@ybl`, `@ibl`, `@axl`, `@sbi`).
  - Decodes UPI intent URLs (`upi://pay?pa=...&pn=...`).
* **Bank Account Details**:
  - Extracts 9 to 18-digit account numbers associated with labels like *"Account Number"*, *"A/C No"*, *"Beneficiary Account"*.
  - Matches valid 11-character Indian Financial System Codes (IFSC) matching `^[A-Z]{4}0[A-Z0-9]{6}$`.
  - Links beneficiary account names to the specific deposit transaction.
* **Cryptocurrency Wallet Addresses**:
  - **TRC-20 (USDT on Tron)**: Validates base58 strings starting with `T` (length 34).
  - **BEP-20 / ERC-20 (USDT / ETH on BSC / Ethereum)**: Validates hex strings starting with `0x` (length 42).
  - **Bitcoin**: Validates addresses starting with `1`, `3`, or `bc1`.

---

### 2. Social Media & Communication Intelligence
Extracts operator identity across both public and authenticated stages:

| Platform | Extraction Pattern / Target | Example Captured Data |
| :--- | :--- | :--- |
| **Telegram** | `t.me/(joinchat/)?([a-zA-Z0-9_]{4,})` | `https://t.me/OfficialPuntitVIP` |
| **WhatsApp** | `wa.me/(\d+)`, `api.whatsapp.com/send?phone=(\d+)` | `+91 9876543210` |
| **Instagram** | `instagram.com/([a-zA-Z0-9_.]+)` | `@puntit_official` |
| **YouTube** | `youtube.com/(@?[a-zA-Z0-9_-]+)` | `https://youtube.com/@puntitcricket` |
| **Facebook** | `facebook.com/([a-zA-Z0-9.]+)` | `fb.com/puntitcasino` |
| **Live Chat** | Embedded scripts for Tawk.to, LiveChat, Zendesk | LiveChat Widget ID & direct endpoint |

---

### 3. Corporate & Regulatory Licensing Intelligence
* Scrapes footers and *"Terms and Conditions"* / *"About Us"* pages.
* Identifies regulatory bodies and license certificate seals:
  - **Curaçao eGaming**: Antillephone N.V. (8048/JAZ), Gaming Curaçao (365/JAZ), Curaçao Interactive Licensing (5536/JAZ).
  - **Malta Gaming Authority (MGA)**: MGA/B2C/... licenses.
  - **Anjouan / Costa Rica / Kahnawake / Isle of Man**.
* **WAF Sanitization Filter**: Strictly blacklists infrastructure terms (e.g. *Cloudflare Ray ID*, *DDoS protection*, *Akamai*, *Amazon CloudFront*) to ensure technical proxy notices are not misidentified as gambling operators.

---

### 4. Technical & Network Intelligence
* **SSL Fingerprint**: Extracts the SHA-256 certificate thumbprint, issuer, validity period, and Common Name (CN).
* **IP & ASN Geolocation**: Resolves domain IP, hosting Autonomous System Number (ASN), ISP name, and hosting country.

---

## 📄 Output: `crawler_forensics.json` Schema

All findings are persisted in a standardized JSON structure under `outputs/{task_id}/crawler_forensics.json`:

```json
{
  "task_id": 303,
  "url": "https://www.puntit-cricket.com",
  "domain": "puntit-cricket.com",
  "ssl_fingerprint_sha256": "8a3f...e4d1",
  "server_ip": "104.21.54.12",
  "server_asn": "AS13335 CLOUDFLARENET",
  "payment_entities": {
    "upi_vpas": [
      {
        "vpa": "merchant.pay@okhdfcbank",
        "merchant_name": "Royal Gaming Services",
        "detected_via": "QR_CODE_SCAN",
        "timestamp": "01m 24s",
        "frame_path": "proof_frames/proof_upi_01m_24s.jpg"
      }
    ],
    "bank_accounts": [
      {
        "bank_name": "ICICI Bank",
        "account_number": "123405009876",
        "ifsc": "ICIC0001234",
        "beneficiary_name": "Starlight Enterprise"
      }
    ],
    "crypto_wallets": [
      {
        "chain": "TRC-20",
        "currency": "USDT",
        "address": "TXYz89abcdef1234567890abcdef123456"
      }
    ]
  },
  "social_intelligence": {
    "telegram": ["https://t.me/PuntitOfficial", "https://t.me/PuntitVIPSupport"],
    "whatsapp": ["+919876543210"],
    "instagram": ["https://instagram.com/puntit_cricket"],
    "youtube": ["https://youtube.com/@puntit_cricket"],
    "livechat": ["https://direct.lc.chat/1234567/"]
  },
  "legal_intelligence": {
    "claimed_license": "Curaçao eGaming 8048/JAZ",
    "operating_company": "Star Entertainment Ltd.",
    "registered_address": "Heelsumstraat 51, E-Commerce Park, Curaçao"
  },
  "apks": [
    {
      "url": "https://puntit-cricket.com/app/puntit.apk",
      "package_name": "com.puntit.cricket",
      "sha256": "4b5c...7a8b"
    }
  ]
}
```

---

## 🛠️ How to Extend or Modify This Component
1. **Adding a New Payment Identifier**: Add regex patterns in `engine/entity_extractor.py` under the appropriate extraction category.
2. **Updating Social Harvesters**: Ensure any new platform patterns are mirrored in both [`crawler_engine/social_harvester.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/crawler_engine/social_harvester.py) and [`engine/entity_extractor.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/engine/entity_extractor.py).
