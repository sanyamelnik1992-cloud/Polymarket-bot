"""Record scheduled releases (reports/119): Polymarket books and trades of the configured events around the release time, and
when the number is visible at its publisher. No orders, no keys. Waits for each release of the config, records it, writes the
summary, and exits after the last one (a restart in the middle of a recording appends to the same file).

    python scripts/record_release.py config/release_rec.toml
"""
import argparse
import asyncio
import gzip
import json
import logging
import os
import signal
import sys
import time

import httpx
import websockets

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot import release as R                      # noqa: E402
from pmbot.config import GAMMA, WS_CLOB_MARKET     # noqa: E402

log = logging.getLogger("release")
DATA_API = "https://data-api.polymarket.com/v2/trades"


def now_ms():
    return time.time() * 1000.0


class Writer:
    """Plain JSONL while recording (appended by a restart; gzip only in `pack` at the end: a killed gzip member followed by an appended
    one cannot be read past the cut), flushed every second so a kill loses at most ~1 s."""

    def __init__(self, path):
        cut = False
        try:
            with open(path, "rb") as f:
                f.seek(0, os.SEEK_END)
                if f.tell():
                    f.seek(-1, os.SEEK_END)
                    cut = f.read(1) != b"\n"                  # the last line was cut by a kill: start ours on a new line
        except OSError:
            pass
        self.f = open(path, "a")
        if cut:
            self.f.write("\n")
        self.dirty = False

    def write(self, rec):
        self.f.write(json.dumps(rec, separators=(",", ":")) + "\n")
        self.dirty = True

    def flush(self):
        if self.dirty:
            self.f.flush()
            self.dirty = False

    def close(self):
        self.f.close()


async def resolve_markets(client, slugs):
    """Gamma events -> [{"slug", "markets": [{"label", "q", "cid", "yes", "no", "tick", "fee_rate"}]}]."""
    out = []
    for slug in slugs:
        for attempt in range(5):
            try:
                r = await client.get(f"{GAMMA}/events", params={"slug": slug}, timeout=20)
                evs = r.json() if r.status_code == 200 else []
                break
            except (httpx.HTTPError, ValueError) as e:
                log.warning("gamma %s: %s", slug, e)
                evs = []
                await asyncio.sleep(3 * (attempt + 1))
        if not evs:
            log.warning("event %s not found", slug)
            continue
        e = evs[0]
        mk = []
        for m in e.get("markets") or []:
            try:
                toks = json.loads(m["clobTokenIds"]) if isinstance(m.get("clobTokenIds"), str) else m.get("clobTokenIds")
                outs = json.loads(m["outcomes"]) if isinstance(m.get("outcomes"), str) else m.get("outcomes")
            except (ValueError, KeyError):
                continue
            if not toks or len(toks) != 2 or [o.lower() for o in outs] != ["yes", "no"]:
                continue
            fs = m.get("feeSchedule") or {}
            mk.append({"label": m.get("groupItemTitle") or m.get("question"), "q": m.get("question"), "cid": m.get("conditionId"),
                       "yes": toks[0], "no": toks[1], "tick": float(m.get("orderPriceMinTickSize") or 0.01),
                       "fee_rate": float(fs.get("rate") or 0.0)})
        out.append({"slug": slug, "title": e.get("title"), "markets": mk})
    return out


async def book_socket(tokens, w, books, stop, name):
    """One market socket for a set of tokens: a "b" record whenever a token's top 5 changes, "tr" for every trade."""
    last = {}
    while not stop.is_set():
        try:
            async with websockets.connect(WS_CLOB_MARKET, open_timeout=15, max_size=2 ** 24, ping_interval=None,
                                          max_queue=None, compression=None) as ws:
                await ws.send(json.dumps({"assets_ids": sorted(tokens), "type": "market"}))
                w.write({"k": "sys", "t": now_ms(), "msg": "connected", "sock": name, "n": len(tokens)})
                pinger = asyncio.create_task(_ping(ws))
                try:
                    while not stop.is_set():
                        try:
                            msg = await asyncio.wait_for(ws.recv(), timeout=1.0)
                        except asyncio.TimeoutError:
                            continue
                        rx = now_ms()
                        if msg == "PONG":
                            continue
                        data = json.loads(msg)
                        for ev in data if isinstance(data, list) else [data]:
                            et = ev.get("event_type")
                            if et == "last_trade_price":
                                w.write({"k": "tr", "t": rx, "ts": ev.get("timestamp"), "a": ev.get("asset_id"),
                                         "p": float(ev.get("price") or 0), "s": float(ev.get("size") or 0), "side": ev.get("side")})
                                continue
                            for a in books.apply(ev):
                                bids, asks = books.top(a)
                                if last.get(a) != (bids, asks):
                                    last[a] = (bids, asks)
                                    w.write({"k": "b", "t": rx, "ts": ev.get("timestamp"), "a": a, "bids": bids, "asks": asks})
                finally:
                    pinger.cancel()
        except Exception as e:  # noqa: BLE001
            w.write({"k": "sys", "t": now_ms(), "msg": f"socket error {type(e).__name__}: {str(e)[:100]}", "sock": name})
            await asyncio.sleep(1)


