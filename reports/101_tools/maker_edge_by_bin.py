"""Realized result per share of the A-class makers' MAKER fills, by minute of the window, side (favourite / underdog by price) and
coin (reports/101). Outcomes from Gamma. BUY fill: win - price; SELL fill: price - win (a split token sold)."""
import json, re, collections, subprocess, time, math
from concurrent.futures import ThreadPoolExecutor
raw = json.load(open("who7_raw.json")); rows = {r["w"]: r for r in json.load(open("archetypes.json"))}
A = [w for w, r in rows.items() if r["ud"] >= 0.8 and r["mk"] >= 0.75]
rx = re.compile(r"(btc|eth|sol|xrp|doge|bnb|hype)-updown-(5m|15m)-(\d+)")
def maker_rows(d):
    a, t = d["all"], d["taker"]
    tk = collections.Counter((x["transaction_hash"], x["side"], x["outcome"], round(float(x["size"]), 4)) for x in t)
    lo = max(min(int(x["timestamp"]) for x in a), min(int(x["timestamp"]) for x in t))
    out = []
    for x in a:
        if int(x["timestamp"]) < lo: continue
        k = (x["transaction_hash"], x["side"], x["outcome"], round(float(x["size"]), 4))
        if tk.get(k): tk[k] -= 1
        else: out.append(x)
    return out
fills = []
for w in A:
    for x in maker_rows(raw[w]):
        m = rx.match(x.get("slug") or x.get("event_slug") or "")
        if m: fills.append((w, m.group(1), m.group(2), int(m.group(3)), x["side"], x["outcome"], float(x["price"]), float(x["size"]), int(x["timestamp"])))
slugs = sorted({f"{c}-updown-{tf}-{s}" for _, c, tf, s, *_ in fills if time.time() > s + (300 if tf == "5m" else 900) + 120})
print("maker fills", len(fills), "windows", len(slugs), flush=True)
def get(u):
    for k in range(4):
        r = subprocess.run(["curl", "-sS", "-m", "60", u], capture_output=True, text=True).stdout
        try: return json.loads(r)
        except Exception: time.sleep(1 + k)
    return []
def batch(sl):
    q = "&".join(f"slug={s}" for s in sl)
    out = {}
    for m in get(f"https://gamma-api.polymarket.com/markets?{q}&closed=true&limit=100") or []:
        try:
            outs, op = json.loads(m["outcomes"]), json.loads(m["outcomePrices"])
            if "1" in op: out[m["slug"]] = outs[op.index("1")]
        except Exception: pass
    return out
try: win = json.load(open("outcomes_w.json"))
except Exception: win = {}
todo = [s for s in slugs if s not in win]
chunks = [todo[i:i + 40] for i in range(0, len(todo), 40)]
with ThreadPoolExecutor(8) as ex:
    for o in ex.map(batch, chunks): win.update(o)
json.dump(win, open("outcomes_w.json", "w"))
print("outcomes known", len(win), "of", len(slugs), flush=True)
# aggregate
def agg(key_fn, label, min_n=300):
    acc = collections.defaultdict(lambda: [0.0, 0.0, 0])
    for w, c, tf, s, side, out, px, sz, ts in fills:
        wn = win.get(f"{c}-updown-{tf}-{s}")
        if wn is None: continue
        k = key_fn(c, tf, s, side, out, px, ts)
        if k is None: continue
        edge = (1.0 if out == wn else 0.0) - px
        if side == "SELL": edge = -edge
        a = acc[k]; a[0] += edge * sz; a[1] += sz; a[2] += 1
    print(f"\n{label}")
    for k in sorted(acc):
        pnl, sh, n = acc[k]
        if n < min_n: continue
        print(f"  {str(k):28s} fills {n:6d} shares {sh:9.0f}  {100 * pnl / sh:+6.2f} c/share   (${pnl:8.0f})")
agg(lambda c, tf, s, side, out, px, ts: (tf, "all") , "all maker fills, by timeframe")
agg(lambda c, tf, s, side, out, px, ts: ("5m", min(max(ts - s, 0) // 60, 4)) if tf == "5m" else None, "5m: by minute of the window (0 = first minute)")
agg(lambda c, tf, s, side, out, px, ts: ("5m", "fav" if px > 0.5 else "dog", min(max(ts - s, 0) // 100, 2)) if tf == "5m" and side == "BUY" else None, "5m BUY fills: side by price (>0.5 favourite) x third of the window (0-100, 100-200, 200-300 s)")
agg(lambda c, tf, s, side, out, px, ts: (c, tf) , "by coin and timeframe")
agg(lambda c, tf, s, side, out, px, ts: ("5m", "px<%.2f" % (math.floor(px * 10) / 10 + 0.1)) if tf == "5m" and side == "BUY" else None, "5m BUY fills by price decile")
