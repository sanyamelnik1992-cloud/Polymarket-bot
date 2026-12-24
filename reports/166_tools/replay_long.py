"""The PRODUCTION daily bot with config/daily_long.toml (2-8 h before the end, reports/166) on the public purchases of 201 days: every purchase is shown to the bot as the ask of its market for one
moment, with the last CLOSED Binance minute at least LAG s before it (35 s old on average) as the price; decisions, paper order, money limits and settlement are the bot's own. We are always first:
an upper bound.   usage: replay_long.py REPO KLINES_DIR TABLE.npz OUT_PREFIX P24.pkl [P24.pkl ...] [--open USD] [--set key=value ...]"""
import argparse
import asyncio
import json
import logging
import os
import sys
import tempfile
import time
from collections import defaultdict

import numpy as np
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("repo"), ap.add_argument("klines"), ap.add_argument("table"), ap.add_argument("pkl", nargs="+")
ap.add_argument("--open", type=float), ap.add_argument("--set", action="append", default=[]), ap.add_argument("--out")
a = ap.parse_args()
sys.path[:0] = [a.repo, os.path.join(a.repo, "reports", "161_tools")]
import hist  # noqa: E402
from pmbot.bot import daily as D  # noqa: E402
from pmbot.bot import lock  # noqa: E402
from pmbot.bot.above import AbovePaperTaker  # noqa: E402
from pmbot.bot.state import Book  # noqa: E402
LAG = 5
COINS = {"bit": ("btc", "BTCUSDT"), "eth": ("eth", "ETHUSDT"), "sol": ("sol", "SOLUSDT"), "xrp": ("xrp", "XRPUSDT")}
CLOCK = [0.0]


class Journal:
    def __init__(self):
        self.n, self.settles, self.entries = defaultdict(int), [], []

    def log(self, kind, **kw):
        self.n[kind] += 1
        {"settle": self.settles, "lock_entry": self.entries}.get(kind, []).append({**kw, "t": CLOCK[0]})


logging.disable(logging.CRITICAL)
hist.dl = a.klines
d = pd.concat([pd.read_pickle(p) for p in a.pkl], ignore_index=True)
ends = sorted(d.E.unique())
d = d[(d.p >= .95) & (d.p <= .99) & (d.tau >= 7000) & (d.tau <= 28900)].sort_values("t", kind="stable")
G = {}
for c, sym in COINS.values():
    t0, cl = hist.load(sym)
    r = np.diff(np.log(cl), prepend=np.nan)
    G[c] = t0, cl, np.cumsum(np.where(np.isfinite(r), r * r, 0.0)), np.cumsum(np.isfinite(r).astype(float))
time.time = lambda: CLOCK[0]
over = {"risk": {"state_file": os.path.join(tempfile.mkdtemp(), "own", "risk.json"), "kill_file": ""}, "lock": {"day_table": a.table}}
if a.open:
    over["risk"]["max_open_usd"] = a.open
for kv in a.set:
    k, v = kv.split("=")
    over["lock"][k] = json.loads(v)
cfg = lock.load_lock_config(os.path.join(a.repo, "config", "daily_long.toml"), overrides=over)
j = Journal()
CLOCK[0] = float(ends[0] - 30000)
bot = D.DailyBot(cfg, j, broker=AbovePaperTaker(None, exec_ms=0))
bot.broker.st = bot.st
chk = [0, 0.0]


async def day(E, g):
    for w in list(bot.st.windows):
        bot.st.drop_window(w)
    for n, q in enumerate(g.itertuples()):
        c = COINS[q.coin][0]
        key = D.day_key(q.kind, c, q.lo if q.kind == "above" or q.lo > 0 else 0.0, q.hi, E - D.DAY)
        if key not in bot.st.windows:
            bot.st.add_window(D.DayWindow(asset=c, start=E - D.DAY, slug="s", condition_id=q.cid, token_up="y" + key, token_down="n" + key, end=E, tick=0.001,
                                          market=q.kind, lo=q.lo if q.lo > 0 else 0.0, hi=q.hi))
        w = bot.st.windows[key]
        CLOCK[0], now = float(q.t), q.t * 1000
        t0, cl, cs, cn = G[c]
        i = (q.t - LAG - t0) // 60 - 1
        if not np.isfinite(cl[i]):
            continue
        px = bot.st.prices[c]
        px.bn_hist.clear()
        for b in range(8, -1, -1):
            px.bn_hist.append((now - b * 1000, float(cl[i])))
        px.bn_last_rx = now
        s = np.prod([(cs[i] - cs[i - m]) / (cn[i] - cn[i - m]) / 60 for m in D.GEO_MIN]) ** .125
        if n == 0 and chk[0] < 40:                          # the production sigma on the same minutes
            x = {int(t0 + 60 * k): float(cl[k]) for k in range(i - 10081, i + 1) if np.isfinite(cl[k])}
            chk[0] += 1
            chk[1] = max(chk[1], abs(D.geo_sigma(x) / s - 1))
        bot.slow[c] = (float(s), float(q.t))
        token = w.token_up if q.out == "Yes" else w.token_down
        bot.st.books[token] = Book(asks={q.p: max(q.sz, 10 * cfg.lock.shares)})
        bot.st.feed_alive["clob"][c] = now
        bot.next_try.pop(key, None)
        await bot.decide_once(now)
        for _ in range(20):
            await asyncio.sleep(0)
            if not bot.busy:
                break
        if bot.busy:
            await asyncio.sleep(0.005)
        assert not bot.busy
        bot.st.books[token] = Book()
    CLOCK[0] = float(E + 120)
    spent = bot.open_cost()
    for key in list(bot.entries):
        m, c, lo, hi, _ = D.parse_day_key(key)
        t0, cl = G[c][:2]
        close = float(cl[(E - 60 - t0) // 60])
        bot._provisional_close(key, close)
        bot._settle(key, "Up" if D.is_yes(m, close, lo, hi) else "Down")
    return spent


async def run():
    return [await day(E, d[d.E == E]) for E in ends]
spent = asyncio.run(run())
pnl = [s["pnl"] for s in j.settles]
by = bot.risk["realized_by_day"]
lost = [s["key"] for s in j.settles if s["pnl"] < 0]
sh = sum((s.get("up") or 0) + (s.get("down") or 0) for s in j.settles)
print(f"{len(ends)} days, {len(pnl)} trades ({len(pnl)/len(ends):.1f} a day), lost {len(lost)}, {sum(pnl):+.2f}$ ({30*sum(pnl)/len(ends):+.1f}$ a month, {100*sum(pnl)/sh:+.2f} c a share), "
      f"worst day {min(by.values(), default=0):+.1f}$, in the market {np.mean(spent):.0f}$ a day (max {max(spent):.0f}$); sigma check {chk[0]} points, max difference {chk[1]:.1e}")
print("  lost:", ", ".join(lost), "| journal:", json.dumps({k: v for k, v in j.n.items() if k != "lock_state"}))
if a.out:
    pd.DataFrame([{**e, "pnl": {s["key"]: s["pnl"] for s in j.settles}.get(e["key"])} for e in j.entries]).to_pickle(a.out)
