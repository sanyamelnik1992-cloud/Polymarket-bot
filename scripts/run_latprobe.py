"""Latency probe of the exchange's order path (pmbot/latprobe.py, reports/119). REAL orders (5 shares, 20+ c under the price, <= $1
resting), only inside the sessions of the config; exits after the last one.

    python scripts/run_latprobe.py config/latprobe.toml --live     the measurement (REAL orders; mode "live" + PMBOT_LIVE_CONFIRM)
    python scripts/run_latprobe.py config/latprobe.toml --dry --now 600
                                                                   no orders: the feeds, signals and timing path for 600 s from now

Files (out_dir): rows.jsonl (one row per place / cancel / fill / ping), events.jsonl (the broker's journal), state.json (counters across
restarts), summary.txt / summary.json, status.json (the /status note), done.json once it is over.
"""
import argparse
import asyncio
import collections
import json
import logging
import os
import random
import signal
import sys
import time

import httpx
import websockets

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot import gamma                                   # noqa: E402
from pmbot import latprobe as P                          # noqa: E402
from pmbot.bot.feeds import BookTickerGate               # noqa: E402
from pmbot.bot.journal import Journal                    # noqa: E402
from pmbot.config import CLOB, WS_BINANCE, WS_BINANCE_FUT  # noqa: E402

log = logging.getLogger("latprobe")
KILL_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "STOP")   # /stop in Telegram (ops.KILL_FILE): no orders while it is there


def now_ms():
    return time.time() * 1000.0


class DryBroker:
    """--dry: answers at once, never sends anything (the feed / signal / timing path without orders)."""

    def __init__(self):
        self.n = 0
        self.fatal = ""
        self.orders = {}
        self._lat = {"http_place": [], "http_cancel": []}

    async def start(self):
        return True

    async def stop(self):
        return None

    async def prewarm(self, token):
        return 0.0

    def note_market(self, token, condition_id):
        return None

    async def place(self, token, key, side, price, size, now_ms, end_s=None, **kw):
        self.n += 1
        oid = f"dry-{self.n}"
        self.orders[oid] = token
        return oid

    async def cancel(self, oids, now_ms):
        for oid in oids:
            self.orders.pop(oid, None)
        return set()

    async def sweep(self, tokens=None, why=""):
        return 0

    async def ping(self):
        return None

    def gc(self, now_ms):
        pass

    def latency_report(self, reset=True):
        return {}


