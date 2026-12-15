"""Binance z of every live early-sniper 15m entry since a time, from public data only (prints no wallet address).

    python -I early_z.py KNOWN_SLUG OUTCOME SHARES SINCE_UNIX CACHE_DIR OUT.csv

Our wallet = the only taker wallet whose BUY shares of OUTCOME in KNOWN_SLUG sum to SHARES. Early entries = its BUYs at
>= 0.98 in 15m Up/Down markets with chain time in [end - 300, end - 110] (chain time is 2-3 s after the match).
Binance: K = mean of 1 s closes [T-62, T-3], S = close 3 s before the chain time, tau0 = end - 62 - t,
sigma_h = RMS of 60 s log returns over the hour before / sqrt(60) (no tick noise), sigma_1s = RMS of 1 s returns over
[T-62, t) (the window so far), z = ln(S / K) / (sigma * sqrt(tau0 + 19.5)) on the side bought."""
import hashlib, json, math, os, subprocess, sys, time
from collections import defaultdict

def get(u):
    for i in range(4):
        r = subprocess.run(["curl", "-sS", "-m", "40", u], capture_output=True, text=True)
        try:
            return json.loads(r.stdout)
        except Exception:
            time.sleep(1 + i)
    raise SystemExit("bad answer: " + u[:80])

slug0, outc, total, since, cache, out = sys.argv[1], sys.argv[2], float(sys.argv[3]), int(sys.argv[4]), sys.argv[5], sys.argv[6]
m = get(f"https://gamma-api.polymarket.com/markets?slug={slug0}&closed=true")[0]
rows, cur = [], None
for _ in range(40):
    j = get(f"https://data-api.polymarket.com/v2/trades?condition={m['conditionId']}&limit=500&taker_only=true" + (f"&cursor={cur}" if cur else ""))
    d = j.get("data") or []; rows += d
    pg = j.get("pagination") or {}; cur = pg.get("next_cursor")
    if not d or not pg.get("has_more") or not cur:
        break
by_w = defaultdict(float)
for r in rows:
    if r["side"] == "BUY" and r["outcome"] == outc:
        by_w[r["proxy_wallet"]] += float(r["size"])
ws = [w for w, s in by_w.items() if abs(s - total) < 0.05]
if len(ws) != 1:
    raise SystemExit(f"not exactly one wallet: {len(ws)}")
W = ws[0]
print("wallet tag", hashlib.sha1(W.encode()).hexdigest()[:6])
mine, cur = [], None
for _ in range(60):
    j = get(f"https://data-api.polymarket.com/v2/trades?user={W}&limit=500&taker_only=true" + (f"&cursor={cur}" if cur else ""))
    d = j.get("data") or []; mine += d
    pg = j.get("pagination") or {}; cur = pg.get("next_cursor")
    if not d or min(int(x["timestamp"]) for x in d) < since or not pg.get("has_more") or not cur:
        break
ent = {}
for x in mine:
    s = x.get("slug") or x.get("market_slug") or x.get("event_slug") or ""
    ts = int(x["timestamp"])
    if ts < since or x["side"] != "BUY" or float(x["price"]) < 0.98 - 1e-9 or "-updown-15m-" not in s:
        continue
    T0 = int(s.rsplit("-", 1)[1]); end = T0 + 900
    if not (end - 300 <= ts <= end - 110):
        continue
    e = ent.setdefault(s, {"slug": s, "coin": s.split("-")[0], "T0": T0, "t": ts, "side": x["outcome"], "sh": 0.0, "usd": 0.0})
    e["t"] = min(e["t"], ts); e["sh"] += float(x["size"]); e["usd"] += float(x["size"]) * float(x["price"])
print("early windows", len(ent))
SYM = {"btc": "BTCUSDT", "eth": "ETHUSDT", "sol": "SOLUSDT", "xrp": "XRPUSDT"}
def kl(sym, interval, st, n, tag_):
    p = os.path.join(cache, f"{sym}_{interval}_{st}.json")
    if os.path.exists(p):
        return json.load(open(p))
    d = get(f"https://data-api.binance.vision/api/v3/klines?symbol={sym}&interval={interval}&startTime={st * 1000}&limit={n}")
    c = {str(k[0] // 1000): float(k[4]) for k in d}
    tmp = p + ".tmp"
    json.dump(c, open(tmp, "w"))
    os.replace(tmp, p)
    return c
from concurrent.futures import ThreadPoolExecutor
jobs = []
for s, e in ent.items():
    sym = SYM.get(e["coin"])
    if sym:
        t = e["t"] - 3
        jobs.append((sym, "1s", e["T0"] - 70, 1000, "w"))
        jobs.append((sym, "1m", (t // 60) * 60 - 3660, 62, "h"))
with ThreadPoolExecutor(8) as ex:
    list(ex.map(lambda a: kl(*a), jobs))
print("klines cached", len(jobs))
res = []
for s, e in sorted(ent.items(), key=lambda kv: kv[1]["t"]):
    sym = SYM.get(e["coin"])
    if not sym:
        continue
    T0 = e["T0"]; end = T0 + 900; t = e["t"] - 3
    c1 = kl(sym, "1s", T0 - 70, 1000, "w")
    cm = kl(sym, "1m", (t // 60) * 60 - 3660, 62, "h")
    g = lambda sec: c1.get(str(sec))
    ks = [g(x) for x in range(T0 - 62, T0 - 2) if g(x)]
    S = g(t) or g(t - 1)
    if len(ks) < 50 or not S:
        continue
    K = sum(ks) / len(ks)
    mins = sorted((int(k), v) for k, v in cm.items() if int(k) + 60 <= t)
    rm = [math.log(b[1] / a[1]) for a, b in zip(mins, mins[1:])]
    sig_h = (sum(r * r for r in rm) / len(rm) / 60) ** 0.5 if rm else float("nan")
    r1, last = [], None
    for sec in range(T0 - 62, t + 1):
        v = g(sec) or last
        if last and v:
            r1.append(math.log(v / last))
        last = v
    sig_1s = (sum(r * r for r in r1) / len(r1)) ** 0.5
    tau0 = end - 62 - t
    sgn = 1 if e["side"] == "Up" else -1
    lead = sgn * math.log(S / K)
    den = math.sqrt(max(tau0, 0) + 19.5)
    fin = [g(x) for x in range(end - 62, end - 2) if g(x)]
    fin_lead = sgn * math.log(sum(fin) / len(fin) / K) if fin else float("nan")
    res.append(dict(slug=s, coin=e["coin"], side=e["side"], day=time.strftime("%Y-%m-%d", time.gmtime(e["t"])),
                    x=end - e["t"], px=round(e["usd"] / e["sh"], 4), sh=round(e["sh"], 2), lead_bp=round(lead * 1e4, 2),
                    tau0=tau0, sig_h=round(sig_h * 1e4, 3), sig_1s=round(sig_1s * 1e4, 3),
                    z_h=round(lead / (sig_h * den), 3), z_1s=round(lead / (sig_1s * den), 3), fin_bp=round(fin_lead * 1e4, 2)))
import csv
with open(out, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(res[0].keys()))
    w.writeheader(); w.writerows(res)
print("rows", len(res), "->", out)
