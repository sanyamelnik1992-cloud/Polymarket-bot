"""Reads the tape the live bot writes on the server (data/watch-ingame/<yyyymmddhh>.csv, pmbot/bot/watch.py `Tape`) for day_ms.py, delay_cost.py and the ms tools of reports/207_tools:
M[id] = [slug, start, type, sport, event], Q[id] = array (exchange ms, bid 0, ask 0), T[id] = list of (exchange ms, outcome, B / S, price, shares, heard ms). id = the condition id; slugs, starts and types come from
the public Gamma API (kept in names.json beside the tape).      TAPE=/path/to/watch-ingame python day_ms.py 12:00 20:00 list"""
import calendar, collections, glob, json, os, time
import httpx, numpy as np
TAPE = os.environ.get("TAPE", "data/watch-ingame")
def names(ids):
    f = os.path.join(TAPE, "names.json"); N = json.load(open(f)) if os.path.exists(f) else {}; todo = [i for i in ids if i not in N]
    with httpx.Client(headers={"User-Agent": "Mozilla/5.0 (compatible; research-script)"}, timeout=30) as c:
        for k in range(0, len(todo), 40):
            for closed in ("false", "true"):
                r = c.get("https://gamma-api.polymarket.com/markets", params=[("condition_ids", i) for i in todo[k:k + 40]] + [("closed", closed), ("limit", 50)])
                for m in r.json() if r.status_code == 200 else []:
                    s = (m.get("gameStartTime") or m.get("startDate") or "1970-01-01 00:00:00")[:19].replace("T", " ")
                    N[m["conditionId"]] = [m["slug"], calendar.timegm(time.strptime(s, "%Y-%m-%d %H:%M:%S")), m.get("sportsMarketType") or "", m["slug"].split("-")[0], ((m.get("events") or [{}])[0]).get("slug", "")]
    if todo: json.dump(N, open(f, "w"))
    return N
def load(since=0, runs=None):
    Q, T, seen = collections.defaultdict(list), collections.defaultdict(list), set()
    for f in sorted(glob.glob(os.path.join(TAPE, "*.csv"))):
        if calendar.timegm(time.strptime(os.path.basename(f)[:10], "%Y%m%d%H")) + 3700 < since: continue
        n = {}
        for l in open(f):
            x = l.rstrip("\n").split(",")
            try:
                if x[0] == "M": n[x[2]] = x[3]; seen.add(x[3])
                elif x[0] == "Q": Q[n[x[3]]].append((int(x[1]) or int(x[2]), float(x[4]), float(x[5])))
                elif x[0] == "T": T[n[x[3]]].append((int(x[1]) or int(x[2]), int(x[4]), x[5][:1], float(x[6]), float(x[7]), int(x[2])))
            except (ValueError, IndexError, KeyError): pass                 # a line cut off at the end of a file that is being written
    N = names(sorted(i for i in seen if i in T)); M = {i: N[i] for i in seen if i in N}
    return M, {k: np.array(sorted(v)) for k, v in Q.items()}, {k: sorted(v) for k, v in T.items()}
