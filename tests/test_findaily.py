"""reports/119: the finance daily paper logger (pmbot/findaily.py, scripts/run_findaily.py, config/findaily.toml). No orders. Times
here are synthetic (never today's calendar)."""
import asyncio
import gzip
import importlib.util
import json
import math
import os

import httpx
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


def _runner():
    spec = importlib.util.spec_from_file_location("run_findaily", os.path.join(os.path.dirname(__file__), "..", "scripts",
                                                                                "run_findaily.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_logger_makes_one_entry_per_market(tmp_path, monkeypatch):
    monkeypatch.delenv("PYTH_API_KEY", raising=False)
    mod = _runner()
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
    assert "scripts/run_findaily.py config/findaily.toml" in svc and "--live" not in svc
    # reports/121: only the optional Pyth key file, never the wallet's env file
    env = [ln.strip() for ln in svc.splitlines() if ln.strip().startswith("EnvironmentFile")]
    assert env == ["EnvironmentFile=-/etc/pmbot/pyth.env"] and "pmbot.env" not in svc
    from pmbot import notify, ops
    assert "pmbot-findaily" in ops.RESEARCH_UNITS and "pmbot-findaily" in notify.BOTS
    inst = open("deploy/install_units.sh").read()
    assert "pmbot-findaily" in inst.split('START_ONCE="')[1].split('"')[0]


# ---------------------------------------------------------------------------------------------- Pyth and the z-rule (reports/121)
def test_pyth_helpers():
    assert F.pyth_symbol("https://pythdata.app/explore/Equity.US.AAPL%2FUSD") == "Equity.US.AAPL/USD"
    assert F.pyth_symbol("https://app.pyth.com/explore/FX.USDXY") == "FX.USDXY"
    assert F.pyth_symbol("https://www.wsj.com/market-data/quotes/index/SPX") is None              # the indices: no feed
    assert F.pyth_symbol("https://example.com/explore/X") is None and F.pyth_symbol(None) is None
    assert F.strike_of("$1,234.5") == 1234.5 and F.strike_of("↑ 760") == 760.0 and F.strike_of("") is None
    v = F.pyth_value({"id": "ab", "price": {"price": "23456789", "conf": "1200", "expo": -5, "publish_time": 1_900_000_000}})
    assert v == pytest.approx((234.56789, 0.012, 1_900_000_000))
    assert F.pyth_value({"price": {}}) is None and F.pyth_value({}) is None
    smp = [(1000 + 10 * i, 100.0 * math.exp(0.001 * (i % 2))) for i in range(31)]                  # 30 returns of 10 bp in 10 s
    assert F.sigma_per_s(smp, 30) == pytest.approx(math.sqrt(1e-7))
    assert F.sigma_per_s(smp[:30], 30) is None                                                     # 29 returns
    assert F.sigma_per_s(smp + [(smp[-1][0], 200.0)], 30) == pytest.approx(math.sqrt(1e-7))       # a repeated publish time
    assert F.z_of(101, 100, 1e-4, 100) == pytest.approx(math.log(1.01) / 1e-3)
    assert F.z_of(99, 100, 1e-4, 100) < 0
    assert F.z_of(101, None, 1e-4, 100) is None and F.z_of(101, 100, None, 100) is None and F.z_of(101, 100, 1e-4, 0) is None
    assert F.side_up({"outs": ["Up", "Down"]}) == 0 and F.side_up({"outs": ["No", "Yes"]}) == 1 and F.side_up({"outs": ["A", "B"]}) is None


def test_decide_z():
    cfg = F.Cfg()
    m = _market()
    books = {"A": {"b": [[0.93, 30]], "k": [[0.95, 30]]}, "B": {"b": [[0.90, 30]], "k": [[0.93, 30]]}}
    e = F.decide_z(m, books, END - 300, cfg, 3.0)
    assert e["side"] == 0 and e["ask"] == 0.95 and e["z"] == 3.0 and e["notional"] <= 10 + 1e-9 and e["shares"] > 10
    assert F.decide_z(m, books, END - 300, cfg, -3.0)["side"] == 1                   # below the reference: Down
    assert F.decide_z(m, books, END - 300, cfg, 2.0) is None                         # |z| < z_min
    assert F.decide_z(m, books, END - 700, cfg, 3.0) is None                         # not in the entry zone
    assert F.decide_z(m, books, END - 30, cfg, 3.0) is None                          # the last minute
    assert F.decide_z(m, books, END - 300, cfg, None) is None
    dear = {"A": {"b": [[0.97, 30]], "k": [[0.98, 30]]}, "B": books["B"]}
    assert F.decide_z(m, dear, END - 300, cfg, 3.0) is None                          # asks above z_cap
    thin = {"A": {"b": [[0.93, 30]], "k": [[0.95, 0.5]]}, "B": books["B"]}
    assert F.decide_z(m, thin, END - 300, cfg, 3.0)["thin"] is True
    assert F.decide_z({**m, "outs": ["A", "B"]}, books, END - 300, cfg, 3.0) is None


def test_markets_of_feed_and_strike():
    ev = _event(slug="aapl-close-above-on-december-7-2026", tags=("finance", "daily-close"))
    ev["markets"][0]["groupItemTitle"] = "$250"
    ev["resolutionSource"] = "https://pythdata.app/explore/Equity.US.AAPL%2FUSD"
    m = F.markets_of(ev)[0]
    assert m["sym"] == "Equity.US.AAPL/USD" and m["k"] == 250.0
    ev["markets"][0]["resolutionSource"] = "https://app.pyth.com/explore/Equity.US.MSFT%2FUSD"     # the market's own source first
    assert F.markets_of(ev)[0]["sym"] == "Equity.US.MSFT/USD"
    ud = F.markets_of(_event())[0]
    assert ud["sym"] is None and ud["k"] is None


def test_settle_and_summary_of_the_z_rule():
    e = {"cid": "c", "slug": "s", "end": END, "outs": ["Up", "Down"], "group": "stock",
         "zr": {"t": END - 300, "side": 0, "ask": 0.95, "z": 3.0, "shares": 10.0, "avg": 0.95, "notional": 9.5, "fee": 0.02,
                "cost": 9.52}}
    s = F.summarize([e], F.Cfg())
    assert s["open"] == 1 and "z" not in s
    assert F.settle(e, ["1", "0"]) and e["res_z"] == {"pay": 1.0, "pnl": pytest.approx(0.48)}
    s = F.summarize([e], F.Cfg())
    assert s["z"]["n"] == 1 and s["z"]["lost"] == 0 and s["z"]["pnl"] == pytest.approx(0.48) and s["n"] == 0 and s["open"] == 0
    txt = F.format_summary({**s, "pyth": "Pyth: нет ключа"})
    assert "Правило по z" in txt and "Pyth: нет ключа" in txt and "Pyth: Pyth" not in txt


class FakeHermes:
    """Hermes with a key: the feed list, the latest price, and prices at a time (the day before END is a closed day)."""

    def __init__(self, end):
        self.end, self.now, self.price, self.ref = end, None, 100.0, 97.0
        self.auth, self.paths = set(), []

    def __call__(self, request):
        self.auth.add(request.headers.get("authorization"))
        path = request.url.path
        self.paths.append(path)
        if path == "/v2/price_feeds":
            return httpx.Response(200, json=[{"id": "0xAAA1", "attributes": {"symbol": "Equity.US.AAPL/USD"}},
                                             {"id": "bbb2", "attributes": {"symbol": "Equity.US.AAPL/USD.PRE"}}])
        if path == "/v2/updates/price/latest":
            return httpx.Response(200, json={"parsed": [{"id": "aaa1", "price": {"price": str(round(self.price * 1e5)), "conf": "100",
                                                                                 "expo": -5, "publish_time": int(self.now)}}]})
        t = int(path.rsplit("/", 1)[1])
        if abs(t - (self.end - 86400)) < 3600:                    # the day before: closed, the next print comes hours later
            pt = t + 3 * 3600
        else:
            pt = t + 1
        return httpx.Response(200, json={"parsed": [{"id": "aaa1", "price": {"price": str(round(self.ref * 1e5)), "conf": "100",
                                                                             "expo": -5, "publish_time": pt}}]})


def test_pyth_sampling_and_the_z_entry(tmp_path, monkeypatch):
    mod = _runner()
    monkeypatch.setenv("PYTH_API_KEY", "test-key")
    lg = mod.Logger(F.Cfg(out_dir=str(tmp_path), sigma_min_n=5))
    assert lg.pyth is not None
    m = {**_market(), "sym": "Equity.US.AAPL/USD", "k": None}
    lg.markets["c"] = m
    assert lg.pyth_watched(END - 3700) == [] and lg.wake_at(m) == END - 3600
    fake = FakeHermes(END)
    books = {"A": {"b": [[0.93, 30]], "k": [[0.95, 30]]}, "B": {"b": [[0.04, 30]], "k": [[0.06, 30]]}}

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as client:
            for i in range(12):
                now = END - 710 + i * 10
                fake.now, fake.price = now, 100.0 + (0.05 if i % 2 else -0.05)
                assert lg.pyth_watched(now) == [m]
                await lg.sample_pyth(client, [m], now)
    asyncio.run(go())
    assert fake.auth == {"Bearer test-key"}
    assert lg.pyth.ids["Equity.US.AAPL/USD"] == "0xAAA1"
    ref = lg.pyth.refs[f"Equity.US.AAPL/USD|{int(END)}"]
    assert ref[0] == pytest.approx(97.0) and ref[1] == int(END - 2 * 86400 - 2) + 1               # the closed day was skipped
    assert len(lg.pyth.samples["Equity.US.AAPL/USD"]) == 12
    now = END - 600
    lg.write_books(books, now)
    lg.on_books([m], books, now)
    zr = lg.entries["c"]["zr"]
    assert zr["side"] == 0 and zr["z"] > 2.5 and zr["ask"] == 0.95 and zr["ref"] == pytest.approx(97.0)
    lg.on_books([m], books, now + 10)
    assert lg.entries["c"]["zr"]["t"] == now                                                       # one z entry a market
    lg.save(now + 10)
    lg.books_f.close()
    lg.py_f.close()
    day = os.listdir(tmp_path / "pyth")[0]
    rows = [json.loads(x) for x in gzip.open(tmp_path / "pyth" / day, "rt")]
    assert sum("py" in r for r in rows) == 12 and sum("z" in r for r in rows) == 2
    assert all("py" not in json.loads(x) and "z" not in json.loads(x) for x in gzip.open(tmp_path / "books" / day, "rt"))
    csv_rows = (tmp_path / "entries.csv").read_text().splitlines()
    assert "z_pnl" in csv_rows[0] and "ref" not in csv_rows[0]                                     # the feed's prices stay out
    assert "97.0" not in csv_rows[1] and "100.0" not in csv_rows[1] and "99.9" not in csv_rows[1]
    assert "Pyth: лент 1" in json.loads((tmp_path / "status.json").read_text())["note"]
    lg.pyth.refs[f"Equity.US.AAPL/USD|{int(END)}"] = [50.0, 0]                                     # a reference far off: no z
    assert lg.pyth.z_for(m, now) is None
    lg.pyth.refs[f"Equity.US.AAPL/USD|{int(END)}"] = [97.0, 0]
    assert lg.pyth.z_for(m, now + 200) is None                                                     # the last price is too old


def test_pyth_closed_on_every_day_and_errors(tmp_path, monkeypatch):
    mod = _runner()
    monkeypatch.setenv("PYTH_API_KEY", "k")
    lg = mod.Logger(F.Cfg(out_dir=str(tmp_path)))
    lg.pyth.ids["X"], lg.pyth.sym_of["x1"] = "x1", "X"

    def closed(request):
        t = int(request.url.path.rsplit("/", 1)[1])
        return httpx.Response(200, json={"parsed": [{"id": "x1", "price": {"price": "1", "conf": "0", "expo": 0, "publish_time": t + 7200}}]})

    def down(request):
        return httpx.Response(503, text="busy")

    async def go(handler):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await lg.pyth.prev_close(client, "X", END)

    asyncio.run(go(closed))
    assert lg.pyth.refs[f"X|{int(END)}"] is None                                   # five closed days: given up, no z
    for i in range(mod.REF_TRIES):
        assert f"X|{int(END) + 1}" not in lg.pyth.refs
        lg.pyth.refs.pop(f"X|{int(END) + 1}", None)

        async def once():
            async with httpx.AsyncClient(transport=httpx.MockTransport(down)) as client:
                await lg.pyth.prev_close(client, "X", END + 1)
        asyncio.run(once())
    assert lg.pyth.refs[f"X|{int(END) + 1}"] is None and lg.pyth.err == mod.REF_TRIES
    assert "ошибок" in lg.pyth_note() and "HTTP 503" in lg.pyth_note()


def test_no_pyth_key_changes_nothing(tmp_path, monkeypatch):
    mod = _runner()
    monkeypatch.delenv("PYTH_API_KEY", raising=False)
    lg = mod.Logger(F.Cfg(out_dir=str(tmp_path)))
    assert lg.pyth is None and "нет ключа" in lg.pyth_note()
    m = {**_market(), "sym": "Equity.US.AAPL/USD", "k": None}
    lg.markets["c"] = m
    assert lg.pyth_watched(END - 100) == [] and lg.wake_at(m) == END - 1200
    lg.save(END - 100)
    assert "нет ключа" in (tmp_path / "summary.txt").read_text() and not (tmp_path / "pyth").exists()
    assert "Pyth выключен" in mod.Logger(F.Cfg(out_dir=str(tmp_path), pyth=False)).pyth_note()


def test_findaily_config_pyth_values():
    cfg = F.load_cfg("config/findaily.toml")
    assert cfg.pyth and (cfg.pyth_watch_s, cfg.z_min, cfg.z_cap, cfg.pyth_key_env) == (3600, 2.5, 0.97, "PYTH_API_KEY")
