"""reports/165: the hourly loop of the paper log pmbot/gpuidx.py (no orders, no keys; public data of api.perpetuals.polymarket.com).

    python scripts/run_gpu_index.py config/gpu_index.toml [--once]

out_dir: state.json, rows.csv (raw hourly values, stays on the server), trades.csv, summary.txt, status.json (the /status note)."""
import json
import logging
import os
import signal
import sys
import threading
import time
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from pmbot import gpuidx as G                # noqa: E402

log = logging.getLogger("gpuidx")
API = "https://api.perpetuals.polymarket.com/v1/info/"
UA = {"User-Agent": "Mozilla/5.0 (compatible; pmbot)"}
STOP = threading.Event()


def get(path, tries=5):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(API + path, headers=UA), timeout=20) as r:
                d = json.load(r)
            return d["data"] if isinstance(d, dict) and "data" in d else d
        except Exception as e:  # noqa: BLE001 - any failure is tried again, then the hour is skipped for this market
            log.warning("%s: %s", path.split("?")[0], type(e).__name__)
            if STOP.wait(3 * (i + 1)):
                return None
    return None


def levels(side):
    return [(float(x["price"]), float(x["quantity"])) if isinstance(x, dict) else (float(x[0]), float(x[1])) for x in side]


def fetch(cfg, st, now):
    out = {}
    tk = {x["symbol"].split("-")[0]: x for x in get("tickers") or []}
    for s, i in cfg.chips.items():
        x, b = tk.get(s), get(f"book?instrument_id={i}")
        if not x or not b or not b.get("bids") or not b.get("asks"):
            continue
        t0 = int(((st["chips"].get(s) or {}).get("fund_t", now - 7200)) * 1000)
        f = get(f"funding?instrument_id={i}&start_timestamp={t0}&end_timestamp={int(now * 1000)}") or []
        out[s] = dict(index=float(x["index_price"]), mark=float(x["mark_price"]), oi=float(x.get("open_interest") or 0), bids=levels(b["bids"]), asks=levels(b["asks"]),
                      funding=[(r["timestamp"] / 1000, float(r["funding_rate"])) for r in f])
    return out


def run_once(cfg, st):
    now = time.time()
    data = fetch(cfg, st, now)
    trades = G.step(cfg, st, now, data)
    p = lambda f: os.path.join(cfg.out_dir, f)  # noqa: E731
    with open(p("rows.csv"), "a") as f:
        for s, d in data.items():
            c = st["chips"][s]
            f.write(f"{int(now)},{s},{d['index']},{d['mark']},{d['bids'][0][0]},{d['asks'][0][0]},{G.impact(d['bids'], 1000)},{G.impact(d['asks'], 1000)},{d['oi']},{c['pos']},{c['eq']:.6f}\n")
    if trades:
        with open(p("trades.csv"), "a") as f:
            for t in trades:
                f.write(",".join(str(v) for v in t) + "\n")
    G.save_json(p("state.json"), st)
    with open(p("summary.txt"), "w") as f:
        f.write(G.summary(cfg, st, now))
    G.save_json(p("status.json"), {"t": now, "note": G.note(cfg, st, now)})
    log.info("%s", G.note(cfg, st, now))


def main(argv):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = G.load_cfg(argv[0])
    os.makedirs(cfg.out_dir, exist_ok=True)
    sf = os.path.join(cfg.out_dir, "state.json")
    st = json.load(open(sf)) if os.path.exists(sf) else G.new_state()
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *_: STOP.set())
    while not STOP.is_set():
        if "--once" not in argv and STOP.wait((cfg.minute * 60 - time.time() % 3600) % 3600):
            break
        try:
            run_once(cfg, st)
        except Exception:  # noqa: BLE001 - a bad answer costs one hour, never the log
            log.exception("step")
        if "--once" in argv or STOP.wait(60):
            break


if __name__ == "__main__":
    main(sys.argv[1:])
