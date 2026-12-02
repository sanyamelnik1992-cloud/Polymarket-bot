"""reports/102: the live maker's results since its first real-money launch (pmbot/makerstats.py, notify.format_maker_since, /makerall,
the digest-time message of scripts/tg_bot.py) and the SDK's HTTP timing (maker_live.HttpTimes). Owner, 1 Dec: "Сделай отчет чисто от
начала запуска реальных денег в тг а то не сильно понятно по цифрам"."""
import asyncio
import importlib.util
import json
import logging
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot import makerstats, notify, ops  # noqa: E402
from pmbot.bot.maker_live import HttpTimes, sdk_logger  # noqa: E402
from test_maker_live import ENV, OK_GEO, FakeClient, broker, run  # noqa: E402
from test_notify import balanced  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
K1 = 1795704300                  # 26 Nov 2026 14:45 UTC, a window start (a multiple of 300)
K2 = 1796148600                  # 1 Dec 2026 18:10 UTC
T1 = K1 - 1680                   # test 1 starts 14:17
T2 = K2 - 1920                   # test 2 starts 17:38
OLD = {"maker": {"dog_spread": 0.0, "gate_bp": 0.0, "k_time": 0.0}}
V2 = {"maker": {"dog_spread": 0.10, "gate_bp": 0.5, "k_time": 0.0}}
V3 = {"maker": {"dog_spread": 0.10, "gate_bp": 0.5, "k_time": 1.5}}


def line(e):
    return json.dumps(e, separators=(",", ":"))


def settle(key, pnl, up, dn, cost=9.0, t=None):
    return {"t": t or int(key.rsplit("-", 1)[1]) + 330, "type": "settle", "key": key, "winner": "Up", "up": up, "down": dn,
            "cost": cost, "payoff": cost + pnl, "rebate": 0.0, "pnl": pnl}


def fill(t, key, side, px, size):
    return {"t": t, "type": "mm_fill", "key": key, "side": side, "price": px, "size": size, "p": px + 0.01}


def placed(t, ms, oid="o"):
    return {"t": t, "type": "order_placed", "order_id": oid, "latency_ms": ms}


def cancelled(t, ms, late=False):
    return {"t": t, "type": "order_cancelled", "order_ids": ["x"], "latency_ms": ms, "not_canceled": {"x": "matched"} if late else {}}


def report(t, **lat):
    return {"t": t, "type": "mm_report", "state": "ok", "minutes": 30, "lat": lat, "balance": 369.7,
            "open": {"windows": 1, "up": 5.0, "dn": 0.0, "worst": 2.3, "bids": 2}}


def put_run(tmp_path, journal, name, events):
    d = tmp_path / "data" / journal / name
    d.mkdir(parents=True)
    (d / "events.jsonl").write_text("\n".join(line(e) for e in events) + "\n")


