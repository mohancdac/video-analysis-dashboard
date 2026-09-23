import json

out = "# ---------------------------------------------------------\n"
out += "# BETTING SIGNALS (Dictionary format: { 'keyword': weight })\n"
out += "# ---------------------------------------------------------\n\n"

# Betting Signals
try:
    with open('rules/bettingSignals.json', 'r') as f:
        b = json.load(f)
        
        brands = {item['term']: item.get('weight', 0) for item in b.get('brand_rules', []) if 'term' in item}
        out += "BETTING_BRANDS = {\n"
        for k, v in brands.items():
            out += f'    "{k}": {v},\n'
        out += "}\n\n"
        
        phrases = {}
        for cat in ['betting_phrases', 'casino_phrases', 'sportsbook_ui_phrases', 'fantasy_ui_phrases']:
            for item in b.get(cat, []):
                if 'phrase' in item:
                    phrases[item['phrase']] = item.get('weight', 0)
            
        out += "GAMBLING_ANCHORS = {\n"
        for k, v in phrases.items():
            out += f'    "{k}": {v},\n'
        out += "}\n\n"
except Exception as e:
    print(f"Error betting: {e}")

out += "# ---------------------------------------------------------\n"
out += "# TRANSACTION SIGNALS (List format)\n"
out += "# Note: Our backend does NOT use static weights for these.\n"
out += "# Instead, it uses a Density-based Mathematical Formula:\n"
out += "# Score = 100 * (1 - 0.88^Hits) * (0.7 + 0.3 * Diversity)\n"
out += "# ---------------------------------------------------------\n\n"

# Transaction Signals
try:
    with open('rules/transactionSignals.json', 'r') as f:
        t = json.load(f)
        roles = t.get('roles', {})
        
        crypto = roles.get('crypto_context', [])
        out += "CRYPTO_KEYWORDS = [\n    "
        out += ",\n    ".join([", ".join([f'"{w}"' for w in crypto[i:i+5]]) for i in range(0, len(crypto), 5)])
        out += "\n]\n\n"
        
        upi = roles.get('financial_context', []) + roles.get('payment_interface', [])
        out += "UPI_PSP_HANDLES = [\n    "
        out += ",\n    ".join([", ".join([f'"{w}"' for w in upi[i:i+5]]) for i in range(0, len(upi), 5)])
        out += "\n]\n\n"
        
        tx_actions = roles.get('user_action', []) + roles.get('progression', []) + roles.get('completion', []) + roles.get('proof', [])
        out += "TRANSACTION_ACTIONS = [\n    "
        out += ",\n    ".join([", ".join([f'"{w}"' for w in tx_actions[i:i+5]]) for i in range(0, len(tx_actions), 5)])
        out += "\n]\n\n"

except Exception as e:
    print(f"Error tx: {e}")

with open('/home/satyam/.gemini/antigravity/brain/66913433-eee6-43dc-946b-3e1c1b6c8087/python_keywords_lists.py', 'w') as f:
    f.write(out)

print("Python lists generated with weights.")
