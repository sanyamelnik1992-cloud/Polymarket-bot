"""reports/165: the paper log of the GPU rental perpetuals (pmbot/gpuidx.py, scripts/run_gpu_index.py, config/gpu_index.toml). No orders, no keys."""
import importlib.util
import json
import os
import time

import pytest

from pmbot import gpuidx as G

T0 = 499_000 * 3600 + 260                                  # hh:04:20 of some hour


def cfg(**kw):
    d = dict(chips={"H100": 99}, exam=["H100"], usd=100.0)
    d.update(kw)
    return G.Cfg(**d)


def book(bid, ask, q=1e6):
    return dict(bids=[(bid, q)], asks=[(ask, q)])


def run(c, prices, index, funding=()):
    """prices = [(bid, ask)], index = [value or None], one pair per hour; funding = {hour number: rate}"""
    st, out = G.new_state(), []
    for i, ((b, a), x) in enumerate(zip(prices, index)):
        now = T0 + 3600 * i
        f = [(now - 260, dict(funding)[i])] if i in dict(funding) else []
        out += G.step(c, st, now, {"H100": dict(index=x, funding=f, **book(b, a))})
        st = json.loads(json.dumps(st))                    # what a restart would read back
    return st, out


def test_the_config_is_the_frozen_rule():
    c = G.load_cfg("config/gpu_index.toml")
    assert (c.look_h, c.thr, c.fee, c.minute, c.usd) == (3, 0.002, 0.00025, 4, 100)
    assert c.chips == {"H100": 99, "B300": 100, "B200": 101, "H200": 111} and c.exam == ["H100", "B300", "B200"] and c.out_dir == "data/gpuidx"


@pytest.mark.parametrize("bad", ["thr = 0.0", "exam = ['XYZ']", "look_h = 0", "minute = 60", "fee = 0.5"])
def test_a_bad_config_is_refused(tmp_path, bad):
    k = bad.split(" ")[0]
    base = {"exam": "exam = ['A']"}
    base[k] = bad
    p = tmp_path / "c.toml"
    p.write_text("\n".join(base.values()) + "\n[chips]\nA = 1\n")
    with pytest.raises(ValueError):
        G.load_cfg(p)


def test_impact_price_walks_the_book():
    assert G.impact([(2.0, 100)], 100) == pytest.approx(2.0)
    p = G.impact([(2.0, 25), (2.5, 100)], 100)             # $50 at 2.0 = 25 pieces, $50 at 2.5 = 20
    assert p == pytest.approx(100 / 45)
    assert G.impact([(2.0, 10)], 100) is None and G.impact([], 100) is None


def test_the_signal_turns_and_keeps_the_position():
    c = cfg()
    assert G.want_of({"10": 1.0, "13": 1.002}, 13, c, 0) == (1, pytest.approx(0.002))
    assert G.want_of({"10": 1.0, "13": 0.998}, 13, c, 1)[0] == -1
    assert G.want_of({"10": 1.0, "13": 1.001}, 13, c, -1)[0] == -1          # in between: keep
    assert G.want_of({"13": 1.5}, 13, c, 1) == (1, None)                    # a missing print: keep


def test_one_long_trade_with_costs_and_funding():
    c = cfg()
    px = [(10.0, 10.0)] * 3 + [(10.0, 10.02), (10.1, 10.12), (10.2, 10.22)]
    st, out = run(c, px, [1.0, 1.0, 1.0, 1.01, 1.02, 1.03], {2: 0.01, 4: 0.001, 5: -0.0005})
    assert [(o[1], o[2], o[3], o[4]) for o in out] == [("H100", "open", 1, 10.02)]
    s = st["chips"]["H100"]
    # the 1 % payment of hour 2 came before the trade: not ours; then a long pays 0.1 % and gets 0.05 %
    assert s["fund"] == pytest.approx(-0.001 + 0.0005)
    assert s["eq"] == pytest.approx(10.21 / 10.02 - 1 - c.fee - 0.0005)
    assert sum(s["days"].values()) == pytest.approx(s["eq"])


def test_a_switch_closes_and_opens_at_the_worse_side():
    c = cfg()
    px = [(10.0, 10.02)] * 4 + [(9.9, 9.92)] * 4
    st, out = run(c, px, [1.0, 1.0, 1.0, 1.01, 0.99, 0.99, 0.99, 0.99])
    assert [(o[2], o[3], o[4]) for o in out] == [("open", 1, 10.02), ("close", 1, 9.9), ("open", -1, 9.9)]
    s = st["chips"]["H100"]
    assert s["pos"] == -1 and s["trades"] == 2
    assert s["real"] == pytest.approx(9.9 / 10.02 - 1 - 3 * c.fee) and s["eq"] == pytest.approx(s["real"] - (9.91 / 9.9 - 1))


def test_a_short_is_paid_by_a_positive_rate():
    st, _ = run(cfg(), [(10.0, 10.0)] * 5, [1.0, 1.0, 1.0, 0.99, 0.98], {4: 0.002})
    assert st["chips"]["H100"]["pos"] == -1 and st["chips"]["H100"]["fund"] == pytest.approx(0.002)


def test_a_thin_or_missing_book_changes_nothing():
    c = cfg()
    st = G.new_state()
    for i, x in enumerate([1.0, 1.0, 1.0]):
        G.step(c, st, T0 + 3600 * i, {"H100": dict(index=x, funding=[], **book(10, 10))})
    assert G.step(c, st, T0 + 3 * 3600, {"H100": dict(index=1.05, funding=[], bids=[(10, 1)], asks=[(10, 1)])}) == []
    assert G.step(c, st, T0 + 4 * 3600, {}) == [] and st["chips"]["H100"]["pos"] == 0
    assert "позиций нет" in G.note(c, st, T0 + 4 * 3600) and "нет позиции" in G.summary(c, st, T0 + 4 * 3600)


