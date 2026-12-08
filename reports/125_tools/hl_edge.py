"""Leader price vs random-walk fair value for every sampled HL outcome, 30-300 s before the end."""
import json, math, sys, datetime, collections

path = sys.argv[1]
SIG = {"BTC": float(sys.argv[2]), "ETH": float(sys.argv[3]), "HYPE": float(sys.argv[4])}
mk, recs = {}, []
for line in open(path):
    d = json.loads(line)
    if "market" in d:
        mk[str(d["market"])] = d
    elif "books" in d:
        recs.append(d)
phi = lambda z: 0.5 * (1 + math.erf(z / 2 ** 0.5))
U = {"BTC": "BTC", "ETH": "ETH", "HYPE": "HYPE", "BTC/USD": "BTC", "ETH/USD": "ETH"}
out = collections.defaultdict(list)
for d in recs:
    for key, b in d["books"].items():
        oid, side = key.split(".")
        if side != "0" or oid not in mk:
            continue
        m = mk[oid]
        end = datetime.datetime.strptime(m["end"], "%Y%m%d-%H%M").replace(tzinfo=datetime.UTC).timestamp()
        r = end - d["t"]
        if r < 30 or r > 300:
            continue
        u = U[m["und"]]
        s, k, sec = float(d["mid"][u]), float(m["k"]), float(m["sec"])
        lead = 1e4 * math.log(s / k)
        var = r if sec <= 1 else (r - sec + sec / 3 if r >= sec else r ** 3 / (3 * sec * sec))
        z = lead / (SIG[u] * math.sqrt(var))
        p_yes = phi(z)
        bids, asks = b
        nob = d["books"].get(f"{oid}.1") or [[], []]
        if z >= 0:   # leader = Yes: buy Yes at its ask or at 1 - No bid
            cands = [float(asks[0][0])] if asks else []
            cands += [1 - float(nob[0][0][0])] if nob[0] else []
            fair = p_yes
        else:        # leader = No
            cands = [float(nob[1][0][0])] if nob[1] else []
            cands += [1 - float(bids[0][0])] if bids else []
            fair = 1 - p_yes
        if not cands:
            continue
        ask = min(cands)
        out[oid].append((r, lead, abs(z), fair, ask))
tot = collections.Counter()
for oid, rows in sorted(out.items(), key=lambda kv: (mk[kv[0]]["end"], kv[0])):
    m = mk[oid]
    rows.sort(reverse=True)
    cheap = [x for x in rows if x[4] < x[3]]
    print(f"{oid} {m['venue']:3s} {m['und']:7s} sec={m['sec']:>3s} end {m['end'][-4:]}: {len(rows)} samples; leader ask below fair in {len(cheap)};"
          f" mean (fair - ask) {sum(x[3] - x[4] for x in rows) / len(rows) * 100:+.1f} c")
    for r, lead, z, fair, ask in rows[:: max(1, len(rows) // 8)]:
        print(f"     r {r:4.0f}s lead {lead:+6.1f}bp |z| {z:4.1f} fair {fair:.3f} ask {ask:.4f} -> {100 * (fair - ask):+5.1f} c")
    for x in rows:
        tot["n"] += 1
        tot["cheap"] += x[4] < x[3]
        if x[2] >= 3:
            tot["z3"] += 1
            tot["z3cheap"] += x[4] < x[3] - 0.005
print(dict(tot))
