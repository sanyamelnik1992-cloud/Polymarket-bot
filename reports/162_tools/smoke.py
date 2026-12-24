"""A rehearsal of the daily bot on the REAL public feeds (Gamma, order books, Binance) without keys and without orders: the live order path with a fake
exchange that only records what would be sent. The zone is opened (the bot itself allows only the last 2 h) and the margin is dropped, so that it has
something to decide at any time of the day: the purchases mean nothing, the plumbing is what is checked.

  python reports/162_tools/smoke.py [SECONDS] [--margin X]"""
import asyncio
import json
import os
import sys
import tempfile
import time
from collections import Counter
from types import SimpleNamespace

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
sys.path.insert(0, ROOT)
from pmbot.bot import daily as D  # noqa: E402
from pmbot.bot import lock  # noqa: E402


class Journal:
    def __init__(self):
        self.ev = []

    def log(self, kind, **kw):
        self.ev.append((kind, kw))


class Recorder:
    """The SDK client's two calls. Nothing is signed, nothing leaves this process."""
    def __init__(self):
        self.sent = []

    async def create_market_order(self, **p):
        await asyncio.sleep(0.03)
        return p

    async def post_order(self, o):
        self.sent.append(o)
        await asyncio.sleep(0.2)
        usd, px = float(o["amount"]), float(o["max_price"])
        return SimpleNamespace(ok=True, making_amount=f"{usd:.2f}", taking_amount=f"{usd / px:.4f}", status="matched", order_id="smoke")


async def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    seconds = float(args[0]) if args else 90
    margin = float(sys.argv[sys.argv.index("--margin") + 1]) if "--margin" in sys.argv else -0.03
    tmp = tempfile.mkdtemp()
    cfg = lock.load_lock_config(os.path.join(ROOT, "config", "daily_live.toml"), overrides={"risk": {
        "state_file": os.path.join(tmp, "own", "risk.json"), "kill_file": os.path.join(tmp, "STOP"),
        "capital_since": time.strftime("%Y-%m-%d", time.gmtime())}})
    cfg.lock.rel_lo, cfg.lock.day_edge, cfg.lock.min_sigma_s = -86000.0, margin, 30.0
    j, client = Journal(), Recorder()
    broker = D.DailyLiveTaker(cfg.risk.max_usd_per_entry, j)
    broker.b.client = client

    async def nothing(*a, **k):
        return True
    broker.start = nothing
    bot = D.DailyBot(cfg, j, broker=broker)
    asyncio.get_running_loop().call_later(seconds, lambda: setattr(bot, "_stop", True))
    t0 = time.time()
    await bot.run()
    print(f"ran {time.time() - t0:.1f} s; events:", dict(Counter(k for k, _ in j.ev)))
    print("event lists:", len([1 for k, _ in j.ev if k == "day_event"]), "| markets known:", len(bot.meta), "| books followed:", len(bot.st.windows),
          "| books filled:", sum(1 for b in bot.st.books.values() if b.asks or b.bids))
    print("sigma bp/s:", {a: round(1e4 * (bot.sigma(a) or 0), 3) for a in cfg.lock.assets}, "| Binance age ms:",
          {a: D.now_ms() - bot.st.prices[a].bn_last_rx for a in cfg.lock.assets})
    print("why now:", dict(Counter(bot.last_why.values()).most_common(8)))
    for k, kw in j.ev:
        if k in ("lock_entry", "order_suppressed", "error", "order_error", "window_blocked", "lock_miss", "budget_error"):
            print(k, json.dumps({x: kw.get(x) for x in ("key", "side", "S", "z", "fair", "ask", "limit", "price", "shares", "verified_ask", "risk_ms", "prepare_ms",
                                                         "ms", "queue_ms", "budget_room", "reason", "error") if x in kw}))
    print("orders recorded:", len(client.sent), client.sent[:2])
    st = json.load(open(cfg.risk.state_file))
    print("state:", {k: (len(v) if isinstance(v, (dict, list)) else v) for k, v in st.items()}, "| room left:",
          round(bot._budget(bot._risk_snapshot(), [], bot.today()).room, 2))


if __name__ == "__main__":
    asyncio.run(main())