def exam_state(rows):
    d0 = (T0 // 86400) * 86400
    day = lambda i: time.strftime("%Y-%m-%d", time.gmtime(d0 + 86400 * i))  # noqa: E731
    ch = {s: {"days": {day(i + 1): r[j] for i, r in enumerate(rows)}, "eq": sum(r[j] for r in rows), "pos": 0, "fund": 0.0, "trades": 1, "sig": None} for j, s in enumerate(("H100", "B300"))}
    for c in ch.values():
        c["days"][day(0)] = 0.5                            # the day of the first trade is not complete: not counted
        c["days"][day(len(rows) + 1)] = -0.5               # today: not counted either
    return {"chips": ch, "start": day(0)}, d0 + 86400 * (len(rows) + 1) + 3600


def test_the_exam_was_written_before_the_data():
    c = cfg(chips={"H100": 99, "B300": 100}, exam=["H100", "B300"])
    good = [(0.01, 0.01)] * 9 + [(-0.005, -0.005)] * 5
    st, now = exam_state(good)
    assert G.exam(c, st, now) == (14, pytest.approx(0.065), 9, pytest.approx(0.065), "сдан")
    st, now = exam_state(good[:13])
    assert G.exam(c, st, now)[0] == 13 and G.exam(c, st, now)[4] is None
    for rows in ([(0.01, 0.01)] * 8 + [(-0.001, -0.001)] * 6,                # too few plus days
                 [(-0.01, 0.05)] * 9 + [(0.0, -0.01)] * 5,                   # H100 minus
                 [(0.001, 0.001)] * 10 + [(-0.01, -0.01)] * 4):              # minus in all
        st, now = exam_state(rows)
        assert G.exam(c, st, now)[4] == "не сдан"
    assert "экзамен" in G.note(c, st, now) and "не сдан" in G.summary(c, st, now)


def _runner():
    spec = importlib.util.spec_from_file_location("run_gpu_index", os.path.join(os.path.dirname(__file__), "..", "scripts", "run_gpu_index.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_hourly_pass_writes_its_files_and_survives_bad_answers(tmp_path, monkeypatch):
    mod = _runner()
    c = cfg(out_dir=str(tmp_path))
    now = [T0 + 0.0]
    monkeypatch.setattr(mod.time, "time", lambda: now[0])
    idx = [1.0]
    asked = []

    def get(path, tries=5):
        asked.append(path)
        if path == "tickers":
            return [{"symbol": "H100-USD", "index_price": str(idx[0]), "mark_price": "10", "open_interest": "5"}, {"symbol": "BTC-USD", "index_price": "1", "mark_price": "1"}]
        if path.startswith("book"):
            return {"bids": [["10.0", "100"]], "asks": [["10.02", "100"]]}
        return [{"timestamp": int((now[0] - 260) * 1000), "funding_rate": "0.0001"}]
    monkeypatch.setattr(mod, "get", get)
    st = G.new_state()
    for i in range(4):
        idx[0] = 1.0 if i < 3 else 1.01
        mod.run_once(c, st)
        now[0] += 3600
    assert len((tmp_path / "rows.csv").read_text().splitlines()) == 4 and (tmp_path / "trades.csv").read_text().count("open") == 1
    assert json.loads((tmp_path / "state.json").read_text())["chips"]["H100"]["pos"] == 1
    assert "H100 лонг" in json.loads((tmp_path / "status.json").read_text())["note"] and "H100: лонг" in (tmp_path / "summary.txt").read_text()
    assert not any("order" in p for p in asked)
    monkeypatch.setattr(mod, "get", lambda path, tries=5: None)              # the exchange does not answer: the hour is skipped
    mod.run_once(c, st)
    assert st["chips"]["H100"]["pos"] == 1


def test_unit_file_registration_and_export(tmp_path):
    svc = open("deploy/pmbot-gpu-index.service").read()
    assert "scripts/run_gpu_index.py config/gpu_index.toml" in svc and "--live" not in svc and "EnvironmentFile" not in svc
    src = open("scripts/run_gpu_index.py").read() + open("pmbot/gpuidx.py").read()
    assert "PRIVATE" not in src and "ornn" not in src.lower()                # only the exchange's own public data
    from pmbot import notify, ops
    assert "pmbot-gpu-index" in ops.RESEARCH_UNITS and "pmbot-gpu-index" in notify.BOTS and ops.STATUS_FILES["pmbot-gpu-index"] == "data/gpuidx/status.json"
    inst = open("deploy/install_units.sh").read()
    for k in ("START_ONCE", "AUTOSTART"):
        assert "pmbot-gpu-index" in inst.split(f'{k}="')[1].split('"')[0].split()
    spec = importlib.util.spec_from_file_location("research_export", "scripts/research_export.py")
    ex = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ex)
    d = tmp_path / "data" / "gpuidx"
    d.mkdir(parents=True)
    for f in ("summary.txt", "trades.csv", "rows.csv", "state.json"):
        (d / f).write_text("1,H100\n")
    ex.main(str(tmp_path / "data"), str(tmp_path / "out"))
    assert sorted(os.listdir(tmp_path / "out" / "gpuidx")) == ["summary.txt", "trades.csv"]          # the index series stays on the server
