"""What does every millisecond of the pull cost? The three live ladders on the recording, with the pull done after 20 ... 1 000 ms; the middle ladder with its kinds of markets of 26 Dec 15:00 UTC. python speed_ms.py FROM TO"""
import sys, collections, numpy as np
import ms_load, day_ms
memo = {}; real = ms_load.load
ms_load.load = lambda *a, **k: memo.setdefault((a, tuple(k.items())), None) or memo.__setitem__((a, tuple(k.items())), real(*a, **k)) or memo[a, tuple(k.items())]
SKIP = set("tennis_completed_match totals first_half_totals second_half_totals both_teams_to_score both_teams_to_score_first_half both_teams_to_score_second_half soccer_first_to_score soccer_exact_score soccer_first_half_exact_score soccer_team_totals soccer_first_half_team_totals soccer_second_half_team_totals".split())
if __name__ == "__main__":
    res = {}
    for L in (0, 20, 40, 60, 90, 120, 160, 250, 500, 1000):
        day_ms.PULL = float(L); rows = day_ms.main(); M = next(iter(memo.values()))[0]; typ = {m[0]: m[2] for m in M.values()}; res[L] = [r for r in rows if r[3] is None or r[3] <= L]
        T = {}
        for nm, f in (("cheap", lambda r: r[1] == "cheap"), ("mid, new rule", lambda r: r[1] == "mid" and typ.get(r[6]) not in SKIP), ("mid, old rule", lambda r: r[1] == "mid"), ("top without soccer", lambda r: r[1] == "top" and r[5] != "soccer"), ("top, soccer to the end game", lambda r: r[1] == "top" and r[5] == "soccer" and not r[9])):
            z = [r for r in res[L] if f(r)]; T[nm] = (len(z), sum(r[2] * r[4] for r in z), sum(r[10] for r in z))
        print(f"pull {L:4d} ms |", " | ".join(f"{k} {n:3d} ${c:6.1f} {g:+7.1f}" for k, (n, c, g) in T.items()), flush=True)
