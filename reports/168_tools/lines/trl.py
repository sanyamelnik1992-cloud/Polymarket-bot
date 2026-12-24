"""Taker trades (from START + MIN minutes to + 5.5 h) of spread / total markets.  python -I trl.py MK.pkl OUTDIR MINVOL MIN THREADS
chunks of 400 markets -> OUTDIR/<n>.pkl = {market slug: array(t, +1 buy / -1 sell, outcome, size, price, buyer number inside the market)}; restartable"""
import datetime, gzip, io, json, os, pickle, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
import numpy as np
UA = {"User-Agent": "Mozilla/5.0 (compatible; research-script)", "Accept-Encoding": "gzip"}
mk, out, minv, mins, thr = pickle.load(open(sys.argv[1], "rb")), sys.argv[2], float(sys.argv[3]), float(sys.argv[4]), int(sys.argv[5])
os.makedirs(out, exist_ok=True)
ts = lambda s: datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
err = [0]
def get(u):
    for k in range(7):
        try:
            b = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=45).read()
            return json.loads(gzip.GzipFile(fileobj=io.BytesIO(b)).read() if b[:2] == b"\x1f\x8b" else b)
        except Exception:  # noqa: BLE001
            time.sleep(min(20, 1.2 * 2 ** k))
    err[0] += 1
def one(m):
    lo, hi, rows, cur, who = ts(m[1]) + mins * 60, ts(m[1]) + 5.5 * 3600, [], None, {}
    for _ in range(200):
        j = get(f"https://data-api.polymarket.com/v2/trades?condition={m[8]}&limit=500&taker_only=true" + (f"&cursor={urllib.parse.quote(cur)}" if cur else ""))
        if j is None:
            return m[13], None
        d = j.get("data") or []
        for q in d:
            t = int(q["timestamp"])
            if lo <= t <= hi:
                rows.append((t, 1 if q["side"] == "BUY" else -1, int(q["outcome_index"]), float(q["size"]), float(q["price"]), who.setdefault(q["proxy_wallet"], len(who))))
        pg = j.get("pagination") or {}; cur = pg.get("next_cursor")
        if not d or not pg.get("has_more") or not cur or int(d[-1]["timestamp"]) < lo:
            break
    return m[13], np.array(rows, dtype=np.float64).reshape(-1, 6)
t0 = time.time(); todo = [m for m in mk if m[9] >= minv and m[1] and sorted(m[7]) == ["0", "1"]]; todo.sort(key=lambda m: m[1]); C = 400; tot = 0
with ThreadPoolExecutor(thr) as ex:
    for i in range(0, len(todo), C):
        p = os.path.join(out, f"{i//C:04d}.pkl")
        if os.path.exists(p):
            continue
        r = dict(ex.map(one, todo[i:i + C])); tot += sum(len(x) for x in r.values() if x is not None)
        pickle.dump(r, open(p + ".tmp", "wb"), protocol=5); os.replace(p + ".tmp", p)
        print(min(i + C, len(todo)), "of", len(todo), tot, "trades", round(time.time() - t0), "s errors", err[0], flush=True)
print("DONE", len(todo), tot, round(time.time() - t0), "s errors", err[0], flush=True)
