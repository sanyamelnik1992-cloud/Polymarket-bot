"""The bot's signal logic against the study's entries: the first moment at which armed() is on = the study's arming trade + 60 s, and the sale above 0.93 at the same trade."""
import os, sys, pickle, collections; os.environ["PACK"] = sys.argv[1]; sys.path.insert(0, "/tmp/claude-0/s/591621585521/scratchpad/night/agents/deadline/"); sys.path.insert(1, "/tmp/claude-0/s/591621585521/scratchpad/hoops_wt")
import engine as e, numpy as np
from pmbot import dates as D
c = D.Cfg(); x = e.dip(e.rows(sys.argv[2]), 75, 3, .65, .85, .9, lag=60); print(len(x), "entries of the study"); n = collections.Counter()
def tape(r):
    a, b = e.off[r.i], e.off[r.i + 1]; tp = D.Tape(1); tp.t = [float(v) for v in e.t_[a:b]]; tp.p = [float(v) for v in e.p_[a:b]]; tp.n = [float(v) for v in e.s_[a:b]]; tp.b = [v == 1 for v in e.k_[a:b]]; return tp
for r in x.sample(min(400, len(x)), random_state=1).itertuples():
    tp = tape(r); s = D.armed(tp, c, r.te); n["armed at the entry"] += s is not None; early = D.armed(tp, c, r.ta + 59.9); n["armed by the study's first trade"] += D.armed(tp, c, r.ta + 60.5) is not None
    n["not armed a minute before"] += early is None or early[0] < r.ta
    j = np.nonzero((e.t_[e.off[r.i]:e.off[r.i + 1]] > r.te + 5) & (e.k_[e.off[r.i]:e.off[r.i + 1]] == 1) & (e.p_[e.off[r.i]:e.off[r.i + 1]] > .9305) & (e.s_[e.off[r.i]:e.off[r.i + 1]] >= 5))[0]
    want = float(e.t_[e.off[r.i] + j[0]]) if len(j) else None; n["same sale"] += D.sold_at_target(tp, c, r.te) == want; n["checked"] += 1
print(dict(n))
