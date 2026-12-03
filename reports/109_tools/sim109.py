"""Report 109 numbers: the bot's rule (last 2 h, z >= 3, ask 0.95-0.99 incl. 0.99, up to 5 entries 60 s apart) by coin / day / hour."""
import json, collections
rows = json.load(open("rows.json"))
rows.sort(key=lambda r: r["t"])
DATES = sorted({r["day"].split("-on-")[1] for r in rows})


def fee(p):
    return 0.01 * p * (1 - p)


def sim(H=7200, Z=3, lo=0.95, hi=0.9905, N=100, k=5, gap=60, H0=0):
    used = collections.defaultdict(list)
    ent = []
    for r in rows:
        if r["tau"] > H or r["tau"] <= H0 or r["z"] < Z or not (lo <= r["p"] < hi):
            continue
        key = (r["day"], r["K"])
        u = used[key]
        if len(u) >= k or (u and r["t"] - u[-1] < gap):
            continue
        u.append(r["t"])
        ent.append((r, min(N, r["sz"])))
    return ent


def show(ent, title):
    n = len(ent); lost = sum(1 for r, q in ent if not r["won"]); sh = sum(q for r, q in ent)
    pnl = sum(q * ((1.0 if r["won"] else 0.0) - r["p"] - fee(r["p"])) for r, q in ent)
    sd = len({(r["day"], r["K"]) for r, q in ent})
    print(f"{title:42s} entries {n:4d} strike-days {sd:3d} lost {lost} shares {sh:7.0f} ({sh/max(n,1):5.1f}/entry) "
          f"c/share {100*pnl/max(sh,1):+5.2f} $ {pnl:+8.2f} $/day {pnl/len(DATES):+5.2f}")
    return pnl


print(len(DATES), "dates", DATES[0], DATES[-1])
e = sim(); show(e, "rule (2 h, z>=3, .95-.99 incl, 5 x 60 s)")
show(sim(k=1), "rule, one entry per strike-day")
show(sim(hi=0.9895), "rule, asks .95-.989")
for c in ("bitcoin", "ethereum"):
    show([x for x in e if x[0]["coin"] == c], "  " + c)
for lo_, hi_ in ((0.95, 0.97), (0.97, 0.98), (0.98, 0.9905)):
    show([x for x in e if lo_ <= x[0]["p"] < hi_], f"  ask {lo_:.2f}-{min(hi_,0.99):.2f}")
for a, b in ((0, 900), (900, 1800), (1800, 3600), (3600, 7200)):
    show([x for x in e if a < x[0]["tau"] <= b], f"  {a//60}-{b//60} min before the end")
print("\nhours 2-3 before the end with the same rule (why the zone starts at 2 h):")
show(sim(H=10800, H0=7200), "2-3 h before the end")
show(sim(H=21600, H0=10800), "3-6 h before the end")
print("\nby date (rule):")
byd = collections.defaultdict(lambda: [0, 0.0, 0])
for r, q in e:
    d = r["day"].split("-on-")[1]
    byd[d][0] += 1; byd[d][1] += q * ((1.0 if r["won"] else 0.0) - r["p"] - fee(r["p"])); byd[d][2] += (not r["won"])
for d in DATES:
    n, p, l = byd.get(d, [0, 0.0, 0])
    print(f"  {d:22s} {n:3d} {p:+7.2f} lost {l}")
print("days with entries:", sum(1 for d in DATES if byd.get(d)), "of", len(DATES))
lost_any = [r for r in rows if r["tau"] <= 7200 and r["z"] >= 3 and 0.95 <= r["p"] < 0.9905 and not r["won"]]
print("ALL public buys in the zone that lost:", len(lost_any), "shares", round(sum(r['sz'] for r in lost_any)))
allz = [r for r in rows if r["tau"] <= 7200 and r["z"] >= 3 and 0.95 <= r["p"] < 0.9905]
print("ALL public buys in the zone:", len(allz), "shares", round(sum(r['sz'] for r in allz)), "strike-days", len({(r['day'], r['K']) for r in allz}))
# z distribution of the entries and the smallest lead
zs = sorted(r["z"] for r, q in e)
print("z of entries: min %.2f median %.2f" % (zs[0], zs[len(zs)//2]), " lead bp min %.0f" % min(r["lead_bp"] for r, q in e))
