"""Pre-registered verdict of the honest paper makers, VERSION 3 (reports/116 + 117; replaces reports/115_tools/verdict.py and the first 116 version).

    python reports/116_tools/verdict.py [data_dir] [--since "2026-12-04 22:00" | all] [--units v2h,v7,v8,...] [--decide v2h,v7]

Reads <data_dir>/journal-maker-<unit>/*/events.jsonl (or <data_dir>/j/maker-<unit>/...). Per unit, for all / hot / calm windows (regime = trailing Binance sigma at the window
START, hot >= 1.3 bp per sqrt(s)), in c per share with window-clustered se: full = fair-marked value (edge + mo30, else outcome), mid = market-marked (book mid of the bought token 30 s
after the fill, the payoff if the window ends sooner, minus the price), out = settle payoff - price. Then the decision on v2h / v7 (looks fixed at 500 / 1000 quoted hot windows), the
GATE sub-analysis on ungated units, and the V8-vs-V7 paired test (section "V8 vs V7"). Rules: reports/116 section 5 and reports/117 section 4.
The Skeptic's round-2 corrections (all included), tested in debate/skeptic/round2/*.log:
 1. LOOK DISCIPLINE: the decision is computed ONLY on the first 500 (look 1) / first 1000 (look 2) QUOTED HOT WINDOWS after --since, never on whatever has accumulated; a KILL/PASS at look 1 is final.
    (the original used all fresh fills at every run; simulation shows the inflation is small (false PASS 3.0 % vs 2.8 % at true 0) but the sample was undefined.)
 2. days = data time (last event - since), not the wall clock; a missing cap: 250 <= N < 500 at >= 14 days -> look 1 is applied to what exists, flagged UNDERPOWERED.
 3. sigma 0.0 / missing = unknown regime (warm-up), not "calm" (small: 2 live windows, 1 v2 window).
 4. QUOTE JOIN is STRICT: the quote resting at the MATCH time (fill time - lag_ms), not the last same-price quote written before the fill was logged (3.5 % of v2h fills used a later quote).  Gate unchanged to within 0.5 c.
 5. Books with bb > ba or spread >= 10 c are dropped from the GATE sample (kept sets had 1.5-3x more of them; live G1 kept set: 45 % bad books).
 6. GATE RULE: the post-fill DRIFT = mid(t+30 s) - mid(at the match) replaces the mid-markout (mid(t+30) - price): the mid-markout contains the wedge mid(match) - price, which is mechanical for G2
    (gap <= -4: the bid sits fair - depth, far under the mid) and by itself gave kept-minus-removed +4.3 c (t 2.1) in LIVE with a drift of +1.4 (t 0.7).  G1 (gap >= +4, price anchored on the mid) is the rule;
    G2 is printed for reference.  Rule: >= 150 windows with kept fills, HOT windows only, kept-minus-removed drift >= +2.0 (t >= 2.5), kept-minus-removed outcome >= 0, kept outcome >= 0.
 7. PASS needs the market mark mid >= +0.5 (was >= 0): the model mark `full` exceeds the market mark by +2.2 c (t 4.4) for v7, +0.9 (t 2.0) pooled v2h+v7.  The unit table prints full-mid.
"""
import argparse, bisect, collections, datetime, glob, json, math
CALM = 1.3
GATE_C = 4.0
UTC = datetime.timezone.utc
LOOKS = (500, 1000)
FEEDPULLS = {}                  # unit -> times of the v8 feed-guard pulls (mm_feed records)

def paths(data, name):
    for pat in (f"{data}/journal-maker-{name}/*/events.jsonl", f"{data}/j/maker-{name}/*/events.jsonl"):
        fs = sorted(glob.glob(pat))
        if fs:
            return fs
    return []

