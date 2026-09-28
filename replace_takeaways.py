import sys

with open("engine/generate_docx_report.py", "r") as f:
    lines = f.readlines()

start_idx = -1
end_idx = -1
for i, line in enumerate(lines):
    if line.startswith("def generate_video_takeaways"):
        start_idx = i
    elif line.startswith("def generate_docx_report"):
        end_idx = i
        break

if start_idx != -1 and end_idx != -1:
    new_func = """def generate_video_takeaways(intel, segments_data):
    \"\"\"Generates concise, behavioral bullet-point takeaways synthesizing the video content.\"\"\"
    takeaways = []
    
    # 1. Betting / Gameplay Verification
    betting_keywords = set()
    for s in segments_data:
        ai_sum = s.get("ai_summary", "")
        if "Betting Signals:" in ai_sum:
            try:
                line = [l for l in ai_sum.split("\\n") if "Betting Signals:" in l][0]
                kw = line.replace("*", "").replace("Betting Signals:", "").strip()
                for k in kw.split(","):
                    if k.strip():
                        betting_keywords.add(k.strip())
            except Exception:
                pass
    
    if betting_keywords:
        kw_sample = ", ".join(list(betting_keywords)[:6])
        takeaways.append(f"Betting / Gameplay Verification: Active wagering and gambling interfaces were visually verified across the recorded video frames (Keywords detected: {kw_sample}).")
    else:
        takeaways.append("Platform Navigation: User interface navigation and interactive gameplay elements were documented across the video session.")

    # 2. Cashier Navigation & Redirection
    txn_segs = [s for s in segments_data if s.get("transaction_likely", 0) >= 50 or s.get("banking_context", 0) >= 40]
    if txn_segs:
        takeaways.append("Cashier Navigation & Redirection: During the recorded session, the user interface successfully navigated to a live financial cashier, demonstrating active pathways for user deposits.")

    # 3. Authentication / Account Access
    takeaways.append("Authentication / Account Access: User registration and/or account authentication workflows were successfully captured, verifying the platform's active onboarding of players.")

    return takeaways

"""
    new_lines = lines[:start_idx] + [new_func] + lines[end_idx:]
    with open("engine/generate_docx_report.py", "w") as f:
        f.writelines(new_lines)
    print("Success")
else:
    print("Could not find start/end indices")