async def _ping(ws):
    while True:
        await asyncio.sleep(5)
        await ws.send("PING")


async def poll_source(src, rel, client, w, stop):
    """Ask one source on its schedule; a "poll" record for every answer, a "hit" record (with a snippet) for the first one that
    shows the number. Stops after max_bad refusals, or after_s past the first hit."""
    bad, first_hit, after_hit = 0, None, 0
    for t in R.poll_times(src, rel.t0, time.time()):
        if stop.is_set():
            return
        if first_hit is not None:
            # a page: keep asking after_s more (does the answer flicker between caches?); the API: one confirming request
            if (src.kind == "bls_api" and after_hit >= 1) or (src.kind != "bls_api" and t > first_hit + src.after_s):
                return
            after_hit += 1
        delay = t - time.time()
        if delay > 0:
            await asyncio.sleep(delay)
        sent = now_ms()
        code, body = None, ""
        try:
            if src.kind == "bls_api":
                y = time.gmtime(rel.t0).tm_year
                r = await client.post(src.url, json={"seriesid": src.series, "startyear": str(y - 1), "endyear": str(y)}, timeout=10)
            else:
                r = await client.get(src.url, timeout=5)
            code, body = r.status_code, r.text
        except httpx.HTTPError as e:
            w.write({"k": "poll", "t": sent, "rx": now_ms(), "src": src.name, "code": None, "err": type(e).__name__[:40]})
            continue
        rx = now_ms()
        hit, val, snip = R.check_answer(src, code, body)
        w.write({"k": "poll", "t": sent, "rx": rx, "src": src.name, "code": code, "n": len(body), "ms": round(rx - sent),
                 "hit": hit, "val": val if not isinstance(val, dict) else None})
        if hit and first_hit is None:
            first_hit = t
            rec = {"k": "hit", "t": sent, "rx": rx, "src": src.name, "val": val if not isinstance(val, dict) else None}
            if src.kind == "bls_api":
                rec["values"] = snip
                rec["numbers"] = R.bls_changes(snip or {})
            else:
                rec["snippet"] = (snip or "")[:4000]
                if src.kind == "title":
                    rec["numbers"] = R.cpi_numbers(snip or "")
            w.write(rec)
        if code in (403, 429):
            bad += 1
            if bad >= src.max_bad:
                w.write({"k": "sys", "t": now_ms(), "msg": f"{src.name}: {bad} refusals, stopped"})
                return


async def fetch_trades(client, events, t_from, t_to):
    """Public trades of the window from the Data API (newest first, cursor pages), wallets as short tags."""
    out = []
    for ev in events:
        for m in ev["markets"]:
            cur, pages = None, 0
            while pages < 40:
                params = {"condition": m["cid"], "limit": 500}
                if cur:
                    params["cursor"] = cur
                try:
                    r = await client.get(DATA_API, params=params, timeout=30)
                    js = r.json()
                except (httpx.HTTPError, ValueError):
                    break
                pages += 1
                data = js.get("data") or []
                for t in data:
                    ts = float(t.get("timestamp") or 0)
                    if t_from <= ts <= t_to:
                        out.append({"ts": ts, "cid": m["cid"], "label": m["label"], "token": t.get("token_id"),
                                    "outcome": t.get("outcome"), "side": t.get("side"), "price": float(t.get("price") or 0),
                                    "size": float(t.get("size") or 0), "w": R.wallet_tag(t.get("proxy_wallet")),
                                    "tx": (t.get("transaction_hash") or "")[:18]})
                pg = js.get("pagination") or {}
                if not data or not pg.get("has_more") or not pg.get("next_cursor") or min(float(t.get("timestamp") or 0) for t in data) < t_from:
                    break
                cur = pg["next_cursor"]
                await asyncio.sleep(0.2)
    return sorted(out, key=lambda t: t["ts"])


def status(out_dir, note):
    """The one-line /status note (ops.STATUS_FILES): what the recorder does now."""
    try:
        tmp = os.path.join(out_dir, "status.json.tmp")
        with open(tmp, "w") as f:
            json.dump({"t": time.time(), "note": note}, f, ensure_ascii=False)
        os.replace(tmp, os.path.join(out_dir, "status.json"))
    except OSError:
        pass