class Probe:
    def __init__(self, cfg, lc, dry=False, sessions=None):
        self.cfg, self.lc, self.dry = cfg, lc, dry
        self.sessions = sessions if sessions is not None else P.sessions_ts(cfg)
        os.makedirs(cfg.out_dir, exist_ok=True)
        self.rows_f = open(os.path.join(cfg.out_dir, "rows.jsonl"), "a", buffering=1)
        self.state_path = os.path.join(cfg.out_dir, "state.json")
        try:
            self.st = json.load(open(self.state_path))
        except (OSError, ValueError):
            self.st = {}
        self.st.setdefault("orders", 0)
        self.st.setdefault("fills", 0)
        self.st.setdefault("fill_usd", 0.0)
        self.st.setdefault("cancels", 0)
        self.fut, self.spot = P.Moves(), P.Moves()
        self.sig = {"fut": None, "spot": None}                  # (rx ms, move bp) of the last signal
        self.sig_ev = {"fut": asyncio.Event(), "spot": asyncio.Event()}
        self.k = 0
        self.placed_t = collections.deque()                     # time.time() of our placements in the last hour (pacing)
        self.windows = {}                                       # window start -> (up token, down token)
        self.stop = asyncio.Event()
        self.kill_file = KILL_FILE
        self._kill_row = 0.0
        self.journal = None
        self.broker = None

    # ------------------------------------------------------------------ bookkeeping
    def tg(self, text):
        """A line to Telegram (live only: the journal's alerts send the "probe" event in live mode)."""
        if self.journal is not None:
            try:
                self.journal.log("probe", text=text)
            except Exception:  # noqa: BLE001  (a message must never stop the measurement)
                pass

    def row(self, kind, **kw):
        rec = {"t": round(time.time(), 3), "k": kind, **kw}
        self.rows_f.write(json.dumps(rec, separators=(",", ":")) + "\n")

    def save(self, in_session=False):
        self.st["in_session"] = in_session
        nxt = P.next_session(self.cfg, time.time()) if not self.dry else None
        self.st["next"] = nxt[0] if nxt else None
        P_atomic(self.state_path, self.st)
        P_atomic(os.path.join(self.cfg.out_dir, "status.json"), {"t": time.time(), "note": P.status_note(self.st)})

    def finish(self, why):
        rows = []
        try:
            for line in open(os.path.join(self.cfg.out_dir, "rows.jsonl")):
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
        except OSError:
            pass
        s = P.summarize(rows)
        P_atomic(os.path.join(self.cfg.out_dir, "summary.json"), s)
        open(os.path.join(self.cfg.out_dir, "summary.txt"), "w").write(P.format_summary(s) + "\n")
        if why:
            self.st["done"], self.st["why"] = True, why
            P_atomic(os.path.join(self.cfg.out_dir, "done.json"), {"t": time.time(), "why": why})
        self.save()

    def on_fill(self, fill):
        usd = float(fill.get("price") or 0) * float(fill.get("size") or 0)
        self.st["fills"] += 1
        self.st["fill_usd"] = round(self.st["fill_usd"] + usd, 4)
        self.row("fill", side=fill.get("side"), price=fill.get("price"), size=fill.get("size"), usd=round(usd, 4),
                 status=fill.get("status"))
        stop = self.st["fills"] >= self.cfg.max_fills or self.st["fill_usd"] >= self.cfg.max_fill_usd
        self.tg(f"исполнение {fill.get('side')} {fill.get('size')} по {fill.get('price')} (${usd:.2f}); всего {self.st['fills']} на "
                f"${self.st['fill_usd']:.2f}" + ("; предел, замер остановлен" if stop else
                                                 f"; замер остановится на {self.cfg.max_fills} или ${self.cfg.max_fill_usd:.2f}"))
        if stop:
            self.st["stop_why"] = f"исполнений {self.st['fills']} на ${self.st['fill_usd']:.2f}: замер остановлен"
            self.stop.set()

    # ------------------------------------------------------------------ Binance feeds (our receive times are the signal times)
    def on_mid(self, src, rx, mid):
        tr = self.fut if src == "fut" else self.spot
        tr.add(rx, mid)
        mv = tr.move(rx, self.cfg.move_ms)
        if mv is not None and abs(mv) >= self.cfg.move_bp:
            self.sig[src] = (rx, mv)
            self.sig_ev[src].set()

    async def feed(self, src, url, alive):
        while alive():
            try:
                async with websockets.connect(f"{url}?streams=btcusdt@bookTicker", open_timeout=15, compression=None) as ws:
                    gate = BookTickerGate(refresh_ms=100)
                    while alive():
                        msg = await asyncio.wait_for(ws.recv(), timeout=30)
                        rx = now_ms()
                        if gate.skip(msg, rx) is not None:
                            continue
                        d = json.loads(msg).get("data") or {}
                        if d.get("b") and d.get("a"):
                            self.on_mid(src, rx, (float(d["b"]) + float(d["a"])) / 2)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                log.warning("%s feed: %s %s", src, type(e).__name__, str(e)[:100])
                await asyncio.sleep(2)

    def moves(self, t):
        return {"mv_fut_1s": _r(self.fut.move(t, 1000)), "mv_fut_2s": _r(self.fut.move(t, 2000)),
                "mv_spot_1s": _r(self.spot.move(t, 1000)), "mv_spot_2s": _r(self.spot.move(t, 2000))}

    # ------------------------------------------------------------------ one window
    async def tokens(self, start):
        if start in self.windows:
            return self.windows[start]
        try:
            e = await asyncio.to_thread(gamma.fetch_event, gamma.slug_for(self.cfg.asset, start))
            w = gamma.parse_event(e) if e else None
        except Exception as ex:  # noqa: BLE001
            log.warning("window %s: %s", start, ex)
            w = None
        if not w:
            return None
        pair = (w["token_up"], w["token_down"])
        self.windows = {s: v for s, v in self.windows.items() if s >= start - 600}
        self.windows[start] = pair
        for tok in pair:
            self.broker.note_market(tok, w.get("condition_id"))     # NEX: the open-order read of a token needs its market
            await self.broker.prewarm(tok)
        return pair

    async def best_bids(self, client, pair):
        try:
            r = await client.post(f"{CLOB}/books", json=[{"token_id": t} for t in pair], timeout=5)
            rows = r.json() if r.status_code == 200 else []
        except (httpx.HTTPError, ValueError):
            return {}
        out = {}
        for b in rows if isinstance(rows, list) else ():
            bids = [float(x["price"]) for x in b.get("bids") or () if float(x.get("size") or 0) > 0]
            out[str(b.get("asset_id"))] = max(bids) if bids else None
        return out

    def killed(self):
        return os.path.exists(self.kill_file)

    async def wait_trigger(self, mode, t_placed, deadline):
        """(trigger, signal time ms, signal move bp) for the pair placed at t_placed (ms); deadline in s. The kill file is looked at every
        0.5 s: it cancels at once ("kill")."""
        if mode == "timer":
            lo, hi = self.cfg.timer_s
            until = min(time.time() + random.uniform(lo, hi), deadline)
            while not self.stop.is_set() and time.time() < until:
                if self.killed():
                    return "kill", now_ms(), None
                await self._sleep(min(0.5, until - time.time()))
            return ("stopped" if self.stop.is_set() else "timer"), now_ms(), None
        src = "fut" if mode == "fut" else "spot"
        ev = self.sig_ev[src]
        t_arm = t_placed + self.cfg.min_rest_ms
        while not self.stop.is_set():
            ev.clear()
            s = self.sig[src]
            if s is not None and s[0] >= t_arm:
                break
            if self.killed():
                return "kill", now_ms(), None
            left = deadline - time.time()
            if left <= 0:
                return mode + "_timeout", now_ms(), None
            try:
                await asyncio.wait_for(ev.wait(), timeout=min(left, 0.5))
            except asyncio.TimeoutError:
                pass
        else:
            return "stopped", now_ms(), None
        t_sig, mv = self.sig[src]
        if mode == "spot_late":
            await asyncio.sleep(max(0.0, min(self.cfg.late_ms / 1000.0, deadline - time.time())))
        return mode, t_sig, mv

    def pace(self, now):
        """Seconds to wait before the next pair so that our placements stay under the broker's hourly cap (reaching it makes the broker
        fatal for the run); 0 = go."""
        while self.placed_t and now - self.placed_t[0] > 3600:
            self.placed_t.popleft()
        cap = max(2, self.lc.max_orders_hour - 10)
        if len(self.placed_t) + 2 <= cap:
            return 0.0
        return max(0.5, self.placed_t[len(self.placed_t) + 2 - cap - 1] + 3600 - now + 0.5)

    async def cycle(self, client, start, pair):
        cfg = self.cfg
        if self.st["orders"] >= cfg.max_orders:
            self.st["stop_why"] = f"{cfg.max_orders} заявок за замер: предел"
            self.stop.set()
            return
        if getattr(self.broker, "fatal", ""):
            self.st["stop_why"] = f"брокер остановлен: {str(self.broker.fatal)[:120]}"
            self.stop.set()
            return
        if self.killed():                                   # /stop: no orders until /resume removes the file
            if time.time() - self._kill_row >= 60:
                self._kill_row = time.time()
                self.row("kill_file")
            await self._sleep(5.0)
            return
        wait = self.pace(time.time())
        if wait > 0:
            await self._sleep(min(wait, 30.0))
            return
        bids = await self.best_bids(client, pair)
        mode = cfg.modes[self.k % len(cfg.modes)]
        self.k += 1
        placed = []
        for side, tok in (("U", pair[0]), ("D", pair[1])):
            px = P.probe_price(bids.get(tok), cfg)
            if px is None:
                continue
            n_http = _n_http(self.broker, "http_place")
            t0 = now_ms()
            oid = await self.broker.place(tok, f"btc-{start}", side, px, cfg.shares, t0, end_s=start + 300)
            t1 = now_ms()
            self.placed_t.append(time.time())               # every attempt (the broker counts its attempts too): pacing errs early
            http = _new_http(self.broker, "http_place", n_http)
            self.row("place", mode=mode, side=side, px=px, bid=bids.get(tok), ok=oid is not None, lat=round(t1 - t0, 1), http=http,
                     rel=round(t0 / 1000 - start, 1), **self.moves(t0))
            if oid is not None:
                placed.append(oid)
                self.st["orders"] += 1
        if not placed:
            await asyncio.sleep(2.0)
            return
        t_placed = now_ms()
        deadline = min(t_placed / 1000 + cfg.max_rest_s, start + cfg.sweep_rel - 3)
        trig, t_sig, mv = await self.wait_trigger(mode, t_placed, deadline)
        held = [o for o in placed if o in self.broker.orders]       # a filled order is gone already: no request, no time to count
        if not held:
            self.row("cancel_skip", mode=mode, trig=trig, n=len(placed))
            return
        n_http = _n_http(self.broker, "http_cancel")
        t_send = now_ms()
        mvs = self.moves(t_send)
        try:
            late = await self.broker.cancel(held, t_send)
        except Exception as e:  # noqa: BLE001
            self.row("cancel_error", mode=mode, error=f"{type(e).__name__}: {str(e)[:120]}")
            await self.broker.sweep(set(pair), why="probe_cancel_error")
            await asyncio.sleep(2.0)
            return
        t_ans = now_ms()
        http = _new_http(self.broker, "http_cancel", n_http)
        self.st["cancels"] += 1
        self.row("cancel", mode=mode, trig=trig, n=len(held), late=len(late or ()), lat=round(t_ans - t_send, 1), http=http,
                 delay=round(t_send - t_sig, 1) if t_sig else None, sig_mv=_r(mv), rest_ms=round(t_send - t_placed),
                 rel=round(t_send / 1000 - start, 1), **mvs)
        try:
            await asyncio.wait_for(self.stop.wait(), timeout=cfg.pause_s)
        except asyncio.TimeoutError:
            pass

    async def session(self, end_t):
        """One session: the broker, the feeds, window after window until end_t (or a stop)."""
        cfg = self.cfg
        in_session = True

        def alive():
            return in_session and not self.stop.is_set()

        if self.dry:
            self.broker = DryBroker()
        else:
            from pmbot.bot.alerts import TelegramAlerts
            from pmbot.bot.maker_live import MakerLiveBroker
            self.journal = self.journal or Journal(cfg.out_dir, alerts=TelegramAlerts(prefix="Замер биржи", mode="live"))
            self.broker = MakerLiveBroker(self.lc, on_fill=self.on_fill, journal=self.journal)
        for attempt in range(3):                       # a gate that refuses (no PMBOT_LIVE_CONFIRM, geoblock, low balance) ends the
            try:                                       # probe for good: no restart loop of systemd; anything else (the exchange or
                await self.broker.start()              # the network for a minute) costs 2 minutes of the session, 5 such = the end
                break
            except Exception as e:  # noqa: BLE001
                self.row("start_error", attempt=attempt, error=f"{type(e).__name__}: {str(e)[:200]}")
                log.warning("broker start: %s", e)
                gate = type(e).__name__ == "LiveGateError"
                if attempt == 2 or gate:
                    try:
                        await self.broker.stop()
                    except Exception:  # noqa: BLE001
                        pass
                    self.st["start_fails"] = self.st.get("start_fails", 0) + 1
                    if gate or self.st["start_fails"] >= 5:
                        self.st["stop_why"] = f"не запустился: {type(e).__name__}: {str(e)[:120]}"
                        self.stop.set()
                    else:
                        self.save()
                        await self._sleep(120.0)
                    return
                await self._sleep(30.0)
        self.row("session", start=time.time(), end=end_t, dry=self.dry)
        self.save(in_session=True)
        self.tg(f"сессия началась, до {time.strftime('%H:%M', time.gmtime(end_t))} UTC: BTC 5 мин, заявки по 5 акций на 20+ ц ниже "
                f"цены (на бирже не больше ${self.lc.max_resting_usd:.2f}); остановить: /off pmbot-latprobe")
        with open(os.path.join(cfg.out_dir, "rows.jsonl")) as f:
            n0 = sum(1 for _ in f)                                       # this session's rows start here (its Telegram summary)
        feeds = [asyncio.create_task(self.feed("spot", WS_BINANCE, alive)), asyncio.create_task(self.feed("fut", WS_BINANCE_FUT, alive))]
        last_ping = 0.0
        try:
            async with httpx.AsyncClient(headers={"User-Agent": "pmbot-research/1.0"}) as client:
                await asyncio.sleep(3.0)                                  # the feeds' first mids
                while not self.stop.is_set() and time.time() < end_t:
                    now = time.time()
                    start = int(now) - int(now) % 300
                    rel = now - start
                    if rel < cfg.rel_lo:
                        await self._sleep(min(start + cfg.rel_lo, end_t) - now)
                        continue
                    if rel >= cfg.rel_hi:
                        pair = self.windows.get(start)
                        if pair:
                            await self.broker.sweep(set(pair), why="window_end")
                        self.broker.gc(now_ms())
                        self.save(in_session=True)
                        self.finish(None)                                 # the summary after every window
                        await self._sleep(min(start + 300 + cfg.rel_lo, end_t) - time.time())
                        continue
                    pair = await self.tokens(start)
                    if not pair:
                        await self._sleep(5.0)
                        continue
                    if now - last_ping >= 30:
                        last_ping = now
                        ms = await self.broker.ping()
                        if ms is not None:
                            self.row("ping", lat=ms)
                    await self.cycle(client, start, pair)
        finally:
            in_session = False
            for t in feeds:
                t.cancel()
            await asyncio.gather(*feeds, return_exceptions=True)
            await self.broker.stop()
            self.row("session_end", t_end=time.time())
            try:
                rows = []
                with open(os.path.join(cfg.out_dir, "rows.jsonl")) as f:
                    for i, line in enumerate(f):
                        if i >= n0:
                            try:
                                rows.append(json.loads(line))
                            except ValueError:
                                pass
                why = self.st.get("stop_why") or ""
                self.tg("сессия закончилась: " + P.tg_line(P.summarize(rows)) + (f". {why}" if why else ""))
            except Exception:  # noqa: BLE001
                pass

    async def _sleep(self, s):
        if s > 0:
            try:
                await asyncio.wait_for(self.stop.wait(), timeout=s)
            except asyncio.TimeoutError:
                pass

    async def run(self):
        if os.path.exists(os.path.join(self.cfg.out_dir, "done.json")) and not self.dry:
            log.info("the probe is over (done.json)")
            return
        while not self.stop.is_set():
            now = time.time()
            cur = next(((a, b) for a, b in self.sessions if a <= now < b), None)
            if cur:
                await self.session(cur[1])
                continue
            nxt = next(((a, b) for a, b in self.sessions if a > now), None)
            if nxt is None:
                break
            self.save()
            await self._sleep(min(nxt[0] - now, 300.0))
        why = self.st.get("stop_why") or ("все сессии прошли" if not self.stop.is_set() else "")
        self.finish(why if (why and not self.dry) else None)


