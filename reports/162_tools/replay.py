"""The PRODUCTION daily bot (pmbot/bot/daily.py, its config files, the order path and the money limits) on the 48 tape days of reports/161: every public
purchase of the last 2 h is shown to the bot as the ask of its market for one moment, with the Binance price LAG seconds earlier; the bot decides, buys
(paper taker, or --live: the live order path with a fake exchange that fills at that ask) and is settled by the Binance close. An upper bound: we are
always first. Nothing is sent anywhere.

  python reports/162_tools/replay.py KLINES_DIR K1S_DIR FAIR_PKL [--live] [--sigma1s] [--shares N] [--open USD]
     KLINES_DIR, K1S_DIR: reports/161_tools/dl.py (minute klines, 1 s closes); FAIR_PKL: reports/161_tools/fair.py (no wallets in it)"""
import argparse
import asyncio
import datetime
import json
import logging
import os
import sys
import tempfile
import time
from collections import defaultdict
from types import SimpleNamespace

import numpy as np
import pandas as pd

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
sys.path[:0] = [ROOT, os.path.join(ROOT, "reports", "161_tools")]
import hist  # noqa: E402
from pmbot.bot import daily as D  # noqa: E402
from pmbot.bot import lock  # noqa: E402
from pmbot.bot.above import AbovePaperTaker  # noqa: E402
from pmbot.bot.state import Book  # noqa: E402

LAG = 4
COINS = {"bit": ("btc", "BTCUSDT"), "eth": ("eth", "ETHUSDT"), "sol": ("sol", "SOLUSDT"), "xrp": ("xrp", "XRPUSDT")}
CLOCK = [0.0]


class Journal:
    def __init__(self):
        self.n, self.settles, self.entries, self.stops = defaultdict(int), [], [], []

    def log(self, kind, **kw):
        self.n[kind] += 1
        {"settle": self.settles, "lock_entry": self.entries, "capital_stop": self.stops}.get(kind, []).append(kw)


