"""One file with every market's status-quo offers and status-quo bid hits.  python3 -I pack.py -> pack75.npz + pack75_meta.pkl
kind 1 = a taker lifted an ask of side S (S = nothing happens) at price pS: that offer was there; kind 0 = a taker hit a bid of S at pS."""
import sys, os, pickle
sys.path.insert(0, "/tmp/claude-0/s/591621585521/scratchpad/night/agents/deadline/")
from common import *
from panel_theme import theme
F = pickle.load(open(D + "fam.pkl", "rb"))
T, PR, SZ, KD, off, meta = [], [], [], [], [0], []
n = 0
for f in F:
    p = D + "dl/tr75/" + f["id"] + ".npy"
    if not os.path.exists(p):
        continue
    a = np.load(p)
    if not len(a):
        continue
    t, sd, ix, sz, px = a[:, 0], a[:, 1], a[:, 2], a[:, 3], a[:, 4]
    inv = inverted(f["q"], f["form"])
    s_ix = 0 if inv else 1                       # outcome index of the status quo
    ps = np.where(ix == s_ix, px, 1 - px)
    ask = ((sd == 1) & (ix == s_ix)) | ((sd == -1) & (ix != s_ix))
    T.append(t.astype(np.int64)); PR.append(ps.astype(np.float32)); SZ.append(sz.astype(np.float32)); KD.append(ask.astype(np.int8))
    n += len(a); off.append(n)
    happened = f["out"] if not inv else 1 - f["out"]
    meta.append(dict(id=f["id"], ev=f["ev"], q=f["q"], title=f["title"], T=f["T"], how=f["how"], form=f["form"], klass=f["klass"], topic=f["topic"], vol=f["vol"], fee=f["fee"], feeType=f["feeType"], closedTs=f["closedTs"], neg=f["negRisk"], end=f["end"],
                     created=f["created"], inv=inv, happened=happened, theme=theme(f), nmk=f["nmk"], tags=f["tags"], group=f["group"]))
M = pd.DataFrame(meta)
M["ym"] = [dt.datetime.fromtimestamp(x - 6 * 3600, dt.timezone.utc).strftime("%Y-%m") for x in M["T"]]
M["feer"] = fee_now(M)
M["cl"] = M["theme"].str.slice(0, 40) + "|" + M["ym"]
M["per"] = np.where(M.ym < "2026-05", "A", np.where(M.ym < "2026-10", "B", "C"))
np.savez(D + "pack75.npz", t=np.concatenate(T), p=np.concatenate(PR), s=np.concatenate(SZ), k=np.concatenate(KD), off=np.array(off))
M.to_pickle(D + "pack75_meta.pkl")
print(len(M), n)
print(M.groupby(["per", "klass"]).agg(n=("id", "size"), hap=("happened", "mean")).round(3))
