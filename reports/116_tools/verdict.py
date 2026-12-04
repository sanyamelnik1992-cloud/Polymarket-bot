"""Pre-registered verdict of the honest paper makers, VERSION 2 (reports/116; it replaces reports/115_tools/verdict.py).

    python reports/116_tools/verdict.py [data_dir] [--since "2026-12-04 22:00" | all] [--units v2h,v7,...]

Why a new tool (reports/116, section 2): the first one (a) subtracted a "broker bias" = v2h - live that mixed REGIME and BROKER effects
(it made a pass impossible), and (b) silently dropped every fill without a 30-s markout = the late-window fills, which lose
(value30 was too kind by up to 1.7 c).  This one reads <data_dir>/journal-maker-<unit>/*/events.jsonl and prints, per unit, for all / hot / calm windows
(regime = the coin's trailing Binance sigma at the window START, known at quote time; hot >= 1.3 bp per sqrt(s)), in c per share with the
window-clustered standard error:

  full = value per share, FULL-FILL estimator: edge + mo30 where the 30-s markout exists, else (settle payoff - price)   [fair-marked: the model's opinion]
  mid  = the model-free mark: book mid of the bought token 30 s after the fill (the settle payoff if the window ends sooner) - price
  out  = settle payoff - price (binary, noisy, the final truth)

then the secondary hypothesis "quote only when the model disagrees with the book" (quote-time gap = fair at placement - mid of that token's book;
G1 = gap >= 4 c, G2 = |gap| >= 4 c) and the decision rules written BEFORE the fresh data (reports/116, section 5).  --since cuts the FRESH sample
(windows that start after it); the history before it is printed for reference only (the gate threshold was chosen on it).
"""
import argparse
import bisect
import collections
import datetime
import glob
import json
import math

CALM = 1.3                      # bp per sqrt(s)
GATE_C = 4.0                    # cents, fixed BEFORE the fresh data
UTC = datetime.timezone.utc


def paths(data, name):
    for pat in (f"{data}/journal-maker-{name}/*/events.jsonl", f"{data}/j/maker-{name}/*/events.jsonl"):
        fs = sorted(glob.glob(pat))
        if fs:
            return fs
    return []


def load(data, name):
    """-> rows (fills with a settled window), quoted {window key: sigma at window start or None}."""
    fills, settles, sig, fv, lastq, quoted = [], {}, [], collections.defaultdict(list), {}, set()
    for fn in paths(data, name):
        pend = []
        for line in open(fn):
            if not any(s in line for s in ('"mm_fill"', '"mm_markout"', '"settle"', '"type":"status"', '"type":"fv"', '"mm_quote"')):
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            t = r.get("type")
            if t == "mm_quote":
                quoted.add(r["key"])
                lastq[(r["key"], r["side"], round(r["price"], 4))] = (r.get("p"), r.get("bb"), r.get("ba"))
            elif t == "status":
                s = r.get("sigma_bp")
                if isinstance(s, dict):
                    sig.append((r["t"], s))
            elif t == "fv":
                fv[r["key"]].append((r["t"], r["mid"]))
            elif t == "mm_fill":
                f = dict(key=r["key"], side=r["side"], price=r["price"], size=r["size"], edge=r.get("edge"), t=r["t"], bn2=r.get("bn2"))
                f["q"] = lastq.get((r["key"], r["side"], round(r["price"], 4)))
                fills.append(f)
                pend.append(f)
            elif t == "mm_markout":
                for f in reversed(pend):
                    if (f["key"] == r["key"] and f["side"] == r["side"] and abs(f["price"] - r["price"]) < 1e-9
                            and abs(f["size"] - r["size"]) < 1e-6 and f"mo{r['h']}" not in f and r["t"] - f["t"] < r["h"] + 3):
                        f[f"mo{r['h']}"] = r["d"]
                        break
            elif t == "settle":
                settles[r["key"]] = r
    sig.sort(key=lambda x: x[0])
    ts = [x[0] for x in sig]

    def sigma_at(t, coin):
        i = bisect.bisect_right(ts, t) - 1
        return sig[i][1].get(coin) if i >= 0 and t - ts[i] < 400 else None

    fvt = {k: ([x[0] for x in sorted(v)], [x[1] for x in sorted(v)]) for k, v in fv.items()}
    rows = []
    for f in fills:
        s = settles.get(f["key"])
        if not s:
            continue
        coin, start = f["key"].split("-")[0], int(f["key"].split("-")[1])
        won = 1.0 if (s["winner"] == "Up") == (f["side"] == "U") else 0.0
        f["start"], f["out"] = start, won - f["price"]
        f["full"] = f["edge"] + f["mo30"] if f.get("edge") is not None and f.get("mo30") is not None else f["out"]
        tt, mid = f["t"] + 30, None
        if tt >= start + 295:
            mid = won
        elif f["key"] in fvt:
            i = bisect.bisect_right(fvt[f["key"]][0], tt) - 1
            if i >= 0 and tt - fvt[f["key"]][0][i] < 20:
                m = fvt[f["key"]][1][i]
                mid = m if f["side"] == "U" else 1 - m
        f["mid"] = None if mid is None else mid - f["price"]
        f["sigma"] = sigma_at(start, coin)
        f["hot"] = None if f["sigma"] is None else f["sigma"] >= CALM
        p, bb, ba = f["q"] if f["q"] else (None, None, None)
        f["gap"] = 100 * (p - (bb + ba) / 2) if p is not None and bb is not None and ba is not None else None
        rows.append(f)
    qwin = {k: sigma_at(int(k.split("-")[1]), k.split("-")[0]) for k in quoted}
    return rows, qwin


