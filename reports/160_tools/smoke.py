"""reports/160: a live rehearsal of the paper configs on Pyth where there are no exchange keys (Pyth needs the CLOB credentials of the server).

  python reports/160_tools/smoke.py warm OUT                      once: the last hour of Binance 1 s closes + the published strikes -> OUT/warm.json
  python reports/160_tools/smoke.py CONFIG UNTIL_EPOCH OUT [cold] one bot until that moment; "cold" = nothing known at the start

Real: the bot's own code, Polymarket books, windows and published strikes (Gamma), Binance. Played: the Pyth socket, by the Binance mid once a
second. So it tests the code (offsets, strikes, decisions, orders, settlement), NOT the accuracy of Pyth. Paper configs only, no keys, no orders.
The paper state file and the journal go to OUT, never to data/."""
import asyncio
import functools
import json
import logging
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from pmbot.bot import feeds, lock  # noqa: E402
from pmbot.bot.journal import Journal  # noqa: E402
from pmbot.gamma import fetch_strike, get_json, slug_for  # noqa: E402
from pmbot.lockmodel import ClSigma, HourSigma  # noqa: E402
from pmbot.pythref import PYTH_COINS, PythRef  # noqa: E402

KLINES = "https://data-api.binance.vision/api/v3/klines"


def klines(coin, t0, t1):
    out, t = {}, t0
    while t < t1:
        rows = get_json(KLINES, {"symbol": coin.upper() + "USDT", "interval": "1s", "startTime": t * 1000, "limit": 1000})
        if not rows:
            break
        out.update((int(r[0]) // 1000, float(r[4])) for r in rows)
        t = max(out) + 1
    return out


def warm(cache):
    """What a bot that has run for an hour knows: the offsets, the volatility, the last prints."""
    now = int(time.time())
    with ThreadPoolExecutor(6) as ex:
        closes = dict(zip(PYTH_COINS, ex.map(lambda a: klines(a, now - 3900, now), PYTH_COINS)))
    starts = [now // 300 * 300 - 300 * k for k in range(7, -1, -1)]
    jobs = [(a, T) for a in PYTH_COINS for T in starts]
    with ThreadPoolExecutor(8) as ex:
        strikes = dict(zip(jobs, ex.map(lambda x: fetch_strike(slug_for(x[0], x[1], "5m"), 7), jobs)))
    ref, d = PythRef(PYTH_COINS), {"sigma": {}, "hsigma": {}, "kl": {}}
    for a in PYTH_COINS:
        kl, i = closes[a], min(closes[a])
        for T in starts:
            while i <= min(T + 3, max(kl)):
                if i in kl:
                    ref.on_print(a, i, kl[i])
                i += 1
            if strikes[(a, T)]:
                print(a, T, ref.on_strike(a, T, strikes[(a, T)]), flush=True)
        s, h = ClSigma(), HourSigma(3600)
        for t in sorted(kl):
            s.on_print(t, kl[t])
            h.on_print(t, kl[t])
        d["sigma"][a] = {"num": s.num, "den": s.den, "n": s.n, "last_sec": s.last_sec, "last_v": s.last_v, "saved": time.time(),
                         "gap_s": lock.SIGMA_GAP_S}
        d["hsigma"][a] = {**h.to_dict(), "saved": time.time()}
        d["kl"][a] = {str(t): v for t, v in kl.items() if t > now - 130}
    d["pyth"] = ref.to_dict()
    with open(cache, "w") as f:
        json.dump(d, f)


class Stream:
    """The keyless Pyth subscription of PolyBolt as feeds.pyth_feed reads it: a snapshot, then one print a second 0.18 s after its stamp."""

    def __init__(self, bot, kl):
        self.bot, self.kl = bot, kl

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def __aiter__(self):
        def ts(s):
            return datetime.fromtimestamp(s, timezone.utc)
        for a in self.bot.ref.assets:
            data = [NS(value=v, timestamp=ts(int(s))) for s, v in sorted((self.kl.get(a) or {}).items(), key=lambda x: int(x[0]))]
            yield NS(type="snapshot", topic="prices.crypto", payload=NS(symbol=a + "usd", source="pyth", data=data))
        while True:
            t = time.time()
            s = int(t) + 1
            await asyncio.sleep(s + 0.18 - t)
            for a in self.bot.ref.assets:
                m = self.bot.st.prices[a].bn_mid()
                if m:
                    yield NS(type="update", topic="prices.crypto", payload=NS(symbol=a + "usd", source="pyth", value=m, timestamp=ts(s)))


def main():
    cfg_path, until, out, cold = sys.argv[1], float(sys.argv[2]), sys.argv[3], "cold" in sys.argv
    os.environ.pop(feeds.CHAINLINK_KEY_ENV, None)
    name = os.path.basename(cfg_path)[:-5] + ("_cold" if cold else "")
    state = os.path.join(out, name + ".json")
    cfg = lock.load_lock_config(cfg_path, overrides={"journal_dir": out, "risk": {"state_file": state, "kill_file": ""}})
    assert cfg.execution.mode == "paper"
    d = {"kl": {}}
    if not cold:
        with open(os.path.join(out, "warm.json")) as f:
            d = json.load(f)
        with open(state, "w") as f:
            json.dump({k: d[k] for k in ("sigma", "hsigma", "pyth")}, f)
    run = os.path.join(out, "j-" + name)
    j = Journal(run)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", filename=os.path.join(run, "bot.log"))
    logging.getLogger("httpx").setLevel(logging.WARNING)
    bot = lock.LockBot(cfg, j)
    assert bot.feed == "pyth"

    async def subscribe(specs):
        assert specs[0].provider == "pyth" and "hypeusd" not in specs[0].symbols
        return Stream(bot, d["kl"])

    lock.pyth_feed = functools.partial(feeds.pyth_feed, client=NS(subscribe=subscribe))

    async def go():
        asyncio.get_running_loop().call_later(max(1, until - time.time()), lambda: setattr(bot, "_stop", True))
        await bot.run()

    asyncio.run(go())
    j.close()


if __name__ == "__main__":
    if sys.argv[1] == "warm":
        os.makedirs(sys.argv[2], exist_ok=True)
        warm(os.path.join(sys.argv[2], "warm.json"))
    else:
        main()
