"""Kinds of markets in the soccer games of today and tomorrow: names, how many, volume; and the slugs of what could end with the first half. python types_now.py"""
import collections, sys, time, httpx, json
sys.path.insert(0, "/tmp/claude-0/s/591621585521/scratchpad/m5_wt")
from pmbot import traps as T
C = httpx.Client(timeout=30, headers={"User-Agent": "Mozilla/5.0 (compatible; research-script)"})
def get(u, q): r = C.get(u, params=q); r.raise_for_status(); return r.json()
now = time.time(); U = T._ingame_of(get, now + 10 * 3600, 14, 1e9, "soccer", .05)
n, v, ex = collections.Counter(), collections.Counter(), {}
for m in U: n[m["typ"]] += 1; v[m["typ"]] += m["vol"]; ex.setdefault(m["typ"], m["slug"])
print(len(U), "markets,", len({m["ev"] for m in U}), "games")
for t, k in n.most_common(60): print(f"{t:44s} {k:5d} ${v[t]:12.0f}  {'FIRST HALF' if t in T.FIRST_HALF else ''}  {ex[t]}")
