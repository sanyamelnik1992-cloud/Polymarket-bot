"""reports/211: the check of Thursday 31 Dec 2026. What the three ladders during games would have bought in finished games, by sport, S and W apart (public trades only).
    cd reports/193_tools && python ev_games.py 2026-12-27 2026-12-31 /tmp/d.json && python orders2.py /tmp/d.json /tmp/d 2026-12-27 2026-12-31 200 game
    python reports/211_tools/check.py /tmp/d.json /tmp/d
S = the order itself starts at the line of the ladder or above, so it ran through a book that stood; W = a later order of the same block (our bid should be gone by then). The rule stands in reports/211, section 3."""
import collections, glob, math, sys, time
import slack as K
LAD = {"cheap": {.02: (6., .28), .03: (8., .28), .06: (10., .28)}, "middle": {.12: (5., .40), .20: (5., .48)}, "upper": {.30: (1.5, .48), .40: (2., .58), .50: (2.5, .68), .60: (3., .78)}}
SKIP = {"totals", "both_teams_to_score", "soccer_first_to_score", "soccer_exact_score", "soccer_team_totals"}                 # not in the middle ladder since 26 Dec 15:00 UTC
US = {"nhl", "nfl", "cfb", "cbb", "ncaab", "cwbb", "wnba", "khl", "shl"}
fam = lambda sp: "esports" if sp in {"cs2", "lol", "dota2", "val"} else "tennis" if sp in {"atp", "wta", "itf", "utr"} else "other" if sp in US or sp.startswith(("bk", "cric", "pdc", "setka", "modus")) else "soccer"
def line(Y, L):
    g, u, won, half = collections.defaultdict(float), 0., 0, 0.
    for z in Y:
        n = min(max(5, math.floor(L[z[0]][0] / z[0] + 1e-9)), z[2]); u += n * z[0]; g[z[4]] += n * (z[3] - z[0]); won += z[3] > .5; half += n * (z[3] - z[0]) * (.5 if z[3] > z[0] else 1)
    v = sorted(g.values(), reverse=True)
    return f"{len(Y):4d} rungs {len(v):3d} games, won {won / max(1, len(Y)):4.0%}, ${u:6.0f} -> {sum(v):+7.0f} (without the 2 best games {sum(v[2:]):+.0f}; with half of every gain {half:+.0f})"
def main(ev, folder):
    files = sorted(glob.glob(folder + "/orders/*.pkl")); T = []
    for name, L in LAD.items():
        Z = [z for z in K.job((ev, files), lo=.40 if name == "cheap" else .42, PR=tuple(L)) if z[8] >= L[z[0]][1] - 1e-9]; T += [z[1] for z in Z]
        for f in ("soccer", "esports", "tennis", "other"):
            for k in "SW": print(f"{name:6s} {f:8s} {k} {line([z for z in Z if fam(z[5]) == f and z[10] == k], L)}")
        if name == "middle":
            for k in "SW": print(f"middle soccer, only the kinds it still buys, {k} {line([z for z in Z if fam(z[5]) == 'soccer' and z[10] == k and str(z[12]) not in SKIP], L)}")
    print("from", time.strftime("%d %b %H:%M", time.gmtime(min(T))), "to", time.strftime("%d %b %H:%M", time.gmtime(max(T))))
if __name__ == "__main__": main(*sys.argv[1:3])
