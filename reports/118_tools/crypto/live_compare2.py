import json, time, math, sys, collections, warnings
warnings.filterwarnings("ignore")
import numpy as np
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/crypto")
from pm_model import *
now = time.time()
evs = json.load(open(D + "cache/live_events.json"))
rows = [r for r in market_rows(evs) if r["K"] and r["op"] and not r["closed"] and r["end"] and r["end"] > now]
sm = {}
for c in ["BTC", "ETH"]:
    sm[c] = Smile(json.load(open(D + f"cache/deribit_{c}.json"))["result"], now)
SYM = {"bitcoin": ("BTC", "BTCUSDT"), "ethereum": ("ETH", "ETHUSDT")}
def utc(s): return dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp()
START = {"hit_w": utc("2026-11-30T05:00:00"), "hit_d": utc("2026-12-05T05:00:00"), "hit_m": utc("2026-12-01T05:00:00"), "hit_y": utc("2026-01-01T05:00:00")}
ext = {}
for coin, (cur, sym) in SYM.items():
    for fam, st in START.items():
        iv = "1d" if fam == "hit_y" else "1h"
        ext[(coin, fam)] = binance_extremes(sym, st, interval=iv)
    print(coin, "extremes", {f: tuple(round(x) for x in ext[(coin, f)]) for f in START}, "now UTC", dt.datetime.fromtimestamp(now, dt.timezone.utc).strftime("%m-%d %H:%M"), flush=True)
out = []
for r in rows:
    if r["coin"] not in SYM or r["fam"] not in ("above_d", "hit_d", "hit_w", "hit_m", "hit_y"): continue
    cur, sym = SYM[r["coin"]]
    S = ext[(r["coin"], "hit_d")][2]
    bid = r["bid"] if r["bid"] is not None else 0.0; ask = r["ask"] if r["ask"] is not None else 1.0
    if r["fam"] == "above_d":
        p, s, pn = sm[cur].digital_above(r["end"], r["K"], S)
        out.append((r, p, s, pn, None))
    else:
        hi, lo, _ = ext[(r["coin"], r["fam"])]
        if r["dir"] == "up":
            p, s = sm[cur].touch_up(r["end"], r["K"], S, hi)
        else:
            p, s = sm[cur].touch_dn(r["end"], r["K"], S, lo)
        # also 2x digital
        dg = None
        if r["dir"] == "up" and hi < r["K"]:
            dg = min(1.0, 2 * sm[cur].digital_above(r["end"], r["K"], S)[0])
        elif r["dir"] == "dn" and lo > r["K"]:
            dg = min(1.0, 2 * (1 - sm[cur].digital_above(r["end"], r["K"], S)[0]))
        out.append((r, p, s, None, dg))
json.dump([dict(coin=r["coin"], fam=r["fam"], ev=r["ev"], K=r["K"], dir=r["dir"], bid=r["bid"], ask=r["ask"], last=r["last"], v24=r["v24"], liq=r["liq"], end=r["end"], model=p, dg2=dg, vol=s) for r, p, s, pn, dg in out], open(D + "cache/live_compare.json", "w"))
def fee(p): return 0.01 * p * (1 - p)
for (coin, fam, ev) in sorted({(r["coin"], r["fam"], r["ev"]) for r, *_ in out}):
    L = sorted([x for x in out if x[0]["coin"] == coin and x[0]["fam"] == fam and x[0]["ev"] == ev], key=lambda x: (x[0]["dir"], x[0]["K"]))
    S = ext[(coin, "hit_d")][2]
    print(f"\n== {coin} {fam} {ev}  end {dt.datetime.fromtimestamp(L[0][0]['end'], dt.timezone.utc):%m-%d %H:%M}  S={S:.0f}  hrs-to-end={(L[0][0]['end']-now)/3600:.1f}")
    print("  dir     K        bid    ask   last |  model  vol%   2xdig | edgeYes(model-ask-fee) edgeNo(bid-model-fee) | v24  liq")
    for r, p, s, pn, dg in L:
        bid = r["bid"] if r["bid"] is not None else 0.0; ask = r["ask"] if r["ask"] is not None else 1.0
        ey = p - ask - fee(ask); en = bid - p - fee(bid)
        flag = " <<<" if max(ey, en) > 0.01 and 0.01 < p < 0.99 else ""
        if (ask < 0.004 and bid <= 0.001 and p < 0.004) or (bid > 0.996 and p > 0.996): continue
        print(f"  {r['dir']} {r['K']:9.0f}  {bid:6.3f} {ask:6.3f} {float(r['last'] or 0):6.3f} | {p:6.3f} {(s or 0)*100:5.1f}  {('%6.3f' % dg) if dg is not None else '   -  '} | {ey:+7.3f} {en:+7.3f} | {float(r['v24'] or 0):7.0f} {float(r['liq'] or 0):7.0f}{flag}")
