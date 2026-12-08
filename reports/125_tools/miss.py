import json, csv, collections, statistics as S
ev = json.load(open("misses.json"))
win = {}
for r in ev:
    if r["type"] == "settle":
        win[r["key"]] = r["winner"][0]
for r in csv.DictReader(open("settles.csv")):
    win.setdefault(r["key"], r["winner"][0])
fee = lambda p: 0.05 * p * (1 - p)
for unit in ("journal-lock-15-live", "journal-lock-15-early-live"):
    E = [r for r in ev if r["unit"] == unit]
    byk = collections.defaultdict(list)
    for r in E:
        byk[r["key"]].append(r)
    filled_w, missed_w, both_w = [], [], []
    for k, rs in byk.items():
        ent = [r for r in rs if r["type"] == "lock_entry"]
        mis = [r for r in rs if r["type"] == "lock_miss"]
        if mis and not ent:
            missed_w.append((k, mis))
        elif mis and ent:
            both_w.append((k, mis, ent))
        elif ent:
            filled_w.append((k, ent))
    print(f"\n===== {unit}: windows filled-first-try {len(filled_w)}, miss-then-fill {len(both_w)}, missed (never filled) {len(missed_w)}")
    # counterfactual on never-filled windows
    rows = []
    for k, mis in missed_w:
        m = mis[0]
        w = win.get(k)
        rows.append((k, m["side"], m["ask"], m.get("ask_sz"), m["limit"], m["ms"], m["rel"], w, len(mis)))
    known = [r for r in rows if r[7]]
    lost = [r for r in known if r[7] != r[1]]
    pnl = [((1 - r[2]) if r[7] == r[1] else -r[2]) - fee(r[2]) for r in known]
    print(f"missed windows with known winner {len(known)} of {len(rows)}; would have lost {len(lost)}; c/share at the seen ask {100*S.mean(pnl) if pnl else 0:+.2f}")
    for r in lost:
        print("   would-lose:", r)
    # filled windows: result per share
    fp = []
    for k, ent in filled_w + [(b[0], b[2]) for b in both_w]:
        e = ent[0]; w = win.get(k)
        if w:
            fp.append(((1 - e["price"]) if w == e["side"] else -e["price"]) - fee(e["price"]))
    print(f"filled windows known {len(fp)}: c/share {100*S.mean(fp):+.2f}, lost {sum(1 for x in fp if x < 0)}")
    lat_m = [m["ms"] for _, mis in missed_w for m in mis]
    lat_f = [e["ms"] for _, ent in filled_w for e in ent]
    print(f"latency ms median: misses {S.median(lat_m):.0f}, fills {S.median(lat_f):.0f}; p90 misses {sorted(lat_m)[int(.9*len(lat_m))]:.0f}, fills {sorted(lat_f)[int(.9*len(lat_f))]:.0f}")
    # miss by ask size and price
    sz = [m.get("ask_sz") or 0 for _, mis in missed_w for m in mis]
    print(f"ask size seen at miss: median {S.median(sz):.0f}; by asset:", collections.Counter(k.split('-')[0] for k, _ in missed_w))
    print("asks at miss:", collections.Counter(round(m['ask'], 3) for _, mis in missed_w for m in mis).most_common(8))
    if unit.endswith("15-live"):
        print("tier p at miss:", [round(m['p'], 3) for _, mis in missed_w for m in mis][:40])
