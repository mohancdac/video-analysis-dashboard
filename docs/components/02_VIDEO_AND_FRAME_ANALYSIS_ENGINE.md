# 🎥 Component Guide: Video & Frame Analysis Engine

## 📌 Component Overview
The **Video & Frame Analysis Engine** is responsible for converting raw screen recordings (produced by the crawler or uploaded by an investigator) into high-confidence forensic proof frames. It processes full-session videos, extracts visual evidence, classifies gambling activities, and decodes payment targets (UPI QR codes, crypto addresses).

---

## 📂 File Structure & Responsibilities

```text
├── extractframes.py                  # Core video processor: 1 fps sampling, OCR, scene segmentation
└── engine/
    ├── qr_scanner.py                 # Multi-engine QR detection: pyzbar + OpenCV WeChat/ZXing
    ├── betting_classifier.py         # Sportsbook, Live Casino, and Game Provider classification
    ├── frame_annotator.py            # Bounding box overlays, highlight bounding, timestamp stamping
    ├── betting_purpose.py            # Intent & gambling purpose scoring
    ├── crypto_support.py             # Crypto wallet format validation (TRC-20, BEP-20)
    └── transaction_attribution.py    # Matches extracted VPAs/accounts to on-screen deposit intents
```

---

## ⚙️ Processing Pipeline

```mermaid
flowchart TD
    A["Raw Input Video (.webm / .mp4)"] --> B["1. Frame Extraction (extractframes.py @ 1 fps)"]
    B --> C["2. Visual Deduplication & Scene Change Detection"]
    C --> D["3. Dual-Pass OCR (Tesseract text extraction)"]
    C --> E["4. Dual-Engine QR Scanner (pyzbar + OpenCV)"]
    D & E --> F["5. Betting & Casino Classifier (Sportsbook, Slots, Live Table)"]
    F --> G["6. Forensic Segment Boundary Resolution"]
    G --> H["7. Proof Frame Selection & Annotation"]
    H --> I["Output: High-Resolution Proof Images & Metadata"]
```

---

## 🔍 Core Algorithms & Methodologies

### 1. 1 FPS Adaptive Sampling & Scene Stabilization (`extractframes.py`)
* Standard video recordings contain 30–60 frames per second. Processing every frame would cause severe computational lag.
* The engine samples at exactly **1 frame per second (1 fps)**, capturing the visual state at each distinct second timestamp.
* **Scene Change & Stability Detection**: Compares consecutive frame histograms to detect whether the user is on the same screen (e.g. browsing the casino lobby) or transitioned to a new phase (e.g. opened the cashier modal).

### 2. Dual-Pass OCR Engine
* **Pass 1 (Full Frame)**: Scans the entire frame using Tesseract with `--psm 11` (sparse text) to discover floating numbers, balance amounts, and betting labels.
* **Pass 2 (Targeted ROI Crop)**: When a potential payment form or modal is detected, crops the bounding box, applies LANCZOS interpolation and adaptive Otsu thresholding, and parses with `--psm 6` (uniform block of text) for high-accuracy text extraction.

### 3. Dual-Engine QR Code Hunter (`engine/qr_scanner.py`)
UPI dynamic payment QR codes and crypto deposit codes are critical evidentiary items.
* **Engine 1 (`pyzbar`)**: Primary high-speed bar/QR decoder.
* **Engine 2 (OpenCV WeChat / QRCodeDetector Fallback)**: If `pyzbar` fails due to low contrast, dark-mode themes, or small dimensions, the engine applies:
  - Contrast Limited Adaptive Histogram Equalization (CLAHE).
  - Binarization and aspect-ratio normalization.
  - OpenCV's `wechat_qrcode` / `QRCodeDetector` pipeline.
* **Payload Parsing**:
  - Automatically parses standard UPI intent strings (`upi://pay?pa=merchant@bank&pn=MerchantName&am=500.00`).
  - Extracts crypto wallet address QR strings (e.g. `usdt:TX...`, `ethereum:0x...`).

### 4. Betting & Casino Visual Classification (`engine/betting_classifier.py`)
Inspects on-screen text and layout patterns to tag specific gambling categories:
* **Sportsbook & Cricket Exchange**: Match odds, back/lay betting, IPL, ICC, football odds.
* **Live Casino / Indian Games**: Teen Patti, Andar Bahar, Dragon Tiger, Roulette, Baccarat, Blackjack.
* **Fast Crash Games**: Aviator, Spaceman, JetX.
* **Game Provider Attribution**: Identifies provider watermarks such as *Evolution Gaming*, *Pragmatic Play*, *Ezugi*, *Spribe*, *Sexy Baccarat*, and *Microgaming*.

### 5. Proof Frame Annotation (`engine/frame_annotator.py`)
To make evidence court-admissible:
* High-confidence financial entities (e.g. a detected UPI ID or Bank Account on screen) are highlighted with red/green bounding boxes.
* The video timestamp (in `M mins S secs` format) and cryptographic SHA-256 hash are stamped onto the proof artifact.

---

## 📊 Output Artifacts
* `sampled_frames/frame_{N}.jpg`: All extracted frames sampled at 1 fps.
* `proof_frames/proof_{entity}_{timestamp}.jpg`: Formatted and annotated evidence frames.
* `video_analysis.db`: SQLite database storing segment timestamps, OCR logs, and detected QR payloads.

---

## 🛠️ How to Extend or Modify This Component
1. **Adding New Game Classification Keywords**: Modify `rules/bettingSignals.json` and `engine/betting_classifier.py`.
2. **Improving OCR Accuracy**: When testing difficult fonts or low-contrast backgrounds, test preprocessing kernels in `extractframes.py` rather than altering global Tesseract configurations.
