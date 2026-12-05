"""reports/119: the release recorder (pmbot/release.py, scripts/record_release.py, config/release_rec.toml). No orders: books, trades
and the publisher's page around a scheduled release. Dates in these tests are relative or synthetic (never today's calendar)."""
import gzip
import json
import os

import pytest

from pmbot import release as R


def test_config_loads_and_is_polite():
    out_dir, rels = R.load_config("config/release_rec.toml")
    assert out_dir == "data/release"
    assert [r.name for r in rels] == sorted([r.name for r in rels], key=lambda n: [x.t0 for x in rels if x.name == n][0])
    assert len(rels) >= 1
    for r in rels:
        assert r.events and r.pre_s <= 3600 and r.post_s <= 3600
        for s in r.sources:
            assert s.kind in ("title", "appear", "bls_api")
            if s.kind == "bls_api":
                assert len(s.offsets) <= 20                     # 25 requests a day without a key
            else:
                assert s.every_s >= 0.5 and s.stop_s - s.start_s <= 120


def test_config_refuses_a_fast_poll(tmp_path):
    p = tmp_path / "r.toml"
    p.write_text('out_dir = "x"\n[[release]]\nname = "a"\nt0 = 1000\nevents = ["e"]\n'
                 '[[release.source]]\nname = "s"\nurl = "https://example.org"\nkind = "title"\nevery_s = 0.1\n')
    with pytest.raises(ValueError):
        R.load_config(str(p))


def test_wallet_tag_hides_the_address():
    a = "0x" + "ab" * 20
    t = R.wallet_tag(a)
    assert len(t) == 10 and a[2:12] not in t
    assert R.wallet_tag(a.upper().replace("0X", "0x")) == t          # case does not matter
    assert R.wallet_tag(None) == "" and R.wallet_tag("") == ""


def test_books_apply_and_top():
    b = R.Books()
    ch = b.apply({"event_type": "book", "asset_id": "Y", "bids": [{"price": "0.40", "size": "10"}, {"price": "0.42", "size": "5"}],
                  "asks": [{"price": "0.47", "size": "3"}, {"price": "0.45", "size": "7"}, {"price": "0.5", "size": "0"}]})
    assert ch == {"Y"}
    bids, asks = b.top("Y")
    assert bids == [[0.42, 5.0], [0.40, 10.0]] and asks == [[0.45, 7.0], [0.47, 3.0]]
    ch = b.apply({"event_type": "price_change", "price_changes": [{"asset_id": "Y", "side": "SELL", "price": "0.45", "size": "0"},
                                                                  {"asset_id": "Y", "side": "BUY", "price": "0.44", "size": "2"}]})
    assert ch == {"Y"}
    bids, asks = b.top("Y")
    assert bids[0] == [0.44, 2.0] and asks == [[0.47, 3.0]]
    assert b.apply({"event_type": "last_trade_price"}) == set()


def _src(**kw):
    base = {"name": "s", "url": "u", "kind": "title"}
    base.update(kw)
    return R.Source(**base)


def test_check_answer_title_appear_and_api():
    title = _src(pattern=r"CONSUMER PRICE INDEX\s*[-–]\s*([A-Z]+ \d{4})", expect="NOVEMBER 2026")
    old = "<html><body><h1>CONSUMER PRICE INDEX – OCTOBER 2026</h1></body></html>"
    new = "<html><body><h1>CONSUMER PRICE INDEX – NOVEMBER 2026</h1><p>The CPI-U increased 0.3 percent</p></body></html>"
    assert R.check_answer(title, 200, old)[:2] == (False, "OCTOBER 2026")
    hit, val, snip = R.check_answer(title, 200, new)
    assert hit and val == "NOVEMBER 2026" and "increased" in snip
    assert R.check_answer(title, 403, new) == (False, None, None)

    appear = _src(kind="appear", pattern=r"Committee decided to [^.]*federal funds rate[^.]*\.")
    assert R.check_answer(appear, 404, "not found")[0] is False
    page = "<p>" + "x " * 300 + "The Committee decided to lower the target range for the federal funds rate to 3 percent. Voting for</p>"
    hit, val, snip = R.check_answer(appear, 200, page)
    assert hit and val.startswith("Committee decided to lower") and "Voting" in snip

    api = _src(kind="bls_api", series=["CUSR0000SA0"], expect="2026 M11")
    body = json.dumps({"Results": {"series": [{"seriesID": "CUSR0000SA0", "data": [{"year": "2026", "period": "M11", "value": "330.1"},
                                                                                   {"year": "2026", "period": "M10", "value": "329.1"}]}]}})
    hit, val, vals = R.check_answer(api, 200, body)
    assert hit and val == "2026 M11" and vals["CUSR0000SA0"][0] == ["2026", "M11", "330.1"]
    body_old = body.replace("M11", "M09")
    assert R.check_answer(api, 200, body_old)[0] is False
    assert R.check_answer(api, 200, "not json")[0] is False


