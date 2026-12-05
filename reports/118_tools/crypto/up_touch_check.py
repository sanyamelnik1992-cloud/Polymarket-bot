import json, os, math, collections, datetime as dt, re
import numpy as np
D = "/private/tmp/claude-501/s/439239089489/scratchpad/research5/crypto/"
evh = json.load(open(D + "cache/hist_events_hit.json"))
MON = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
obs = []
for slug, mk in evh.items():
    if "-hit-on-" not in slug: continue
    m_ = re.search(r"-hit-on-([a-z]+)-(\d+)-(\d+)$", slug); day = f"{m_.group(3)}-{MON.index(m_.group(1)) + 1:02d}-{int(m_.group(2)):02d}"
    coin = "BTC" if "bitcoin" in slug else "ETH"
    for m in mk:
        if not m["tok"] or not m["end"] or len(m["op"]) != 2 or not m["start"]: continue
        if m["op"][0] in ("1", "1.0") and m["op"][1] in ("0", "0.0"): y = 1
        elif m["op"][0] in ("0", "0.0") and m["op"][1] in ("1", "1.0"): y = 0
        else: continue
        fn = D + f"cache/hp/{m['tok'][:24]}.json"
        if not os.path.exists(fn): continue
        h = json.load(open(fn))
        if not h: continue
        end = dt.datetime.fromisoformat(m["end"].replace("Z", "+00:00")).timestamp(); st = dt.datetime.fromisoformat(m["start"].replace("Z", "+00:00")).timestamp()
        ts = np.array([x["t"] for x in h], float); ps = np.array([x["p"] for x in h], float)
        dirn = "dn" if "↓" in (m["git"] or "") else "up"
        for H in (20, 12, 6, 3):
            te = end - H * 3600
            if te < st + 3600: continue
            i = np.searchsorted(ts, te, side="right") - 1
            if i < 0 or te - ts[i] > 5400: continue
            obs.append(dict(day=day, coin=coin, dir=dirn, H=H, p=float(ps[i]), y=y))
days = sorted({o["day"] for o in obs}); split = days[len(days) // 2]
print("hit_d obs", len(obs), "days", len(days), "split", split)
def cl_se(v, cl):
    v = np.asarray(v, float); n = len(v)
    if n < 3: return float("nan")
    m = v.mean(); d = collections.defaultdict(float)
    for a, c in zip(v, cl): d[c] += a - m
    g = len(d); return math.sqrt(sum(x * x for x in d.values())) / n * math.sqrt(g / max(g - 1, 1))
def short_yes(sel, cost=0.01):
    p = np.array([o["p"] for o in sel]); y = np.array([o["y"] for o in sel]); pnl = p - y - cost - 0.01 * p * (1 - p)
    return len(sel), len({o["day"] for o in sel}), p.mean(), y.mean(), pnl.mean(), cl_se(pnl, [o["day"] for o in sel])
print("SHORT YES (buy No, cost +1 c) on daily touch ladders, by direction; clustered by day")
print("dir  H  band       ALL n days price rate pnl/sh (SE) t | EARLY n pnl (SE) | LATE n pnl (SE)")
for d in ("up", "dn"):
    for H in (20, 12, 6):
        for lo, hi in ((0.03, 0.15), (0.15, 0.40)):
            sel = [o for o in obs if o["dir"] == d and o["H"] == H and lo <= o["p"] < hi]
            if len(sel) < 20: continue
            a = short_yes(sel); e = short_yes([o for o in sel if o["day"] <= split]); l = short_yes([o for o in sel if o["day"] > split])
            print(f"{d}  {H:3d} {lo:.2f}-{hi:.2f} {a[0]:5d} {a[1]:3d} {a[2]:.3f} {a[3]:.3f} {a[4]:+.4f} ({a[5]:.4f}) t={a[4] / a[5] if a[5] > 0 else float('nan'):4.1f} | {e[0]:4d} {e[4]:+.4f} ({e[5]:.4f}) | {l[0]:4d} {l[4]:+.4f} ({l[5]:.4f})")
# BTC drift in each half (regime)
kl = np.array(json.load(open(D + "cache/kl1h_BTCUSDT.json")))
def px(day): 
    t = dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc).timestamp() * 1000; i = np.searchsorted(kl[:, 0], t); return kl[min(i, len(kl) - 1), 1]
print("BTC open", {d: round(px(d)) for d in (days[0], split, days[-1])})
# far-strike No near expiry (1-6 h): zero-touch sample counts
for H in (6, 3, 1):
    pass
