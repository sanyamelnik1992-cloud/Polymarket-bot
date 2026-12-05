"""reports/119: the finance daily paper logger (pmbot/findaily.py, scripts/run_findaily.py, config/findaily.toml). No orders. Times
here are synthetic (never today's calendar)."""
import json

import pytest

from pmbot import findaily as F

END = 1_900_000_000.0


def _event(slug="spy-up-or-down-on-december-7-2026", tags=("finance", "daily-close", "indicies"), n=1):
    mk = []
    for i in range(n):
        mk.append({"conditionId": f"0xc{i}", "question": f"Q{i}", "groupItemTitle": f"K{i}",
                   "clobTokenIds": json.dumps([f"T{i}a", f"T{i}b"]), "outcomes": json.dumps(["Up", "Down"]),
                   "endDate": "2030-03-17T21:00:00Z", "orderPriceMinTickSize": 0.01, "feeSchedule": {"rate": 0.05}})
    return {"slug": slug, "tags": [{"slug": t} for t in tags], "markets": mk, "endDate": "2030-03-17T21:00:00Z"}


def _market(end=END):
    return {"cid": "c", "slug": "s", "q": "q", "label": "", "group": "stock", "end": end, "toks": ["A", "B"], "outs": ["Up", "Down"],
            "tick": 0.01, "fee": 0.05}


def test_config_loads():
    cfg = F.load_cfg("config/findaily.toml")
    assert (cfg.lo, cfg.hi, cfg.zone_lo_s, cfg.zone_hi_s, cfg.budget_usd) == (0.85, 0.95, 600, 60, 10.0)
    assert cfg.every_s >= 2 and cfg.out_dir == "data/findaily"
    assert (cfg.gate_n, cfg.gate_max_lost, cfg.gate_min_roi, cfg.gate_min_depth_usd) == (100, 9, 0.01, 8.0)


def test_config_refuses_bad_values(tmp_path):
    for body in ("lo = 0.96\n", "every_s = 1\n", "zone_lo_s = 30\n", "no_such_key = 1\n"):
        p = tmp_path / "c.toml"
        p.write_text(body)
        with pytest.raises(ValueError):
            F.load_cfg(str(p))


def test_which_events_are_watched():
    assert F.wanted({"slug": "spy-up-or-down-on-december-7-2026"})
    assert F.wanted({"slug": "nvda-close-above-on-december-7-2026"})
    assert F.wanted({"slug": "spy-closes-above-on-december-7-2026"})
    assert not F.wanted({"slug": "spy-opens-up-or-down-on-december-7-2026"})       # decided at the open
    assert not F.wanted({"slug": "btc-updown-1d-1796317200"})                       # the crypto daily (another rule)
    assert not F.wanted({"slug": "nvda-quarterly-earnings-beat"})
    assert F.group_of(["forex"]) == "fx" and F.group_of(["commodities"]) == "cmd" and F.group_of(["indicies"]) == "idx"
    assert F.group_of(["finance"]) == "stock"


def test_markets_of():
    ms = F.markets_of(_event(n=2))
    assert len(ms) == 2
    m = ms[0]
    assert m["toks"] == ["T0a", "T0b"] and m["outs"] == ["Up", "Down"] and m["group"] == "idx" and m["fee"] == 0.05
    assert m["end"] == F.parse_t("2030-03-17T21:00:00Z")
    assert F.markets_of(_event(slug="spy-opens-up-or-down-on-x")) == []
    bad = _event()
    bad["markets"][0]["outcomes"] = json.dumps(["A", "B", "C"])
    assert F.markets_of(bad) == []
    nofee = _event()
    nofee["markets"][0].pop("feeSchedule")
    assert F.markets_of(nofee, fee_default=0.07)[0]["fee"] == 0.07


def test_parse_t_and_top():
    assert F.parse_t("2026-12-04 21:21:32.09+00") == pytest.approx(F.parse_t("2026-12-04T21:21:32.09Z"))
    assert F.parse_t("") is None and F.parse_t("nonsense") is None
    lv = [{"price": "0.5", "size": "10"}, {"price": "0.52", "size": "0"}, {"price": "0.49", "size": "3"}, {"bad": 1}]
    assert F.top(lv, 5, desc=True) == [[0.5, 10.0], [0.49, 3.0]]
    assert F.top(lv, 1, desc=False) == [[0.49, 3.0]]


