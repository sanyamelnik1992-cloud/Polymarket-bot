"""Live lead of OpenDota (net worth) against the gold lead of the finished record, minute by minute."""
import json, collections, sys, time, httpx, numpy as np, os
D = "/tmp/claude-0/s/591621585521/scratchpad/night/agents/esports/dl/"; C = httpx.Client(headers={"User-Agent": "Mozilla/5.0 (compatible; research-script)"}, timeout=40)
L = [json.loads(x) for f in ("live.jsonl", "live_dense.jsonl") for x in open(D + f)]; by = collections.defaultdict(list)
for x in L: by[str(x["match_id"])].append(x)
os.makedirs("m", exist_ok=True); R = []
for k, v in by.items():
    f = f"m/{k}.json"
    if not os.path.exists(f):
        r = C.get(f"https://api.opendota.com/api/matches/{k}"); time.sleep(1.1)
        if r.status_code != 200: print(k, r.status_code); continue
        j = r.json(); json.dump({a: j.get(a) for a in ("match_id", "duration", "radiant_win", "radiant_gold_adv", "radiant_xp_adv", "start_time", "radiant_score", "dire_score", "pauses", "leagueid")}, open(f, "w"))
    j = json.load(open(f)); g = j.get("radiant_gold_adv")
    if not g: print(k, "no gold curve yet", j.get("duration")); 
    if not g: os.remove(f); continue
    for x in v:
        m = x["game_time"] / 60
        if 1 <= m < len(g) - 1: i = int(m); e = g[i] + (m - i) * (g[i + 1] - g[i]); R.append((k, m, x["radiant_lead"], e))
R = np.array([(float(a), b, c, d) for a, b, c, d in R]); print(len(set(R[:, 0])), "games", len(R), "looks")
for a, b in ((0, 10), (10, 20), (20, 30), (30, 40), (40, 50), (50, 90)):
    z = R[(R[:, 1] >= a) & (R[:, 1] < b)]
    if len(z): s = np.sign(z[:, 3]); q = z[np.abs(z[:, 3]) > 3000]; print(f"minute {a:2d}-{b:2d}: {len(z):4d} looks {len(set(z[:,0])):2d} games; live minus gold (towards the leader) median {np.median((z[:, 2] - z[:, 3]) * s):+7.0f}; ratio where the lead > 3000: 10/50/90 % {np.round(np.quantile(q[:, 2] / q[:, 3], [.1, .5, .9]), 2) if len(q) else ''}")
