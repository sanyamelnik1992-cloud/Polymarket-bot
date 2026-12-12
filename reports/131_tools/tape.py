"""Taker trades of one market by window second (chain time: 2-3 s after the match), our rows marked, wallets as hash tags.

    python tape.py TRADES.json WINDOW_START FROM_S TO_S"""
import hashlib
import json
import sys

path, start, lo, hi = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
d = json.load(open(path))
try:
    ours = set(json.load(open(path + ".ours")))
except OSError:
    ours = set()
for r in sorted(d["taker"], key=lambda x: x["timestamp"]):
    rel = r["timestamp"] - start
    if not lo <= rel <= hi:
        continue
    t = hashlib.sha1(r["proxy_wallet"].encode()).hexdigest()[:6]
    up = float(r["price"]) if r["outcome"] == "Up" else 1 - float(r["price"])
    print(f"s {rel:4d} {'OURS ' if t in ours else ''}{r['side']:4s} {r['outcome']:4s} {float(r['size']):9.2f} @ "
          f"{float(r['price']):.4f}  (Up = {up:.3f})  w {t}")