def test_virtual_fak():
    asks = [[0.88, 5], [0.90, 10], [0.95, 100]]
    sh, avg, notional, fee, depth = F.fak(asks, 0.95, 10.0, 0.05)
    assert depth == pytest.approx(0.88 * 5 + 0.90 * 10)                         # the asks at 0.95 are not under hi
    assert notional == pytest.approx(10.0)
    assert sh == pytest.approx(5 + (10 - 4.4) / 0.90)
    assert fee == pytest.approx(0.05 * 0.88 * 0.12 * 5 + 0.05 * 0.9 * 0.1 * (5.6 / 0.9))
    assert avg == pytest.approx(notional / sh)
    sh, avg, notional, fee, depth = F.fak([[0.96, 50]], 0.95, 10.0, 0.05)
    assert sh == 0 and avg is None and depth == 0


def test_decide_ask_zone_side_and_thin_books():
    cfg = F.Cfg()
    m = _market()
    books = {"A": {"b": [[0.86, 20]], "k": [[0.88, 20]]}, "B": {"b": [[0.10, 20]], "k": [[0.13, 20]]}}
    assert F.decide_ask(m, books, END - 700, cfg) is None                        # before the zone
    assert F.decide_ask(m, books, END - 30, cfg) is None                         # in the last minute
    e = F.decide_ask(m, books, END - 300, cfg)
    assert e["side"] == 0 and e["ask"] == 0.88 and e["bid"] == 0.86 and e["rel"] == 300
    assert e["notional"] == pytest.approx(10.0) and e["cost"] == pytest.approx(10.0 + e["fee"])
    thin = {"A": {"b": [[0.86, 1]], "k": [[0.88, 1]]}, "B": {"b": [], "k": []}}
    t = F.decide_ask(m, thin, END - 300, cfg)
    assert t["thin"] and t["depth"] == pytest.approx(0.88)
    out = {"A": {"b": [[0.95, 9]], "k": [[0.96, 9]]}, "B": {"b": [[0.03, 9]], "k": [[0.05, 9]]}}
    assert F.decide_ask(m, out, END - 300, cfg) is None                          # nobody in [0.85, 0.95)


def test_decide_mid():
    cfg = F.Cfg()
    m = _market()
    books = {"A": {"b": [[0.86, 20]], "k": [[0.90, 20]]}, "B": {"b": [[0.09, 20]], "k": [[0.13, 20]]}}
    e = F.decide_mid(m, books, END - 200, cfg)
    assert e["side"] == 0 and e["mid"] == pytest.approx(0.88)
    assert e["cost1"] == pytest.approx(0.88 + 0.01 + 0.05 * 0.88 * 0.12)
    assert F.decide_mid(m, books, END - 601, cfg) is None


def _entry(side=0, pay_prices=("1", "0"), avg=0.9, shares=11.0, depth=20.0, end=END, t=None):
    cost = round(avg * shares * 1.005, 4)
    e = {"cid": "c", "slug": "s", "end": end, "outs": ["Up", "Down"], "group": "stock",
         "ask": {"t": t if t is not None else end - 300, "side": side, "ask": avg, "avg": avg, "shares": shares, "notional": avg * shares,
                 "cost": cost, "depth": depth},
         "mid": {"t": end - 300, "side": side, "mid": avg - 0.01, "cost1": avg}}
    F.settle(e, list(pay_prices))
    return e


def test_settle_and_payout():
    assert F.payout(["1", "0"], 0) == 1.0 and F.payout(["1", "0"], 1) == 0.0
    assert F.payout(["0.5", "0.5"], 1) == 0.5
    assert F.payout(["0.97", "0.03"], 0) is None                                # not resolved yet
    assert F.payout(None, 0) is None
    e = _entry(side=1, pay_prices=("0", "1"))
    assert e["res_ask"]["pay"] == 1.0 and e["res_ask"]["pnl"] == pytest.approx(11.0 - e["ask"]["cost"])
    assert e["res_mid"]["roi"] == pytest.approx(1 / 0.9 - 1, abs=1e-4)
    lost = _entry(side=0, pay_prices=("0", "1"))
    assert lost["res_ask"]["pnl"] == pytest.approx(-lost["ask"]["cost"])
    open_ = {"ask": {"side": 0, "shares": 5, "cost": 4.5}, "mid": None}
    assert F.settle(open_, ["0.6", "0.4"]) is False and open_.get("res_ask") is None


