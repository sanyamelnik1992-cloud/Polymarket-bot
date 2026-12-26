import sys, collections, httpx, time
sys.path.insert(0, "/tmp/claude-0/s/591621585521/scratchpad/m5_wt")
from pmbot import traps as T
from pmbot.http import get_json
U = T.fetch_games(get_json, time.time(), 6.0, 0.0)
G = collections.defaultdict(list)
for m in U:
    if m["fam"] == "soccer": G[m["ev"]].append(m)
L = sorted(G.values(), key=lambda v: -len(v))
print(len(G), "soccer games in the next 6 h;", "markets a game:", [len(v) for v in L][:40])
for v in L[:7]:
    h = [m for m in v if any(x in m["typ"] for x in T.FIRST_HALF)]; w = [m for m in v if m not in h and "exact" not in m["typ"]]; e = [m for m in v if "exact" in m["typ"]]
    f = lambda z: f"{len(z)} ({sum(m['vol'] > 0 for m in z)} traded, {sum(m['vol'] >= 100 for m in z)} from 100 shares, {sum(m['vol'] >= 1000 for m in z)} from 1000)"
    print(v[0]["slug"][:60], time.strftime("%H:%M", time.gmtime(v[0]["start"])), "| first half", f(h), "| exact", f(e), "| rest", f(w)); print("     ", dict(collections.Counter(m["typ"] for m in v).most_common(14)))
