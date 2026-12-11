"""Weather race recorder (reports/130): NO orders, no keys, public data only.

  python scripts/record_wx_race.py [--out data/wxrace] [--minutes N]

When does each METAR first appear in each allowed source (AWC API, NOAA tgftp files, NWS API), and what does the "No" book of a
dead temperature bucket look like then and for five minutes after. Files: OUT/YYYYmmdd.jsonl, status.json, summary.txt / summary.json
(pmbot/weather/race.py and race_summary.py describe the rows and the three gates of reports/129 section 5.3).
"""
import argparse
import logging
import os
import signal
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot.weather.race import DEFAULT_SOURCES, Recorder  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/wxrace")
    ap.add_argument("--minutes", type=float, default=None, help="stop after N minutes (a test run)")
    ap.add_argument("--sources", default=",".join(DEFAULT_SOURCES), help="comma list of awc, tgftp, iem (iem is 5-10 min behind AWC)")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    rec = Recorder(a.out, sources=[x for x in a.sources.split(",") if x])
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: setattr(rec, "stop", True))
    rec.run(a.minutes)


if __name__ == "__main__":
    main()