def load(data, name):
    fills, settles, sig, fv, qhist, quoted, last_t = [], {}, [], collections.defaultdict(list), collections.defaultdict(list), set(), 0.0
    for fn in paths(data, name):
        pend = []
        for line in open(fn):
            if not any(s in line for s in ('"mm_fill"', '"mm_markout"', '"settle"', '"type":"status"', '"type":"fv"', '"mm_quote"', '"mm_feed"')):
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            t = r.get("type"); last_t = max(last_t, r.get("t") or 0)
            if t == "mm_quote":
                quoted.add(r["key"]); qhist[(r["key"], r["side"], round(r["price"], 4))].append((r["t"], r.get("p"), r.get("bb"), r.get("ba")))
            elif t == "status":
                s = r.get("sigma_bp")
                if isinstance(s, dict):
                    sig.append((r["t"], s))
            elif t == "fv":
                fv[r["key"]].append((r["t"], r["mid"]))
            elif t == "mm_feed":
                FEEDPULLS.setdefault(name, []).append(r["t"])
            elif t == "mm_fill":
                f = dict(key=r["key"], side=r["side"], price=r["price"], size=r["size"], edge=r.get("edge"), t=r["t"], bn2=r.get("bn2"), lag=(r.get("lag_ms") or 0) / 1000.0, fa=r.get("feed_age_ms"), el=r.get("exch_ts_lag_ms"))
                fills.append(f); pend.append(f)
            elif t == "mm_markout":
                for f in reversed(pend):
                    if (f["key"] == r["key"] and f["side"] == r["side"] and abs(f["price"] - r["price"]) < 1e-9
                            and abs(f["size"] - r["size"]) < 1e-6 and f"mo{r['h']}" not in f and r["t"] - f["t"] < r["h"] + 3):
                        f[f"mo{r['h']}"] = r["d"]
                        break
            elif t == "settle":
                settles[r["key"]] = r
    sig.sort(key=lambda x: x[0]); ts = [x[0] for x in sig]
    def sigma_at(t, coin):
        i = bisect.bisect_right(ts, t) - 1
        if i < 0 or t - ts[i] >= 400:
            return None
        v = sig[i][1].get(coin)
        return v if v else None                      # 0.0 = warm-up / no estimate: unknown regime, NOT calm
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
        def fvmid(tt):
            if f["key"] in fvt:
                i = bisect.bisect_right(fvt[f["key"]][0], tt) - 1
                if i >= 0 and tt - fvt[f["key"]][0][i] < 20:
                    m = fvt[f["key"]][1][i]
                    return m if f["side"] == "U" else 1 - m
            return None
        tm = f["t"] - f["lag"]
        m0 = fvmid(tm)
        tt = f["t"] + 30
        mid = won if tt >= start + 295 else fvmid(tt)
        f["mid"] = None if mid is None else mid - f["price"]
        f["drift"] = None if (mid is None or m0 is None) else mid - m0
        f["sigma"] = sigma_at(start, coin)
        f["hot"] = None if f["sigma"] is None else f["sigma"] >= CALM
        qq = [q for q in qhist.get((f["key"], f["side"], round(f["price"], 4)), []) if q[0] <= tm]     # STRICT: the quote resting at the match
        p, bb, ba = (qq[-1][1:] if qq else (None, None, None))
        f["gap"] = 100 * (p - (bb + ba) / 2) if None not in (p, bb, ba) else None
        f["bad"] = None if None in (bb, ba) else (bb > ba or ba - bb >= 0.10)
        rows.append(f)
    qwin = {k: sigma_at(int(k.split("-")[1]), k.split("-")[0]) for k in quoted}
    return rows, qwin, last_t

def wstat(rows, col):
    xs = [(r, r[col]) for r in rows if r.get(col) is not None]
    sh = sum(r["size"] for r, _ in xs)
    if not sh:
        return None
    m = sum(r["size"] * v for r, v in xs) / sh
    byw = collections.defaultdict(float)
    for r, v in xs:
        byw[r["key"]] += r["size"] * (v - m)
    return 100 * m, 100 * math.sqrt(sum(x * x for x in byw.values())) / sh, sh, len(byw)

