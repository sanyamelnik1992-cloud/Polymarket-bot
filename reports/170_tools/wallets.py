"""Report 170: what the replayed purchases would have given one wallet (the wallet of the bot itself, pmbot/stocks.py), counting only the shares somebody really bought there.
python3 -W ignore reports/170_tools/wallets.py REPLAY.pkl [...]     (the files replay.py writes with OUT=...)"""
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from pmbot import stocks as S                                  # noqa: E402

for f in sys.argv[1:]:
    b = pd.read_pickle(f)
    b = b[b.g == "main"]
    for nm, x in (("May - Aug", b[b.day < "2026-09-01"]), ("1 Sep - 23 Dec", b[b.day >= "2026-09-01"])):
        r = [{"t": p.t, "day": p.day, "pay": float(p.won), "off": [(p.ask, p.size_)], "rate": S.FEE, "dir": p.dir} for p in x.rename(columns={"size": "size_"}).itertuples()]
        n = x.day.nunique()
        for a in (300, 1000, 3000):
            u, worst, k, days, left = S.wallet(r, float(a))
            print(f"{os.path.basename(f):20s} {nm:15s} ${a}: ${u / n:+.2f} a day, worst day ${worst:.0f}, purchases a day {k / n:.0f} of {len(x) / n:.0f}, no room for ${left / n:.0f} a day")
