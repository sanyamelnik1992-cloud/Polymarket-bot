"""Skeptic's toolkit: honest arithmetic for near-certain-outcome bets (debate, 10 Dec 2026).

Run as a script for quick checks of anybody's numbers (round 2):

  python3 -I risklib.py ev     --price 0.99 --q 0.0032 [--fee 0.07] [--shares 40 --n 11]
        EV per share, break-even loss rate, $/day for n entries/day of `shares` shares, win/loss sizes, wins per loss.
  python3 -I risklib.py bound  --k 6 --n 1877 [--price 0.99] [--fee 0.07]
        exact (Clopper-Pearson) 95 % interval of the loss rate, one-sided upper 95 %, break-even, exact one-sided p of
        "loss rate >= break-even", windows still needed without a loss to prove it, and P(this streak | true q = b/e).
  python3 -I risklib.py multi  --t 3.2 --m 20
        multiple-testing correction: Bonferroni / Sidak p, the t a best-of-m noise search reaches on average
        (E max of m |N(0,1)|) and the Bonferroni t threshold.
  python3 -I risklib.py need   --edge 0.6 --target 50
        shares a day (and per-window / capital) needed for $target a day at `edge` cents a share.
  python3 -I risklib.py streak --q 0.008 --n 278
        probability of n entries in a row without a loss at true loss rate q.

Everything is plain numpy-free Python (math only), so it runs anywhere.
Fee convention of the bot: fee per share = rate * p * (1 - p), rate 0.07 for 5m/15m crypto (reconciled with the wallet,
reports 77 / 126), 0.01 for 1h / daily markets.
A share bought at price p pays 1 if it wins:  win  = 1 - p - fee,  loss = -(p + fee),
EV per share = (1 - p - fee) - q   (q = probability that the window is lost),   break-even q* = 1 - p - fee.
"""
import argparse
import math


# ---------------------------------------------------------------- basic economics
def fee(p, rate=0.07):
    return rate * p * (1.0 - p)


def breakeven(p, rate=0.07):
    """Loss rate at which a share bought at p (plus fee) has zero expectation."""
    return 1.0 - p - fee(p, rate)


def ev_share(q, p, rate=0.07):
    """Expected $ per share (bought at p, held to resolution) when the loss probability is q."""
    return breakeven(p, rate) - q


def win_loss(p, rate=0.07):
    f = fee(p, rate)
    return 1.0 - p - f, -(p + f)


# ---------------------------------------------------------------- binomial bounds
def _lbinom(n, k):
    return math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)


def binom_cdf(k, n, p):
    """P(X <= k), X ~ Bin(n, p)."""
    if p <= 0:
        return 1.0
    if p >= 1:
        return 0.0 if k < n else 1.0
    if k < 0:
        return 0.0
    lp, lq = math.log(p), math.log1p(-p)
    s = 0.0
    for i in range(0, min(k, n) + 1):
        s += math.exp(_lbinom(n, i) + i * lp + (n - i) * lq)
    return min(1.0, s)


def binom_sf(k, n, p):
    """P(X >= k)."""
    return 1.0 - binom_cdf(k - 1, n, p) if k > 0 else 1.0


def _solve(f, lo, hi, it=100):
    for _ in range(it):
        mid = (lo + hi) / 2
        if f(mid):
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def upper(k, n, conf=0.95):
    """One-sided upper bound (Clopper-Pearson)."""
    if n == 0:
        return 1.0
    if k >= n:
        return 1.0
    a = 1 - conf
    return _solve(lambda p: binom_cdf(k, n, p) > a, k / n, 1.0)


def lower(k, n, conf=0.95):
    """One-sided lower bound (Clopper-Pearson)."""
    if k == 0:
        return 0.0
    a = 1 - conf
    return _solve(lambda p: binom_sf(k, n, p) < a, 0.0, k / n)


def cp95(k, n):
    """Two-sided 95 % Clopper-Pearson interval."""
    return lower(k, n, 0.975), upper(k, n, 0.975)


def p_vs_breakeven(k, n, be):
    """Exact one-sided p-value of H0: q >= be (small k is evidence of an edge)."""
    return binom_cdf(k, n, be)


def need_zero(k, n, be, conf=0.95):
    """Further windows WITHOUT a loss needed until the one-sided upper bound drops below be."""
    if upper(k, n, conf) < be:
        return 0
    m = 1
    while upper(k, n + m, conf) >= be:
        m *= 2
        if m > 10 ** 7:
            return None
    lo, hi = m // 2, m
    while lo < hi:
        mid = (lo + hi) // 2
        if upper(k, n + mid, conf) < be:
            hi = mid
        else:
            lo = mid + 1
    return lo


def p_streak(q, n):
    return (1.0 - q) ** n


# ---------------------------------------------------------------- multiple testing
def norm_sf(z):
    return 0.5 * math.erfc(z / math.sqrt(2))


