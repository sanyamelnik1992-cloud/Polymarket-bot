"""How the A-class makers quote: coins, 5m vs 15m, seconds into the window of their MAKER fills, price and clip size, both sides in a window."""
import json, re, collections, statistics as st
raw = json.load(open("who7_raw.json")); rows = {r["w"]: r for r in json.load(open("archetypes.json"))}
A = [w for w, r in rows.items() if r["ud"] >= 0.8 and r["mk"] >= 0.75]
A.sort(key=lambda w: -rows[w]["pnl"])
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
print(f"{'wallet':10s} {'mk fills':>8s} {'hours':>5s} | coins btc/eth/sol/xrp %   | 5m% | sec in window (5m): 0-60 / 60-120 / 120-180 / 180-240 / 240-300 % | med $ | mean $ | p>0.5 buys % | avg px | both sides/window %")
tot_bins = collections.Counter(); tot_n = 0; coins_all = collections.Counter(); usd_all = []
for w in A:
    ms = maker_rows(raw[w])
    if len(ms) < 200: continue
    coins = collections.Counter(); bins = collections.Counter(); n5 = 0; usd = []; fav = 0; nb = 0; px = []; byw = collections.defaultdict(set)
    ts = [int(x["timestamp"]) for x in ms]
    for x in ms:
        m = rx.match(x.get("slug") or x.get("event_slug") or "")
        if not m: continue
        coin, tf, start = m.group(1), m.group(2), int(m.group(3))
        coins[coin] += 1
        if tf == "5m":
            n5 += 1
            sec = int(x["timestamp"]) - start
            bins[min(max(sec, 0) // 60, 4)] += 1
        usd.append(float(x["price"]) * float(x["size"]))
        if x["side"] == "BUY":
            nb += 1; fav += float(x["price"]) > 0.5; px.append(float(x["price"]))
        byw[(coin, tf, start)].add(x["outcome"])
    n = sum(coins.values())
    if n < 100: continue
    two = sum(len(v) == 2 for v in byw.values()) / max(len(byw), 1)
    hrs = (max(ts) - min(ts)) / 3600
    tb = sum(bins.values()) or 1
    print(f"{w[:10]} {n:8d} {hrs:5.1f} | {100*coins['btc']/n:3.0f}/{100*coins['eth']/n:3.0f}/{100*coins['sol']/n:3.0f}/{100*coins['xrp']/n:3.0f} "
          f"| {100*n5/n:3.0f} | " + " / ".join(f"{100*bins[i]/tb:3.0f}" for i in range(5)) +
          f" | {st.median(usd):5.1f} | {st.mean(usd):6.1f} | {100*fav/max(nb,1):4.0f} | {st.mean(px) if px else 0:5.2f} | {100*two:4.0f}")
    for i in range(5): tot_bins[i] += bins[i]
    tot_n += tb; coins_all.update(coins); usd_all += usd
print("\nall A makers pooled: 5m maker fills by minute of the window (0-60, 60-120, 120-180, 180-240, 240-300): "
      + " / ".join(f"{100*tot_bins[i]/tot_n:.0f} %" for i in range(5)))
c = sum(coins_all.values())
print("coins:", {k: f"{100*v/c:.0f} %" for k, v in coins_all.most_common()}, "| clip $ median", round(st.median(usd_all), 1), "p90", round(sorted(usd_all)[int(.9*len(usd_all))], 1), "p99", round(sorted(usd_all)[int(.99*len(usd_all))], 1))