class FakeExchange:
    """Fills a FAK budget completely at the ask shown now."""
    ask = None

    async def create_market_order(self, **p):
        return p

    async def post_order(self, o):
        usd = float(o["amount"])
        return SimpleNamespace(ok=True, making_amount=f"{usd:.2f}", taking_amount=f"{usd / self.ask:.4f}", status="matched", order_id="replay")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("klines"), ap.add_argument("k1s"), ap.add_argument("fair")
    ap.add_argument("--live", action="store_true"), ap.add_argument("--sigma1s", action="store_true")
    ap.add_argument("--shares", type=int), ap.add_argument("--open", type=float), ap.add_argument("--config", default="daily.toml")
    ap.add_argument("--set", action="append", default=[], help="[lock] key=value for a what-if run, e.g. day_p_min=0.995")
    ap.add_argument("--since", default="2026-11-05", help="capital_since of a --live run: the first day of the tape")
    a = ap.parse_args()
    logging.disable(logging.CRITICAL)
    hist.dl = a.klines
    d = pd.read_pickle(a.fair).sort_values("t", kind="stable")
    d = d[(d.p <= 0.99) & (d.p >= 0.5) & (d.tau > 60)]
    ends = sorted(d.E.unique())
    minute = {c: hist.load(sym) for c, sym in COINS.values()}
    time.time = lambda: CLOCK[0]
    lock.PEER_FUSE = True
    tmp = tempfile.mkdtemp()
    over = {"risk": {"state_file": os.path.join(tmp, "own", "risk.json"), "kill_file": ""}, "lock": {}}
    if a.live:
        over["risk"]["capital_since"] = a.since
    if a.shares:
        over["lock"]["shares"] = a.shares
    for kv in a.set:
        k, v = kv.split("=")
        over["lock"][k] = json.loads(v)
    if a.open:
        over["risk"]["max_open_usd"] = a.open
        if a.live:
            over["risk"]["peer_open_limit"] = a.open
    cfg = lock.load_lock_config(os.path.join(ROOT, "config", "daily_live.toml" if a.live else a.config), overrides=over)
    d = d[d.p >= (cfg.lock.day_fav_min or 0.95)]
    j = Journal()
    CLOCK[0] = float(ends[0] - 7200)
    bot = D.DailyBot(cfg, j, broker=None if a.live else AbovePaperTaker(None, exec_ms=0))
    fake = FakeExchange()
    if a.live:
        bot.broker.b.client = fake
        bot._check_history()
    else:
        bot.broker.st = bot.st
    ex0 = bot.broker.exec_ms if hasattr(bot.broker, "exec_ms") else None
    assert ex0 in (0, None)

    async def day(E, g):
        date = datetime.datetime.fromtimestamp(E, datetime.timezone.utc).date()
        sec = {}
        for c, sym in COINS.values():
            x = np.load(os.path.join(a.k1s, f"{sym}-{date}.npy"))
            v = np.full(11100, np.nan)
            i = (x[:, 0] - (E - 11000)).astype(int)
            ok = (i >= 0) & (i < len(v))
            v[i[ok]] = x[ok, 1]
            r = np.diff(np.log(v), prepend=np.nan)
            sec[c] = v, np.cumsum(np.where(np.isfinite(r), r * r, 0.0)), np.cumsum(np.isfinite(r))
        for w in list(bot.st.windows):
            bot.st.drop_window(w)
        for q in g.itertuples():
            c = COINS[q.coin][0]
            key = D.day_key(q.kind, c, q.lo if q.kind == "above" or q.lo > 0 else 0.0, q.hi, E - D.DAY)
            if key not in bot.st.windows:
                bot.st.add_window(D.DayWindow(asset=c, start=E - D.DAY, slug="s", condition_id=q.cid, token_up="y" + key, token_down="n" + key, end=E,
                                              tick=0.001, market=q.kind, lo=q.lo if q.lo > 0 else 0.0, hi=q.hi))
            w = bot.st.windows[key]
            CLOCK[0], now = float(q.t), q.t * 1000
            v, cs, cn = sec[c]
            i = q.t - LAG - (E - 11000)
            px = bot.st.prices[c]
            px.bn_hist.clear()
            for b in range(8, -1, -1):
                if np.isfinite(v[i - b]):
                    px.bn_hist.append((now - b * 1000, float(v[i - b])))
            px.bn_last_rx = now
            t0, closes = minute[c]
            m = (q.t - LAG - t0) // 60 - 1                       # the last closed minute
            x = [float(z) for z in closes[m - 360:m + 1] if np.isfinite(z)]
            bot.slow[c] = (max(D.minute_sigma(x), D.LAST_HOUR_K * D.minute_sigma(x[-61:], min_returns=50)), float(q.t))
            s1 = float(np.sqrt((cs[i] - cs[i - 3600]) / max(cn[i] - cn[i - 3600], 1))) if a.sigma1s else 0.0
            bot.hsig[c] = SimpleNamespace(sigma=lambda n, s1=s1: s1, last_sec=None)
            token = w.token_up if q.out == "Yes" else w.token_down
            bot.st.books[token] = Book(asks={q.p: max(q.sz, 10 * cfg.lock.shares)})
            bot.st.feed_alive["clob"][c] = now
            fake.ask = q.p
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
            _, c, lo, hi, _ = D.parse_day_key(key)
            t0, closes = minute[c]
            close = float(closes[(E - 60 - t0) // 60])
            market = D.parse_day_key(key)[0]
            bot._provisional_close(key, close)
            bot._settle(key, "Up" if D.is_yes(market, close, lo, hi) else "Down")
        return spent

    async def run():
        return [await day(E, d[d.E == E]) for E in ends]
    spent = asyncio.run(run())
    pnl = [s["pnl"] for s in j.settles]
    by_day = bot.risk["realized_by_day"]
    lost = [s["key"] for s in j.settles if s["pnl"] < 0]
    print(f"{'live path' if a.live else 'paper'}: {len(ends)} days, {len(pnl)} trades ({len(pnl) / len(ends) * 30:.0f} a month), lost {len(lost)}, "
          f"{sum(pnl):+.2f}$ ({sum(pnl) / len(ends) * 30:+.1f}$ a month), worst day {min(by_day.values(), default=0):+.1f}$, "
          f"in the market {np.mean(spent):.0f}$ a day (max {max(spent):.0f}$)")
    print("lost:", ", ".join(lost), "| journal:", json.dumps({k: v for k, v in j.n.items() if k not in ("lock_state",)}))
    by = defaultdict(lambda: [0, 0, 0.0])
    for s in j.settles:
        m, c = D.parse_day_key(s["key"])[:2]
        for k in (m, c, "p < 0.95" if s.get("cost", 0) / max(s.get("up", 0) + s.get("down", 0), 1e-9) < 0.9495 else "p >= 0.95"):
            by[k][0] += 1
            by[k][1] += s["pnl"] < 0
            by[k][2] += s["pnl"]
    print("  ".join(f"{k}: {n} / {ls} lost / {p:+.2f}$" for k, (n, ls, p) in sorted(by.items())))


if __name__ == "__main__":
    main()