def fake_repo(tmp_path, monkeypatch, state="active", twin=True, markers=True):
    """The live maker: test 1 = two runs (the old rule, then v2) with 4 windows, test 2 = one run with 3 windows."""
    (tmp_path / "deploy").mkdir()
    (tmp_path / "config").mkdir()
    (tmp_path / "data" / "state").mkdir(parents=True)
    for unit, cfg, jd, mode in (("pmbot-maker-live", "maker_live", "jm", "live"), ("pmbot-maker-v2", "maker_v2", "jv2", "paper")):
        (tmp_path / "deploy" / f"{unit}.service").write_text(
            f"[Service]\nExecStart=__REPO__/.venv/bin/python scripts/run_maker.py --config config/{cfg}.toml"
            + (" --live" if mode == "live" else "") + "\n")
        (tmp_path / "config" / f"{cfg}.toml").write_text(
            f'journal_dir = "data/{jd}"\n[risk]\nstate_file = "data/state/{jd}.json"\ndaily_loss_limit = 20.0\n'
            f'[execution]\nmode = "{mode}"\n[maker]\nshares = 5\n')
    # test 1, run 1: the old rule, 2 windows
    put_run(tmp_path, "jm", "20261126-141700", [
        {"t": T1, "type": "start"}, dict(t=T1, type="mm_config", **OLD),
        placed(K1 + 100, 150.0), placed(K1 + 130, 160.0), placed(K1 + 400, 140.0), cancelled(K1 + 110, 180.0),
        {"t": K1 + 120, "type": "mm_exec", "order_id": "a"}, fill(K1 + 120, f"btc-{K1}", "U", 0.48, 10),
        fill(K1 + 125, f"btc-{K1}", "D", 0.50, 10),
        settle(f"btc-{K1}", 1.30, 10.0, 10.0), settle(f"btc-{K1 + 300}", 1.05, 10.0, 10.0),
        report(K1 + 1800, place={"n": 10, "med": 150.0, "p95": 600.0}, cancel={"n": 9, "med": 180.0, "p95": 700.0}),
        {"t": K1 + 3500, "type": "status"}])
    # test 1, run 2 (a restart): v2, 2 windows, the daily stop at the end
    put_run(tmp_path, "jm", "20261126-151600", [
        {"t": K1 + 3600, "type": "start"}, dict(t=K1 + 3600, type="mm_config", **V2),
        placed(K1 + 3700, 155.0), cancelled(K1 + 3710, 190.0, late=True),
        {"t": K1 + 3720, "type": "mm_exec", "order_id": "b"}, fill(K1 + 3720, f"btc-{K1 + 3000}", "U", 0.46, 5),
        settle(f"btc-{K1 + 3000}", -1.15, 10.0, 10.0), settle(f"btc-{K1 + 3300}", -3.15, 10.0, 5.0),
        {"t": K1 + 7000, "type": "kill", "reason": "daily loss limit 5.0 reached", "pnl_day": -5.25},
        {"t": K1 + 7100, "type": "status"}])
    # test 2: v2, 3 windows, the newest report with the HTTP time
    put_run(tmp_path, "jm", "20261201-173752", [
        {"t": T2, "type": "start"}, dict(t=T2, type="mm_config", **V2),
        placed(K2 + 50, 300.0), placed(K2 + 60, 340.0), placed(K2 + 70, 1200.0), placed(K2 + 80, 320.0),
        cancelled(K2 + 90, 400.0), cancelled(K2 + 95, 420.0, late=True), cancelled(K2 + 99, 1500.0),
        {"t": K2 + 100, "type": "order_rejected", "code": "post_only_would_cross"},
        {"t": K2 + 110, "type": "mm_exec", "order_id": "c"}, {"t": K2 + 111, "type": "mm_exec", "order_id": "d"},
        fill(K2 + 110, f"btc-{K2}", "D", 0.47, 5), fill(K2 + 111, f"btc-{K2 + 300}", "U", 0.60, 5),
        fill(K2 + 112, f"btc-{K2 + 600}", "U", 0.40, 10), fill(K2 + 113, f"btc-{K2 + 600}", "D", 0.50, 10),
        {"t": K2 + 140, "type": "mm_markout", "h": 5, "size": 5, "d": 0.02},
        {"t": K2 + 141, "type": "mm_markout", "h": 5, "size": 15, "d": -0.01},
        {"t": K2 + 170, "type": "mm_markout", "h": 30, "size": 5, "d": 0.05},
        settle(f"btc-{K2}", -1.20, 0.0, 5.0, cost=1.2), settle(f"btc-{K2 + 300}", 1.10, 5.0, 0.0, cost=3.9),
        settle(f"btc-{K2 + 600}", 2.30, 10.0, 10.0, cost=9.0),
        settle(f"btc-{K2 + 600}", 99.0, 10.0, 10.0),                         # the same window again (a restart): counted once
        report(K2 + 1800, place={"n": 4, "med": 330.0, "p95": 1200.0}, cancel={"n": 3, "med": 410.0, "p95": 1500.0},
               ping={"n": 100, "med": 30.0, "p95": 45.0}, http_place={"n": 4, "med": 290.0, "p95": 1100.0},
               http_cancel={"n": 3, "med": 380.0, "p95": 1400.0}),
        {"t": K2 + 7200, "type": "status"}])
    if twin:
        put_run(tmp_path, "jv2", "20261201-120000", [
            {"t": T2 - 36000, "type": "start"}, settle(f"btc-{K2 - 3600}", 9.99, 5.0, 0.0, t=T2 - 100),   # before the launch: not counted
            settle(f"btc-{K2}", -5.60, 5.0, 10.0), settle(f"btc-{K2 + 300}", 1.60, 5.0, 0.0),
            settle(f"btc-{K2 + 900}", 2.00, 5.0, 0.0), {"t": K2 + 7000, "type": "status"}])
    if markers:
        for name, t in ((".started-pmbot-maker-live", T1 + 5), (".started-pmbot-maker-live@test2", T2 + 3)):
            p = tmp_path / "data" / "state" / name
            p.write_text("")
            os.utime(p, (t, t))
    monkeypatch.setattr(ops, "REPO", str(tmp_path))
    monkeypatch.setattr(ops, "unit_state", lambda u: (state, time.time() - 3600))
    return tmp_path


# ---------------------------------------------------------------- reading journals
def test_a_journal_line_is_read_without_parsing_it():
    h = makerstats._head
    assert h(b'{"t":12.5,"type":"settle","key":"a"}\n') == (12.5, "settle")
    assert h(b'{"t":1796148601.123,"type":"mm_fill","size":5}') == (1796148601.123, "mm_fill")
    for bad in (b"", b"garbage", b'{"t":1,"typ', b'{"t":abc,"type":"x"}', b'{"t":3,"x":1}', b'{"t":3', b'{"type":"x","t":1}'):
        assert h(bad) == (None, None), bad


