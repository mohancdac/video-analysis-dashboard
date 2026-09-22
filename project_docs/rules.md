# Forensic Detection Rules & Governance Constraints

---

### 1. Forensic Categorization Rules

The computer vision and OCR engine (`extractframes.py`) classifies detected keywords into 5 regulatory categories:

```
┌───────────────────┬──────────────────────────────────┬────────────────────────┐
│ Category          │ Detection Patterns & Keywords     │ Bounding Box Color     │
├───────────────────┼──────────────────────────────────┼────────────────────────┤
│ 🟢 Financial       │ UPI, Bank Transfer, Deposit,      │ Emerald Green          │
│                   │ Withdrawal, Wallet, INR (₹), Net │ (0, 255, 0)            │
│                   │ Banking, IMPS, NEFT, IFSC        │                        │
├───────────────────┼──────────────────────────────────┼────────────────────────┤
│ 🔵 Gaming         │ Casino, Sportsbook, Slots, Live  │ Amber / Blue           │
│                   │ Dealer, Roulette, Odds, Bet,     │ (255, 128, 0)          │
│                   │ In-Play, Stake, Wager            │                        │
├───────────────────┼──────────────────────────────────┼────────────────────────┤
│ 🟡 Authentication │ Login, Register, OTP, Password,  │ Cyan / Yellow          │
│                   │ Account ID, Mobile No, Sign Up   │ (0, 255, 255)          │
├───────────────────┼──────────────────────────────────┼────────────────────────┤
│ 🟣 Legal          │ Terms & Conditions, License,     │ Purple                 │
│                   │ Curaçao, Malta, 18+, Privacy     │ (128, 0, 128)          │
│                   │ Policy, Responsible Gambling     │                        │
├───────────────────┼──────────────────────────────────┼────────────────────────┤
│ 🔴 Payment        │ Decoded UPI QR Codes, Merchant   │ Crimson Red            │
│    Indicator      │ VPA, Preset Amount, 12-Digit     │ (0, 0, 255)            │
│                   │ UTR Ref ID, Proof Upload         │                        │
└───────────────────┴──────────────────────────────────┴────────────────────────┘
```

---

### 2. Pattern Matching Rules

#### 2.1 UPI Handle Validation (Regex)
```regex
[a-zA-Z0-9.\-_]+@[a-zA-Z0-9]+
```
Matches handles such as `merchant@ybl`, `paytmqr123@paytm`, `kixo9pay@okicici`.

#### 2.2 IFSC Code Validation (Regex)
```regex
^[A-Z]{4}0[A-Z0-9]{6}$
```
Matches valid Indian Financial System Codes (e.g. `SBIN0001234`, `HDFC0000123`).

#### 2.3 Cryptocurrency Address Patterns
* **Bitcoin (BTC)**: `^(1|3|bc1)[a-zA-HJ-NP-Z0-9]{25,39}$`
* **Tron TRC-20**: `^T[a-zA-Za-zA-Z0-9]{33}$`
* **Ethereum ERC-20**: `^0x[a-fA-F0-9]{40}$`

---

### 3. Governance & Chain-of-Custody Constraints

1. **Cryptographic Proof**: Every source video recording captured during a crawl must have its MD5 and SHA-256 hashes calculated immediately and stored in `evidence_report.json` and `evidence_report.docx`.
2. **Jargon Reduction**: Reports must use plain regulatory terminology ("WEBSITE EVIDENCE REPORT", "Decoded QR Code Details", "Summary & Key Details") avoiding overly complex internal jargon.
3. **Data Protection**: Local seed account credentials (`rules/seed_accounts.csv`) must remain strictly local and excluded from version control (`.gitignore`).
