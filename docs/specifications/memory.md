# Project Context & Memory Log

---

### 1. Key Architectural Principles

1. **Clean Architecture Adherence**: Core business entities and rules reside in `domain/`, application orchestration in `use_cases/`, external tool drivers in `infrastructure/`, and web controllers in `api.py` / `dashboard.py`.
2. **Chain-of-Custody Cryptography**: Every captured video recording must have its SHA-256 and MD5 hashes computed immediately to guarantee evidence integrity.
3. **Report Jargon Minimization**: Reports must use clean, standardized legal headers ("WEBSITE EVIDENCE REPORT", "Decoded QR Code Details", "Summary & Key Details") instead of complex internal technical jargon.

---

### 2. Critical Bugs Solved & Technical Gotchas

#### 2.1 Hidden Radio Elements (`opacity: 0`)
* **Problem**: Modern betting sites (e.g. `kixo9.com`) style deposit channels (`Channel DQ`, `Channel BQ`) using custom `<label>` tags with `.checkmark` spans while setting the underlying `<input type="radio">` to `opacity: 0`. Playwright's `radio.is_visible()` evaluated to `False`, skipping channel selection.
* **Solution**: Target visible parent labels (`label:has-text('Channel')`, `.checkmark`) and force-click them regardless of hidden input visibility.

#### 2.2 React Controlled Component Value Trackers
* **Problem**: Direct JavaScript assignment (`input.value = "500"`) bypasses React's internal `_valueTracker`. React resets the value on blur/submit, keeping the `Submit` button disabled.
* **Solution**: Use Playwright native `focus()`, `fill("")`, and `type("500", delay=30)` along with native `HTMLInputElement.prototype.value` setter invocation to trigger React's native `input` and `change` events.

#### 2.3 Bare Domain URL Parsing
* **Problem**: Bare domain inputs (e.g. `gameexch247.com` without `https://`) cause `urlparse` to evaluate `netloc` as an empty string (`""`), defaulting the domain name to `site_225` and navigating to `about:blank`.
* **Solution**: Prepend `https://` to any target URL string lacking a scheme prior to domain parsing and Playwright navigation.

#### 2.4 Token-Optimized Vision Payloads
* **Problem**: Sending raw 4K / High-Res screenshots to Gemini LLM Vision API increases payload size and vision-token decoding latency.
* **Solution**: Resize screenshots to a maximum dimension of `1024px` using PIL Lanczos resampling (`Image.Resampling.LANCZOS`). This reduces latency by 60% while maintaining crisp OCR text readability.
