"""Run "Заявки заранее" (pmbot/bot/restbids.py, reports/168).

  live:   python scripts/run_restbids.py --config config/restbids_live.toml --live     (REAL MONEY: 5-share test)
  paper:  the same config with --paper: no keys, no orders, its own journal and state (".paper" is added to both)

Stop with Ctrl+C / SIGTERM or the kill file STOP: the bids are pulled at once, positions are held to the result.
"""
import argparse
import asyncio
import dataclasses
import logging
import os
import signal
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot.bot.journal import Journal  # noqa: E402
from pmbot.bot.restbids import RestBids, load_config  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config/restbids_live.toml")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--live", action="store_true", help="REAL MONEY (execution.mode = 'live' + the env gates of pmbot/bot/live.py)")
    g.add_argument("--paper", action="store_true", help="run a live config without orders")
    ap.add_argument("--minutes", type=float, default=None)
    args = ap.parse_args()
    cfg = load_config(args.config, live_flag=args.live or args.paper)
    if args.paper:
        cfg = dataclasses.replace(cfg, mode="paper", journal_dir=cfg.journal_dir + ".paper", state_file=cfg.state_file + ".paper")
    run_dir = os.path.join(cfg.journal_dir, time.strftime("%Y%m%d-%H%M%S"))
    alerts = None
    if cfg.mode == "live":
        from pmbot.bot.alerts import TelegramAlerts
        alerts = TelegramAlerts(prefix="restbids-live", config_path=args.config, mode="live")
    journal = Journal(run_dir, alerts=alerts)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(os.path.join(run_dir, "bot.log"))])
    for n in ("websockets", "httpx"):
        logging.getLogger(n).setLevel(logging.WARNING)

    async def runner():
        bot = RestBids(cfg, journal)
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, lambda: setattr(bot, "_stop", True))
        if args.minutes:
            loop.call_later(args.minutes * 60, lambda: setattr(bot, "_stop", True))
        await bot.run()

    logging.info("restbids (%s) journal=%s", cfg.mode, run_dir)
    try:
        asyncio.run(runner())
    except Exception as e:
        journal.log("kill", mode=cfg.mode, reason=f"{type(e).__name__}: {str(e)[:300]}")
        raise
    finally:
        time.sleep(1.0 if alerts else 0.0)          # the alert thread sends the last message
        journal.close()


if __name__ == "__main__":
    main()