def test_a_big_journal_is_entered_by_time_and_nothing_is_lost(tmp_path, monkeypatch):
    """The paper twin's journal is large: reading from `since` must give exactly the wanted lines from that time on, wherever `since`
    falls (inside a line, on a line, before the first, after the last), and a cut line or a stray line is skipped."""
    monkeypatch.setattr(ops, "REPO", str(tmp_path))
    d = tmp_path / "data" / "j" / "20261201-000000"
    d.mkdir(parents=True)
    rows, wanted = [], []
    for i in range(30000):
        t = 1000.0 + i * 0.5
        if i % 997 == 0:
            e = {"t": t, "type": "settle", "key": f"btc-{i}", "pnl": float(i)}
            wanted.append(e)
        else:
            e = {"t": t, "type": "fv", "key": "btc-1", "pad": "x" * 60}
        rows.append(line(e))
    rows.insert(5, "not json at all")
    rows.insert(20000, '{"t":9000,"type":"settle","key":"cut"')                         # a cut line in the middle
    (d / "events.jsonl").write_text("\n".join(rows) + "\n")
    assert os.path.getsize(d / "events.jsonl") > 1_000_000
    for since in (0.0, 999.0, 1000.0, 1000.25, 4000.0, 9000.1, 15000.0, 15999.5, 16000.0, 99999.0):
        got = [e["key"] for e in makerstats.read_since("data/j", since, {"settle"}) if e["key"] != "cut"]
        assert got == [e["key"] for e in wanted if e["t"] >= since], since
    bounded = makerstats.read_since("data/j", 4000.0, {"settle"}, until_ts=9000.0)
    assert [e["key"] for e in bounded] == [e["key"] for e in wanted if 4000.0 <= e["t"] < 9000.0]
    assert makerstats.read_since("data/none", 0.0) == [] and makerstats.run_spans("data/none") == []


def test_a_run_that_ended_before_the_time_is_not_opened(tmp_path, monkeypatch):
    monkeypatch.setattr(ops, "REPO", str(tmp_path))
    put_run(tmp_path, "j", "20261101-000000", [{"t": 100.0, "type": "settle", "key": "btc-1", "pnl": 1.0}])
    os.utime(tmp_path / "data" / "j" / "20261101-000000" / "events.jsonl", (500, 500))
    assert makerstats.read_since("data/j", 600.0, {"settle"}) == []
    assert len(makerstats.read_since("data/j", 0.0, {"settle"})) == 1


# ---------------------------------------------------------------- the numbers
def test_the_numbers_of_a_launch(tmp_path, monkeypatch):
    fake_repo(tmp_path, monkeypatch)
    d = makerstats.build(now=K2 + 7300)
    t1, t2 = d["launches"]
    assert [l["n"] for l in d["launches"]] == [1, 2]
    # test 1: four windows, +1.30 +1.05 -1.15 -3.15
    assert t1["windows"] == 4 and (t1["won"], t1["lost"]) == (2, 2) and t1["pnl"] == pytest.approx(-1.95)
    assert (t1["best"], t1["worst"]) == (1.30, -3.15) and t1["rules"] == ["старое", "v2"]
    assert [k["reason"] for k in t1["kills"]] == ["daily loss limit 5.0 reached"]
    assert t1["hours"] == pytest.approx((1680 + 3500 + 3500) / 3600)                   # two runs: from their first to their last record
    # test 2: three windows (the duplicate settle of the last window is ignored)
    assert t2["windows"] == 3 and (t2["won"], t2["lost"]) == (2, 1) and t2["pnl"] == pytest.approx(2.20)
    assert t2["paired"] == 1 and t2["paired_shares"] == 10.0 and t2["unpaired_shares"] == 10.0
    assert t2["fills"] == 4 and t2["shares"] == 30.0 and t2["avg_price"] == pytest.approx((5 * .47 + 5 * .6 + 10 * .4 + 10 * .5) / 30)
    assert t2["per_share_c"] == pytest.approx(100 * 2.20 / 30)
    assert t2["orders"] == 4 and t2["filled_orders"] == 2 and t2["rejected"] == {"post_only_would_cross": 1}
    assert t2["cancel_calls"] == 3 and t2["cancel_late"] == 1
    assert t2["place_ms"] == {"n": 4, "med": 340.0, "p95": 1200.0}                    # 4 samples: the upper median
    assert t2["cancel_ms"] == {"n": 3, "med": 420.0, "p95": 1500.0}
    assert t2["markout_c"][5] == pytest.approx(100 * (0.02 * 5 - 0.01 * 15) / 20) and t2["markout_c"][30] == pytest.approx(5.0)
    assert t2["reported_ms"]["ping"]["med"] == 30.0 and t2["reported_ms"]["http_place"]["med"] == 290.0
    assert t2["rules"] == ["v2"] and t2["hours"] == pytest.approx((1920 + 7200) / 3600)
    # all of it together; days by the window's end (UTC)
    assert d["total"]["windows"] == 7 and d["total"]["pnl"] == pytest.approx(0.25) and d["total"]["won"] == 4
    assert d["days"] == [("2026-11-26", 4, pytest.approx(-1.95)), ("2026-12-01", 3, pytest.approx(2.20))]
    assert d["first_t"] == T1 and d["last"]["t"] == K2 + 1800
    # the paper twin since the launch: 3 windows (the one before it is out), 2 of them are the live ones
    tw = d["twin"]
    assert tw["windows"] == 3 and (tw["won"], tw["lost"]) == (2, 1) and tw["pnl"] == pytest.approx(-2.0)
    assert tw["common"] == 2 and tw["live"] == pytest.approx(-0.10) and tw["paper"] == pytest.approx(-4.0)
    # 3 windows in 2 hours: too few to call a pace
    assert d["gate"] == {"need": 300, "have": 3, "rate_per_h": None, "eta_days": None}


