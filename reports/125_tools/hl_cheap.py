"""Samples where the leader sold at <= 0.99 while |z| >= ZMIN (60-300 s before the end), with the size there."""
import json, math, sys, datetime

path, ZMIN = sys.argv[1], float(sys.argv[5])
SIG = {"BTC": float(sys.argv[2]), "ETH": float(sys.argv[3]), "HYPE": float(sys.argv[4])}
U = {"BTC": "BTC", "ETH": "ETH", "HYPE": "HYPE", "BTC/USD": "BTC", "ETH/USD": "ETH"}
mk, recs = {}, []
for line in open(path):
    d = json.loads(line)
    if "market" in d:
        mk[str(d["market"])] = d
    elif "books" in d:
        recs.append(d)
phi = lambda z: 0.5 * (1 + math.erf(z / 2 ** 0.5))
for d in recs:
    for key, b in d["books"].items():
        oid, side = key.split(".")
        if side != "0" or oid not in mk:
            continue
        m = mk[oid]
        end = datetime.datetime.strptime(m["end"], "%Y%m%d-%H%M").replace(tzinfo=datetime.UTC).timestamp()
        r = end - d["t"]
        if r < 20 or r > 300:
            continue
        u = U[m["und"]]
        s, k, sec = float(d["mid"][u]), float(m["k"]), float(m["sec"])
        lead = 1e4 * math.log(s / k)
        var = r if sec <= 1 else (r - sec + sec / 3 if r >= sec else r ** 3 / (3 * sec * sec))
        z = lead / (SIG[u] * math.sqrt(var))
        if abs(z) < ZMIN:
            continue
        nob = d["books"].get(f"{oid}.1") or [[], []]
        lv = (b[1] if z > 0 else nob[1])  # leader's own asks
        cheap = [(float(p), float(q)) for p, q in lv if float(p) <= 0.99]
        if cheap:
            fair = phi(abs(z))
            print(f"{oid} {m['venue']} {m['und']:7s} end {m['end'][-4:]} r {r:4.0f}s lead {lead:+6.1f}bp |z| {abs(z):.1f} fair {fair:.4f}"
                  f" asks<=0.99: {[(p, int(q)) for p, q in cheap]}")