def wstat(rows, col):
    xs = [(r, r[col]) for r in rows if r.get(col) is not None]
    sh = sum(r["size"] for r, _ in xs)
    if not sh:
        return None
    m = sum(r["size"] * v for r, v in xs) / sh
    byw = collections.defaultdict(float)
    for r, v in xs:
        byw[r["key"]] += r["size"] * (v - m)
    se = math.sqrt(sum(x * x for x in byw.values())) / sh
    return 100 * m, 100 * se, sh, len(byw)


def wdiff(a, b, col):
    """kept minus removed (c/share) with a window-clustered se (influence-function version)."""
    xa, xb = [r for r in a if r.get(col) is not None], [r for r in b if r.get(col) is not None]
    sa, sb = sum(r["size"] for r in xa), sum(r["size"] for r in xb)
    if not sa or not sb:
        return None
    ma, mb = sum(r["size"] * r[col] for r in xa) / sa, sum(r["size"] * r[col] for r in xb) / sb
    u = collections.defaultdict(float)
    for r in xa:
        u[r["key"]] += r["size"] * (r[col] - ma) / sa
    for r in xb:
        u[r["key"]] -= r["size"] * (r[col] - mb) / sb
    return 100 * (ma - mb), 100 * math.sqrt(sum(x * x for x in u.values()))


def fmt(s):
    return "      -      " if not s else f"{s[0]:6.2f} ({s[1]:4.2f},t{(s[0] / s[1] if s[1] else float('nan')):5.1f})"


def line(label, rows):
    if not rows:
        print(f"  {label:16s} no fills")
        return
    print(f"  {label:16s} win {len({r['key'] for r in rows}):4d} sh {sum(r['size'] for r in rows):6.0f} | full {fmt(wstat(rows, 'full'))} | "
          f"mid {fmt(wstat(rows, 'mid'))} | out {fmt(wstat(rows, 'out'))}")