def test_the_pace_and_the_eta_come_from_the_hours_the_maker_ran(tmp_path, monkeypatch):
    fake_repo(tmp_path, monkeypatch, twin=False)
    # 12 more windows in test 2's run: 15 windows in 2.5 hours
    more = [settle(f"btc-{K2 + 900 + 300 * i}", 0.1, 5.0, 5.0) for i in range(12)]
    p = tmp_path / "data" / "jm" / "20261201-173752" / "events.jsonl"
    rows = sorted([json.loads(x) for x in p.read_text().splitlines()] + more, key=lambda e: e["t"])        # a journal is in time order
    p.write_text("\n".join(line(e) for e in rows) + "\n")
    d = makerstats.build(now=K2 + 7300)
    g = d["gate"]
    assert g["have"] == 15 and g["rate_per_h"] == pytest.approx(15 / ((7200 - 50) / 3600), abs=0.01)      # from the run's first order on
    assert g["eta_days"] == pytest.approx((300 - 15) / g["rate_per_h"] / 24, abs=0.01) and d["twin"] is None
    assert "темп 7.6 окна в час, пока котирует; ещё ~1.6 дня" in notify.format_maker_since(data=d, now=K2 + 7300)
    assert d["launches"][-1]["quote_hours"] == pytest.approx((7200 - 50) / 3600) and d["launches"][-1]["hours"] > d["launches"][-1]["quote_hours"]


def test_without_start_markers_the_whole_journal_is_one_launch(tmp_path, monkeypatch):
    fake_repo(tmp_path, monkeypatch, markers=False)
    d = makerstats.build(now=K2 + 7300)
    assert len(d["launches"]) == 1 and d["launches"][0]["windows"] == 7 and d["launches"][0]["t0"] == T1


def test_nothing_to_report_without_a_journal(tmp_path, monkeypatch):
    fake_repo(tmp_path, monkeypatch)
    monkeypatch.setattr(ops, "REPO", str(tmp_path / "empty"))
    assert makerstats.build() is None
    assert "журнала мейкера ещё нет" in notify.format_maker_since()
    assert makerstats.stats([])["windows"] == 0 and makerstats.stats([])["per_share_c"] is None
    assert makerstats.rule_label(None) == "старое" and makerstats.rule_label(V3) == "v3" and makerstats.rule_label(V2) == "v2"


