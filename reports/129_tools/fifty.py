"""The $50-a-day arithmetic: what volume, which share of the market, how much capital.

  python3 -I fifty.py [--target 50]

Inputs are written below with their source (my *_out.txt files or the reports).  Edit them to test another agent's claim:
every lane = EV cents a share, our shares a day now, the market's flow we fish in, the loss of one entry at the size that gives
the target, and the wallet that size needs by the 5 % rule (one loss <= 5 % of the wallet).
"""
import argparse

# EV c/share: early ESX = b/e 0.931 - q 0.32 % (risklib ev); Steps plan +3.0 (between history +2.0 and live +4.8);
# daily V3: history +0.95 (above) / +1.20 (range) (report 123); 1h/4h/1d early: +0.2..0.6 assumed (no proof); 5m XRP +0.61 (r.126).
# shares/day now: early ESX 6.5 entries/day x 40 sh (live since the raise, live_stats_out.txt), Steps 5.3 entries/day x 20.7 sh
# (MC basis: 60 % calm days 7.7/day, 40 % volatile 1.7/day), daily: 0 (paper), 1h/4h/1d: paper 9.6+5.4+3.6 entries/day x ~8 sh.
# market flow: early ESX = all takers' buys at 0.98-0.99 in the zone in OUR windows (capture_out.txt: ETH 206 x 3.4/d, SOL 132 x 4.2/d,
# XRP 82 x 2.9/d); Steps = pie_t15.txt last minute 0.95-0.98 + 0.90-0.95, ALL windows, ALL coins (upper bound, not our selection);
# 1h: pie_1h.txt 0.985-0.99 last 900-62 s (10.8k/day); 4h: pie_4h.txt 0.98-0.99 last 2 h (5.1k/day); 1d: 1.0k/day.
LANES = [
    # name, EV c/sh, sh/day now, market flow sh/day, price, market's OWN realized $/day there (all takers, pie_*.txt)
    ("early 15m ETH/SOL/XRP", 0.61, 260, 206 * 3.4 + 132 * 4.2 + 82 * 2.9, 0.99, 52.31 - 8.19 + 15.61),
    ("early 15m BTC", -0.27, 190, 1263 * 7.5, 0.99, 91.04),
    ("Steps 15m (plan +3 c)", 3.0, 110, 18361 + 15069, 0.91, 194.93 + 19.40),
    ("daily V3 above+range", 1.07, 0, None, 0.985, None),
    ("early 1h", 0.4, 77, 10797, 0.99, 35.97),
    ("early 4h", 0.4, 43, 5119, 0.99, 61.87),
    ("early 1d", 0.4, 29, 1006, 0.99, 14.77),
]
# NOTE: "market flow" for Steps / 1h / 4h / 1d is ALL windows of the zone (not our selection): flow x our EV is NOT a ceiling
# there; the honest ceiling is the market's own realized $/day (last column): what ALL takers together made at those prices.

