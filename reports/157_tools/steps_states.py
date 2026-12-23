"""Ступени 15m live: entries per day (all history) and, since SINCE, what every closing minute looked like.
Read-only. Usage: python3 -I st15.py <journal_root> [since_unix]"""
import collections
import datetime as dt
import json
import os
import sys

ROOT = sys.argv[1]
SINCE = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0
GUARDS = {"binance_against", "binance_jump", "shock", "agree", "dist", "spot_side"}
TIERS = [(0.99, 0.98), (0.97, 0.95), (0.95, 0.93), (0.93, 0.91)]


def tier_limit(p):
    best = None
    for pm, am in TIERS:
        if p >= pm - 1e-12 and (best is None or am > best):
            best = am
    return best


def day_of(key):
    s = int(key.split("-")[1])
    return dt.datetime.utcfromtimestamp(s + 900).strftime("%Y-%m-%d")


entries, settles, misses, supp = {}, {}, collections.Counter(), collections.Counter()
W = collections.defaultdict(lambda: {"maxp": 0.0, "whys": collections.Counter(), "asks": [], "dec_whys": collections.Counter(),
                                     "near": None})
for d in sorted(os.listdir(ROOT)):
    f = os.path.join(ROOT, d, "events.jsonl")
    if not os.path.exists(f):
        continue
    with open(f, errors="replace") as fh:
        for line in fh:
            if '"lock_' not in line and '"settle"' not in line and '"order_suppressed"' not in line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            ty, key = r.get("type"), r.get("key")
            if not key or "-" not in key:
                continue
            if ty == "lock_entry":
                entries.setdefault(key, []).append(r)
            elif ty == "settle":
                settles[key] = r
            elif ty == "lock_miss":
                misses[key] += 1
            elif ty == "order_suppressed":
                supp[key] += 1
            elif ty == "lock_state" and r.get("t", 0) >= SINCE:
                w = W[key]
                why = r.get("why")
                w["whys"][why] += 1
                p = r.get("p")
                if isinstance(p, (int, float)):
                    w["maxp"] = max(w["maxp"], p)
                    if p >= 0.95:
                        w["dec_whys"][why] += 1
                        if r.get("ask") is not None:
                            w["asks"].append((r["ask"], tier_limit(p), p))

# 1) entries per UTC day, whole history
per = collections.OrderedDict()
for key in sorted(entries, key=lambda k: int(k.split("-")[1])):
    dd = day_of(key)
    x = per.setdefault(dd, {"n": 0, "lost": 0, "pnl": 0.0, "sh": 0.0})
    x["n"] += 1
    x["sh"] += sum(e.get("shares", 0) for e in entries[key])
    s = settles.get(key)
    if s:
        x["pnl"] += s.get("pnl", 0.0)
        if s.get("pnl", 0.0) < 0:
            x["lost"] += 1
print("== entries per UTC day (window end), all history ==")
wk = collections.OrderedDict()
for dd, x in per.items():
    print(f"{dd} {dt.date.fromisoformat(dd).strftime('%a')} entries {x['n']:2d} lost {x['lost']} shares {x['sh']:6.1f} pnl {x['pnl']:+7.2f}")
    y = dt.date.fromisoformat(dd)
    k = (y - dt.timedelta(days=y.weekday())).isoformat()
    z = wk.setdefault(k, {"n": 0, "days": set(), "pnl": 0.0, "lost": 0})
    z["n"] += x["n"]
    z["days"].add(dd)
    z["pnl"] += x["pnl"]
    z["lost"] += x["lost"]
print("== by week (Mon) ==")
for k, z in wk.items():
    print(f"week {k}: {z['n']} entries on {len(z['days'])} days with entries, lost {z['lost']}, pnl {z['pnl']:+.2f}")

if not SINCE:
    sys.exit()
# 2) closing minutes since SINCE
print(f"== closing minutes since {dt.datetime.utcfromtimestamp(SINCE)} UTC ==")
byday = collections.OrderedDict()
for key in sorted(W, key=lambda k: int(k.split("-")[1])):
    w = W[key]
    dd = day_of(key)
    c = byday.setdefault(dd, collections.Counter())
    c["windows"] += 1
    coin = key.split("-")[0]
    if key in entries:
        c["ENTERED"] += 1
        continue
    if w["maxp"] < 0.95:
        c["not_decided(p<0.95)"] += 1
        continue
    c["decided(p>=0.95)"] += 1
    dw = w["dec_whys"]
    risk = [k for k in dw if k and k.startswith("risk:")]
    if risk:
        c["blocked_by_limit:" + ",".join(sorted(risk))] += 1
        continue
    if misses.get(key) or supp.get(key):
        c["order_missed_or_suppressed"] += 1
        continue
    asks = w["asks"]
    if asks:
        gap = min(a - lim for a, lim, p in asks if lim is not None) if any(lim is not None for _, lim, _ in asks) else None
        mn = min(a for a, _, _ in asks)
        if mn >= 0.99:
            c["seller_only_at>=0.99"] += 1
        elif gap is not None and gap <= 0.02 + 1e-9:
            c["seller_1-2c_above_our_limit"] += 1
        else:
            c["seller_above_limit(other)"] += 1
        continue
    if set(dw) <= GUARDS | {"no_ask", "bn_stale", "cl_stale", "no_binance", "time", None}:
        if dw.get("no_ask") and not (set(dw) & GUARDS):
            c["no_seller_at_all"] += 1
        else:
            c["guard_or_no_seller"] += 1
        continue
    c["other:" + ",".join(sorted(str(k) for k in dw))] += 1
tot = collections.Counter()
for dd, c in byday.items():
    tot.update(c)
    print(dd, dt.date.fromisoformat(dd).strftime('%a'), dict(sorted(c.items(), key=lambda kv: -kv[1])))
print("TOTAL", dict(sorted(tot.items(), key=lambda kv: -kv[1])))
# coin split of decided windows
cc = collections.Counter()
for key, w in W.items():
    if w["maxp"] >= 0.95:
        cc[key.split("-")[0]] += 1
print("decided windows by coin:", dict(cc))
