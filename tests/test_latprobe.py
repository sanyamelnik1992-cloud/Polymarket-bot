"""reports/119: the latency probe of the exchange's order path (pmbot/latprobe.py, scripts/run_latprobe.py, config/latprobe.toml).
REAL orders on the server; here only the caps, the pricing, the signal and timing code and a dry cycle (no orders). Times are synthetic
(never today's calendar), sessions are passed explicitly."""
import asyncio
import dataclasses
import gzip
import importlib.util
import json
import os

import pytest

from pmbot import latprobe as P
from pmbot.bot.maker_live import MakerLiveCfg


def _runner():
    spec = importlib.util.spec_from_file_location("run_latprobe", os.path.join(os.path.dirname(__file__), "..", "scripts",
                                                                                "run_latprobe.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_nex_run_keeps_the_old_engine_data_apart():
    """reports/153: the run on the new engine writes to its own folder (fresh counters, its own summary); the old engine's 7 Dec rows stay
    in data/latprobe for the comparison. The /status note and the hourly export follow the new folder."""
    from pmbot import ops
    cfg, _ = P.load_cfg("config/latprobe.toml")
    assert cfg.out_dir == "data/latprobe-nex" and ops.STATUS_FILES["pmbot-latprobe"] == "data/latprobe-nex/status.json"
    ss = P.sessions_ts(cfg)
    assert ss[0][0] >= P.parse_t("2026-12-14T12:00:00Z")                      # every session runs on NEX


def test_the_probe_tells_the_broker_the_market_of_each_token(tmp_path, monkeypatch):
    rl, pr = _probe(tmp_path)
    noted = []
    pr.broker.note_market = lambda tok, cid: noted.append((tok, cid))
    monkeypatch.setattr(rl.gamma, "fetch_event", lambda slug: {"slug": slug})
    monkeypatch.setattr(rl.gamma, "parse_event", lambda e: {"token_up": "tu", "token_down": "td", "condition_id": "0xc"})
    assert asyncio.run(pr.tokens(1_900_000_200)) == ("tu", "td")
    assert noted == [("tu", "0xc"), ("td", "0xc")]


def test_config_is_a_small_live_measurement():
    cfg, lc = P.load_cfg("config/latprobe.toml")
    assert cfg.mode == "live" and cfg.asset == "btc" and cfg.shares == 5 and lc.max_shares == 5
    assert 0.05 <= cfg.price_min <= cfg.price_max <= 0.10 and cfg.under >= 0.15
    assert lc.max_resting_usd <= 1.0 and lc.reserve_usd >= 40 and lc.max_orders_hour <= 2000
    assert cfg.sweep_rel <= 230 and cfg.rel_hi <= cfg.sweep_rel - 10            # gone well before the 5m Sniper's last minute
    assert cfg.max_fills <= 3 and cfg.max_fill_usd <= 1.5
    ss = P.sessions_ts(cfg)
    assert ss and all(0 < b - a <= 4 * 3600 for a, b in ss) and sum(b - a for a, b in ss) <= 10 * 3600


@pytest.mark.parametrize("change,live", [
    ({"asset": "eth"}, {}), ({"shares": 6}, {}), ({}, {"max_shares": 10}), ({"price_max": 0.12}, {}), ({"price_min": 0.04}, {}),
    ({"under": 0.10}, {}), ({}, {"max_resting_usd": 2.0}), ({}, {"reserve_usd": 10}), ({}, {"max_orders_hour": 3000}),
    ({"sweep_rel": 235, "rel_hi": 200}, {}), ({"rel_hi": 220}, {}), ({"rel_lo": 2}, {}), ({"modes": ("fut", "always")}, {}),
    ({"max_fills": 6}, {}), ({"max_fill_usd": 5.0}, {}), ({"max_rest_s": 200}, {}), ({"max_orders": 20000}, {}),
    ({"min_rest_ms": -1}, {}),
    ({"sessions": (("2030-01-01T10:00:00Z", "2030-01-01T15:00:00Z"),)}, {}),
    ({"sessions": tuple((f"2030-01-0{d}T10:00:00Z", f"2030-01-0{d}T13:30:00Z") for d in range(1, 5))}, {}),
])
def test_caps_refuse(change, live):
    cfg, lc = P.load_cfg("config/latprobe.toml")
    cfg = dataclasses.replace(cfg, **change)
    lc = dataclasses.replace(lc, **live)
    with pytest.raises(ValueError):
        P.check(cfg, lc)


def test_unknown_keys_are_refused(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text(open("config/latprobe.toml").read() + "\nsize_usd = 100\n")
    with pytest.raises(ValueError):
        P.load_cfg(str(p))


def test_probe_price():
    cfg = P.ProbeCfg()
    assert P.probe_price(0.50, cfg) == 0.10                       # capped at price_max
    assert P.probe_price(0.27, cfg) == 0.07
    assert P.probe_price(0.255, cfg) == 0.05
    assert P.probe_price(0.24, cfg) is None                       # would be under price_min: no bid on that side
    assert P.probe_price(None, cfg) is None
    for bid in (0.25, 0.31, 0.47, 0.6, 0.99):
        px = P.probe_price(bid, cfg)
        assert px is None or (cfg.price_min <= px <= cfg.price_max and px <= bid - cfg.under + 1e-9)


def test_moves_and_buckets():
    mv = P.Moves(keep_ms=5000)
    assert mv.move(1000, 1000) is None
    for i in range(31):
        mv.add(i * 100.0, 100.0 * (1 + 1e-5 * i))                 # +0.1 bp every 100 ms
    assert mv.last() == (3000.0, pytest.approx(100.03))
    assert mv.move(3000, 1000) == pytest.approx(1.0, abs=0.01)
    assert mv.move(3000, 2000) == pytest.approx(2.0, abs=0.01)
    assert mv.move(3050, 1000) == pytest.approx(1.0, abs=0.01)    # the last mid at or before each time
    assert mv.move(500, 1000) is None                             # no mid that old
    mv.add(9000.0, 100.0)
    assert len(mv.t) == 1                                         # older than keep_ms: dropped
    assert [P.bucket(x) for x in (None, 0.1, -0.3, 0.7, 1.5, 3.0, -9)] == [0, 0, 1, 2, 3, 4, 4]
    assert P.quant([], 0.5) is None and P.quant([1, 2, 3, 4], 0.5) == 2.5


def test_sessions():
    cfg = P.ProbeCfg(sessions=(("2030-01-02T10:00:00Z", "2030-01-02T11:00:00Z"), ("2030-01-01T10:00:00Z", "2030-01-01T12:00:00Z")))
    a1, b1 = P.parse_t("2030-01-01T10:00:00Z"), P.parse_t("2030-01-01T12:00:00Z")
    a2 = P.parse_t("2030-01-02T10:00:00Z")
    assert P.sessions_ts(cfg)[0] == (a1, b1)
    assert P.session_at(cfg, a1 + 10) == (a1, b1) and P.session_at(cfg, b1) is None
    assert P.next_session(cfg, b1 + 1)[0] == a2 and P.next_session(cfg, a2 + 7200) is None


def _rows():
    rows = []
    for i, (mode, mv) in enumerate([("fut", 1.5), ("spot", 0.7), ("timer", 0.1), ("fut", 3.0)]):
        rows.append({"t": 1000.0 + i, "k": "place", "ok": True, "lat": 150.0 + i, "http": 120.0, "mv_spot_2s": mv})
        rows.append({"t": 1000.5 + i, "k": "cancel", "trig": mode, "lat": 200.0 + 100 * i, "http": None if i == 2 else 170.0,
                     "delay": None if mode == "timer" else 5.0, "mv_fut_1s": mv, "mv_spot_2s": mv, "late": 0})
    rows += [{"t": 1010.0, "k": "place", "ok": False, "lat": 90.0}, {"t": 1011.0, "k": "fill", "usd": 0.4},
             {"t": 1012.0, "k": "ping", "lat": 30.0}, {"t": 1013.0, "k": "cancel_error", "error": "x"}]
    return rows


def test_summary():
    s = P.summarize(_rows())
    assert (s["cancels"], s["places"], s["fills"], s["refused"], s["errors"]) == (4, 4, 1, 1, 1)
    assert s["fill_usd"] == 0.4 and s["from"] == 1000.0 and s["to"] == 1013.0
    assert s["by_mode"]["fut"]["cancel"]["n"] == 2 and s["by_mode"]["fut"]["cancel"]["q50"] == 350
    assert s["by_mode"]["timer"]["http"]["n"] == 0 and s["by_mode"]["timer"]["delay"]["n"] == 0
    assert [b["n"] for b in s["cancel_by_bucket"]] == [1, 0, 1, 1, 1]
    assert s["ping"]["q50"] == 30
    txt = P.format_summary(s)
    assert "по таймеру (спокойно)" in txt and "HTTP —;" in txt and "None" not in txt
    assert "ждёт сессию" in P.status_note({"next": 1_900_000_000})
    assert P.status_note({"done": True, "why": "все сессии прошли"}).startswith("замер окончен")
    assert "идёт замер" in P.status_note({"in_session": True, "cancels": 3})


def _probe(tmp_path, broker=None, **kw):
    rl = _runner()
    cfg, lc = P.load_cfg("config/latprobe.toml")
    cfg = dataclasses.replace(cfg, out_dir=str(tmp_path), timer_s=(0.01, 0.02), pause_s=0.0, **kw)
    pr = rl.Probe(cfg, lc, dry=True, sessions=[])
    pr.broker = broker or rl.DryBroker()
    return rl, pr


def _read_rows(tmp_path):
    return [json.loads(x) for x in open(tmp_path / "rows.jsonl")]


def test_a_dry_cycle_places_two_far_bids_and_cancels_them_in_one_call(tmp_path):
    rl, pr = _probe(tmp_path, modes=("timer",))

    async def bids(client, pair):
        return {"U": 0.55, "D": 0.47}
    pr.best_bids = bids
    start = 1_900_000_200 - 1_900_000_200 % 300
    calls = []
    orig = pr.broker.cancel

    async def cancel(oids, now_ms):
        calls.append(list(oids))
        return await orig(oids, now_ms)
    pr.broker.cancel = cancel
    asyncio.run(pr.cycle(None, start, ("U", "D")))
    rows = _read_rows(tmp_path)
    places = [r for r in rows if r["k"] == "place"]
    assert [(r["side"], r["px"], r["ok"]) for r in places] == [("U", 0.10, True), ("D", 0.10, True)]
    assert calls == [["dry-1", "dry-2"]]                                    # ONE cancel call for both
    c = [r for r in rows if r["k"] == "cancel"][0]
    assert c["trig"] == "timer" and c["n"] == 2 and c["http"] is None and pr.st["orders"] == 2 and pr.st["cancels"] == 1
    assert pr.broker.orders == {}


def test_a_filled_order_is_not_timed_as_a_cancel(tmp_path):
    rl, pr = _probe(tmp_path, modes=("timer",))

    async def bids(client, pair):
        return {"U": 0.55, "D": 0.10}                                      # Down's bid too low: one order only
    pr.best_bids = bids
    orig = pr.broker.place

    async def place(*a, **kw):
        oid = await orig(*a, **kw)
        pr.broker.orders.pop(oid, None)                                     # filled at once: the broker forgot it
        return oid
    pr.broker.place = place
    asyncio.run(pr.cycle(None, 1_900_000_000, ("U", "D")))
    rows = _read_rows(tmp_path)
    assert [r["k"] for r in rows] == ["place", "cancel_skip"]


def test_a_fatal_broker_or_the_order_cap_ends_the_probe(tmp_path):
    rl, pr = _probe(tmp_path)
    pr.broker.fatal = "place: HTTP 401"
    asyncio.run(pr.cycle(None, 1_900_000_000, ("U", "D")))
    assert pr.stop.is_set() and "брокер остановлен" in pr.st["stop_why"]
    rl, pr = _probe(tmp_path / "b", max_orders=2)
    pr.st["orders"] = 2
    asyncio.run(pr.cycle(None, 1_900_000_000, ("U", "D")))
    assert pr.stop.is_set() and "предел" in pr.st["stop_why"]


def test_the_kill_file_stops_orders_and_cancels_at_once(tmp_path):
    rl, pr = _probe(tmp_path, modes=("fut",))
    pr.kill_file = str(tmp_path / "STOP")

    async def bids(client, pair):
        return {"U": 0.55, "D": 0.47}
    pr.best_bids = bids

    async def go():
        open(pr.kill_file, "w").write("x")
        await pr.cycle(None, 1_900_000_000, ("U", "D"))                    # STOP: no order at all
        assert pr.broker.n == 0
        os.remove(pr.kill_file)

        async def later():
            await asyncio.sleep(0.2)
            open(pr.kill_file, "w").write("x")
        task = asyncio.create_task(later())
        t0 = rl.time.time()
        await pr.cycle(None, int(t0) - 30, ("U", "D"))                       # placed at window second 30, then STOP while waiting
        await task
        return rl.time.time() - t0
    took = asyncio.run(go())
    rows = _read_rows(tmp_path)
    assert rows[0]["k"] == "kill_file"
    c = [r for r in rows if r["k"] == "cancel"][0]
    assert c["trig"] == "kill" and took < 2.0 and pr.broker.orders == {}


def test_a_failed_broker_start_ends_the_probe_only_on_a_gate_or_after_five_tries(tmp_path, monkeypatch):
    rl, pr = _probe(tmp_path)
    naps = []

    async def nap(s):
        naps.append(s)
    pr._sleep = nap

    class LiveGateError(Exception):
        pass

    def broker_raising(exc):
        class B(rl.DryBroker):
            async def start(self):
                raise exc
        return B

    monkeypatch.setattr(rl, "DryBroker", broker_raising(OSError("connection reset")))
    for i in range(4):                                                      # the exchange or the network: 2 min, then try again
        asyncio.run(pr.session(rl.time.time() + 3600))
        assert not pr.stop.is_set() and pr.st["start_fails"] == i + 1
    assert naps.count(120.0) == 4 and naps.count(30.0) == 8
    asyncio.run(pr.session(rl.time.time() + 3600))                          # the fifth time: the end
    assert pr.stop.is_set() and pr.st["stop_why"].startswith("не запустился: OSError")

    rl2, pr2 = _probe(tmp_path / "gate")
    pr2._sleep = nap
    monkeypatch.setattr(rl2, "DryBroker", broker_raising(LiveGateError("PMBOT_LIVE_CONFIRM is not set")))
    asyncio.run(pr2.session(rl2.time.time() + 3600))                         # a gate refuses: at once, for good
    assert pr2.stop.is_set() and "LiveGateError" in pr2.st["stop_why"]
    assert not any(r["k"] == "place" for r in _read_rows(tmp_path / "gate"))


def test_fills_stop_the_probe(tmp_path):
    rl, pr = _probe(tmp_path)
    sent = []

    class J:
        def log(self, kind, **kw):
            sent.append((kind, kw))
    pr.journal = J()
    pr.on_fill({"side": "U", "price": 0.10, "size": 5, "status": "MATCHED"})
    assert not pr.stop.is_set() and pr.st["fill_usd"] == 0.5
    pr.on_fill({"side": "D", "price": 0.10, "size": 5})
    pr.on_fill({"side": "D", "price": 0.10, "size": 5})
    assert pr.stop.is_set() and "замер остановлен" in pr.st["stop_why"]
    assert [k for k, _ in sent] == ["probe"] * 3                            # every fill goes to Telegram (live only)
    assert "остановится на 3" in sent[0][1]["text"] and "предел" in sent[2][1]["text"]


def test_probe_lines_reach_telegram_only_in_live_mode():
    from pmbot import notify
    from pmbot.bot.alerts import TelegramAlerts
    rec = {"t": 1.0, "type": "probe", "text": "сессия <началась>"}
    live = TelegramAlerts(token="x", chat="y", prefix="Замер биржи", mode="live")
    live.enabled = False                                                    # render only, no thread, no network
    msg = live.render("probe", rec)
    assert msg.startswith("⏱ <b>Замер биржи</b>: ") and "&lt;началась&gt;" in msg
    assert TelegramAlerts(prefix="Замер биржи", mode="paper").render("probe", rec) is None
    assert notify.event_message("probe", rec, prefix="Замер биржи", mode="live").endswith("сессия &lt;началась&gt;")


def test_tg_line_reads_the_summary():
    rows = [{"t": 1, "k": "cancel", "trig": "fut", "lat": 180.0, "http": 150.0, "mv_spot_2s": 3.0},
            {"t": 2, "k": "cancel", "trig": "timer", "lat": 200.0, "http": 170.0, "mv_spot_2s": 0.1},
            {"t": 3, "k": "cancel", "trig": "fut_timeout", "lat": 210.0},
            {"t": 4, "k": "fill", "usd": 0.35}]
    line = P.tg_line(P.summarize(rows))
    assert line.startswith("снятий 3, исполнений 1 ($0.35); снятие, медиана: ")
    assert "по фьючерсам 180 мс (n 1); спокойно 200 мс (n 1)" in line and "timeout" not in line
    assert P.tg_line(P.summarize([])).endswith("медиана: —")


def test_pacing_stays_under_the_brokers_hourly_cap(tmp_path):
    rl, pr = _probe(tmp_path)
    cap = pr.lc.max_orders_hour - 10
    now = 10_000.0
    assert pr.pace(now) == 0.0
    pr.placed_t.extend([now - 3000 + i * 0.1 for i in range(cap - 1)])
    w = pr.pace(now)
    assert w == pytest.approx((now - 3000) + 3600 - now + 0.5)              # the oldest must age out first
    assert pr.pace(now + 700) == 0.0 or len(pr.placed_t) + 2 <= cap


def test_signal_wait_and_timeout(tmp_path):
    rl, pr = _probe(tmp_path)

    async def go():                                                         # one loop: the probe's events belong to it
        t = rl.now_ms() - pr.cfg.min_rest_ms                                # the pair has rested long enough
        pr.on_mid("fut", t - 1500, 100.0)                                   # the feed's older mids
        pr.on_mid("fut", t - 900, 100.0)
        pr.on_mid("fut", t + 1, 100.0)
        assert pr.sig["fut"] is None                                        # no move yet
        pr.on_mid("fut", t + pr.cfg.min_rest_ms + 100, 100.02)              # +2 bp within 1 s: a signal
        trig, t_sig, mv = await pr.wait_trigger("fut", t, rl.time.time() + 1)
        assert trig == "fut" and mv == pytest.approx(2.0, abs=0.01)
        assert (await pr.wait_trigger("spot", rl.now_ms(), rl.time.time() + 0.05))[0] == "spot_timeout"
        t = rl.now_ms()                                                     # a move before the pair rested min_rest_ms does not count
        pr.on_mid("spot", t - 1500, 100.0)
        pr.on_mid("spot", t + 5, 100.03)
        assert pr.sig["spot"] is not None
        assert (await pr.wait_trigger("spot", t, rl.time.time() + 0.05))[0] == "spot_timeout"
        trig, _, _ = await pr.wait_trigger("timer", t, rl.time.time() + 1)
        assert trig == "timer"
    asyncio.run(go())


def test_live_needs_the_flag_and_the_config(tmp_path):
    rl = _runner()
    import argparse
    args = argparse.Namespace(config="config/latprobe.toml", live=False, dry=False, now=0, out="")
    with pytest.raises(SystemExit):
        asyncio.run(rl.main(args))
    p = tmp_path / "paper.toml"
    p.write_text(open("config/latprobe.toml").read().replace('mode = "live"', 'mode = "paper"'))
    args = argparse.Namespace(config=str(p), live=True, dry=False, now=0, out="")
    with pytest.raises(SystemExit):
        asyncio.run(rl.main(args))


def test_unit_and_registration():
    svc = open("deploy/pmbot-latprobe.service").read()
    assert "scripts/run_latprobe.py config/latprobe.toml --live" in svc and "EnvironmentFile=/etc/pmbot/pmbot.env" in svc
    inst = open("deploy/install_units.sh").read()
    assert "pmbot-latprobe" in inst.split('START_ONCE="')[1].split('"')[0]
    # reports/124 (8 Dec): retired with the maker; reports/153 (18 Dec, owner: "ну давай замеряй мейкер"): back for ONE run on the
    # new engine NEX, started once more by its own START_ONCE tag
    for lst in ("RETIRED", "STOP_LIVE", "PAUSED"):
        assert "pmbot-latprobe" not in inst.split(f'\n{lst}="')[1].split('"')[0].split(), lst
    assert "pmbot-latprobe@nex-1219" in inst.split('START_ONCE="')[1].split('"')[0].split()
    from pmbot import notify, ops
    assert "pmbot-latprobe" in ops.RESEARCH_UNITS and "pmbot-latprobe" in notify.BOTS
    assert "pmbot-latprobe" not in ops.BOT_UNITS                              # not a trading bot: no settles, no PnL


def test_research_export(tmp_path):
    spec = importlib.util.spec_from_file_location("research_export", os.path.join(os.path.dirname(__file__), "..", "scripts",
                                                                                   "research_export.py"))
    ex = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ex)
    data, out = tmp_path / "data", tmp_path / "out"
    rel = data / "release" / "cpi"
    rel.mkdir(parents=True)
    (rel / "summary.txt").write_text("s")
    (rel / "rec.jsonl").write_text("{}\n")                                   # still recording: nothing yet
    fd = data / "findaily" / "books"
    fd.mkdir(parents=True)
    (data / "findaily" / "summary.txt").write_text("f")
    (fd / "2030-01-01.jsonl.gz").write_bytes(b"x")
    (fd / "2030-01-02.jsonl.gz").write_bytes(b"y")
    lp = data / "latprobe"
    lp.mkdir()
    addr = "0x" + "ab" * 20
    (lp / "rows.jsonl").write_text(json.dumps({"k": "start_error", "error": f"balance of {addr} too low"}) + "\n")
    (lp / "events.jsonl").write_text("order journal\n")
    now = P.parse_t("2030-01-02T12:00:00Z")
    n = ex.main(str(data), str(out), now=now)
    assert not (out / "release" / "cpi").exists()
    assert (out / "findaily" / "summary.txt").read_text() == "f"
    assert (out / "findaily" / "books" / "2030-01-01.jsonl.gz").exists()
    assert not (out / "findaily" / "books" / "2030-01-02.jsonl.gz").exists()      # today's file is still being written
    rows = gzip.decompress((out / "latprobe" / "rows.jsonl.gz").read_bytes()).decode()
    assert addr not in rows and "0x.." in rows
    assert not (out / "latprobe" / "events.jsonl").exists()
    assert n == 3
    assert ex.main(str(data), str(out), now=now) == 0                       # nothing changed: nothing written
    nx = data / "latprobe-nex"                                               # reports/153: the run on NEX, exported apart
    nx.mkdir()
    (nx / "summary.txt").write_text("nex")
    assert ex.main(str(data), str(out), now=now) == 1 and (out / "latprobe-nex" / "summary.txt").read_text() == "nex"
    assert (out / "latprobe" / "rows.jsonl.gz").exists()                       # the old engine's export is untouched
    (rel / "done.json").write_text("{}")
    assert ex.main(str(data), str(out), now=now) == 1 and (out / "release" / "cpi" / "summary.txt").exists()
