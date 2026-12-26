"""Run "Ловушки" (pmbot/bot/traps.py, reports/174): far bids in quiet markets.

  paper:  python scripts/run_traps.py --config config/traps.toml                      (no keys, no orders)
  live:   python scripts/run_traps.py --config config/traps_live.toml --live          (REAL MONEY)
  games:  the same with config/traps_games.toml (paper) and config/traps_games_live.toml --live (REAL MONEY)
  during a game (reports/177): config/traps_ingame.toml (paper) and config/traps_ingame_live.toml --live (REAL MONEY)
  the second ladder during games (reports/195): config/traps_mid_live.toml --live (REAL MONEY)
  the third ladder during games (reports/196): config/traps_top_live.toml --live (REAL MONEY)
  the short Up / Down markets of thin coins and commodities (reports/182): config/traps_updown_live.toml --live (REAL MONEY)
  the other kinds of markets in their last week (reports/183): config/traps_wide_live.toml --live (REAL MONEY)
  "No" in the daily temperature markets (reports/208): config/traps_weather_live.toml --live (REAL MONEY)

Stop with Ctrl+C / SIGTERM: every order of the bot is pulled, open positions stay in the state file and are sold after the next start.
The kill file STOP pulls the bids and keeps selling what was bought.
"""
import argparse
import asyncio
import logging
import os
import signal
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot.bot.journal import Journal  # noqa: E402
from pmbot.bot.traps import Traps, load_config, name_of  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config/traps.toml")
    ap.add_argument("--live", action="store_true", help="REAL MONEY (execution.mode = 'live' + the env gates of pmbot/bot/live.py)")
    ap.add_argument("--minutes", type=float, default=None)
    args = ap.parse_args()
    cfg = load_config(args.config, live_flag=args.live)
    run_dir = os.path.join(cfg.journal_dir, time.strftime("%Y%m%d-%H%M%S"))
    alerts = None
    if cfg.mode == "live":
        from pmbot.bot.alerts import TelegramAlerts
        name = "traps-live" if cfg.traps.what == "quiet" else f"traps-{name_of(cfg.traps)}-live"
        alerts = TelegramAlerts(prefix=name, config_path=args.config, mode="live")
    journal = Journal(run_dir, alerts=alerts)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(os.path.join(run_dir, "bot.log"))])
    for n in ("websockets", "httpx"):
        logging.getLogger(n).setLevel(logging.WARNING)

    async def runner():
        bot = Traps(cfg, journal)
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, lambda: setattr(bot, "_stop", True))
        if args.minutes:
            loop.call_later(args.minutes * 60, lambda: setattr(bot, "_stop", True))
        await bot.run()

    logging.info("traps (%s) journal=%s", cfg.mode, run_dir)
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
