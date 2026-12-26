"""Does the exchange's own score stream tell a goal before or after the prices fall? For each score change in soccer: the first moment within -120 .. +60 s at which prices of that game's markets moved for good.
python goal_lag.py [league ...]"""
import sys, glob, gzip, json, time, collections, numpy as np, httpx
sys.path.insert(0, "/tmp/claude-0/s/591621585521/scratchpad/play_rec")
import ms_load
SKIP = {"cs2", "dota2", "lol", "val", "utr", "tennis-itf", "atp", "wta", "cricket", "hok", "mlbb"}
R = []
for f in sorted(glob.glob("data/*.gz")):
    try:
        for l in gzip.open(f, "rt"): R.append(json.loads(l))
    except EOFError: pass
last, G = {}, []
for r in R:
    lg = str(r.get("leagueAbbreviation") or "").lower(); k = r.get("gameId")
    if lg in SKIP or not k or not r.get("live"): continue
    s = r.get("score")
    if k in last and last[k] != s and s: G.append((r["ms"], k, lg, last[k], s, r.get("elapsed"), r.get("homeTeam"), r.get("awayTeam")))
    last[k] = s
print(len(R), "rows,", len(last), "games,", len(G), "changes of a score")
c = httpx.Client(headers={"User-Agent": "Mozilla/5.0 (compatible; research-script)"}, timeout=30); ev = {}
for k in {g[1] for g in G}:
    d = c.get("https://gamma-api.polymarket.com/events", params={"game_id": k}).json(); ev[k] = [e["slug"] for e in d if e.get("gameId") in (k, str(k))] if isinstance(d, list) else []
M, Q, T = ms_load.load(); by = collections.defaultdict(list)
for k, m in M.items():
    if k in Q: by[m[0][:m[0].index("-2026-") + 11] if "-2026-" in m[0] else m[0]].append(k)
for ms, k, lg, a, b, el, h, w in G:
    slugs = {s[:s.index("-2026-") + 11] for s in ev.get(k, []) if "-2026-" in s}; keys = [x for s in slugs for x in by.get(s, [])]; J = []
    for x in keys:
        q = np.array(Q[x], float); t = q[:, 0]; i0, i1 = np.searchsorted(t, ms - 120000), np.searchsorted(t, ms + 60000)
        if i1 - i0 < 3: continue
        t_, bid, ask = t[i0:i1], q[i0:i1, 1], q[i0:i1, 2]; ok = (bid > 0) & (ask < 1) & (ask - bid < .12); t_, mid = t_[ok], ((bid + ask) / 2)[ok]
        if len(mid) < 4: continue
        pre = np.median(mid[t_ < ms - 60000]) if (t_ < ms - 60000).any() else mid[0]; post = np.median(mid[-max(3, len(mid) // 5):])
        if abs(post - pre) < .10: continue
        z = np.flatnonzero(np.abs(mid - pre) > .6 * abs(post - pre))
        if len(z): J.append((t_[z[0]], M[x][0], round(pre, 2), round(post, 2)))
    J.sort(); print(time.strftime("%H:%M:%S", time.gmtime(ms / 1000)), lg, f"{h} - {w} {a} -> {b} ({el}')", "| markets that moved:", len(J), "| the score came", f"{(ms - J[0][0]) / 1000:+.1f} s after the first, {(ms - np.median([j[0] for j in J])) / 1000:+.1f} s after the middle one" if J else "-", J[0][1:] if J else (sorted(slugs), len(keys)))