def norm_isf(a):
    return _solve(lambda z: norm_sf(z) > a, -10, 10)


def exp_max_abs_normal(m, grid=4000):
    """E[max of m iid |N(0,1)|] by numeric integration."""
    # E[max] = int_0^inf (1 - F(x)^m) dx, F = CDF of |N|
    s, h = 0.0, 10.0 / grid
    for i in range(grid):
        x = (i + 0.5) * h
        F = 1.0 - 2 * norm_sf(x)
        s += (1.0 - F ** m) * h
    return s


def exp_max_normal(m, grid=4000):
    """E[max of m iid N(0,1)] (one-sided search: the best of m variants)."""
    s, h = 0.0, 16.0 / grid
    for i in range(grid):
        x = -8 + (i + 0.5) * h
        F = 1.0 - norm_sf(x)
        s += ((1.0 - F ** m) * (x >= 0) - (F ** m) * (x < 0)) * h
    return s


def multi(t, m):
    p1 = norm_sf(t)
    return {
        "p_one_sided": p1,
        "bonferroni_p": min(1.0, m * p1),
        "sidak_p": 1 - (1 - p1) ** m,
        "t_needed_bonf_5pc_one_sided": norm_isf(0.05 / m),
        "E_max_t_of_m_noise_variants": exp_max_normal(m),
    }


# ---------------------------------------------------------------- the $50 arithmetic
def shares_needed(target_usd, edge_cents):
    return target_usd / (edge_cents / 100.0)


# ---------------------------------------------------------------- CLI
def _cli():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["ev", "bound", "multi", "need", "streak"])
    ap.add_argument("--price", type=float, default=0.99)
    ap.add_argument("--q", type=float, default=0.0)
    ap.add_argument("--fee", type=float, default=0.07)
    ap.add_argument("--shares", type=float, default=0)
    ap.add_argument("--n", type=float, default=0)
    ap.add_argument("--k", type=int, default=0)
    ap.add_argument("--t", type=float, default=0)
    ap.add_argument("--m", type=int, default=1)
    ap.add_argument("--edge", type=float, default=0.5)
    ap.add_argument("--target", type=float, default=50)
    a = ap.parse_args()
    if a.cmd == "ev":
        w, l = win_loss(a.price, a.fee)
        be = breakeven(a.price, a.fee)
        e = ev_share(a.q, a.price, a.fee)
        print(f"price {a.price} fee/sh {fee(a.price, a.fee):.5f}: win {100 * w:+.3f} c, loss {100 * l:+.2f} c, "
              f"one loss = {-l / w:.1f} wins; break-even loss rate {100 * be:.3f} %")
        print(f"q {100 * a.q:.3f} % -> EV {100 * e:+.3f} c/share")
        if a.shares and a.n:
            print(f"{a.n:g} entries/day x {a.shares:g} sh -> EV ${a.n * a.shares * e:+.2f}/day; "
                  f"sd/day (binomial losses) ${a.shares * math.sqrt(a.n * a.q * (1 - a.q)) * 1.0:.2f}; "
                  f"one loss ${a.shares * l:+.2f}; P(day has a loss) {100 * (1 - (1 - a.q) ** a.n):.1f} %")
    elif a.cmd == "bound":
        lo, hi = cp95(a.k, int(a.n))
        u = upper(a.k, int(a.n))
        be = breakeven(a.price, a.fee)
        print(f"{a.k} lost of {int(a.n)}: {100 * a.k / a.n:.3f} %  two-sided 95 % [{100 * lo:.3f}, {100 * hi:.3f}] %, "
              f"one-sided upper95 {100 * u:.3f} %")
        print(f"break-even at {a.price} (fee {a.fee}) = {100 * be:.3f} %; exact p(q >= b/e) = {p_vs_breakeven(a.k, int(a.n), be):.4g}; "
              f"windows w/o loss still needed: {need_zero(a.k, int(a.n), be)}; "
              f"EV c/sh at point {100 * ev_share(a.k / a.n, a.price, a.fee):+.3f}, at upper95 {100 * ev_share(u, a.price, a.fee):+.3f}")
        print(f"P(<= {a.k} losses in {int(a.n)} | q = b/e) = {binom_cdf(a.k, int(a.n), be):.4g}")
    elif a.cmd == "multi":
        r = multi(a.t, a.m)
        for k, v in r.items():
            print(f"{k:32s} {v:.4g}")
    elif a.cmd == "need":
        s = shares_needed(a.target, a.edge)
        print(f"${a.target}/day at {a.edge} c/share needs {s:,.0f} shares/day "
              f"(= {s / 96:,.0f} per 15-min slot if traded every slot, {s / 24:,.0f} per hour)")
    elif a.cmd == "streak":
        print(f"P({int(a.n)} in a row without a loss | q = {100 * a.q:.3f} %) = {p_streak(a.q, int(a.n)):.4f}")


if __name__ == "__main__":
    _cli()
