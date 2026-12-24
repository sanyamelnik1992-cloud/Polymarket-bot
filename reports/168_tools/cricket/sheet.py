"""Second-innings states of all limited-overs matches of the open Cricsheet archive.  python -I sheet.py ZIP OUT.npz
one row per legal ball bowled in the chase (the state AFTER it): match no, runs still needed, legal balls left, wickets in hand, chasing side won, over limit, female, year*100+month, target"""
import json, sys, zipfile
from concurrent.futures import ProcessPoolExecutor
import numpy as np
Z, OUT = sys.argv[1:3]
def part(a):
    names, base = a; z = zipfile.ZipFile(Z); R, info = [], []
    for k, n in enumerate(names):
        try:
            j = json.loads(z.read(n))
        except Exception:
            continue
        i = j["info"]; mt = i.get("match_type"); ov = i.get("overs")
        if mt not in ("T20", "IT20", "ODI", "ODM") or not ov or ov not in (20, 50):
            continue
        inn = [x for x in j.get("innings", []) if not x.get("super_over")]; oc = i.get("outcome", {})
        if len(inn) != 2 or "target" not in inn[1] or "runs" not in inn[1]["target"]:
            continue
        w = oc.get("winner") or oc.get("eliminator") or oc.get("bowl_out")
        if not w:
            continue
        tg = inn[1]["target"]; T, lim = int(tg["runs"]), float(tg.get("overs", ov)); full = int(lim) * 6 + round((lim - int(lim)) * 10)
        chase = inn[1]["team"]; y = w == chase; runs = legal = wk = 0; dl = "method" in oc
        bpo = i.get("balls_per_over", 6)
        if bpo != 6:
            continue
        m = base + k; d = str(i["dates"][0]); ym = int(d[:4]) * 100 + int(d[5:7]); fem = i.get("gender") == "female"; rows = [(m, T, full, 10, y, ov, fem, ym, T, dl)]
        for o in inn[1].get("overs", []):
            for b in o["deliveries"]:
                ex = b.get("extras", {}); runs += b["runs"]["total"]
                if "wides" not in ex and "noballs" not in ex:
                    legal += 1
                for q in b.get("wickets", ()):
                    if q.get("kind") not in ("retired hurt", "retired not out"):
                        wk += 1
                rows.append((m, max(0, T - runs), max(0, full - legal), 10 - min(10, wk), y, ov, fem, ym, T, dl))
        R += rows
    return np.array(R, dtype=np.int32).reshape(-1, 10)
if __name__ == "__main__":
    names = [n for n in zipfile.ZipFile(Z).namelist() if n.endswith(".json")]; n = 600; jobs = [(names[i:i + n], i) for i in range(0, len(names), n)]
    with ProcessPoolExecutor(4) as ex:
        A = np.concatenate(list(ex.map(part, jobs)))
    np.savez_compressed(OUT, A=A); f = A[np.r_[True, A[1:, 0] != A[:-1, 0]]]
    for ov in (20, 50):
        for fe in (0, 1):
            g = f[(f[:, 5] == ov) & (f[:, 6] == fe)]; print(ov, "overs", "women" if fe else "men", "matches", len(g), "chases won", round(g[:, 4].mean(), 3), "with D/L", int(g[:, 9].sum()), "newest", g[:, 7].max(), "since 2025-10:", int((g[:, 7] >= 202510).sum()))
    print("rows", len(A))
