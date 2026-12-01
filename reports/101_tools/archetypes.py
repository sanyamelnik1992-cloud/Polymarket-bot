"""Competitor archetypes of the 5m / 15m crypto Up/Down markets from the exchange's own record (reports/101).
Reads prof7.json, who7_raw.json, upnl.json of the current folder. Wallets are printed as 10-char prefixes only."""
import json, re, collections, time, statistics as st
raw = json.load(open("who7_raw.json")); prof = {r["w"]: r for r in json.load(open("prof7.json"))}; up = json.load(open("upnl.json"))
def kind(slug):
    s = slug or ""
    m = re.match(r"(btc|eth|sol|xrp|doge|bnb|hype)-updown-(5m|15m|4h)-", s)
    return m.group(2) if m else "other"
rows = []
for w, d in raw.items():
    a, t = d["all"], d["taker"]
    if not a or not t: continue
    k = collections.Counter(kind(x.get("slug") or x.get("event_slug")) for x in a)
    ud = (k["5m"] + k["15m"]) / len(a)
    tkeys = collections.Counter((x["transaction_hash"], x["side"], x["outcome"], round(float(x["size"]), 4)) for x in t)
    lo = max(min(int(x["timestamp"]) for x in a), min(int(x["timestamp"]) for x in t))
    left = tkeys.copy(); mk = n = 0
    for x in a:
        if int(x["timestamp"]) < lo: continue
        n += 1; key = (x["transaction_hash"], x["side"], x["outcome"], round(float(x["size"]), 4))
        if left.get(key): left[key] -= 1
        else: mk += 1
    buys = sum(x["side"] == "BUY" for x in a) / len(a)
    rows.append(dict(w=w, ud=ud, mk=mk / max(n, 1), buys=buys, k5=k["5m"] / len(a), k15=k["15m"] / len(a), **{kk: prof[w][kk] for kk in ("pnl", "reb", "fees", "vol", "n")}))
def arch(r):
    if r["ud"] < 0.8: return "other"
    if r["mk"] >= 0.75: return "A maker"
    if r["buys"] < 0.2 and r["mk"] < 0.2: return "C sell-set taker"
    if r["mk"] < 0.35: return "B taker"
    return "mixed"
groups = collections.defaultdict(list)
for r in rows: groups[arch(r)].append(r)
print(f"{'class':18s} {'n':>3s} {'pnl7':>9s} {'volume':>11s} {'roi%':>6s} {'trades':>9s} {'$/trade':>8s} {'fees':>8s} {'rebate':>7s}")
for g, rs in sorted(groups.items()):
    pnl = sum(r["pnl"] for r in rs); vol = sum(r["vol"] for r in rs); n = sum(r["n"] for r in rs)
    print(f"{g:18s} {len(rs):3d} {pnl:9.0f} {vol:11.0f} {100 * pnl / max(vol, 1):6.2f} {n:9.0f} {pnl / max(n, 1):8.2f} {sum(r['fees'] for r in rs):8.0f} {sum(r['reb'] for r in rs):7.0f}")
# 28 days of daily pnl per class: stability
now = time.time()
def daily(w, days=28):
    pts = sorted(up.get(w) or [], key=lambda p: p["timestamp"])
    out = []
    for i in range(1, len(pts)):
        if pts[i]["timestamp"] > now - days * 86400:
            out.append((pts[i].get("economic_pnl") or 0) - (pts[i - 1].get("economic_pnl") or 0))
    return out
print("\nper wallet, last 28 days of the exchange's daily economic PnL (A = bid-side makers, B = takers, C = sell-set takers):")
print(f"{'wallet':10s} {'cls':16s} {'days':>4s} {'+days%':>6s} {'mean':>8s} {'worst':>8s} {'best':>8s} {'sd':>7s} {'worst/mean':>10s} | last7 {'7d':>7s} prev7 {'7d':>7s} prev14 {'7d':>7s}")
allA = []
for g in ("A maker", "B taker", "C sell-set taker"):
    for r in sorted(groups[g], key=lambda r: -r["pnl"])[:8]:
        d = daily(r["w"])
        if len(d) < 14: continue
        pos = sum(x > 0 for x in d) / len(d)
        w1, w2, w3 = sum(d[-7:]), sum(d[-14:-7]), sum(d[-21:-14])
        mean = st.mean(d)
        print(f"{r['w'][:10]} {g:16s} {len(d):4d} {100 * pos:6.0f} {mean:8.0f} {min(d):8.0f} {max(d):8.0f} {st.pstdev(d):7.0f} {min(d) / mean if mean else 0:10.1f} |  {w1:14.0f} {w2:14.0f} {w3:14.0f}")
        if g == "A maker": allA.append(d)
if allA:
    n = min(len(d) for d in allA); tot = [sum(d[-n + i] for d in allA) for i in range(n)]
    print(f"\nthe top A makers together: {n} days, +days {100 * sum(x > 0 for x in tot) / n:.0f} %, mean {st.mean(tot):.0f}, worst day {min(tot):.0f}; weekly sums (old -> new): "
          + ", ".join(f"{sum(tot[i:i + 7]):.0f}" for i in range(0, n - 6, 7)))
json.dump(rows, open("archetypes.json", "w"))