# ---------------------------------------------------------------- the Telegram text
def test_the_whole_story_in_plain_russian(tmp_path, monkeypatch):
    fake_repo(tmp_path, monkeypatch)
    (tmp_path / "data" / "state" / "wallet.json").write_text(json.dumps({"t": K2 + 7000, "usd": 369.74}))
    msg = notify.format_maker_since(now=K2 + 7300)
    assert balanced(msg) and len(msg) < 3900
    for part in ("Мейкер · реальные деньги · с самого начала", "с 26 ноя 14:17 UTC · сейчас 🟢 работает", "лимиты: 5 акций · стоп −$20 в день",
                 "<b>Итог за всё время</b>", "<b>+0.25$</b> · окон 7 (+4/−3)", "лучшее окно +2.30$ · худшее −3.15$",
                 "кошелёк: 369.74$", "сейчас в позиции окон 1: Up 5 · Down 0 · худший случай −2.30$",
                 "<b>тест 1</b> · с 26 ноя 14:17 · работал", "правило старое → v2", "<b>−1.95$</b> · окон 4 (+2/−2)", "⛔ дневной стоп 26 ноя",
                 "<b>тест 2</b> · с 1 дек 17:38 · идёт 2 ч", "правило v2", "<b>+2.20$</b> · окон 3 (+2/−1)", "+7.3¢ на акцию",
                 "26 ноя  −1.95$ · окон 4", "1 дек  +2.20$ · окон 3 ← сегодня", "стоп при −20$",
                 "<b>Тест 2 подробно</b>", "заявок поставлено 4 → исполнено 2 (50.0%)", "куплено 30 акций по 0.48 на 14.35$", "(исполнений 4)",
                 "окон с парой Up+Down 1 из 3 · акций в паре 10, без пары 10", "итог на 1 акцию: +7.3¢", "через 5 с", "через 30 с",
                 "отказы биржи: post_only_would_cross 1",
                 "поставить 340 мс (p95 1200) · снять 420 мс (p95 1500) · связь 30 мс", "из них сам запрос к бирже: заявка 290 мс · снятие 380 мс",
                 "не успели снять 1 из 3 раз", "в тесте 1 было: поставить 155 мс · снять 190 мс",
                 "<b>Бумажный близнец</b> (то же правило без денег) за время теста 2", "окон 3 (+2/−1) · −2.00$",
                 "в одних и тех же 2 окнах: живой −0.10$, бумага −4.00$",
                 "окон 3 из ~300 нужных для вывода (1%)", "дневных стопов в тесте 2: 0 (стоп при −20$)", "одно окно дало от −1.20$ до +2.30$",
                 "остановим тест, если на ~300 окнах итог на акцию ниже нуля при плюсовой бумаге или дневной стоп сработает два дня подряд",
                 "<i>Окно = один 5-минутный рынок BTC.", "комиссии у мейкера нет", "v2 = фаворит ближе к цене"):
        assert part in msg, part
    assert "темп" not in msg                                                       # 3 windows: no pace is claimed


def test_a_stopped_maker_is_said_plainly_and_nothing_is_invented(tmp_path, monkeypatch):
    fake_repo(tmp_path, monkeypatch, state="inactive", twin=False)
    msg = notify.format_maker_since(now=K2 + 90000)
    assert balanced(msg) and "⚪ выключен · запуск: /restart pmbot-maker-live" in msg and "работал" in msg and "идёт" not in msg
    assert "Бумажный близнец" not in msg and "сейчас в позиции" not in msg           # the newest report is a day old
    assert "1 дек" in msg and "закрытых окон пока нет" in msg                         # no window closed today (UTC day of `now`)


def test_a_quiet_launch_has_no_division_by_zero(tmp_path, monkeypatch):
    fake_repo(tmp_path, monkeypatch, twin=False)
    d = makerstats.build(now=K2 + 7300)
    last = d["launches"][-1]
    for k in ("windows", "won", "lost", "pnl", "fills", "shares", "notional", "orders", "filled_orders", "paired", "paired_shares",
              "unpaired_shares"):
        last[k] = 0
    last.update(best=None, worst=None, avg_price=None, per_share_c=None, place_ms=None, cancel_ms=None, cancel_calls=0, kills=[],
                markout_c={}, rejected={}, reported_ms={}, windows_list=[])
    d["total"].update(windows=0, won=0, lost=0, pnl=0.0, best=None, worst=None)
    d["days"], d["last"], d["gate"] = [], None, {"need": 300, "have": 0, "rate_per_h": None, "eta_days": None}
    msg = notify.format_maker_since(data=d, now=K2 + 7300)
    assert balanced(msg) and "закрытых окон с позицией пока нет" in msg and "окон 0 из ~300 нужных для вывода (0%)" in msg


def test_the_half_hour_report_points_to_the_whole_story_and_shows_the_http_time():
    from test_maker_report import sample
    msg = notify.maker_report(sample(lat={**sample()["lat"], "http_place": {"n": 148, "med": 120.4, "p95": 300.0},
                                          "http_cancel": {"n": 140, "med": 160.0, "p95": 400.0}}))
    assert "/makerall" in msg and "из них сам запрос к бирже: заявка 120 мс · снятие 160 мс" in msg and balanced(msg)
    assert "из них сам" not in notify.maker_report(sample())                          # old records have no HTTP time
    assert "/makerall" not in notify.maker_report(sample(mode="paper", lat={}, broker={}, balance=None), "pmbot-maker-v2")


# ---------------------------------------------------------------- the control bot
def load_tg():
    spec = importlib.util.spec_from_file_location("tg", os.path.join(ROOT, "scripts", "tg_bot.py"))
    tg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tg)
    return tg


def test_the_command_is_wired_into_the_control_bot(monkeypatch):
    tg = load_tg()
    assert "/makerall" in tg.COMMANDS and "/makerall" in tg.VIEWER_COMMANDS and "/makerall —" in tg.HELP
    src = open(os.path.join(ROOT, "scripts", "tg_bot.py")).read()
    assert '("/makerall",' in src                                                    # in the command menu too
    monkeypatch.setattr(tg.notify, "format_maker_since", lambda *a, **k: "TOTAL")
    assert tg.COMMANDS["/makerall"]("") == "TOTAL"


