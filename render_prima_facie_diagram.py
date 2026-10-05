#!/usr/bin/env python3
"""
Render the updated Prima Facie Assessment Framework diagram matching
the EXACT visual style, language, and pink/blue color palette of the user's original image.
"""

import asyncio
import os
from playwright.async_api import async_playwright

HTML_CONTENT = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Online Gaming Apps - Prima Facie Assessment Framework</title>
  <script src="https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js"></script>
  <style>
    @import url('https://fonts.googleapis.com/css2?family=Segoe+UI:wght@400;500;600&display=swap');
    body {
      font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, sans-serif;
      background-color: #f8fafc;
      margin: 0;
      padding: 30px;
      display: flex;
      justify-content: center;
      align-items: center;
    }
    .diagram-container {
      background: #ffffff;
      border: 1.5px solid #475569;
      border-radius: 8px;
      padding: 35px 50px;
      box-shadow: 0 4px 12px rgba(0, 0, 0, 0.08);
      display: flex;
      flex-direction: column;
      align-items: center;
      min-width: 600px;
    }
    .title {
      font-size: 20px;
      font-weight: 500;
      color: #0f172a;
      margin-bottom: 25px;
      text-align: center;
      letter-spacing: -0.2px;
    }
    .mermaid {
      width: 100%;
      display: flex;
      justify-content: center;
    }
    .mermaid svg {
      max-width: 100% !important;
      height: auto;
    }
  </style>
</head>
<body>
  <div class="diagram-container">
    <div class="title">Online Gaming Apps - Prima Facie Assessment Framework</div>
    <div class="mermaid">
flowchart TD
    %% STYLING TO MATCH EXACT ORIGINAL IMAGE
    classDef pinkBox fill:#FFEDF7,stroke:#FF4081,stroke-width:1.5px,color:#1e293b,rx:6px,ry:6px;
    classDef blueDiamond fill:#E0F2FE,stroke:#0288D1,stroke-width:1.5px,color:#0f172a;

    Step1["Received<br/>Complaint"]:::pinkBox
    Step2["Preliminary<br/>Investigation"]:::pinkBox
    
    Step3{"Check<br/>for Telegram<br/>Channel"}:::blueDiamond
    Step3_Yes["Collect<br/>Metadata of<br/>Telegram<br/>Channel"]:::pinkBox
    
    Step4["Collect<br/>Metadata of<br/>Web App"]:::pinkBox
    Step5["Launch App &<br/>Login"]:::pinkBox
    
    %% ADDED DETAIL: Anti-Bot & Captcha
    Step5A["Bypass Anti-Bot<br/>& Solve CAPTCHA"]:::pinkBox
    
    Step6["Screen<br/>Navigation &<br/>Capture"]:::pinkBox
    
    %% ADDED DETAIL: Frame Extraction
    Step6A["Extract Frames<br/>& Skip Duplicates<br/>(1 FPS)"]:::pinkBox
    
    Step7["Text Extraction<br/>and keyword<br/>matching"]:::pinkBox
    Step8["Identify critical<br/>Screenshot"]:::pinkBox
    
    %% THE MISSING INTERMEDIATE STEPS (IN SAME LANGUAGE)
    Step8A["Decode QR Codes<br/>& Payment Details"]:::pinkBox
    Step8B["Annotate Evidence<br/>Bounding Boxes"]:::pinkBox
    Step8C["Segment Video &<br/>Select Proof Frame"]:::pinkBox
    Step8D["Calculate Risk Scores<br/>(Heuristic & Bayesian)"]:::pinkBox
    Step8E["Generate SHA-256<br/>Evidence Hash"]:::pinkBox
    
    Step9["Summarizing<br/>the insights<br/>Screenshots"]:::pinkBox
    Step10["Report<br/>Preparation"]:::pinkBox

    %% CONNECTIONS
    Step1 --> Step2
    Step2 --> Step3
    Step3 -- Yes --> Step3_Yes
    Step3 -- No --> Step4
    Step3_Yes --> Step4
    Step4 --> Step5
    Step5 --> Step5A
    Step5A --> Step6
    Step6 --> Step6A
    Step6A --> Step7
    Step7 --> Step8
    
    %% INTERMEDIATE FLOW
    Step8 --> Step8A
    Step8A --> Step8B
    Step8B --> Step8C
    Step8C --> Step8D
    Step8D --> Step8E
    
    Step8E --> Step9
    Step9 --> Step10

    %% LINK STYLING
    linkStyle default stroke:#334155,stroke-width:1.5px;
    </div>
  </div>

  <script>
    mermaid.initialize({
      startOnLoad: true,
      theme: 'neutral',
      securityLevel: 'loose',
      flowchart: {
        useMaxWidth: true,
        htmlLabels: true,
        curve: 'linear'
      }
    });
  </script>
</body>
</html>
"""

async def render():
    html_file = os.path.abspath("prima_facie_framework_updated.html")
    output_png = os.path.abspath("prima_facie_framework_updated.png")
    
    with open(html_file, "w", encoding="utf-8") as f:
        f.write(HTML_CONTENT)
    print(f"Written updated HTML template to {html_file}")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 800, "height": 2200}, device_scale_factor=2)
        await page.goto(f"file://{html_file}", wait_until="networkidle")
        
        # Wait for mermaid SVG to be rendered
        await page.wait_for_selector(".mermaid svg", timeout=15000)
        await page.wait_for_timeout(800)
        
        # Screenshot the container
        container = page.locator(".diagram-container")
        await container.screenshot(path=output_png)
        await browser.close()

    print(f"✅  Successfully generated matched framework diagram image at: {output_png}")

if __name__ == "__main__":
    asyncio.run(render())
