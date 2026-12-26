"""The purchases of a paper bot as lines of a file, for the process that repeats them with real money (pmbot/bot/mirror.py, reports/190).

The paper bot has no keys and does not know whether anybody reads the file; a fault here must never cost it a purchase, so note_buy never raises."""
import json
import logging
import math
import os

log = logging.getLogger("buys")
FILE = "buys.jsonl"


def note_buy(out_dir, **kw):
    """One line per purchase, written right after it (keys: read_buy)."""
    try:
        with open(os.path.join(out_dir, FILE), "a", encoding="utf-8") as f:
            f.write(json.dumps(kw, separators=(",", ":"), ensure_ascii=False) + "\n")
    except Exception as e:  # noqa: BLE001
        log.warning("%s: %s %s", FILE, type(e).__name__, e)


def read_buy(line):
    """A line -> the purchase, ValueError when anything in it cannot be right.

    t time, id name of the purchase, g its group, ev event, cid / tok market and token, s 0 or 1 = which outcome, out its name, q the question, ask the best price at which the paper
    bot bought, cap the highest one its rule still allows, rate the fee rate, nr a market of the exchange's second (neg-risk) contract, tgt sell to any bid from this price on (None = never),
    end when the market is due; not every bot knows them: bid the best bid at that moment, ap how far the two old trades behind its value were apart"""
    try:
        r = json.loads(line)
        x = {k: str(r[k]) for k in ("id", "g", "ev", "cid", "tok", "out", "q")}
        x.update(t=float(r["t"]), s=int(r["s"]), ask=float(r["ask"]), cap=float(r["cap"]), rate=float(r["rate"]), nr=bool(r["nr"]), end=float(r.get("end") or 0),
                 **{k: None if r.get(k) is None else float(r[k]) for k in ("tgt", "bid", "ap")})
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError(f"bad line: {type(e).__name__} {e}") from None
    if not all(math.isfinite(x[k]) for k in ("t", "ask", "cap", "rate", "end")) or not 0 < x["ask"] <= x["cap"] + 1e-4 or not x["cap"] < 1 or x["s"] not in (0, 1) or not 0 <= x["rate"] <= 0.1 \
            or any(x[k] is not None and not 0 <= x[k] < 1 for k in ("bid", "ap")) or not all(x[k] for k in ("id", "g", "ev", "cid")) or not x["tok"].isdecimal() or (x["tgt"] is not None and not x["cap"] < x["tgt"] < 1):
        raise ValueError("bad numbers")
    return x
