"""Read-only: slow live units vs their paper twins on BTC/ETH/SOL/XRP windows since the live start: entered, refused (why), missed."""
import collections, datetime, glob, json

PAIRS = [("lock-1h-early-live", "lock-1h-early"), ("lock-4h-early-live", "lock-4h-early"), ("lock-1d-early-live", "lock-1d-early"),
         ("lock-15-early-live", "lock-15-early")]
LIVE_COINS = {"btc", "eth", "sol", "xrp"}

def scan(unit, since=0):
    ent, st, why, miss, start = {}, {}, collections.defaultdict(set), set(), None
    for f in sorted(glob.glob(f"data/journal-{unit}/*/events.jsonl")):
        with open(f) as fh:
            for line in fh:
                if not ('"lock_entry"' in line or '"settle"' in line or '"risk:' in line or '"lock_miss"' in line or '"start"' in line):
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                t = e.get("type")
                if t == "start":
                    start = e["t"] if start is None else min(start, e["t"])
                if e.get("t", 0) < since:
                    continue
                if t == "lock_entry":
                    ent.setdefault(e["key"], e)
                elif t == "settle":
                    st[e["key"]] = e
                elif t == "lock_miss":
                    miss.add(e["key"])
                elif t == "lock_state" and str(e.get("why", "")).startswith("risk:"):
                    why[e["why"]].add(e["key"])
    return ent, st, why, miss, start

for live, paper in PAIRS:
    le, ls, lw, lm, lstart = scan(live)
    since = lstart or 0
    pe, ps, pw, pm, _ = scan(paper, since)
    pkeys = {k for k in ps if k.split("-")[0] in LIVE_COINS}
    lkeys = set(ls)
    days = (datetime.datetime.utcnow().timestamp() - since) / 86400
    both = pkeys & lkeys
    only_p = pkeys - lkeys
    reasons = collections.Counter()
    for k in only_p:
        r = [w for w, ks in lw.items() if k in ks]
        reasons[",".join(sorted(r)) if r else ("miss" if k in lm else "none")] += 1
    pnl_only_p = sum(ps[k]["pnl"] / max(1e-9, (ps[k].get("up") or 0) + (ps[k].get("down") or 0)) for k in only_p)
    print(f"== {live} since {datetime.datetime.utcfromtimestamp(since):%m-%d %H:%M} ({days:.1f} d): live windows {len(lkeys)}, paper (4 coins) {len(pkeys)}, both {len(both)}, paper only {len(only_p)} ({100*pnl_only_p/ max(1,len(only_p)):+.2f} c/share avg), live only {len(lkeys - pkeys)}")
    print("   paper-only windows, why live had none:", dict(reasons.most_common()))
    print("   live risk refusals (distinct windows):", {w: len(ks) for w, ks in lw.items()})
