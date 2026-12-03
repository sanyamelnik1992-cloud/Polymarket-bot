"""Daily '<coin> above K on <date>' markets (Binance BTC/USDT 1m candle close at 12:00 ET): are the near-certain buys of the last
hours right, by Binance z at the trade, and what would a 'decided outcome' rule have made?

  python above_rule.py markets.json trades.json bn1s.npz

z of a side = ln(S / K) / (sigma * sqrt(tau)), S = Binance 1 s close of the second BEFORE the trade, tau = seconds to the
resolving close, sigma = per-second sigma from 60 s returns of the trailing 6 h (max with 1 s returns of the trailing 1 h)."""
import calendar, json, math, sys, time, collections
import numpy as np

M = {m["cid"]: m for m in json.load(open(sys.argv[1]))}
T = json.load(open(sys.argv[2]))
B = np.load(sys.argv[3])
T0 = int(B["t0"])
SYM = {"bitcoin": "BTCUSDT", "ethereum": "ETHUSDT"}
PX = {c: B[s] for c, s in SYM.items() if s in B.files}


def ts(s):
    return calendar.timegm(time.strptime(s[:19], "%Y-%m-%dT%H:%M:%S"))


def px(coin, t):
    i = int(t) - T0
    a = PX[coin]
    return float(a[i]) if 0 <= i < len(a) and not math.isnan(a[i]) else None


SIG = {}


def sigma(coin, t):
    """Per-second sigma at t (cached per minute): max of the 60 s-return estimate over 6 h and the 1 s one over 1 h."""
    k = (coin, int(t) // 60)
    if k in SIG:
        return SIG[k]
    a = PX[coin]
    i = int(t) - T0
    s60 = s1 = None
    if i - 6 * 3600 >= 0:
        x = a[i - 6 * 3600:i + 1:60]
        r = np.diff(np.log(x))
        r = r[~np.isnan(r)]
        if len(r) > 100:
            s60 = float(np.sqrt(np.mean(r * r)) / math.sqrt(60))
    if i - 3600 >= 0:
        x = a[i - 3600:i + 1]
        r = np.diff(np.log(x))
        r = r[~np.isnan(r)]
        if len(r) > 1000:
            s1 = float(np.sqrt(np.mean(r * r)))
    v = max([s for s in (s60, s1) if s] or [None]) if (s60 or s1) else None
    SIG[k] = v
    return v


# 1. which close resolves: the 1 s close at 16:59:59 (candle 11:59 ET, "closing at 12:00") or at 17:00:59 (candle 12:00 ET)?
agree = collections.Counter()
for m in M.values():
    if m["coin"] not in PX or m["win"] is None:
        continue
    E = ts(m["end"])
    for name, t in (("close 16:59:59", E - 1), ("close 17:00:59", E + 59)):
        p = px(m["coin"], t)
        if p is None:
            continue
        yes = p > m["strike"]
        agree[(name, (m["win"] == "Yes") == yes)] += 1
        if (m["win"] == "Yes") != yes and abs(p / m["strike"] - 1) < 0.003:
            agree[(name, "near-miss", round(p / m["strike"] - 1, 5))] += 1
print("resolution check:", dict(agree))
RES = -1        # resolving second relative to endDate: set from the check above (see print)
if agree.get(("close 17:00:59", False), 0) < agree.get(("close 16:59:59", False), 0):
    RES = 59
print("using resolving second endDate", f"{RES:+d} s")

# 2. every taker BUY at 0.90-0.999 in the last 12 h with its z
rows = []
for cid, trs in T.items():
    m = M[cid]
    if m["coin"] not in PX or m["win"] is None:
        continue
    E = ts(m["end"]) + RES
    K = m["strike"]
    for t, side, out, sz, p, w in trs:
        if side != "B" or not (0.90 <= p < 0.9995):
            continue
        tau = E - t
        if tau <= 0:
            continue
        S = px(m["coin"], t - 1)
        sg = sigma(m["coin"], t)
        if S is None or not sg:
            continue
        zy = math.log(S / K) / (sg * math.sqrt(tau))
        z = zy if out == "Yes" else -zy
        won = out == m["win"]
        rows.append(dict(coin=m["coin"], cid=cid, day=m["slug"], K=K, t=t, tau=tau, p=p, sz=sz, z=z, won=won, wallet=w, out=out,
                         lead_bp=(1 if out == "Yes" else -1) * math.log(S / K) * 1e4, sg=sg))
print("buys 0.90-0.999 with z:", len(rows))


def fee(p):
    return 0.01 * p * (1 - p)          # the markets' feeSchedule: rate 0.01, exponent 1, taker only


def table(sel, title):
    print(f"\n{title}")
    print(f"{'':24s} {'trades':>7s} {'shares':>9s} {'lost sh %':>9s} {'days':>5s} {'c/share':>8s}")
    groups = collections.OrderedDict()
    for name, f in sel:
        g = [r for r in rows if f(r)]
        sh = sum(r["sz"] for r in g)
        if not sh:
            continue
        lost = sum(r["sz"] for r in g if not r["won"])
        pnl = sum(r["sz"] * ((1.0 if r["won"] else 0.0) - r["p"] - fee(r["p"])) for r in g)
        days = len({r["day"] for r in g})
        print(f"{name:24s} {len(g):7d} {sh:9.0f} {100 * lost / sh:9.2f} {days:5d} {100 * pnl / sh:+8.2f}")


zb = [("z < 2", lambda r: r["z"] < 2), ("z 2-3", lambda r: 2 <= r["z"] < 3), ("z 3-4", lambda r: 3 <= r["z"] < 4),
      ("z 4-5", lambda r: 4 <= r["z"] < 5), ("z 5-7", lambda r: 5 <= r["z"] < 7), ("z >= 7", lambda r: r["z"] >= 7)]
for coin in PX:
    for lo, hi in ((0.90, 0.95), (0.95, 0.97), (0.97, 0.98), (0.98, 0.99), (0.99, 0.9995)):
        table([(n, (lambda f: (lambda r: r["coin"] == coin and lo <= r["p"] < hi and r["tau"] <= 6 * 3600 and f(r)))(f)) for n, f in zb],
              f"{coin}: buys at {lo:.2f}-{hi:.3f}, last 6 h, by z of the bought side")
    table([(n, (lambda f: (lambda r: r["coin"] == coin and 0.95 <= r["p"] < 0.99 and f(r)))(f)) for n, f in
           (("< 15 min", lambda r: r["tau"] < 900), ("15-60 min", lambda r: 900 <= r["tau"] < 3600),
            ("1-3 h", lambda r: 3600 <= r["tau"] < 3 * 3600), ("3-6 h", lambda r: 3 * 3600 <= r["tau"] < 6 * 3600),
            ("6-12 h", lambda r: r["tau"] >= 6 * 3600))],
          f"{coin}: buys at 0.95-0.99 by time left (all z)")

json.dump(rows, open("rows.json", "w"))
