"""Rows for the robustness checks: better matching of the games and more columns.  python -I build2.py EV.json TRDIR ES.pkl OUT.pkl
A game not found by both team names is looked for by ONE name (a team plays once a day) and kept only if the other name shares a word;
new = 1 marks those: evalwp.py had not looked at them."""
import datetime, json, os, pickle, re, sys
import numpy as np
evf, trd, esf, out = sys.argv[1:5]
ts = lambda s: datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() if s else np.nan
def norm(s):
    s = (s or "").lower().replace("&", " and ").replace("'", "").replace("`", "").replace("é", "e").replace("ʻ", "").replace("’", "")
    s = re.sub(r"[^a-z0-9 ]", " ", s); s = re.sub(r"\bst\b", "state", s); s = re.sub(r"\bsaint\b", "state", s)
    return re.sub(r"\s+", " ", s).strip()
E = pickle.load(open(esf, "rb")); idx = {}; words = {}
STOP = {"state", "university", "of", "the", "college", "and", "a", "m", "north", "south", "east", "west", "southern", "northern", "eastern", "western", "central", "bulldogs", "tigers", "eagles", "wildcats", "bears", "panthers", "hawks", "lions", "cougars", "huskies", "warriors", "knights", "rams", "cardinals"}
for e in E:
    e["t"] = ts(e["start"])
    for side in "ha":
        w = set()
        for f in ("loc", "disp", "short", "nick", "abb"):
            v = e.get(side + f)
            if v:
                idx.setdefault(norm(v), []).append((e, side)); w |= set(norm(v).split())
        if e.get(side + "loc") and e.get(side + "nick"):
            idx.setdefault(norm(e[side + "loc"] + " " + e[side + "nick"]), []).append((e, side))
        words[(e["id"], side)] = w
ev = json.load(open(evf)); rows, miss, bad = [], [], 0; other = {"h": "a", "a": "h"}
for m in ev.values():
    p = os.path.join(trd, m["slug"] + ".npy")
    if not os.path.exists(p) or sorted(m["px"]) != ["0", "1"]:
        continue
    t0 = ts(m["start"]); a_, b_ = norm(m["outcomes"][0]), norm(m["outcomes"][1])
    ca = {(e["id"], s): (e, s) for e, s in idx.get(a_, []) if abs(e["t"] - t0) < 30 * 3600}
    cb = {(e["id"], other[s]): (e, other[s]) for e, s in idx.get(b_, []) if abs(e["t"] - t0) < 30 * 3600}
    hit = {k: v for k, v in ca.items() if k in cb}; new = 0
    if len(hit) != 1:
        new = 1; near = {}
        for k, (e, s) in ca.items():
            if abs(e["t"] - t0) < 12 * 3600 and (set(b_.split()) - STOP) & words[(e["id"], other[s])]:
                near[k] = (e, s)
        for k, (e, s) in cb.items():
            if abs(e["t"] - t0) < 12 * 3600 and (set(a_.split()) - STOP) & words[(e["id"], s)]:
                near[k] = (e, s)
        if len(near) != 1:
            miss.append(m["slug"]); continue
        hit = near
    e, s0 = next(iter(hit.values())); P = e["plays"]
    if len(P) < 50 or np.isfinite(P[:, 1]).mean() < .5:
        miss.append("NOPLAYS " + m["slug"]); continue
    won0 = m["px"][0] == "1"
    if (e["hs"] > e["as_"]) != (won0 if s0 == "h" else not won0):
        bad += 1; continue
    tr = np.load(p)
    if not len(tr):
        continue
    P = P[np.argsort(P[:, 0], kind="stable")]; P = P[np.isfinite(P[:, 1])]; tr = tr[np.argsort(tr[:, 0], kind="stable")]
    buy = tr[:, 1] > 0; side = np.where(buy, tr[:, 2], 1 - tr[:, 2]).astype(np.int8); px = np.where(buy, tr[:, 4], 1 - tr[:, 4])
    h0 = s0 == "h"; per = P[:, 4]; left = np.where(per <= 2, (2 - per) * 1200 + P[:, 5], P[:, 5])
    rows.append(dict(slug=m["slug"], day=m["slug"][-10:], start=t0, closed=ts(m["closed"]), fin=ts(m["fin"]), t=tr[:, 0], side=side, px=px, sz=tr[:, 3], buy=buy, who=tr[:, 5].astype(int),
                     win=0 if won0 else 1, w=P[:, 0], ph=P[:, 1] if h0 else 1 - P[:, 1], mar=(P[:, 2] - P[:, 3]) * (1 if h0 else -1), left=left, per=per, neutral=bool(e["neutral"]), home0=h0,
                     spread=None if e["spread"] is None else (-e["spread"] if h0 else e["spread"]), vol=m["vol"] or 0, new=new, gid=e["id"]))
pickle.dump(rows, open(out, "wb"), protocol=5)
print(os.path.basename(out), "rows", len(rows), "of them newly matched", sum(r["new"] for r in rows), "missed", len(miss), "result differs", bad, "no spread", sum(r["spread"] is None for r in rows))
print("   still missed:", miss[:12])
