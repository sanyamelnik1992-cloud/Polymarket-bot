"""Live touch/above gaps vs Deribit smile, with the window of each touch market starting at its own creation time (rules: 'price action before creation not considered')."""
import json, time, math, sys, collections, warnings
warnings.filterwarnings("ignore")
import numpy as np
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/crypto")
from pm_model import *
now = time.time()
def k1m(sym, start_ms):
    out = []; t = start_ms
    while True:
        r = curl_json(f"https://api.binance.com/api/v3/klines?symbol={sym}&interval=1m&startTime={t}&limit=1000", gz=False); time.sleep(0.25)
        if not isinstance(r, list) or not r: break
        out += [[x[0], float(x[2]), float(x[3]), float(x[4])] for x in r]; t = r[-1][0] + 60000
        if len(r) < 1000: break
    return np.array(out)
s0 = int(dt.datetime(2026, 11, 29, tzinfo=dt.timezone.utc).timestamp() * 1000)
K1 = {c: k1m(s, s0) for c, s in (("bitcoin", "BTCUSDT"), ("ethereum", "ETHUSDT"))}
print({c: (len(v), dt.datetime.fromtimestamp(v[-1][0] / 1000, dt.timezone.utc).strftime("%m-%d %H:%M")) for c, v in K1.items()}, flush=True)
evs = json.load(open(D + "cache/live_events.json"))
rows = [r for r in market_rows(evs) if r["K"] and r["op"] and not r["closed"] and r["end"] and r["end"] > now and r["coin"] in ("bitcoin", "ethereum") and r["fam"] in ("hit_d", "hit_w", "hit_m", "hit_y")]
sm = {c: Smile(json.load(open(D + f"cache/deribit_{c}.json"))["result"], now) for c in ("BTC", "ETH")}
CUR = {"bitcoin": "BTC", "ethereum": "ETH"}
out = []
for r in rows:
    a = K1[r["coin"]]; st = r["start"] or 0
    msk = a[:, 0] / 1000 >= st
    if msk.sum() == 0: continue
    hi, lo = a[msk, 1].max(), a[msk, 2].min(); S = a[-1, 3]
    sM = sm[CUR[r["coin"]]]
    if r["dir"] == "up":
        p, s = sM.touch_up(r["end"], r["K"], S, hi); dg = None if hi >= r["K"] else min(1.0, 2 * sM.digital_above(r["end"], r["K"], S)[0])
        touched = hi >= r["K"]
    else:
        p, s = sM.touch_dn(r["end"], r["K"], S, lo); dg = None if lo <= r["K"] else min(1.0, 2 * (1 - sM.digital_above(r["end"], r["K"], S)[0]))
        touched = lo <= r["K"]
    bid = r["bid"] if r["bid"] is not None else 0.0; ask = r["ask"] if r["ask"] is not None else 1.0
    out.append(dict(r=r, p=p, dg=dg, touched=touched, hi=hi, lo=lo, S=S, bid=bid, ask=ask))
print("\nTOUCHED barrier but market still open (resolution lag): bid/ask of Yes")
for o in sorted(out, key=lambda o: (o["r"]["coin"], o["r"]["fam"], o["r"]["K"])):
    if o["touched"]:
        r = o["r"]; print(f"  {r['coin']:9s} {r['fam']} {r['dir']} K={r['K']:.0f} start={dt.datetime.fromtimestamp(r['start'], dt.timezone.utc):%m-%d %H:%M} bid {o['bid']:.3f} ask {o['ask']:.3f} v24={float(r['v24'] or 0):.0f} liq={float(r['liq'] or 0):.0f}")
print("\nNOT touched: model (lognormal w/ smile vol) vs 2x smile-digital vs market (bid/ask), gap = market mid - model range")
tot = collections.defaultdict(list)
for o in sorted(out, key=lambda o: (o["r"]["coin"], o["r"]["fam"], o["r"]["dir"], o["r"]["K"])):
    if o["touched"]: continue
    r = o["r"]; mid = (o["bid"] + o["ask"]) / 2
    if o["ask"] >= 0.999 or (o["bid"] == 0 and o["ask"] < 0.004): continue
    m_lo = min(o["p"], o["dg"] if o["dg"] is not None else o["p"]); m_hi = max(o["p"], o["dg"] if o["dg"] is not None else o["p"])
    print(f"  {r['coin'][:3]} {r['fam']} {r['dir']} K={r['K']:7.0f} st={dt.datetime.fromtimestamp(r['start'], dt.timezone.utc):%m-%d %H} end={dt.datetime.fromtimestamp(r['end'], dt.timezone.utc):%m-%d} mkt {o['bid']:.3f}/{o['ask']:.3f} model {m_lo:.3f}-{m_hi:.3f} lnorm {o['p']:.3f} 2dig {('%.3f' % o['dg']) if o['dg'] is not None else '  -  '} v24={float(r['v24'] or 0):7.0f}")
