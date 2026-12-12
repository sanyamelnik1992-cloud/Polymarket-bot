"""Find our fill in a market's public trades (trades.py output) by its exact total size from settles.csv.

    python find_ours.py TRADES.json OUTCOME SHARES WINDOW_START DURATION_S
    e.g. python find_ours.py btc.json Down 158.2609 1797044400 900

Prints the matching taker row(s) and writes TRADES.json.ours = the short hash tags of the matching wallet(s): no wallet
address is printed or saved (the repo is public)."""
import hashlib
import json
import sys
from collections import defaultdict


def tag(w):
    return hashlib.sha1(w.encode()).hexdigest()[:6]


path, outcome, total, start = sys.argv[1], sys.argv[2], float(sys.argv[3]), int(sys.argv[4])
tk = json.load(open(path))["taker"]
by_w = defaultdict(float)
for r in tk:
    if r["side"] == "BUY" and r["outcome"] == outcome:
        by_w[r["proxy_wallet"]] += float(r["size"])
ours = sorted({tag(w) for w, s in by_w.items() if abs(s - total) < 0.05})
print("wallets whose buys of", outcome, "sum to", total, ":", ours)
for r in sorted(tk, key=lambda x: x["timestamp"]):
    if tag(r["proxy_wallet"]) in ours:
        print(f"  chain second {r['timestamp']} (window second {r['timestamp'] - start})  {r['side']} {r['outcome']} "
              f"{float(r['size']):.4f} @ {float(r['price']):.4f}")
json.dump(ours, open(path + ".ours", "w"))