COMPETITOR = dict(per_day_avg=12.5, per_day_best5=30.0, shares_per_entry=(100, 130), turnover_per_day=38500 / 14, edge_pct=0.45)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=float, default=50.0)
    a = ap.parse_args()
    T = a.target
    print(f"target ${T:.0f}/day\n")
    print(f"{'lane':26s} {'EV c/sh':>7s} {'sh/day now':>10s} {'$/day now':>9s} {'sh/day for T':>12s} {'x now':>6s} {'market sh/day':>13s} {'% of market':>11s} {'flow x EV':>9s} {'all takers made $/d':>19s}")
    tot_now = 0.0
    for name, ev, now, mkt, px, made in LANES:
        d_now = now * ev / 100
        tot_now += d_now
        need = T / (ev / 100) if ev > 0 else float("inf")
        mult = need / now if now else float("inf")
        pm = (100 * need / mkt) if (mkt and ev > 0) else float("nan")
        ceil = (mkt * ev / 100) if mkt else float("nan")
        print(f"{name:26s} {ev:+7.2f} {now:10.0f} {d_now:+9.2f} {need:12,.0f} {mult:6.1f} {mkt if mkt else float('nan'):13,.0f} {pm:11.0f} {ceil:+9.1f} {made if made is not None else float('nan'):+19.1f}")
    print(f"{'TOTAL now':26s} {'':7s} {'':10s} {tot_now:+9.2f}")
    print("\nIf ONE lane had to make the target alone, per entry and per wallet (5 % rule = one loss <= 5 % of the wallet):")
    for name, ev, entries_day, px in (("early ETH/SOL/XRP 15m", 0.61, 6.5, 0.99), ("Steps 15m", 3.0, 5.3, 0.91),
                                      ("early 1h/4h/1d together", 0.4, 18.6, 0.99)):
        need = T / (ev / 100)
        per_entry = need / entries_day
        loss = per_entry * px
        print(f"  {name:26s} {need:8,.0f} sh/day = {per_entry:6,.0f} sh per entry; one loss ${loss:,.0f} -> wallet >= ${20 * loss:,.0f}")
    c = COMPETITOR
    print(f"\nCompetitor (reports 88/92): ~${c['per_day_avg']}/day average, ~${c['per_day_best5']} in his best 5 days, "
          f"{c['shares_per_entry'][0]}-{c['shares_per_entry'][1]} sh per entry at 0.98-0.99, turnover ~${c['turnover_per_day']:,.0f}/day at "
          f"+{c['edge_pct']} % -> ${c['turnover_per_day'] * c['edge_pct'] / 100:.1f}/day; ${T:.0f}/day at his edge needs "
          f"${T / (c['edge_pct'] / 100):,.0f}/day of turnover = {T / (c['edge_pct'] / 100) / c['turnover_per_day']:.1f}x his volume.")
    # what is realistic by wallet (assumptions spelled out; every factor is a guess to be argued about in round 2)
    print("\nRealistic $/day by wallet (expectation, all lanes that are proven or likely; my assumptions, see memo s.2):")
    rows = [
        # lane, $400, $1000, $3000, why
        ("early ETH/SOL/XRP", 1.7, 1.9, 3.0, "book/queue-limited: 2x today's fill at most even at $3k"),
        ("early BTC (removed)", 0.0, 0.0, 0.0, "no edge in 96 days"),
        ("Steps", 3.2, 4.3, 5.8, "nominal 40 -> 55 -> 100 sh, fill ~52 % -> ~45 % -> ~37 % of nominal"),
        ("daily V3", 0.8, 2.5, 6.0, "brother $1.9 / $4.6-5.1 / $7.9-9.2 at $360 / $1000 / $2000; capital shared with 15m, x0.7 replay->live"),
        ("early 1h/4h/1d", 0.0, 0.8, 1.5, "after a history proof only; ~8-15 sh fills"),
        ("5m XRP + HYPE + DOGE/BNB", 0.0, 0.8, 1.5, "brother's r.126 s.8 numbers x0.5 (5m replays overstated before)"),
        ("Sniper 5m", 0.0, 0.0, 0.0, "~0 at our latency"),
    ]
    s = [0.0, 0.0, 0.0]
    for r in rows:
        print(f"  {r[0]:24s} ${r[1]:4.1f}  ${r[2]:4.1f}  ${r[3]:4.1f}   {r[4]}")
        for i in range(3):
            s[i] += r[1 + i]
    print(f"  {'SUM':24s} ${s[0]:4.1f}  ${s[1]:4.1f}  ${s[2]:4.1f}   (if every candidate passes; probability-weighted lower)")
    # my probabilities that each lane delivers its expectation on real money (memo s.2)
    prob = {"early ETH/SOL/XRP": 0.85, "early BTC (removed)": 1.0, "Steps": 0.75, "daily V3": 0.5, "early 1h/4h/1d": 0.4,
            "5m XRP + HYPE + DOGE/BNB": 0.3, "Sniper 5m": 1.0}
    w = [sum(r[1 + i] * prob[r[0]] for r in rows) for i in range(3)]
    print(f"  {'probability-weighted':24s} ${w[0]:4.1f}  ${w[1]:4.1f}  ${w[2]:4.1f}   (weights: " +
          ", ".join(f"{k} {v:.2f}" for k, v in prob.items() if v < 1) + ")")
    print("  NOTE: the $400 column of the SUM assumes daily V3 already live; today without it the MC central is $4.56 (month_mc.py).")


if __name__ == "__main__":
    main()
