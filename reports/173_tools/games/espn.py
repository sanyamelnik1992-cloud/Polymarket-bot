"""ESPN public data: games of a league with, per play, the wall clock, ESPN's own win probability, the score, period and clock.  python -I espn.py LEAGUEPATH GROUPS FROM TO OUT.pkl THREADS"""
import datetime as dt, gzip, io, json, pickle, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
import numpy as np
lg, groups, frm, to, out, thr = sys.argv[1:7]
UA = {"User-Agent": "Mozilla/5.0 (compatible; research-script)", "Accept-Encoding": "gzip"}
B = "https://site.api.espn.com/apis/site/v2/sports/" + lg
nerr = [0]


def get(u):
    for k in range(4):
        try:
            b = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40).read()
            return json.loads(gzip.GzipFile(fileobj=io.BytesIO(b)).read() if b[:2] == b"\x1f\x8b" else b)
        except Exception:  # noqa: BLE001
            nerr[0] += 1; time.sleep(1.0 * 2 ** k)
    return {}


def day(d):
    r = []
    for g in groups.split(","):
        for e in get(f"{B}/scoreboard?dates={d}&limit=400" + (f"&groups={g}" if g != "0" else "")).get("events") or []:
            c = e["competitions"][0]; T = {t["homeAway"]: t for t in c["competitors"]}
            if e.get("status", {}).get("type", {}).get("completed") and "home" in T and "away" in T:
                r.append(dict(id=e["id"], start=e["date"], neutral=c.get("neutralSite"), hs=float(T["home"].get("score") or 0), as_=float(T["away"].get("score") or 0),
                              **{k + n: T[s]["team"].get(f) for s, k in (("home", "h"), ("away", "a")) for n, f in (("loc", "location"), ("nick", "name"), ("abb", "abbreviation"), ("short", "shortDisplayName"), ("disp", "displayName"))}))
    return r


def secs(p, clock):
    m = (clock or "0:00").split(":")
    try:
        return float(m[-1]) + (60 * float(m[-2]) if len(m) > 1 else 0)
    except ValueError:
        return 0.0


def game(e):
    x = get(f"{B}/summary?event={e['id']}")
    pl = x.get("plays") or [p for d in ((x.get("drives") or {}).get("previous") or []) for p in d.get("plays", [])]
    wp = {w["playId"]: w["homeWinPercentage"] for w in x.get("winprobability") or []}
    rows = []
    for p in pl:
        t = p.get("wallclock")
        if not t:
            continue
        try:
            u = dt.datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp()
        except ValueError:
            continue
        rows.append((u, wp.get(p["id"], np.nan), p.get("homeScore") or 0, p.get("awayScore") or 0, (p.get("period") or {}).get("number") or 0, secs(p, (p.get("clock") or {}).get("displayValue"))))
    e["plays"] = np.array(rows, dtype=np.float64).reshape(-1, 6)
    s = [q.get("spread") for q in x.get("pickcenter") or [] if q.get("spread") is not None]
    e["spread"] = s[0] if s else None
    return e


t0 = time.time()
a, b = dt.date.fromisoformat(frm), dt.date.fromisoformat(to)
D = [(a + dt.timedelta(days=i)).strftime("%Y%m%d") for i in range((b - a).days + 1)]
with ThreadPoolExecutor(int(thr)) as ex:
    G = {e["id"]: e for r in ex.map(day, D) for e in r}
    print("games", len(G), round(time.time() - t0), "s", flush=True)
    done = 0; L = []
    for e in ex.map(game, G.values()):
        L.append(e); done += 1
        if done % 200 == 0:
            print(done, round(time.time() - t0), "s errors", nerr[0], flush=True)
pickle.dump(L, open(out, "wb"))
n = [len(e["plays"]) for e in L]; k = [np.isfinite(e["plays"][:, 1]).mean() if len(e["plays"]) else 0 for e in L]
print("DONE", len(L), "with plays", sum(1 for x in n if x > 50), "with win probability", sum(1 for x in k if x > .5), round(time.time() - t0), "s errors", nerr[0])
