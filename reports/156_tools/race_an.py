"""reports/156: where would OUR taker order arrive after a Binance move (BTC 5m, NEX)? Reads race_rec.py's race.jsonl.
Event = Binance spot mid moved >= MOVE_BP within 2 s (our receive time t, one event per 3 s), window second 20-240.
Favoured trades = takers buying the token the move favours (or selling the other one), exchange time stamps.
Our match time = t + D (decide + sign ~5 ms, network ~10 ms, taker hold 150 ms; D2 adds 50 ms of our own overhead).
Prints: how many favoured taker orders matched before us (minus the same count 10 s earlier = background), and what the
favoured trades matched AFTER our time earned: the favoured token's book mid 5 s after the move minus the price, minus the fee.
usage: python3 -I race_an.py race.jsonl [MOVE_BP]"""
import bisect, collections, json, math, sys

path = sys.argv[1]
MOVE_BP = float(sys.argv[2]) if len(sys.argv) > 2 else 2.0
D1, D2 = 165, 215
recs = [json.loads(l) for l in open(path) if l.strip()]
bn = [(r["rx"], r["mid"]) for r in recs if r["k"] == "bn"]
bn_t = [x[0] for x in bn]
tok = {}
for r in recs:
    if r["k"] == "tok":
        tok.update({t: (int(v[0]), v[1]) for t, v in r["map"].items()})
by_win = collections.defaultdict(dict)
for t, (s, sd) in tok.items():
    by_win[s][sd] = t
trades = sorted((r for r in recs if r["k"] == "tr" and r["a"] in tok), key=lambda r: r["ts"])
tr_ts = [r["ts"] for r in trades]
books = collections.defaultdict(list)
for r in recs:
    if r["k"] == "bk" and r["a"] in tok and r["bb"] is not None and r["ba"] is not None:
        books[r["a"]].append((r["rx"], (r["bb"] + r["ba"]) / 2))


def mid_at(token, t):
    b = books.get(token) or []
    i = bisect.bisect_right([x[0] for x in b], t) - 1
    return b[i][1] if i >= 0 else None


def bn_at(t):
    i = bisect.bisect_right(bn_t, t) - 1
    return bn[i][1] if i >= 0 else None


events, last = [], -1e18
for i, (t, m) in enumerate(bn):
    m0 = bn_at(t - 2000)
    if not m0 or t - bn[0][0] < 2000:
        continue
    r = math.log(m / m0) * 1e4
    if abs(r) >= MOVE_BP and t - last >= 3000:
        S = int(t // 1000 // 300 * 300)
        rel = t / 1000 - S
        if 20 <= rel <= 240 and "U" in by_win.get(S, {}) and "D" in by_win.get(S, {}):
            events.append((t, 1 if r > 0 else -1, abs(r), S))
        last = t


def fav_trades(t, d, S, lo, hi):
    up, dn = by_win[S]["U"], by_win[S]["D"]
    good, bad = ((up, "BUY"), (dn, "SELL")) if d > 0 else ((dn, "BUY"), (up, "SELL"))
    ftok = good[0]
    out = []
    for r in trades[bisect.bisect_left(tr_ts, lo):bisect.bisect_left(tr_ts, hi)]:
        if (r["a"], r["s"]) == good:
            out.append((r["ts"], r["p"], r["q"]))
        elif (r["a"], r["s"]) == bad:
            out.append((r["ts"], round(1 - r["p"], 4), r["q"]))      # selling the other token = buying ours at 1 - p
    return ftok, out


def orders(tr):
    return len({ts for ts, _, _ in tr})


rows = []
for t, d, size, S in events:
    ftok, tr = fav_trades(t, d, S, t - 200, t + 3000)
    _, base = fav_trades(t, d, S, t - 10000 - 200, t - 10000 + D1)
    m5 = mid_at(ftok, t + 5000)
    ahead1 = orders([x for x in tr if x[0] < t + D1])
    ahead2 = orders([x for x in tr if x[0] < t + D2])
    after = [x for x in tr if t + D1 <= x[0] < t + D1 + 1000]
    edge_sh = sum((m5 - p - 0.05 * p * (1 - p)) * q for _, p, q in after) if m5 is not None else 0.0
    sh = sum(q for _, _, q in after)
    rows.append(dict(t=t, d=d, size=size, ahead1=ahead1, ahead2=ahead2, base=orders(base), after_orders=orders(after),
                     after_sh=sh, after_edge=edge_sh, m5=m5))

n = len(rows)
print(f"events (Binance >= {MOVE_BP} bp in 2 s, window s 20-240): {n} over {(bn[-1][0] - bn[0][0]) / 60000:.0f} min")
if not n:
    sys.exit()
q = lambda xs, p: sorted(xs)[min(len(xs) - 1, int(p * len(xs)))]
for name, k in (("ahead of us at +165 ms", "ahead1"), ("ahead of us at +215 ms", "ahead2"), ("background (same span 10 s earlier)", "base")):
    xs = [r[k] for r in rows]
    print(f"{name:38s} mean {sum(xs) / n:5.2f}  median {q(xs, .5)}  p75 {q(xs, .75)}  p90 {q(xs, .9)}  zero in {sum(1 for x in xs if x == 0)}/{n}")
ex = [r["ahead1"] - r["base"] for r in rows]
print(f"excess taker orders ahead of us (minus background): mean {sum(ex) / n:.2f}, median {q(ex, .5)}")
sh = sum(r["after_sh"] for r in rows)
ed = sum(r["after_edge"] for r in rows)
print(f"favoured taker trades in the 1 s AFTER our time: {sum(r['after_orders'] for r in rows)} orders, {sh:.0f} shares, "
      f"edge vs the book mid 5 s later net of fee {100 * ed / sh if sh else 0:+.2f} c a share, ${ed:+.2f} in all")
big = [r for r in rows if r["size"] >= 4]
if big:
    sh4, ed4 = sum(r["after_sh"] for r in big), sum(r["after_edge"] for r in big)
    print(f"  moves >= 4 bp: {len(big)} events, ahead +165 ms mean {sum(r['ahead1'] for r in big) / len(big):.2f}, after-us edge "
          f"{100 * ed4 / sh4 if sh4 else 0:+.2f} c on {sh4:.0f} shares")

# --- edge of the favoured taker trades by when they matched, relative to OUR receive time t of the move ---
print("\nfavoured taker trades by match time (exchange ms - t), value = favoured token's book mid H s after t - price - fee:")
BUCKETS = ((-1500, -200), (-200, 0), (0, D1), (D1, 500), (500, 1500), (1500, 3000))
for H in (10, 30):
    line = []
    for lo, hi in BUCKETS:
        sh = ed = 0.0
        for t, d, size, S in events:
            ftok, tr = fav_trades(t, d, S, t + lo, t + hi)
            mH = mid_at(ftok, t + H * 1000)
            if mH is None:
                continue
            for _, p, qq in tr:
                sh += qq
                ed += (mH - p - 0.05 * p * (1 - p)) * qq
        line.append(f"[{lo},{hi}) {100 * ed / sh if sh else 0:+.2f}c/{sh:.0f}sh")
    print(f"  H={H:2d}s  " + "  ".join(line))