def halves_ok(rows):
    h = [[r for r in rows if (r["start"] // 300) % 2 == k] for k in (0, 1)]
    s = [wstat(x, "full") for x in h]
    return all(x and x[0] > 0 for x in s)


def decide(unit, rows, nhot, days):
    s = wstat(rows, "full")
    if not s:
        return "no hot fills yet"
    est, se = s[0], s[1]
    t = est / se if se else float("nan")
    o, m = wstat(rows, "out"), wstat(rows, "mid")
    side = bool(o and o[0] > 0 and m and m[0] >= 0 and halves_ok(rows) and t >= 2)
    if nhot < 250 and days >= 10:
        return f"CLOSE: only {nhot} hot windows in {days:.0f} days (the market stayed calm; nothing can be shown)"
    if nhot < 500:
        return f"keep counting: {nhot}/500 hot windows (est {est:+.2f} c, se {se:.2f})"
    if nhot < 1000:
        if est < 0.2:
            return f"KILL: est {est:+.2f} c < +0.2 at {nhot} hot windows"
        if est >= 1.5 and side:
            return f"PASS -> a real-money probe ONLY on the owner's word (5 shares, hot windows only, $25 cap on the marked loss, paired with the honest twin): est {est:+.2f} c, t {t:.1f}"
        return f"extend once to 1000 hot windows: est {est:+.2f} c (se {se:.2f}); pass needs >= +1.5 AND out > 0 AND mid >= 0 AND both halves > 0 AND t >= 2"
    if est < 0.5:
        return f"KILL: est {est:+.2f} c < +0.5 at {nhot} hot windows"
    if est >= 1.2 and side:
        return f"PASS -> a real-money probe ONLY on the owner's word (see above): est {est:+.2f} c, t {t:.1f}"
    return f"CLOSED as not proven at {nhot} hot windows: est {est:+.2f} c (se {se:.2f})"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data", nargs="?", default="data")
    ap.add_argument("--since", default="2026-12-04 22:00")
    ap.add_argument("--units", default="live,v2,v2h,v3h,v7,v7e,v7f")
    a = ap.parse_args()
    since = 0 if a.since == "all" else datetime.datetime.strptime(a.since, "%Y-%m-%d %H:%M").replace(tzinfo=UTC).timestamp()
    now = datetime.datetime.now(UTC).timestamp()
    L = {}
    for u in a.units.split(","):
        rows, qwin = load(a.data, u)
        if rows or qwin:
            L[u] = (rows, qwin)
    print("=== HISTORY (all windows; the gate threshold and every idea of reports/116 were found on it: descriptive only)  [c per share, se clustered by window]")
    for u, (rows, _) in L.items():
        print(f" maker-{u}")
        line("all", rows)
        line(f"hot >={CALM}", [r for r in rows if r["hot"]])
        line(f"calm <{CALM}", [r for r in rows if r["hot"] is False])
    fresh_label = "all history" if not since else f"windows starting after {a.since} UTC"
    print(f"\n=== FRESH SAMPLE: {fresh_label} (the pre-registered test)")
    pooled = []
    for u, (rows, qwin) in L.items():
        fr = [r for r in rows if r["start"] > since]
        qh = [k for k, s in qwin.items() if int(k.split("-")[1]) > since and s is not None and s >= CALM]
        qc = [k for k, s in qwin.items() if int(k.split("-")[1]) > since and s is not None and s < CALM]
        print(f" maker-{u}: quoted windows hot {len(qh)}, calm {len(qc)}")
        line("hot", [r for r in fr if r["hot"]])
        line("calm", [r for r in fr if r["hot"] is False])
        if u in ("v2h", "v7"):
            pooled += fr
            days = (now - since) / 86400 if since else 0
            print(f"   DECISION {u}: {decide(u, [r for r in fr if r['hot']], len(qh), days)}")
        if u == "v2h":
            print(f"   calm falsifier: honest v2h in >= 300 calm windows should read about -2.7 c (range -4.4..-0.8), full-fill; "
                  f"{'now ' + fmt(wstat([r for r in fr if r['hot'] is False], 'full')) + ' in ' + str(len(qc)) + ' calm windows' if len(qc) >= 300 else 'only ' + str(len(qc)) + ' calm windows so far: no test yet'}")
    print("\n=== GATE (secondary hypothesis, ONE threshold fixed before the fresh data: 4 c): kept = fills the gate would still take, windows clustered across units")
    for lab, sample in (("FRESH", [r for r in pooled]), ("HISTORY (in-sample)", [r for u in ("v2h", "v7") if u in L for r in L[u][0] if r["start"] <= since])):
        for gname, keep in (("G1 gap>=4", lambda r: r["gap"] is not None and r["gap"] >= GATE_C), ("G2 |gap|>=4", lambda r: r["gap"] is not None and abs(r["gap"]) >= GATE_C)):
            k = [r for r in sample if keep(r)]
            x = [r for r in sample if r["gap"] is not None and not keep(r)]
            if not k or not x:
                print(f" {lab:20s} {gname:12s} not enough data")
                continue
            print(f" {lab:20s} {gname:12s} kept {100 * sum(r['size'] for r in k) / sum(r['size'] for r in k + x):4.1f} % sh, windows with kept fills {len({r['key'] for r in k})}")
            line("  kept", k)
            line("  removed", x)
            d = {c: wdiff(k, x, c) for c in ("full", "mid", "out")}
            print("      kept - removed: " + " | ".join(f"{c} {v[0]:+6.2f} (t {v[0] / v[1] if v[1] else float('nan'):4.1f})" for c, v in d.items() if v))
            if lab == "FRESH":
                km, dm, ko = wstat(k, "mid"), d["mid"], wstat(k, "out")
                ok = bool(len({r["key"] for r in k}) >= 150 and km and km[0] >= 1.0 and dm and dm[0] >= 2.0 and dm[0] / dm[1] >= 2.5 and ko and ko[0] >= 0)
                print(f"      RULE (>= 150 fresh windows with kept fills; kept mid >= +1.0; kept - removed mid >= +2.0 with t >= 2.5; kept out >= 0): "
                      f"{'MET -> build the gated unit' if ok else 'not met yet / not proven'}")


if __name__ == "__main__":
    main()
