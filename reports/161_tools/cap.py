"""How much is sold at our prices (capacity), and what an ordinary month looks like for the chosen rule."""
import sys, os, json
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
d = pd.read_pickle(sys.argv[1]).sort_values("t"); d = d[(d.p <= .995) & (d.p >= .85) & (d.tau > 60)]; allE = sorted(d.E.unique())
for fm, em in ((.97, .007), (.97, .01), (.985, .003)):
    x = d[(d.fair >= fm) & (d.edge >= em)]
    g = x.groupby("cid").agg(sh=("sz", "sum"), n=("sz", "size"), usd=("sz", lambda s: float((s * x.loc[s.index, "p"]).sum())), e=("edge", "mean"))
    t = x.assign(gain=x.sz * x.pnl, exp=x.sz * x.edge).groupby("E")[["sz", "gain", "exp"]].sum().reindex(allE, fill_value=0)
    print(f"шанс>={fm} запас>={100*em:.1f}ц: рынков {len(g)}, куплено всеми в рынке по таким ценам: медиана {g.sh.median():.0f} акций, четверти {g.sh.quantile(.25):.0f}/{g.sh.quantile(.75):.0f}; доля рынков, где >=10: {100*(g.sh>=10).mean():.0f}%, >=30: {100*(g.sh>=30).mean():.0f}%, >=100: {100*(g.sh>=100).mean():.0f}%, >=300: {100*(g.sh>=300).mean():.0f}%")
    print(f"    всего в день у всех покупателей: {t.sz.mean():.0f} акций, ожидаемая прибыль {t.exp.mean():+.1f}$, вышло {t.gain.mean():+.1f}$ (медиана дня {t.gain.median():+.1f}$)")
    for N in (10, 20, 30, 50, 100):
        ex = g.sh.clip(upper=N).sum() / len(allE); m = x.copy(); m["cum"] = m.groupby("cid").sz.cumsum(); m["take"] = (m.sz - (m.cum - N).clip(lower=0)).clip(lower=0); h = m[m["take"] > 0]; day = (h["take"] * h.pnl).groupby(h.E).sum().reindex(allE, fill_value=0); de = (h["take"] * h.edge).sum() / len(allE); c = (h["take"] * h.p).groupby(h.E).sum().reindex(allE, fill_value=0)
        print(f"    до {N:3d} акций на рынок: {ex:5.0f} акций/день, в рынке ${c.mean():.0f} (макс ${c.max():.0f}), ждём {de:+.2f}$/день, вышло {day.mean():+.2f}$/день, худший день {day.min():+.0f}$")
