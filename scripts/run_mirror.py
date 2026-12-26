#!/usr/bin/env python3
"""Real money behind a paper bot (pmbot/bot/mirror.py, reports/190): buys what the paper bot has just bought, with limits of its own.

  live:   python scripts/run_mirror.py --config config/dips_live.toml --live     (REAL MONEY)
  paper:  the same config with --paper: no keys, no orders, the real books; its own journal and state (".paper" is added to both)

Stop with Ctrl+C / SIGTERM: an order on its way gets its answer, what is held stays in the state file. The kill file STOP: no purchase and no sale."""
import argparse
import asyncio
import dataclasses
import logging
import os
import signal
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot.bot.journal import Journal                          # noqa: E402
from pmbot.bot.mirror import Mirror, load_config               # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--live", action="store_true", help="REAL MONEY (execution.mode = 'live' + the env gates of pmbot/bot/live.py)")
    g.add_argument("--paper", action="store_true", help="run a live config without orders")
    ap.add_argument("--seconds", type=float)
    a = ap.parse_args()
    cfg = load_config(a.config, live_flag=a.live or a.paper)
    if a.paper:
        cfg = dataclasses.replace(cfg, mode="paper", journal_dir=cfg.journal_dir + ".paper", state_file=cfg.state_file + ".paper")
    run_dir, alerts = os.path.join(cfg.journal_dir, time.strftime("%Y%m%d-%H%M%S")), None
    if cfg.mode == "live":
        from pmbot.bot.alerts import TelegramAlerts
        alerts = TelegramAlerts(prefix="mirror-live", config_path=a.config, mode="live")
    journal = Journal(run_dir, alerts=alerts)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(os.path.join(run_dir, "bot.log"))])
    logging.getLogger("httpx").setLevel(logging.WARNING)

    async def go():
        bot = Mirror(cfg, journal)
        for sig in (signal.SIGINT, signal.SIGTERM):
            asyncio.get_running_loop().add_signal_handler(sig, bot.stop.set)
        await bot.run(a.seconds)

    logging.info("mirror (%s) of %s, journal %s", cfg.mode, cfg.mirror.dir, run_dir)
    try:
        asyncio.run(go())
    except Exception as e:
        journal.log("kill", mode=cfg.mode, reason=f"{type(e).__name__}: {str(e)[:300]}")
        raise
    finally:
        time.sleep(1.0 if alerts else 0.0)                     # the alert thread sends the last message
        journal.close()


if __name__ == "__main__":
    main()
