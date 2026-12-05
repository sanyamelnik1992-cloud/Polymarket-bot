import json, time, math, sys, collections
import numpy as np
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/crypto")
from pm_model import *
now = time.time()
evs = json.load(open(D + "cache/live_events.json"))
rows = market_rows(evs)
print("rows", len(rows), collections.Counter((r["coin"], r["fam"]) for r in rows))
# show one example market of each family (fields)
seen = set()
for r in rows:
    key = (r["coin"], r["fam"])
    if key in seen or r["coin"] != "bitcoin": continue
    seen.add(key)
    print({k: r[k] for k in ["fam", "ev", "slug", "q", "git", "K", "dir", "bid", "ask", "last", "op", "v24", "liq", "mintick", "minsize", "fee"]}, dt.datetime.utcfromtimestamp(r["end"]) if r["end"] else None)
sm = {}
for c in ["BTC", "ETH"]:
    d = json.load(open(D + f"cache/deribit_{c}.json"))["result"]
    sm[c] = Smile(d, now)
    print(c, "expiries", [(dt.datetime.utcfromtimestamp(e).strftime("%d%b%y"), round(v["T"] * 365.25, 2), round(v["F"]), round(v["atm"], 3), v["n"]) for e, v in sm[c].exps.items()][:14])
