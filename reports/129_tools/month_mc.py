"""Monte Carlo of the three live lanes at TODAY's sizes: $/day, spread, negative days / weeks / months, drawdowns of a $400 wallet.

  python3 -I month_mc.py [--sims 20000] [--days 30] [--scen all|central|...] [--seed 1]

Lanes (inputs are written in SCEN below; every number has its source in the comment next to it):
  early  - "Ранний снайпер 15м": slots with >= 1 entry a day (Poisson), 1-3 entries per slot (live distribution), coin mix of
           the live entries, shares per entry by coin, price 0.99 + bot fee, loss rate per coin; CORRELATION: when one entry of a
           slot loses, every other entry of that slot also loses with probability `corr` (all of a slot resolve in the same second);
           the day stops after the first lost slot (live: daily_loss_limit 3 = the first loss ends the day).
  steps  - "Ступени 15м": Poisson entries a day, shares drawn from the live sizes since the 8 Dec raise, cost per share incl. fee,
           loss rate; the day stops when the day's P&L <= -36 (daily_loss_limit 36).
  sniper - "Снайпер 5м": Poisson entries, 15 shares, cost 0.9788 (live average incl. fee), loss rate; first loss ends its day.
A day is "calm" with probability `p_calm`, else "volatile" (entry rates of 3-5 Dec, report 126 section 3).
With --param-unc the loss rates of each simulated month are drawn from Jeffreys posteriors of the history counts (Beta(k+.5, n-k+.5)),
so a "bad month" (like Sep-Oct for BTC) appears with its real frequency instead of being averaged away.
Outputs per scenario: mean $/day, sd of a day, P(day < 0), worst day (5 % quantile and the month's worst, median), P(week < 0),
P(month < 0), P(the month's running loss from the start reaches $100 = 25 % / $200 = 50 % of a $400 wallet), and the share of the
money each lane contributes.
"""
import argparse
import numpy as np

FEE = 0.07


def cost_per_share(p):
    return p + FEE * p * (1 - p)


# live early entries per slot (settles 26 Nov - 10 Dec: 182 slots, {1: 120, 2: 56, 3: 6}) -> live_stats.py
SLOT_N = np.array([1, 2, 3])
SLOT_P = np.array([120, 56, 6]) / 182.0
COINS = ["btc", "eth", "sol", "xrp"]
COIN_W = np.array([104, 48, 58, 40]) / 250.0          # live early entries by coin (live_stats.py)
STEPS_SIZES = np.array([40, 42.89, 10, 5, 30, 18, 22.5, 5, 20.45, 20.22, 29.83, 5, 20.22])  # live Steps since 8 Dec 12:24

BASE = dict(
    # early sniper
    e_slots_calm=13.0,      # slots with an entry a day, 26 Nov - 10 Dec average (182 slots / 14 d)
    e_slots_vol=5.5,        # 5-10 Dec: 8, 19, 8, 8, 7 entries a day ~ 5-6 slots
    e_sh=dict(btc=29, eth=42, sol=30, xrp=33),   # current caps BTC 30 / others 50 with top-ups; fills from live + report 114/126
    e_q=dict(btc=0.0120, eth=0.0032, sol=0.0032, xrp=0.0032),   # 96-day history (report 122 s.6)
    e_corr=0.33,            # P(other entry of the slot loses | one lost): report 114 s.7, 3 of 9 on the looser rule
    # Steps
    s_rate_calm=7.7,        # live since 8 Dec raise (13 entries / 1.69 d); history calm 7.8 (report 126)
    s_rate_vol=1.7,         # 3-5 Dec (report 126 s.3)
    s_cost=0.9096,          # live cost per share since raise, fee incl. (settles)
    s_q=0.042,              # live all time 8/195 = 4.1 %, history 3.72 % (no XRP) / 4.27 % (all)
    s_stop=36.0,
    # Sniper 5m
    k_rate=0.3, k_sh=15, k_cost=0.9788, k_q=0.020,   # ~0 entries since 3 Dec; q ~ break-even (report 123: EV ~ 0 at LAG 4)
    p_calm=0.6,             # share of calm days (assumption; 96 days: report 126 counts 16 entries/day calm vs 4.7 volatile)
    param_unc=False,
)

# Jeffreys posteriors from the history counts (report 122 s.6 / 123 s.1) for --param-unc
HIST = dict(btc=(27, 2248), esx=(6, 1877), steps=(49, 1316), sniper=(0, 77))