def hm(t):
    return time.strftime("%d.%m %H:%M", time.gmtime(t))


def pack(d):
    """rec.jsonl -> rec.jsonl.gz (the copy for the server report), then the plain file goes. Idempotent: a kill in the middle leaves
    the plain file, and the next start packs it again."""
    raw, gz = os.path.join(d, "rec.jsonl"), os.path.join(d, "rec.jsonl.gz")
    if not os.path.exists(raw):
        return gz
    tmp = gz + ".tmp"
    with open(raw, "rb") as fi, gzip.open(tmp, "wb", compresslevel=6) as fo:
        while True:
            chunk = fi.read(1 << 20)
            if not chunk:
                break
            fo.write(chunk)
    os.replace(tmp, gz)
    os.remove(raw)
    return gz


def finish(d, rel, trades):
    recs = R.read_records(pack(d))
    s = R.summarize(recs, trades, budget=rel.budget_usd, max_price=rel.max_price)
    json.dump(s, open(os.path.join(d, "summary.json"), "w"), indent=1, ensure_ascii=False)
    open(os.path.join(d, "summary.txt"), "w").write(R.format_summary(s) + "\n")
    json.dump({"t": time.time()}, open(os.path.join(d, "done.json"), "w"))


async def run_release(rel, out_dir, stop_all):
    d = os.path.join(out_dir, rel.name)
    os.makedirs(d, exist_ok=True)
    if os.path.exists(os.path.join(d, "done.json")):
        return
    end = rel.t0 + rel.post_s
    rec_path = os.path.join(d, "rec.jsonl")
    if time.time() > end and not os.path.exists(rec_path) and not os.path.exists(rec_path + ".gz"):
        json.dump({"t": time.time(), "missed": True}, open(os.path.join(d, "done.json"), "w"))
        log.warning("%s: missed (started after its window)", rel.name)
        return
    status(out_dir, f"ждёт {rel.name}: выход {hm(rel.t0)} UTC, запись с {hm(rel.t0 - rel.pre_s)}")
    while time.time() < rel.t0 - rel.pre_s and not stop_all.is_set():
        await asyncio.sleep(min(30.0, rel.t0 - rel.pre_s - time.time()))
    if stop_all.is_set():
        return
    headers = {"User-Agent": R.UA, "Accept": "application/json, text/html"}
    async with httpx.AsyncClient(headers=headers, follow_redirects=True) as client:
        if time.time() < end:
            status(out_dir, f"пишет {rel.name} до {hm(end)} UTC")
            events = await resolve_markets(client, rel.events)
            w = Writer(rec_path)
            w.write({"k": "meta", "t": now_ms(), "release": rel.name, "t0": rel.t0, "pre_s": rel.pre_s, "post_s": rel.post_s,
                     "budget_usd": rel.budget_usd, "max_price": rel.max_price, "events": events,
                     "sources": [s.__dict__ for s in rel.sources]})
            books = R.Books()
            stop = asyncio.Event()
            tasks = [asyncio.create_task(book_socket({m[k] for m in ev["markets"] for k in ("yes", "no")}, w, books, stop, ev["slug"]))
                     for ev in events if ev["markets"]]
            tasks += [asyncio.create_task(poll_source(s, rel, client, w, stop)) for s in rel.sources]
            try:
                while time.time() < end and not stop_all.is_set():
                    await asyncio.sleep(1.0)
                    w.flush()
            finally:
                stop.set()
                for t in tasks:
                    t.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                w.write({"k": "sys", "t": now_ms(), "msg": "end" if time.time() >= end else "stopped"})
                w.close()
            if stop_all.is_set():
                return
        else:
            events = next((r["events"] for r in R.read_records(pack(d)) if r.get("k") == "meta"), [])
        trades = await fetch_trades(client, events, rel.t0 - rel.pre_s, end)
    with gzip.open(os.path.join(d, "trades.jsonl.gz"), "wt") as f:
        for t in trades:
            f.write(json.dumps(t, separators=(",", ":")) + "\n")
    finish(d, rel, trades)
    status(out_dir, f"{rel.name} записан")
    log.info("%s: done", rel.name)


async def main(path):
    out_dir, rels = R.load_config(path)
    stop_all = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop_all.set)
    for rel in rels:
        if stop_all.is_set():
            break
        await run_release(rel, out_dir, stop_all)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)        # one line per request every 10 s otherwise
    asyncio.run(main(a.config))
