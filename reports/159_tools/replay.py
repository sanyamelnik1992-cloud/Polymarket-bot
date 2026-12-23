"""reports/159: is the closing-minute model honest on prices that are NOT Chainlink's? The bot's own code (PythRef, ClSigma, decide_state with the
live [lock] of Ступени) decides once a second in the closing minute of every 5-minute window; the strike and the outcome are the published ones.

  python reports/159_tools/replay.py DATA [--basis on|off|both] [--ladder .93,.95,.97,.99]

DATA = a pickle (K, B): K[slug] = priceToBeat of `<coin>-updown-5m-<T>`, B[coin][second] = the source's price at that second (Binance 1 s closes: label =
open second, so the price at second s is B[s - 1]), or a folder of the raw recorder (rows ["p", coin, ts, rx, value, src], ["k", slug, field, T, value, ..]).
The close of window T is the strike of T + 300. Nothing is bought here: "entry" = the first second of a window at which the model reaches a level,
whether or not somebody sells. Compare the lost share with what the level promises (p) and with the same table on Chainlink prints (reports/75, 151)."""
import argparse
import concurrent.futures as cf
import glob
import json
import math
import os
import pickle
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from pmbot.bot.lock import decide_state, load_lock_config  # noqa: E402
from pmbot.lockmodel import ClSigma, Tables  # noqa: E402
from pmbot.pythref import PythRef  # noqa: E402

COINS = ("btc", "eth", "sol", "xrp")
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
PUBLISH_S = 25          # the strike of a window is on Gamma this long after its start (22-25 s on 22 Dec)