def test_cpi_numbers_from_the_summary_text():
    text = ("The Consumer Price Index for All Urban Consumers (CPI-U) increased 0.3 percent on a seasonally adjusted basis in "
            "November, the U.S. Bureau of Labor Statistics reported today. Over the last 12 months, the all items index increased "
            "2.9 percent before seasonal adjustment. The index for all items less food and energy rose 0.2 percent in November. "
            "The all items less food and energy index rose 3.1 percent over the last 12 months.")
    assert R.cpi_numbers(text) == {"mom": 0.3, "yoy": 2.9, "core_mom": 0.2, "core_yoy": 3.1}
    flat = "for All Urban Consumers (CPI-U) was unchanged on a seasonally adjusted basis in November"
    assert R.cpi_numbers(flat) == {"mom": 0.0}
    down = "Urban Consumers (CPI-U) decreased 0.1 percent on a seasonally adjusted basis"
    assert R.cpi_numbers(down) == {"mom": -0.1}


def test_bls_changes():
    vals = {"CUSR0000SA0": [["2026", "M11", "330.330"], ["2026", "M10", "329.340"]],
            "CUUR0000SA0": [["2026", "M11", "330.000"], ["2026", "M10", "331.000"]] + [["2025", "M11", "320.000"]],
            "APU0000708111": [["2026", "M11", "3.456"]]}
    out = R.bls_changes(vals)
    assert out["mom"] == round(100 * (330.33 / 329.34 - 1), 1) == 0.3
    assert out["yoy"] == round(100 * (330.0 / 320.0 - 1), 1)
    assert out["eggs"] == 3.456 and "core_mom" not in out
    jan = {"CUSR0000SA0": [["2027", "M01", "101"], ["2026", "M12", "100"]]}
    assert R.bls_changes(jan)["mom"] == 1.0                            # January compares with December of the year before


def test_poll_times():
    t0 = 1_000_000.0
    page = _src(every_s=0.5, start_s=-10, stop_s=60)
    ts = R.poll_times(page, t0, t0 - 100)
    assert len(ts) == 141 and ts[0] == t0 - 10 and ts[-1] == t0 + 60
    assert R.poll_times(page, t0, t0 + 61) == []
    api = _src(kind="bls_api", offsets=[-5, 0, 1, 30])
    assert R.poll_times(api, t0, t0 + 0.2) == [t0, t0 + 1, t0 + 30]


def _records(t0):
    """A synthetic recording: one event with two range markets; the number is visible 0.8 s after t0, the winner's book moves."""
    ms = t0 * 1000
    meta = {"k": "meta", "t": ms - 900000, "release": "test", "t0": t0, "budget_usd": 50, "max_price": 0.97,
            "events": [{"slug": "ev", "markets": [{"label": "0.3%", "yes": "Y1", "no": "N1", "fee_rate": 0.0},
                                                   {"label": "0.4%", "yes": "Y2", "no": "N2", "fee_rate": 0.0}]}]}
    recs = [meta,
            {"k": "b", "t": ms - 5000, "a": "Y1", "bids": [[0.48, 100]], "asks": [[0.52, 100]]},
            {"k": "b", "t": ms - 5000, "a": "Y2", "bids": [[0.40, 100]], "asks": [[0.45, 100]]},
            {"k": "b", "t": ms - 5000, "a": "N2", "bids": [[0.54, 100]], "asks": [[0.58, 100]]},
            {"k": "poll", "t": ms + 500, "rx": ms + 800, "src": "bls_page", "code": 200, "ms": 300, "hit": True, "val": "NOVEMBER 2026"},
            {"k": "poll", "t": ms - 500, "rx": ms - 300, "src": "bls_page", "code": 200, "ms": 200, "hit": False},
            {"k": "hit", "t": ms + 800, "src": "bls_page", "numbers": {"mom": 0.3}},
            {"k": "b", "t": ms + 1500, "a": "Y1", "bids": [[0.80, 50]], "asks": [[0.85, 50]]},
            {"k": "b", "t": ms + 3000, "a": "Y1", "bids": [[0.92, 50]], "asks": [[0.95, 50]]},
            {"k": "b", "t": ms + 9000, "a": "Y1", "bids": [[0.98, 50]], "asks": [[0.99, 50]]},
            {"k": "b", "t": ms + 2500, "a": "N2", "bids": [[0.90, 50]], "asks": [[0.93, 50]]},
            {"k": "tr", "t": ms + 1200, "a": "Y1", "p": 0.6, "s": 20}]
    return recs


