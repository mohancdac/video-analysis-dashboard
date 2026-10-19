# UI/UX & Component Design System Document

---

### 1. Design System Overview

The platform presentation layer is built around a modern, high-contrast, dark-mode dashboard tailored for regulatory investigators and forensic analysts.

---

### 2. Design Tokens & Visual Hierarchy

#### 2.1 Palette & Color Tokens
* **Background Primary**: `#0F172A` (Slate 900)
* **Card & Surface Background**: `#1E293B` (Slate 800)
* **Border Token**: `#334155` (Slate 700)
* **Primary Text**: `#F8FAFC` (Slate 50)
* **Secondary Text**: `#94A3B8` (Slate 400)
* **Accent Primary**: `#3B82F6` (Blue 500)
* **Accent Success**: `#10B981` (Emerald 500)
* **Accent Alert**: `#EF4444` (Crimson 500)

#### 2.2 Category Color Standards
* **Financial**: `#10B981` (Emerald Green)
* **Gaming**: `#3B82F6` (Royal Blue)
* **Authentication**: `#06B6D4` (Cyan)
* **Legal / Social**: `#8B5CF6` (Purple)
* **Payment Indicator**: `#EF4444` (Crimson Red)

---

### 3. Component Hierarchy

```
┌─────────────────────────────────────────────────────────────────────────────┐
│ 🖥️ FORENSIC INVESTIGATOR COMMAND CENTER                                    │
├───────────────────────────────┬─────────────────────────────────────────────┤
│ 📌 SIDEBAR OPERATIONS         │ 🎬 VIDEO PLAYBACK & SYNCHRONIZED EXPLORER   │
│ • Web Investigator            │ ┌─────────────────────────────────────────┐ │
│ • Manual Evidence Upload      │ │                                         │ │
│ • Monitor Tasks               │ │       Synced Video Player (.webm)       │ │
│ • ⭐ Suggested Quick Select   │ │                                         │ │
│   [#226 gameexch] [#223 kixo9]│ └─────────────────────────────────────────┘ │
│ • 🔍 Live Search Bar          │ 🟢 Bounding Box Legend                      │
│   [Search domain or ID...]    │ Financial | Gaming | Auth | Legal | Payment │
│ • Select Existing Analysis    │                                             │
│   [⭐ #226 gameexch247.com  ▼]│                                             │
├───────────────────────────────┴─────────────────────────────────────────────┤
│ 📊 EVIDENCE KPI CARDS & REPORT DOWNLOADS                                   │
│ ┌──────────────────────┐ ┌──────────────────────┐ ┌──────────────────────┐ │
│ │ Target Domain        │ │ Confidence Score     │ │ QR Code Evidence     │ │
│ │ kixo9.com            │ │ 98.5% Verified       │ │ Scannable UPI QR     │ │
│ └──────────────────────┘ └──────────────────────┘ └──────────────────────┘ │
│ 📥 Download Package: [📄 DOCX Evidence Report] [📄 PDF Report] [🌐 HTML]    │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

### 4. Layout Specifications

1. **Synchronized Explorer**: Video playback timeline is synchronized to detected text segments and keyframe bounding box crops.
2. **Decoded QR Modal**: Pop-up window displaying scannable QR crops alongside parsed merchant name, UPI VPA, and preset deposit amount.
3. **Report Action Bar**: Provides one-click downloads for `.docx`, `.pdf`, `.html`, and structured `.json` evidence packages.
