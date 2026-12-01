import json, re, collections
raw = json.load(open("who7_raw.json")); rows = {r["w"]: r for r in json.load(open("archetypes.json"))}
win = json.load(open("outcomes_w.json"))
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
def edge(x, wn):
    e = (1.0 if x["outcome"] == wn else 0.0) - float(x["price"])
    return -e if x["side"] == "SELL" else e
def table(title, pick):
    print(title)
    tot = [0.0, 0.0]; pos = neg = 0
    for w in A:
        acc = [0.0, 0.0, 0]
        for x in maker_rows(raw[w]):
            m = rx.match(x.get("slug") or x.get("event_slug") or "")
            if not m or m.group(1) != "btc": continue
            wn = win.get(f"{m.group(1)}-updown-{m.group(2)}-{m.group(3)}")
            if wn is None or not pick(m.group(2), int(m.group(3)), int(x["timestamp"]), x): continue
            sz = float(x["size"]); acc[0] += edge(x, wn) * sz; acc[1] += sz; acc[2] += 1
        if acc[2] >= 30:
            print(f"   {w[:10]} fills {acc[2]:5d} shares {acc[1]:8.0f}  {100*acc[0]/acc[1]:+6.2f} c/share")
            tot[0] += acc[0]; tot[1] += acc[1]; pos += acc[0] > 0; neg += acc[0] <= 0
    print(f"   -> {pos} wallets plus, {neg} minus; pooled {100*tot[0]/max(tot[1],1):+.2f} c/share on {tot[1]:.0f} shares\n")
table("BTC 15m maker fills by wallet:", lambda tf, s, ts, x: tf == "15m")
table("BTC 5m maker fills in the FIRST minute by wallet:", lambda tf, s, ts, x: tf == "5m" and ts - s < 60)
table("BTC 5m maker fills in minutes 2-4 (60-240 s) by wallet:", lambda tf, s, ts, x: tf == "5m" and 60 <= ts - s < 240)