def test_the_total_comes_after_each_digest_while_the_maker_works_or_worked_today(tmp_path, monkeypatch):
    tg = load_tg()
    sent = []
    monkeypatch.setattr(tg, "send", sent.append)
    monkeypatch.setattr(tg.notify, "format_maker_since", lambda unit="u", data=None, now=None: "TOTAL")
    w = tg.Watcher.__new__(tg.Watcher)
    fake_repo(tmp_path, monkeypatch, state="active")
    assert w.maker_total(now=K2 + 7300) == "TOTAL" and sent == ["TOTAL"]             # running: always
    monkeypatch.setattr(ops, "unit_state", lambda u: ("inactive", None))
    assert w.maker_total(now=K2 + 1800 + 3600) == "TOTAL"                            # stopped, its last report is 1 h old: still sent
    assert w.maker_total(now=K2 + 1800 + 90000) is None and len(sent) == 2           # stopped for over a day: silent
    monkeypatch.setattr(ops, "REPO", str(tmp_path / "empty"))
    assert w.maker_total(now=K2 + 7300) is None                                      # never ran here: silent
    monkeypatch.setattr(ops, "unit_state", lambda u: ("active", None))
    monkeypatch.setattr(tg.notify, "format_maker_since", lambda *a, **k: 1 / 0)
    assert w.maker_total(now=K2 + 7300) is None and len(sent) == 2                   # a fault is logged, never raised into the watcher


def test_the_digest_sends_the_total_after_itself(monkeypatch):
    tg = load_tg()
    sent = []
    monkeypatch.setattr(tg, "send", sent.append)
    monkeypatch.setattr(tg.notify, "format_digest", lambda since, hours: "DIGEST")
    w = tg.Watcher.__new__(tg.Watcher)
    w.maker_total = lambda now=None: sent.append("TOTAL")
    w.digest(1_800_000_000 - 1_800_000_000 % 86400 + 6 * 3600)
    assert sent == ["DIGEST", "TOTAL"]


# ---------------------------------------------------------------- the SDK's HTTP time
def rec(msg, *args):
    return logging.LogRecord("x", logging.DEBUG, "f", 1, msg, args, None)


def test_only_the_http_time_of_an_order_a_cancel_and_a_ping_is_kept():
    got = []
    h = HttpTimes(lambda op, ms: got.append((op, ms)))
    ok = "polymarket http %s %s -> %d in %.1fms"
    h.emit(rec(ok, "POST", "/order", 200, 312.46))
    h.emit(rec(ok, "DELETE", "/orders", 200, 401.0))
    h.emit(rec(ok, "DELETE", "/order", 200, 390.0))
    h.emit(rec(ok, "GET", "/midpoint", 200, 31.0))
    h.emit(rec(ok, "GET", "/data/order/0xabc", 200, 50.0))                            # an order read: not one of the three
    h.emit(rec(ok, "POST", "/heartbeats", 200, 20.0))
    h.emit(rec("polymarket http %s %s failed in %.1fms: %s", "POST", "/order", 90.0, "boom"))   # a failure line has no status
    h.emit(rec("RTDS reconnect failed: %r; rescheduling", "x"))
    h.emit(rec(ok, "POST", "/order", 200, "not a number"))                            # a fault is swallowed
    h.emit(rec(ok, "POST", "/order"))                                                 # wrong arguments too
    assert got == [("http_place", 312.5), ("http_cancel", 401.0), ("http_cancel", 390.0), ("http_ping", 31.0)]


def test_the_sdk_logger_keeps_numbers_only_and_prints_nothing(caplog):
    got = []
    lg = sdk_logger(lambda op, ms: got.append((op, ms)))
    assert lg.propagate is False and lg.isEnabledFor(logging.DEBUG) and len(lg.handlers) == 1
    with caplog.at_level(logging.DEBUG):
        lg.debug("polymarket http %s %s -> %d in %.1fms", "POST", "/order", 200, 150.0)
        lg.warning("polymarket http %s %s failed in %.1fms: %s", "POST", "/order", 10.0, "x")
    assert got == [("http_place", 150.0)] and caplog.records == []                      # nothing reached the root logger
    sdk_logger(lambda *a: None)
    assert len(lg.handlers) == 1                                                       # a second start does not stack handlers