def scenarios():
    """Steps EV per share = (1 - s_cost) - s_q.  live: cost 0.9096, q 4.2 % -> +4.84 c; plan: +3.0 c (cost 0.928);
    history (report 123, no XRP, real strikes, LAG 4): q 3.72 %, b/e 5.73 % -> cost 0.9427 -> +2.0 c."""
    S = {}
    plan = dict(BASE, s_cost=0.928)                      # Steps +3.0 c a share (between history +2.0 and live +4.8)
    S["central"] = plan
    S["steps_live_px"] = dict(BASE)                      # Steps at the live price since the raise: +4.84 c
    S["steps_hist"] = dict(BASE, s_cost=0.9427, s_q=0.0372)   # Steps at the history's numbers: +2.0 c
    S["no_corr"] = dict(plan, e_corr=0.0)
    S["full_corr"] = dict(plan, e_corr=1.0)
    S["all_calm"] = dict(plan, p_calm=1.0)
    S["all_volatile"] = dict(plan, p_calm=0.0)
    S["bad_month"] = dict(plan, e_q=dict(btc=0.017, eth=0.0056, sol=0.0056, xrp=0.0056), s_q=0.055)  # Sep (BTC) / Oct (ESX)
    S["param_unc"] = dict(plan, param_unc=True)
    S["no_btc_early"] = dict(plan, drop_btc=True)
    S["early_30sh"] = dict(plan, e_sh=dict(btc=29, eth=27, sol=20, xrp=22))   # rollback sizes (report 124 s.4)
    S["steps_20sh"] = dict(plan, s_stop=18.0)            # placeholder: sizes are rescaled in simulate() when s_scale set
    S["steps_20sh"]["s_scale"] = 0.5
    return S


def simulate(P, sims, days, rng):
    """Pure-Python inner loop (random module) for speed; numpy only for the summaries.
    Slot correlation that KEEPS each coin's marginal loss rate (the history rates already contain co-losses):
    a common slot shock with probability b = corr * min(q of the slot's coins) makes EVERY entry of the slot lose;
    otherwise each entry loses on its own with a_i = (q_i - b) / (1 - b).  P(j loses | i lost) = b / q_i (= corr for the
    coin with the smallest q)."""
    import random
    R = random.Random(int(rng.integers(1 << 30)))
    out = np.zeros((sims, days))
    lane = np.zeros((sims, 3))
    win_e, loss_e = 1 - cost_per_share(0.99), -cost_per_share(0.99)
    slot_cum = np.cumsum(SLOT_P).tolist()
    steps_sizes = (STEPS_SIZES * P.get('s_scale', 1.0)).tolist()
    cw = COIN_W.copy()
    cw = (cw / cw.sum()).tolist()
    drop_btc = bool(P.get("drop_btc"))   # BTC entries are simply not taken (same slots, fewer entries)

    def pois(lam):
        return int(rng.poisson(lam)) if lam > 30 else _pois(R, lam)

    for s in range(sims):
        if P.get("param_unc"):
            qb = R.betavariate(HIST["btc"][0] + .5, HIST["btc"][1] - HIST["btc"][0] + .5)
            qx = R.betavariate(HIST["esx"][0] + .5, HIST["esx"][1] - HIST["esx"][0] + .5)
            qs0 = R.betavariate(HIST["steps"][0] + .5, HIST["steps"][1] - HIST["steps"][0] + .5)
            qs = max(0.0, qs0 + (P["s_q"] - HIST["steps"][0] / HIST["steps"][1]))
            qk = R.betavariate(HIST["sniper"][0] + .5, HIST["sniper"][1] - HIST["sniper"][0] + .5)
            eq = [qb, qx, qx, qx]
        else:
            eq = [P["e_q"][c] for c in COINS]
            qs, qk = P["s_q"], P["k_q"]
        for d in range(days):
            calm = R.random() < P["p_calm"]
            # ---- early
            pe = 0.0
            ns = _pois(R, P["e_slots_calm"] if calm else P["e_slots_vol"])
            for _ in range(ns):
                u = R.random()
                k = 1 if u < slot_cum[0] else (2 if u < slot_cum[1] else 3)
                coins = []
                avail = [i for i in range(4) if cw[i] > 0]
                k = min(k, len(avail))
                ww = [cw[i] for i in avail]
                for _j in range(k):
                    c = R.choices(avail, weights=ww)[0]
                    idx = avail.index(c)
                    avail.pop(idx)
                    ww.pop(idx)
                    coins.append(c)
                if drop_btc:
                    coins = [c for c in coins if c != 0]
                    if not coins:
                        continue
                b = P["e_corr"] * min(eq[c] for c in coins) if len(coins) > 1 else 0.0
                shock = R.random() < b
                anyl = False
                for c in coins:
                    if shock:
                        l = True
                    else:
                        a = (eq[c] - b) / (1 - b) if b < 1 else 0.0
                        l = R.random() < a
                    anyl = anyl or l
                    pe += P["e_sh"][COINS[c]] * (loss_e if l else win_e)
                if anyl:
                    break   # day stop
            # ---- steps
            ps = 0.0
            n = _pois(R, P["s_rate_calm"] if calm else P["s_rate_vol"])
            for _ in range(n):
                sh = steps_sizes[int(R.random() * len(steps_sizes))]
                if R.random() < qs:
                    ps -= sh * P["s_cost"]
                else:
                    ps += sh * (1 - P["s_cost"])
                if ps <= -P["s_stop"]:
                    break
            # ---- sniper 5m
            pk = 0.0
            n = _pois(R, P["k_rate"])
            for _ in range(n):
                if R.random() < qk:
                    pk -= P["k_sh"] * P["k_cost"]
                    break
                pk += P["k_sh"] * (1 - P["k_cost"])
            out[s, d] = pe + ps + pk
            lane[s, 0] += pe
            lane[s, 1] += ps
            lane[s, 2] += pk
    return out, lane


