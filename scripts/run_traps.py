"""Run "Ловушки" (pmbot/bot/traps.py, reports/174): far bids in quiet markets.

  paper:  python scripts/run_traps.py --config config/traps.toml                      (no keys, no orders)
  live:   python scripts/run_traps.py --config config/traps_live.toml --live          (REAL MONEY)
  games:  the same with config/traps_games.toml (paper) and config/traps_games_live.toml --live (REAL MONEY)
  play:   config/traps_play.toml (paper): bids of 5 and 10 cents in games that are being played (pmbot/bot/traps_play.py, reports/177)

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
import tomllib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot.bot.journal import Journal  # noqa: E402
from pmbot.bot import traps, traps_play  # noqa: E402


def kind(path):
    """[traps] what = "quiet" | "games" | "play" -> (the word, the bot, its loader)."""
    with open(path, "rb") as f:
        what = (tomllib.load(f).get("traps") or {}).get("what", "quiet")
    return (what, traps_play.PlayTraps, traps_play.load_config) if what == "play" else (what, traps.Traps, traps.load_config)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config/traps.toml")
    ap.add_argument("--live", action="store_true", help="REAL MONEY (execution.mode = 'live' + the env gates of pmbot/bot/live.py)")
    ap.add_argument("--minutes", type=float, default=None)
    args = ap.parse_args()
    what, bot_class, load_config = kind(args.config)
    cfg = load_config(args.config, live_flag=args.live)
    run_dir = os.path.join(cfg.journal_dir, time.strftime("%Y%m%d-%H%M%S"))
    alerts = None
    if cfg.mode == "live":
        from pmbot.bot.alerts import TelegramAlerts
        alerts = TelegramAlerts(prefix="traps-live" if what == "quiet" else f"traps-{what}-live", config_path=args.config, mode="live")
    journal = Journal(run_dir, alerts=alerts)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(os.path.join(run_dir, "bot.log"))])
    for n in ("websockets", "httpx"):
        logging.getLogger(n).setLevel(logging.WARNING)

    async def runner():
        bot = bot_class(cfg, journal)
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, lambda: setattr(bot, "_stop", True))
        if args.minutes:
            loop.call_later(args.minutes * 60, lambda: setattr(bot, "_stop", True))
        await bot.run()

    logging.info("traps %s (%s) journal=%s", what, cfg.mode, run_dir)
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