def wdiff(a, b, col):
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
        print(f"  {label:16s} no fills"); return
    d = [r for r in rows if r.get("mid") is not None]
    gm = wdiff(d, [], "mid") if False else None
    fm = wstat([dict(r, fm=r["full"] - r["mid"]) for r in d], "fm")
    print(f"  {label:16s} win {len({r['key'] for r in rows}):4d} sh {sum(r['size'] for r in rows):6.0f} | full {fmt(wstat(rows, 'full'))} | mid {fmt(wstat(rows, 'mid'))} | "
          f"out {fmt(wstat(rows, 'out'))} | full-mid {fmt(fm)}")

def halves_ok(rows):
    s = [wstat([r for r in rows if (r["start"] // 300) % 2 == k], "full") for k in (0, 1)]
    return all(x and x[0] > 0 for x in s)

def decide(unit, fresh_hot, qh_starts, days):
    """qh_starts = sorted start times of the quoted hot windows after --since.  Looks are fixed at N = 500 / 1000 hot windows; later data never change a look."""
    n = len(qh_starts)
    def evalat(N, look):
        cut = qh_starts[N - 1] if N <= n else float("inf")
        rows = [r for r in fresh_hot if r["start"] <= cut]
        s = wstat(rows, "full")
        if not s:
            return "no hot fills yet", None
        est, se = s[0], s[1]; t = est / se if se else float("nan")
        o, m = wstat(rows, "out"), wstat(rows, "mid")
        side = bool(o and o[0] > 0 and m and m[0] >= 0.5 and halves_ok(rows) and t >= 2)
        lo, hi = (0.2, 1.5) if look == 1 else (0.5, 1.2)
        tag = f"est {est:+.2f} c (se {se:.2f}, t {t:.1f}), mid {m[0] if m else float('nan'):+.2f}, out {o[0] if o else float('nan'):+.2f}, N={N}"
        if est < lo:
            return f"KILL at look {look}: {tag} < +{lo}", "KILL"
        if est >= hi and side:
            return f"PASS at look {look} -> a real-money probe ONLY on the owner's word (5 sh, hot windows only, $25 cap on the marked loss, paired with the honest twin): {tag}", "PASS"
        if look == 2:
            return f"CLOSED as not proven at look 2: {tag}", "CLOSED"
        return f"look 1 inconclusive ({tag}); extend to 1000 hot windows; pass needs >= +1.5 AND out > 0 AND mid >= +0.5 AND both halves > 0 AND t >= 2", None
    if n < LOOKS[0]:
        if n < 250 and days >= 10:
            return f"CLOSE: only {n} hot windows in {days:.0f} days"
        if days >= 14 and n >= 250:
            msg, res = evalat(n, 1); return f"UNDERPOWERED look 1 at {n} windows after {days:.0f} days: {msg}"
        return f"keep counting: {n}/500 hot windows"
    msg, res = evalat(LOOKS[0], 1)
    if res or n < LOOKS[1]:
        return msg + ("" if res else f" [{n}/1000 hot windows so far]")
    return evalat(LOOKS[1], 2)[0]

def v8_section(L, since):
    """V8 vs V7 (reports/117 section 4): paired by window, HOT windows quoted by v7 after v8 started, mid-marked dollars per window; looks fixed at the first 300 / 850 windows."""
    print("\n=== V8 vs V7 (reports/117 section 4): paired by window, hot windows quoted by v7 after v8 started; market-marked $ per window")
    if "v8" not in L or "v7" not in L or not L["v8"][1]:
        print("  v8 has not run yet"); return
    rows8, q8, last8 = L["v8"]; rows7, q7, _ = L["v7"]
    t0 = max(since, min(int(k.split("-")[1]) for k in q8) - 1)
    W = sorted(int(k.split("-")[1]) for k, s in q7.items() if int(k.split("-")[1]) > t0 and s is not None and s >= CALM)
    def stats(Wsub):
        ws = set(Wsub); n = len(Wsub)
        def pw(rows):
            d = collections.defaultdict(float)
            for r in rows:
                if r["start"] in ws:
                    d[r["start"]] += r["size"] * (r["mid"] if r.get("mid") is not None else r["out"])
            return d
        a, b = pw(rows8), pw(rows7)
        diffs = [(w, a.get(w, 0.0) - b.get(w, 0.0)) for w in Wsub]
        mean = sum(d for _, d in diffs) / n
        se = math.sqrt(sum((d - mean) ** 2 for _, d in diffs) / (n - 1) / n) if n > 1 else float("nan")
        hv = []
        for k in (0, 1):
            x = [d for w, d in diffs if (w // 300) % 2 == k]
            hv.append(sum(x) / len(x) if x else float("nan"))
        f8 = [r for r in rows8 if r["start"] in ws]; f7 = [r for r in rows7 if r["start"] in ws]
        return dict(n=n, mean=mean, se=se, t=mean / se if se else float("nan"), halves=hv, m8=wstat(f8, "mid"), o8=wstat(f8, "out"), m7=wstat(f7, "mid"), o7=wstat(f7, "out"),
                    out_pw=sum(r["size"] * r["out"] for r in f8) / n)
    def show(s, tag):
        print(f"  {tag}: N={s['n']} hot windows: v8 - v7 market-marked ${s['mean']:+.3f} per window (se {s['se']:.3f}, t {s['t']:.1f}); alternating halves {s['halves'][0]:+.3f} / {s['halves'][1]:+.3f}")
        print(f"     v8 fills: mid {fmt(s['m8'])} | out {fmt(s['o8'])} c/sh | outcome ${s['out_pw']:+.3f} per window;   v7 same windows: mid {fmt(s['m7'])} | out {fmt(s['o7'])}")
    def passed(s):
        return bool(s["mean"] >= 0.15 and s["t"] >= 2.5 and all(h > 0 for h in s["halves"]) and s["m8"] and s["m8"][0] >= 2.0)
    n = len(W)
    if n < 20:
        print(f"  {n} hot windows so far: nothing to show"); return
    show(stats(W), "so far")
    ex = [r for r in rows8 if r["start"] > t0]
    if ex:
        have = sum(1 for r in ex if r.get("el") is not None)
        fas = sorted(r["fa"] for r in ex if r.get("fa") is not None)
        hours = max((last8 - t0) / 3600.0, 1e-9)
        pulls = len([x for x in FEEDPULLS.get("v8", []) if x > t0])
        print(f"  feed guard: exch_ts_lag_ms logged on {100 * have / len(ex):.0f} % of fills (must be > 0 in the first hour), median feed_age_ms {fas[len(fas) // 2] if fas else float('nan'):.0f}, "
              f"guard pulls {pulls} = {pulls / hours:.1f} per hour (bad-price share needs ticks: debate/execution/lib.py)")
    if n < 300:
        print(f"  DECISION v8: keep counting: {n}/300 hot windows"); return
    s1 = stats(W[:300])
    if s1["mean"] < 0.05 or (s1["m8"] and s1["m8"][0] < 1.0):
        show(s1, "look 1 (first 300)"); print("  DECISION v8: KILL at look 1 (v8 - v7 < +$0.05 per window, or v8 market-marked < +1.0 c/sh)"); return
    if n < 850:
        show(s1, "look 1 (first 300)")
        print("  DECISION v8: " + ("look 1 PASSED; count on to 850 for the outcome check" if passed(s1) else "look 1 inconclusive; count on to 850"))
        return
    s2 = stats(W[:850]); show(s2, "look 2 (first 850)")
    print("  DECISION v8: " + ("PASS -> a 5-share real-money probe may be DISCUSSED, only on the owner's word (hot windows only, $25 cap on the marked loss, paired with the honest twin)"
                                if passed(s2) and s2["out_pw"] > 0 else "CLOSED as not proven at look 2"))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data", nargs="?", default="data"); ap.add_argument("--since", default="2026-12-04 22:00")
    ap.add_argument("--units", default="live,v2,v2h,v3h,v7,v7e,v7f,v8"); ap.add_argument("--decide", default="v2h,v7")
    a = ap.parse_args()
    since = 0 if a.since == "all" else datetime.datetime.strptime(a.since, "%Y-%m-%d %H:%M").replace(tzinfo=UTC).timestamp()
    L = {}
    for u in a.units.split(","):
        rows, qwin, last_t = load(a.data, u)
        if rows or qwin:
            L[u] = (rows, qwin, last_t)
    print("=== HISTORY (descriptive only: the gate and every idea of reports/116 were found on it)  [c per share, window-clustered se]")
    for u, (rows, _, _) in L.items():
        print(f" maker-{u}"); line("all", rows); line(f"hot >={CALM}", [r for r in rows if r["hot"]]); line(f"calm <{CALM}", [r for r in rows if r["hot"] is False])
    print(f"\n=== FRESH SAMPLE: {'all history (IN-SAMPLE)' if not since else 'windows starting after ' + a.since + ' UTC'}")
    pooled = []
    for u, (rows, qwin, last_t) in L.items():
        fr = [r for r in rows if r["start"] > since]
        qh = sorted(int(k.split("-")[1]) for k, s in qwin.items() if int(k.split("-")[1]) > since and s is not None and s >= CALM)
        qc = [k for k, s in qwin.items() if int(k.split("-")[1]) > since and s is not None and s < CALM]
        print(f" maker-{u}: quoted windows hot {len(qh)}, calm {len(qc)}")
        line("hot", [r for r in fr if r["hot"]]); line("calm", [r for r in fr if r["hot"] is False])
        if u in a.decide.split(","):
            days = (last_t - (since or min([int(k.split("-")[1]) for k in qwin] or [last_t]))) / 86400
            print(f"   DECISION {u}: {decide(u, [r for r in fr if r['hot']], qh, days)}")
            pooled += [r for r in fr if r["hot"]]
        if u == "v2h":
            print(f"   calm falsifier: honest v2h in >= 300 calm windows should read about -2.7 c (range -4.4..-0.8), full-fill; "
                  f"{'now ' + fmt(wstat([r for r in fr if r['hot'] is False], 'full')) + ' in ' + str(len(qc)) + ' calm windows' if len(qc) >= 300 else 'only ' + str(len(qc)) + ' calm windows so far: no test yet'}")
    print("\n=== GATE (secondary hypothesis, ONE threshold 4 c, HOT windows, clean books, strict join; units must quote UNGATED so that the removed group exists)")
    clean = [r for r in pooled if r["gap"] is not None and r["bad"] is False]
    for gname, keep in (("G1 gap>=4 (RULE)", lambda r: r["gap"] >= GATE_C), ("G2 |gap|>=4 (reference)", lambda r: abs(r["gap"]) >= GATE_C)):
        k = [r for r in clean if keep(r)]; x = [r for r in clean if not keep(r)]
        if not k or not x:
            print(f" {gname:24s} not enough data"); continue
        print(f" {gname:24s} kept {100 * sum(r['size'] for r in k) / sum(r['size'] for r in clean):4.1f} % sh, windows with kept fills {len({r['key'] for r in k})}")
        line("  kept", k); line("  removed", x)
        d = {c: wdiff(k, x, c) for c in ("drift", "mid", "out", "full")}
        print("      kept - removed: " + " | ".join(f"{c} {v[0]:+6.2f} (t {v[0] / v[1] if v[1] else float('nan'):4.1f})" for c, v in d.items() if v))
        if gname.startswith("G1"):
            ko = wstat(k, "out"); dd = d["drift"]; do = d["out"]
            ok = bool(len({r["key"] for r in k}) >= 150 and dd and dd[0] >= 2.0 and dd[0] / dd[1] >= 2.5 and do and do[0] >= 0 and ko and ko[0] >= 0)
            print("      RULE (>= 150 windows with kept fills; kept-minus-removed DRIFT >= +2.0 with t >= 2.5; kept-minus-removed out >= 0; kept out >= 0): "
                  + ("MET -> build the gated unit" if ok else "not met yet / not proven"))
    v8_section(L, since)


if __name__ == "__main__":
    main()