def _pois(R, lam):
    import math
    L, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= R.random()
        if p <= L:
            return k
        k += 1


def report(name, out, lane, wallet=400.0):
    sims, days = out.shape
    day = out.ravel()
    wk = out[:, :28].reshape(sims, 4, 7).sum(axis=2).ravel()
    mon = out.sum(axis=1)
    cum = np.cumsum(out, axis=1)
    run_min = np.minimum(cum.min(axis=1), 0)
    peak = np.maximum.accumulate(np.concatenate([np.zeros((sims, 1)), cum], axis=1), axis=1)[:, 1:]
    dd = (peak - cum).max(axis=1)
    worst = out.min(axis=1)
    tot = lane.sum(axis=0) / (sims * days)
    print(f"{name:18s} mean ${day.mean():+6.2f}/day (early {tot[0]:+.2f}, steps {tot[1]:+.2f}, sniper {tot[2]:+.2f})  "
          f"sd ${day.std():5.2f}  P(day<0) {100 * (day < 0).mean():4.1f}%  day q05 ${np.quantile(day, .05):+6.1f}  "
          f"month-worst-day med ${np.median(worst):+6.1f} q05 ${np.quantile(worst, .05):+6.1f}  "
          f"P(week<0) {100 * (wk < 0).mean():4.1f}%  P(month<0) {100 * (mon < 0).mean():4.1f}%  "
          f"month q05 ${np.quantile(mon, .05):+6.0f} med ${np.median(mon):+5.0f}  "
          f"P(run loss>=25%) {100 * (run_min <= -0.25 * wallet).mean():4.2f}%  >=50% {100 * (run_min <= -0.5 * wallet).mean():4.2f}%  "
          f"P(peak-trough>=25%) {100 * (dd >= 0.25 * wallet).mean():4.2f}%")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sims", type=int, default=20000)
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--scen", default="all")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--wallet", type=float, default=400.0)
    ap.add_argument("--scale-early", type=float, default=1.0, help="multiply early shares per entry (fills)")
    ap.add_argument("--scale-steps", type=float, default=1.0, help="multiply Steps shares per entry and its day stop")
    ap.add_argument("--p-calm", type=float, default=None)
    a = ap.parse_args()
    rng = np.random.default_rng(a.seed)
    S = scenarios()
    names = list(S) if a.scen == "all" else a.scen.split(",")
    print(f"sims {a.sims} x {a.days} days, wallet ${a.wallet:.0f}; lanes at today's sizes (early 50/BTC 30, Steps 40/XRP 10, Sniper 15)")
    for nm in names:
        P = dict(S[nm])
        if a.scale_early != 1.0:
            P["e_sh"] = {k: v * a.scale_early for k, v in P["e_sh"].items()}
        if a.scale_steps != 1.0:
            P["s_scale"] = P.get("s_scale", 1.0) * a.scale_steps
            P["s_stop"] = P["s_stop"] * a.scale_steps
        if a.p_calm is not None:
            P["p_calm"] = a.p_calm
        out, lane = simulate(P, a.sims, a.days, rng)
        tag = nm + (f" xE{a.scale_early:g}" if a.scale_early != 1 else "") + (f" xS{a.scale_steps:g}" if a.scale_steps != 1 else "")
        report(tag, out, lane, wallet=a.wallet)


if __name__ == "__main__":
    main()
