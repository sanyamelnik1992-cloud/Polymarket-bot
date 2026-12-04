"""The early 15m 0.99 zone on the public tape: depth for a bigger stake, the market's own result, our entries among the losing windows.

  python zone15.py SETTLES.csv TAPE_DIR [TAPE_DIR ...]

TAPE_DIR = output of reports/107_tools/fetch_tape.py for 15m windows (windows.json + trades.json, taker rows only).
SETTLES.csv = settles.csv of the server-reports branch (our units' windows: key = asset-start).
Zone = [end - 300, end - 120] (+5 s: the tape's time is the chain time, 2-3 s after the match), asks 0.985-0.99 = the live
early rule (config/lock15_early_live.toml). Public data only; no wallet is read or printed."""
import collections, csv, datetime as dt, json, sys

LO, HI, Z0, Z1 = 0.985, 0.99, 300, 115
UNITS = ("pmbot-lock-15-early-live", "pmbot-lock-15-early")


def load(dirs):
    for d in dirs:
        W = {w["slug"]: w for w in json.load(open(f"{d}/windows.json"))}
        for slug, rows in json.load(open(f"{d}/trades.json")).items():
            w = W.get(slug)
            if w:
                e = w["end"]
                b = [(ts, outc, size, price) for ts, side, outc, size, price, _ in rows
                     if side == "B" and e - Z0 <= ts <= e - Z1 and LO - 1e-9 <= price <= HI + 1e-9]
                yield w, b


def q(xs, f):
    xs = sorted(xs)
    return xs[int(f * (len(xs) - 1))] if xs else 0


def main(settles, dirs):
    ours = collections.defaultdict(dict)          # key -> unit -> shares
    for r in csv.DictReader(open(settles)):
        if r["unit"] in UNITS:
            ours[r["key"]][r["unit"]] = float(r["up"]) + float(r["down"])
    per, money = [], collections.defaultdict(lambda: [0.0, 0.0, 0, 0])   # cost, payoff, windows, lost windows
    lost_rows = []
    for w, b in load(dirs):
        key = f"{w['asset']}-{w['start']}"
        win = [x for x in b if x[1] == w["win"]]
        lost = [x for x in b if x[1] != w["win"]]
        per.append(dict(key=key, asset=w["asset"], n=len(b), win_sh=sum(x[2] for x in win),
                        big=max((x[2] for x in win), default=0.0), ours=ours.get(key, {})))
        if not b:
            continue
        day = dt.datetime.fromtimestamp(w["start"], dt.UTC).strftime("%m-%d")
        for k in (day, w["asset"], "all", "windows our early units entered" if key in ours else "windows they skipped"):
            m = money[k]
            m[0] += sum(x[2] * x[3] for x in b); m[1] += sum(x[2] for x in win); m[2] += 1; m[3] += bool(lost)
        if lost:
            lost_rows.append((key, len(lost), sum(x[2] for x in lost), w["end"] - min(x[0] for x in lost), sorted(ours.get(key, {}))))

    act = [p for p in per if p["n"]]
    print(f"15m windows {len(per)}, with buys at {LO}-{HI} in the zone {len(act)} ({len(act) / max(1, len(per)):.0%})")
    print("\n1. Depth: winner shares bought by takers in the zone per active window (all takers / the biggest single buy)")
    for a in ("btc", "eth", "sol", "xrp"):
        A = [p for p in act if p["asset"] == a]
        if A:
            print(f"   {a}: median {q([p['win_sh'] for p in A], .5):.0f} / {q([p['big'] for p in A], .5):.0f}, p25 {q([p['win_sh'] for p in A], .25):.0f}"
                  f" / {q([p['big'] for p in A], .25):.0f}; single buy >= 30: {sum(p['big'] >= 30 for p in A) / len(A):.0%}, >= 100: {sum(p['big'] >= 100 for p in A) / len(A):.0%}")

    print("\n2. The market's own result: every taker buy at those asks in the zone, by outcome")
    for k, (c, pay, n, nl) in sorted(money.items()):
        print(f"   {k}: windows {n}, with a losing buy {nl}, money {c:,.0f}$ -> {pay - c:+,.0f}$ ({(pay - c) / c * 100:+.2f} %)")

    mine = [p for p in act if p["ours"]]
    print(f"\n3. Windows with a losing buy: {len(lost_rows)} of {len(act)}; our early units entered {sum(1 for r in lost_rows if r[4])} of them"
          f" (they entered {len(mine)} of the {len(act)} active windows)")
    for r in lost_rows:
        print(f"   {r[0]}: losing buys {r[1]} / {r[2]:.0f} sh, the first {r[3]} s before the end; ours: {r[4]}")

    live = [p for p in act if "pmbot-lock-15-early-live" in p["ours"]]
    if live:
        print(f"\n4. Stake -> shares a live entry would get ({len(live)} live entries; depth = max(our fill, the biggest single buy of others))")
        for S in (15, 20, 30, 50, 75, 100):
            f = [min(S, max(min(p["ours"]["pmbot-lock-15-early-live"], S), p["big"])) for p in live]
            by = collections.defaultdict(list)
            for p, x in zip(live, f):
                by[p["asset"]].append(x)
            print(f"   {S:3d}: {sum(f) / len(f):5.1f} a entry; " + ", ".join(f"{a} {sum(v) / len(v):.0f}" for a, v in sorted(by.items())))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
