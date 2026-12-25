"""Second innings ball by ball for the matched markets.  python -I pbp.py THREADS   -> pbp/<espn id>.npy  rows: time (s), runs needed, balls left, wickets down, ball limit, target"""
import httpx, json, os, sys, time
from concurrent.futures import ThreadPoolExecutor
import numpy as np
P = json.load(open("dl_pairs.json")); os.makedirs("pbp", exist_ok=True); nt = int(sys.argv[1]); bad = [0]; none = [0]
c = httpx.Client(headers={"User-Agent": "Mozilla/5.0 (compatible; research-script)"}, timeout=60, limits=httpx.Limits(max_connections=nt))
def one(p):
    f = os.path.join("pbp", p["espn"] + ".npy")
    if os.path.exists(f):
        return
    for k in range(6):
        try:
            r = c.get(f"https://site.api.espn.com/apis/site/v2/sports/cricket/{p['lg']}/playbyplay", params=dict(contentorigin="espn", event=p["espn"], page=1, period=2, section="head", limit=500))
            if r.status_code == 200:
                it = (r.json().get("commentary") or {}).get("items") or []
                a = np.array([((x.get("bbbTimestamp") or 0) / 1000, x["innings"].get("remainingRuns") if x["innings"].get("remainingRuns") is not None else -1, x["innings"].get("remainingBalls") if x["innings"].get("remainingBalls") is not None else -1, x["innings"].get("wickets") or 0, x["innings"].get("ballLimit") or 0, x["innings"].get("target") or 0, x.get("sequence") or 0) for x in it if x.get("innings")], dtype=float).reshape(-1, 7)
                none[0] += not len(a); np.save(f, a); return
            if r.status_code in (400, 404):
                np.save(f, np.zeros((0, 7))); none[0] += 1; return
        except Exception:
            pass
        bad[0] += 1; time.sleep(1 + 2 * k)
t0 = time.time()
with ThreadPoolExecutor(nt) as ex:
    for i, _ in enumerate(ex.map(one, sorted(P, key=lambda p: -p["vol"]))):
        if i % 100 == 99: print(i + 1, "of", len(P), "empty", none[0], "refused", bad[0], round(time.time() - t0), "s", flush=True)
print("DONE", len(os.listdir("pbp")), "empty", none[0], "refused", bad[0], round(time.time() - t0), "s", flush=True)