def _r(x):
    return None if x is None else round(x, 3)


def _n_http(broker, op):
    return len(broker._lat.get(op, ()))


def _new_http(broker, op, n_before):
    """The SDK's HTTP time of the call just made, None if it logged none (the list is trimmed when it grows: any change of its length
    means a new entry)."""
    xs = broker._lat.get(op, ())
    return xs[-1] if xs and len(xs) != n_before else None


def P_atomic(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)


async def main(args):
    cfg, lc = P.load_cfg(args.config)
    sessions = None
    if args.dry:
        if args.out:
            cfg.out_dir = args.out
        sessions = [(time.time(), time.time() + args.now)] if args.now else None
    elif not args.live or cfg.mode != "live":
        raise SystemExit("REAL orders: needs mode = \"live\" in the config AND --live (or --dry for no orders)")
    probe = Probe(cfg, lc, dry=args.dry, sessions=sessions)
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, probe.stop.set)
    await probe.run()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("--live", action="store_true", help="REAL orders (5 shares, 20+ c under the price)")
    ap.add_argument("--dry", action="store_true", help="no orders: feeds, signals and timing only")
    ap.add_argument("--now", type=float, default=0, help="--dry: one session of this many seconds from now")
    ap.add_argument("--out", default="", help="--dry: output directory")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("websockets").setLevel(logging.WARNING)
    asyncio.run(main(a))