def test_the_broker_hands_the_sdk_that_logger_and_reports_the_http_time():
    seen = {}

    class SDK:
        @staticmethod
        async def create(**kw):
            seen.update(kw)
            return FakeClient()

    import polymarket
    real = getattr(polymarket, "AsyncSecureClient", None)
    polymarket.AsyncSecureClient = SDK
    try:
        from pmbot.bot.maker_live import MakerLiveBroker, MakerLiveCfg
        b = MakerLiveBroker(MakerLiveCfg(), geoblock_get=OK_GEO, env=ENV)
        b._user_stream = lambda: asyncio.sleep(3600)
        b._upkeep_loop = lambda: asyncio.sleep(3600)

        async def go():
            assert await b.start()
            b._stopping = True
            for t in b._tasks:
                t.cancel()
        run(go())
    finally:
        if real is not None:
            polymarket.AsyncSecureClient = real
    lg = seen["logger"]
    assert lg is not None and lg.propagate is False
    lg.debug("polymarket http %s %s -> %d in %.1fms", "POST", "/order", 200, 280.0)      # the SDK logs through it
    lg.debug("polymarket http %s %s -> %d in %.1fms", "DELETE", "/orders", 200, 350.0)
    rep = b.latency_report()
    assert rep["http_place"] == {"n": 1, "med": 280.0, "p95": 280.0, "max": 280.0} and rep["http_cancel"]["med"] == 350.0
    assert rep["place"] == {"n": 0} and b.latency_report()["http_place"] == {"n": 0}


def test_the_server_report_shows_the_ping_and_the_http_time(capsys):
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import report_journal as rj
    ev = [{"t": 1.0, "type": "mm_quote"}, placed(2.0, 300.0), placed(3.0, 340.0),
          report(4.0, ping={"n": 100, "med": 30.0, "p95": 45.0}, http_place={"n": 2, "med": 290.0, "p95": 330.0},
                 http_cancel={"n": 2, "med": 380.0, "p95": 400.0}),
          report(5.0, ping={"n": 100, "med": 50.0, "p95": 79.0})]
    rj.maker_live_report(ev)
    out = capsys.readouterr().out
    assert "ping ms 40 (p95 62)" in out and "HTTP of the SDK: place 290 ms, cancel 380 ms" in out


def test_the_hourly_server_report_carries_the_same_story_as_plain_text(tmp_path, monkeypatch):
    fake_repo(tmp_path, monkeypatch)
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import server_report
    text = server_report.maker_since()
    assert "Мейкер · реальные деньги · с самого начала" in text and "<b>" not in text and "<i>" not in text
    assert "тест 2" in text and "+2.20$" in text
    monkeypatch.setattr(notify, "format_maker_since", lambda *a, **k: 1 / 0)
    assert server_report.maker_since().startswith("не удалось собрать: ZeroDivisionError")           # never costs the report


def test_a_dust_window_counts_like_everywhere_else_won_above_zero_lost_below(tmp_path, monkeypatch):
    """The 30-minute report and the hourly server report say "lost" for any pnl < 0: a 0.01-share leftover that cost a tenth of a cent
    (1 Dec 19:20) is a lost window here too, or the same day would read +6/-5 in one message and +6/-6 in the next."""
    fake_repo(tmp_path, monkeypatch, twin=False)
    p = tmp_path / "data" / "jm" / "20261201-173752" / "events.jsonl"
    rows = sorted([json.loads(x) for x in p.read_text().splitlines()]
                  + [settle(f"btc-{K2 + 900}", -0.0011, 0.0, 0.01, cost=0.0011), settle(f"btc-{K2 + 1200}", 0.0, 0.0, 0.0, cost=0.0)],
                  key=lambda e: e["t"])
    p.write_text("\n".join(line(e) for e in rows) + "\n")
    t2 = makerstats.build(now=K2 + 7300)["launches"][-1]
    assert (t2["windows"], t2["won"], t2["lost"]) == (5, 2, 2) and t2["windows"] - t2["won"] - t2["lost"] == 1      # one exactly 0
    assert "(+2/−2" in notify.format_maker_since(now=K2 + 7300)


def test_the_server_report_splits_the_fills_a_late_cancel_could_not_stop(capsys):
    """reports/103: 28 of the live test's first 61 fills came while our cancel was on its way; the run report shows what they earned."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import report_journal as rj
    k = "btc-1796148600"
    ev = [{"t": 1.0, "type": "mm_quote"},
          {"t": 2.0, "type": "fill", "key": k, "side": "U", "price": 0.5, "size": 5.0, "order_id": "late1"},
          {"t": 2.0, "type": "mm_fill", "key": k, "side": "U", "price": 0.5, "size": 5.0, "edge": -0.02},
          {"t": 2.1, "type": "order_cancelled", "order_ids": [], "not_canceled": {"late1": "matched"}},
          {"t": 3.0, "type": "fill", "key": k, "side": "D", "price": 0.4, "size": 5.0, "order_id": "ok1"},
          {"t": 3.0, "type": "mm_fill", "key": k, "side": "D", "price": 0.4, "size": 5.0, "edge": 0.03},
          {"t": 9.0, "type": "settle", "key": k, "winner": "Down", "up": 5.0, "down": 5.0, "pnl": 0.5}]
    rj.maker_report(ev)
    out = capsys.readouterr().out
    late = next(x for x in out.splitlines() if "filled while our cancel was on its way" in x)
    other = next(x for x in out.splitlines() if "all other fills" in x)
    assert "-2.00" in late and "-50.00 (5)" in late and "+3.00" in other and "+60.00 (5)" in other
    assert "fill known after" not in out                                      # paper journals (no placed orders) print no such line


def test_the_server_report_shows_how_late_a_live_fill_is_known_and_the_holds_it_caused(capsys):
    """reports/105 section 9: the delay between the exchange's match and our count of it is what let two 5-share bids follow a fill
    that was not counted yet (Down 15 under a 10-share cap)."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import report_journal as rj
    k = "btc-1796148600"
    ev = [{"t": 1.0, "type": "order_placed", "order_id": "a"}]
    for i, lag in enumerate((120, 300, 900, 2600)):
        ev.append({"t": 2.0 + i, "type": "mm_fill", "key": k, "side": "D", "price": 0.5, "size": 5.0, "edge": 0.01, "lag_ms": lag})
    ev += [{"t": 7.0, "type": "mm_late_hold", "key": k, "side": "D", "have": 5.0, "hold_ms": 6000},
           {"t": 9.0, "type": "settle", "key": k, "winner": "Down", "up": 0.0, "down": 20.0, "pnl": 10.0}]
    rj.maker_report(ev)
    out = capsys.readouterr().out
    line = next(x for x in out.splitlines() if "fill known after" in x)
    assert "median 900" in line and "max 2600" in line and "over 1 s 1 of 4" in line and "held after a late cancel: 1" in line