def load(path):
    if os.path.isdir(path):
        K, P = {}, {c: {} for c in COINS}
        for f in sorted(glob.glob(os.path.join(path, "raw-*.jsonl"))):
            for line in open(f):
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r[0] == "p" and r[1] in P and str(r[5]).startswith("pyt"):
                    P[r[1]][r[2] // 1000] = r[4]
                elif r[0] == "k" and "-updown-5m-" in r[1]:
                    T = int(r[1].rsplit("-", 1)[1]) + (300 if r[2] == "finalPrice" else 0)
                    K[f"{r[1].split('-')[0]}-updown-5m-{T}"] = float(r[4])
        return K, P
    K, B = pickle.load(open(path, "rb"))
    return K, {c: {s + 1: v for s, v in d.items()} for c, d in B.items()}


def run(job):
    """One coin: rows (T, second, p, side_won, lead bp, sigma bp, noise bp) for every decision second whose state passes every guard at p >= .9."""
    path, coin, basis_on = job
    K, P = load(path)
    P, cfg = P[coin], load_lock_config(os.path.join(ROOT, "config", "lock15_live.toml")).lock
    c = type(cfg)(**{**cfg.__dict__, "theta": 0.9, "agree": min(cfg.agree, 0.9), "shock_bp": 0.0})
    tables, ref, sig, rows, errs, nwin = Tables(), PythRef([coin]), ClSigma(), [], [], 0
    if not P:
        return coin, rows, errs, nwin
    lo, hi = min(P), max(P)
    cl, last_new = {}, None
    for s in range(lo, hi + 1):
        v = P.get(s)
        if v is not None:
            ref.on_print(coin, s, v)
            if sig.last_sec is None or s - sig.last_sec > 60:
                sig.last_sec, sig.last_v = s, v
            else:
                for q in range(sig.last_sec + 1, s + 1):
                    sig.on_print(q, P.get(q, sig.last_v))
        T5 = s // 300 * 300
        if s - T5 == PUBLISH_S and (T5, coin) != last_new:
            k = K.get(f"{coin}-updown-5m-{T5}")
            if k and ref.mean(coin, T5) is not None:
                rec = ref.on_strike(coin, T5, k)
                last_new = (T5, coin)
                if rec and "err_bp" in rec:
                    errs.append((T5, rec["err_bp"], rec["noise_bp"]))
                f = ref.factor(coin, s)
                cl = {} if f is None else {q: ref.shifted(coin, q) * f for q in ref.raw[coin] if q > s - 100}
        rel = s - T5
        f = ref.factor(coin, s) if v is not None else None
        if f is None:
            continue
        cl[s] = ref.shifted(coin, s) * f
        if len(cl) > 700:
            cl = {q: x for q, x in cl.items() if q > s - 400}
        if not 240 <= rel < 299 or sig.n < cfg.min_sigma_prints:
            continue
        k, final = K.get(f"{coin}-updown-5m-{T5}"), K.get(f"{coin}-updown-5m-{T5 + 300}")
        if not k or not final:
            continue
        nwin += rel == 240
        noise = ref.noise_bp(coin)
        b0, b1, b3 = v, P.get(s - 1), P.get(s - 3)
        side, p, ctx = decide_state(c, tables, coin, T5, k, s * 1000 + 200, cl, (v * f, s * 1000, s * 1000 + 180), sig.sigma(), b0, b0, b1, b3,
                                    basis_bp=noise if basis_on else 0.0)
        if side:
            rows.append((T5, rel, p, (side == "U") == (final >= k), ctx["dist_bp"], ctx["sigma_bp"], noise, abs(final / k - 1) * 1e4))
    return coin, rows, errs, nwin


def table(all_rows, levels):
    out = []
    for i, lv in enumerate(levels):
        hi = levels[i + 1] if i + 1 < len(levels) else 1.01
        first = {}
        for coin, rows in all_rows.items():
            for r in rows:
                if r[2] >= lv and (coin, r[0]) not in first:
                    first[(coin, r[0])] = r
        only = {}
        for coin, rows in all_rows.items():                 # the band alone: the first second of the window inside [lv, hi)
            for r in rows:
                if lv <= r[2] < hi and (coin, r[0]) not in only:
                    only[(coin, r[0])] = r
        n, lost = len(first), sum(not r[3] for r in first.values())
        m, l2 = len(only), sum(not r[3] for r in only.values())
        out.append((lv, n, lost, m, l2, sum(1 - r[2] for r in only.values())))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data", nargs="+")
    ap.add_argument("--basis", default="both")
    ap.add_argument("--levels", default=".93,.95,.97,.99")
    ap.add_argument("--by-coin", action="store_true")
    a = ap.parse_args()
    levels = [float(x) for x in a.levels.split(",")]
    for on in ([True, False] if a.basis == "both" else [a.basis == "on"]):
        jobs = [(d, c, on) for d in a.data for c in COINS]
        rows, errs, nwin = {}, {c: [] for c in COINS}, 0
        with cf.ProcessPoolExecutor(min(8, len(jobs))) as ex:
            for c, r, e, n in ex.map(run, jobs):
                rows.setdefault(c, []).extend(r)
                errs[c] += e
                nwin += n
        print(f"\n== the model {'KNOWS' if on else 'does NOT know'} the error of the source; windows {nwin}")
        pooled = []                                # reports/160: rule 3 of report 159 speaks of all measurements together
        for c in COINS:
            if errs[c] and on:
                z = [abs(x[1]) for x in errs[c]]
                q = sorted(z)
                r = [abs(x[1]) / y[2] for x, y in zip(errs[c][1:], errs[c][:-1])]        # the error against the noise known BEFORE it
                pooled += r
                print(f"  {c}: |error| p50 {q[len(q) // 2]:.2f} p95 {q[int(.95 * len(q))]:.2f} max {q[-1]:.2f} bp; error / claimed noise: > 1 "
                      f"{sum(x > 1 for x in r) / len(r):.1%}, > 2 {sum(x > 2 for x in r) / len(r):.1%}, > 3 {sum(x > 3 for x in r) / len(r):.2%}")
        if pooled:
            print(f"  all: {len(pooled)} measurements; error / claimed noise: > 1 {sum(x > 1 for x in pooled) / len(pooled):.1%}, "
                  f"> 2 {sum(x > 2 for x in pooled) / len(pooled):.1%}, > 3 {sum(x > 3 for x in pooled) / len(pooled):.2%}")
        for name, rr in [("all", rows)] + ([(c, {c: rows[c]}) for c in COINS] if a.by_coin else []):
            for lv, n, lost, m, l2, promised in table(rr, levels):
                if n:
                    print(f"  {name:4s} p >= {lv:.2f}: windows {n:6d} ({n / max(1, nwin if name == 'all' else nwin / 4):.0%}) lost {lost:4d} = {lost / n:.2%}"
                          f" | first time inside the band: {m:6d} lost {l2:4d} = {l2 / max(1, m):.2%}, the model promises {promised / max(1, m):.2%}")


if __name__ == "__main__":
    main()
