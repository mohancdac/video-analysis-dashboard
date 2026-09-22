import json

md_content = "# System Keywords Dictionary\n\nThis document contains all the keywords currently stored in the system for Forensic AI analysis.\n\n"

md_content += "## 🎲 Betting & Gambling Signals (`bettingSignals.json`)\n\n"
try:
    with open('rules/bettingSignals.json', 'r') as f:
        bet_data = json.load(f)
        for category, items in bet_data.items():
            if category == 'meta' or not isinstance(items, list): continue
            
            title = category.replace('_', ' ').title()
            md_content += f"### {title}\n"
            
            keywords = []
            for item in items:
                if 'term' in item: keywords.append(f"`{item['term']}` ({item.get('weight', 0)}w)")
                elif 'phrase' in item: keywords.append(f"`{item['phrase']}` ({item.get('weight', 0)}w)")
            
            md_content += ", ".join(keywords) + "\n\n"
except Exception as e:
    md_content += f"*Error loading betting signals: {e}*\n\n"


md_content += "---\n\n## 💰 Financial & Transaction Signals (`transactionSignals.json`)\n\n"
try:
    with open('rules/transactionSignals.json', 'r') as f:
        tx_data = json.load(f)
        roles = tx_data.get('roles', {})
        for role, words in roles.items():
            title = role.replace('_', ' ').title()
            md_content += f"### {title}\n"
            formatted_words = [f"`{w}`" for w in words]
            md_content += ", ".join(formatted_words) + "\n\n"
except Exception as e:
    md_content += f"*Error loading transaction signals: {e}*\n\n"

with open('/home/satyam/.gemini/antigravity/brain/66913433-eee6-43dc-946b-3e1c1b6c8087/system_keywords.md', 'w') as f:
    f.write(md_content)

print("Markdown generated successfully.")