# ---------------------------------------------------------------- reports/104: one failed heartbeat is not an alarm
def test_one_failed_heartbeat_is_not_an_alert_two_in_a_row_are_and_the_all_clear_follows():
    from pmbot.bot.alerts import TelegramAlerts
    a = TelegramAlerts(token="", chat="", config_path="config/maker_live.toml", mode="live")
    assert a.render("api_error", {"op": "heartbeat", "err": "TransportError", "error": "Request failed", "backoff_s": 2.0}) is None
    assert a.render("heartbeat_error", {"error": "Request failed", "n": 1}) is None
    msg = a.render("heartbeat_error", {"error": "Request failed", "n": 2})      # the skipped one did not use up the rate limit
    assert msg and "нет связи с биржей" in msg and "n=2" in msg and balanced(msg)
    assert "заявки на обе стороны" not in msg and "Мейкер · живой тест" in msg      # the short name in the header
    ok = a.render("heartbeat_ok", {"after": 3})
    assert ok.startswith("✅") and "3 heartbeat подряд" in ok and balanced(ok)
    assert a.render("heartbeat_ok", {"after": 1}) is None
    assert a.render("api_error", {"op": "place", "err": "TransportError", "error": "x", "backoff_s": 2.0})   # other calls still alert
    b = TelegramAlerts(token="", chat="", config_path="config/lock_99_live.toml", mode="live")
    assert b.render("heartbeat_error", {"error": "other brokers log no n"})                                   # unchanged for them


def test_the_live_broker_counts_failed_heartbeats_in_a_row_and_logs_the_all_clear():
    import asyncio
    from test_maker_live import J
    j = J()
    b = broker(journal=j)
    calls = {"n": 0}
    script = [RuntimeError("Request failed"), RuntimeError("Request failed"), None, RuntimeError("x"), None]

    async def hb():
        r = script[calls["n"]]
        calls["n"] += 1
        if r is not None:
            raise r
        if calls["n"] >= len(script):
            b._stopping = True
    b._heartbeat_once = hb
    b.lc.heartbeat_s = 0.0
    asyncio.run(b._heartbeat_loop())
    errs = j.of("heartbeat_error")
    assert [e["n"] for e in errs] == [1, 2, 1] and [e["after"] for e in j.of("heartbeat_ok")] == [2]
    assert [e["op"] for e in j.of("api_error")] == ["heartbeat"] * 3 and b._hb_fail == 0


def test_the_run_report_splits_maker_fills_by_price_band(capsys):
    """reports/104: the centre of the book (0.40-0.60) is where our fills lost; the hourly report shows every maker's fills by price."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import report_journal as rj
    k = "btc-1796148600"
    ev = [{"t": 1.0, "type": "mm_quote"},
          {"t": 2.0, "type": "mm_fill", "key": k, "side": "U", "price": 0.5, "size": 5.0, "edge": 0.01},
          {"t": 3.0, "type": "mm_fill", "key": k, "side": "D", "price": 0.85, "size": 5.0, "edge": 0.02},
          {"t": 9.0, "type": "settle", "key": k, "winner": "Down", "up": 5.0, "down": 5.0, "pnl": -0.35}]
    rj.maker_report(ev)
    out = capsys.readouterr().out
    centre = next(x for x in out.splitlines() if "price 0.40-0.60" in x)
    top = next(x for x in out.splitlines() if "price 0.80-1.00" in x)
    assert "-50.00 (5)" in centre and "+15.00 (5)" in top