def test_summary_and_verdict():
    cfg = F.Cfg(gate_n=10, gate_max_lost=2)
    es = [_entry(end=END + i * 86400, t=END + i * 86400 - 300) for i in range(8)]
    s = F.summarize(es, cfg, now=END + 9 * 86400)
    assert s["n"] == 8 and s["lost"] == 0 and s["roi"] > 0 and s["days"] == 8 and s["verdict"].startswith("идёт")
    assert s["mid"]["n"] == 8 and s["mid"]["common"] == 8
    es += [_entry(pay_prices=("0", "1"), end=END + (8 + i) * 86400, t=END + (8 + i) * 86400 - 300) for i in range(3)]
    s = F.summarize(es, cfg, now=END + 20 * 86400)
    assert s["lost"] == 3                                          # 2 of them within the first 10 (<= gate_max_lost), but the money:
    assert s["verdict"].startswith("закрыть: доход")
    s = F.summarize(es, F.Cfg(gate_n=10, gate_max_lost=1))
    assert s["verdict"].startswith("закрыть: проиграно 2 из первых 10")
    ok = [_entry(end=END + i * 86400, t=END + i * 86400 - 300) for i in range(10)]
    assert F.summarize(ok, cfg)["verdict"].startswith("проходит")
    thin = [_entry(depth=3.0, end=END + i * 86400, t=END + i * 86400 - 300) for i in range(10)]
    assert "медиана доступного" in F.summarize(thin, cfg)["verdict"]
    txt = F.format_summary(F.summarize(es, cfg))
    assert "Вердикт: закрыть" in txt and "акции" in txt
    assert "входов пока нет" in F.status_note(F.summarize([], cfg), next_end=END)
    assert "Закрытых входов пока нет" in F.format_summary(F.summarize([], cfg))


def test_logger_makes_one_entry_per_market(tmp_path):
    import importlib.util
    import os
    spec = importlib.util.spec_from_file_location("run_findaily", os.path.join(os.path.dirname(__file__), "..", "scripts",
                                                                                "run_findaily.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cfg = F.Cfg(out_dir=str(tmp_path))
    lg = mod.Logger(cfg)
    m = _market()
    lg.markets[m["cid"]] = m
    books = {"A": {"b": [[0.86, 20]], "k": [[0.88, 20]]}, "B": {"b": [[0.10, 20]], "k": [[0.13, 20]]}}
    assert lg.watched(END - 1300) == [] and lg.watched(END - 1000) == [m]
    lg.on_books([m], books, END - 900)                                         # watched, not in the zone yet
    assert lg.entries == {}
    lg.on_books([m], books, END - 500)
    e = lg.entries["c"]
    assert e["ask"]["ask"] == 0.88 and e["mid"]["mid"] == pytest.approx(0.87)
    first = dict(e["ask"])
    books2 = {"A": {"b": [[0.90, 20]], "k": [[0.92, 20]]}, "B": books["B"]}
    lg.on_books([m], books2, END - 490)                                        # one poll later: the ask then is logged, no 2nd entry
    assert e["ask"]["t"] == first["t"] and e["ask"]["after"] == 0.92
    lg.write_books(books, END - 500)
    lg.save(END - 480)
    for f in ("state.json", "summary.json", "summary.txt", "entries.csv", "status.json"):
        assert (tmp_path / f).exists(), f
    assert len((tmp_path / "entries.csv").read_text().splitlines()) == 2
    lg2 = mod.Logger(cfg)                                                      # a restart keeps the entries
    assert "c" in lg2.entries and "c" in lg2.markets


def test_unit_file_and_registration():
    svc = open("deploy/pmbot-findaily.service").read()
    assert "scripts/run_findaily.py config/findaily.toml" in svc and "--live" not in svc and "EnvironmentFile" not in svc
    from pmbot import notify, ops
    assert "pmbot-findaily" in ops.RESEARCH_UNITS and "pmbot-findaily" in notify.BOTS
    inst = open("deploy/install_units.sh").read()
    assert "pmbot-findaily" in inst.split('START_ONCE="')[1].split('"')[0]