def test_summarize_and_format():
    t0 = 1_800_000_000.0
    s = R.summarize(_records(t0), trades=[{"ts": t0 + 2, "side": "BUY", "price": 0.7, "size": 10, "w": "abc", "label": "0.3%"}])
    assert s["t_vis_ms"] == 800
    assert s["sources"]["bls_page"]["first_hit_ms"] == 800 and s["sources"]["bls_page"]["requests"] == 2
    assert s["numbers"] == {"bls_page": {"mom": 0.3}}
    e = s["events"][0]
    assert e["winner"] == "0.3%" and e["winner_pre"] == {"bid": 0.48, "ask": 0.52}
    assert e["winner_ask_moved_5c_ms"] == 1500 and e["winner_bid_90_ms"] == 3000 and e["winner_bid_97_ms"] == 9000
    assert e["first_trade_ms"] == 1200 and e["trades_60s"] == 1 and e["usd_60s"] == 12.0
    assert e["first_book_change_ms"] == 1500
    p = e["paper_after_visible"]
    # +0.3 s after the number (1.1 s after t0): Y1 still at the old ask 0.52 (100 shares, $50 -> 96.15 shares), N2 at 0.58
    assert p["0.3"]["shares"] == pytest.approx(50 / 0.52 + 50 / 0.58, abs=0.01)
    # +10 s: Y1 ask 0.99 > max_price 0.97, N2 ask 0.93 x 50 = $46.5
    assert p["10.0"]["shares"] == pytest.approx(50, abs=0.01) and p["10.0"]["cost"] == pytest.approx(46.5, abs=0.01)
    assert s["first_public_trades"][0]["s_after"] == 2.0 and s["top_wallets_60s"] == [["abc", 7.0]]
    txt = R.format_summary(s)
    assert "Релиз test" in txt and "0.3%" in txt and "+0.80 с" in txt
    assert R.summarize([])["error"] and "релиз" in R.format_summary(R.summarize([]))


def _recorder():
    import importlib.util
    spec = importlib.util.spec_from_file_location("record_release", os.path.join(os.path.dirname(__file__), "..", "scripts",
                                                                                 "record_release.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_a_kill_and_a_restart_lose_at_most_the_cut_line(tmp_path):
    """The recording is plain JSONL until it is packed: a line cut by a kill is skipped, the restart's lines are kept (a gzip member
    cut by a kill and followed by an appended one could not be read past the cut)."""
    rr = _recorder()
    d = str(tmp_path)
    raw = os.path.join(d, "rec.jsonl")
    w = rr.Writer(raw)
    w.write({"k": "meta"})
    w.close()
    with open(raw, "a") as f:
        f.write('{"k": "b", "t": 1')                                   # a line cut by a kill
    w = rr.Writer(raw)                                                  # the restart
    w.write({"k": "sys"})
    w.close()
    assert [r["k"] for r in R.read_records(raw)] == ["meta", "sys"]
    gz = rr.pack(d)
    assert gz.endswith("rec.jsonl.gz") and not os.path.exists(raw)
    assert [r["k"] for r in R.read_records(gz)] == ["meta", "sys"]
    assert rr.pack(d) == gz                                             # packing again is a no-op
    assert R.read_records(str(tmp_path / "missing.gz")) == []
    with open(tmp_path / "cut.gz", "wb") as f:                          # a gzip cut in the middle ends the reading, no exception
        f.write(gzip.compress(b'{"k": "meta"}\n' * 1000)[:50])
    assert len(R.read_records(str(tmp_path / "cut.gz"))) < 1000         # what was readable before the cut


def test_unit_file_and_registration():
    svc = open("deploy/pmbot-release-rec.service").read()
    assert "scripts/record_release.py config/release_rec.toml" in svc and "--live" not in svc
    assert "EnvironmentFile" not in svc                                     # no keys: it never needs the secrets file
    from pmbot import notify, ops
    assert "pmbot-release-rec" in ops.RESEARCH_UNITS and "pmbot-release-rec" in notify.BOTS
    inst = open("deploy/install_units.sh").read()
    assert "pmbot-release-rec" in inst.split('START_ONCE="')[1].split('"')[0]
    assert os.path.exists("scripts/record_release.py")
