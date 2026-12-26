import glob, sys, time, numpy as np
import rank_sim as S
from rank_sim import soc, sim, load
K = {"volume (live)": lambda x: (0, x[6]), "others, half, rest": lambda x: (2 if not soc(x) else 1 if x[5] else 0, x[6]), "others, half, winner, rest": lambda x: (3 if not soc(x) else 2 if x[5] else 1 if "moneyline" in x[4] and x[6] >= 300 else 0, x[6]),
     "others, half + winner, rest": lambda x: (2 if not soc(x) else 1 if x[5] or ("moneyline" in x[4] and x[6] >= 300) else 0, x[6]), "all but exact by volume": lambda x: (0 if "exact" in x[4] else 1, x[6]), "others + half, rest": lambda x: (1 if not soc(x) or x[5] else 0, x[6]),
     "others but college, half, rest": lambda x: (2 if not soc(x) and x[3] not in ("cfb", "cbb") else 1 if soc(x) and x[5] else 0, x[6]),
     "others but college + half, rest": lambda x: (1 if (not soc(x) and x[3] not in ("cfb", "cbb")) or (soc(x) and x[5]) else 0, x[6]),
     "others but college, half from 100, rest": lambda x: (2 if not soc(x) and x[3] not in ("cfb", "cbb") else 1 if soc(x) and x[5] and x[6] >= 100 else 0, x[6]),
     "others but college + half, rest without exact": lambda x: (1 if (not soc(x) and x[3] not in ("cfb", "cbb")) or (soc(x) and x[5]) else -1 if "exact" in x[4] else 0, x[6])}
WD = "" ; fs = sys.argv[1:] or sorted(glob.glob("places/w*.pkl")); PL, B = load(fs)
sat = lambda t: time.gmtime(t).tm_wday == 5 and 12 <= time.gmtime(t).tm_hour < 21
for nm, when in (("Saturday 12 - 21 UTC", sat), ("all days", lambda t: True)):
    print(f"\ntop, {nm}: income (every / first) kept with 125, 250, 500, 1000, 2000 places")
    for k, key in K.items():
        tot, r, want = sim(PL, B, "top", key, (125, 250, 500, 1000, 2000), when); print(f"   {k:30s}", "  ".join(f"{r[n][0] / tot[0]:4.0%}/{r[n][1] / tot[1]:4.0%}" for n in (125, 250, 500, 1000, 2000)), f"  of {tot[0]:+.0f}/{tot[1]:+.0f}")
