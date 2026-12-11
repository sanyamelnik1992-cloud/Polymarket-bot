"""Weather race recorder (reports/130): parsing, dead buckets, the first-sighting flow with a scripted network, the summary gates."""
import datetime
import json
import os
from collections import Counter

from pmbot.weather import race, race_summary

T0 = datetime.datetime(2026, 12, 11, 13, 40, tzinfo=datetime.timezone.utc).timestamp()      # 08:40 in New York
OLD = "METAR KLGA 111251Z 36006KT 10SM SCT070 BKN100 06/01 A2962 RMK AO2 SLP030 T00610006"   # 12:51Z, 6.1 C = 43 F
NEW = "KLGA 111351Z 36006KT 10SM SCT070 BKN100 11/01 A2964 RMK AO2 SLP035 T01110006"         # 13:51Z, 11.1 C = 52 F (no label)
EVENT = {"slug": "highest-temperature-in-nyc-on-december-11-2026", "city": "nyc", "date": "2026-12-11", "station": "KLGA", "unit": "F",
         "end": "2026-12-11T12:00:00Z", "closed": False, "rules_ok": True,
         "markets": [dict(label=lab, lo=lo, hi=hi, cid=f"c{i}", yes=f"y{i}", no=f"n{i}", closed=False, won=None)
                     for i, (lab, lo, hi) in enumerate([("47°F or below", None, 47), ("48-49°F", 48, 49), ("50-51°F", 50, 51),
                                                        ("52°F or higher", 52, None)])]}


class ImmediatePool:
    def submit(self, fn):
        fn()

    def shutdown(self, **kw):
        pass


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


class FakeNet:
    """Reports become visible per source at scripted times: awc and iem show every visible report, tgftp only the newest one."""

    def __init__(self, clock, events=(EVENT,)):
        self.clock, self.evs, self.reports, self.calls = clock, list(events), [], Counter()
        self.fail = {}                                              # source -> status to answer with

    def add(self, line, **vis):
        self.reports.append((line, vis))

    def visible(self, source):
        return [ln for ln, vis in self.reports if source in vis and vis[source] <= self.clock()]

    def _answer(self, source, lines):
        self.calls[source] += 1
        return self.fail.get(source, 200), ([] if source in self.fail else lines), self.clock() - 0.2, self.clock()

    def awc(self, stations, hours=2):
        return self._answer("awc", self.visible("awc"))

    def tgftp(self, st):
        return self._answer("tgftp", self.visible("tgftp")[-1:])

    def iem(self, stations, hours=2):
        return self._answer("iem", self.visible("iem"))

    def books(self, tokens):
        self.calls["books"] += 1
        return {t: dict(bid=0.01, bid_sz=100.0, ask=0.60, ask_sz=80.0, bid_depth=100.0, ask_depth=150.0) for t in tokens}, self.clock(), self.clock()

    def events(self, cities, discover):
        return ["nyc"], self.evs, True


def make(tmp_path, net_setup, stations=None):
    clock = Clock(T0)
    net = FakeNet(clock)
    net_setup(net)
    rec = race.Recorder(str(tmp_path), clock=clock, pool=ImmediatePool(), net=net, summary=False, sources=("awc", "tgftp", "iem"),
                        stations=stations or {"KLGA": {"tz": "America/New_York"}})
    return rec, clock, net


def run(rec, clock, until, tick=5.0):
    while clock.t < until:
        rec.step()
        clock.t += tick
    rec.step()


def rows(tmp_path):
    out = []
    for f in sorted(os.listdir(tmp_path)):
        if f.endswith(".jsonl"):
            out += [json.loads(line) for line in open(os.path.join(tmp_path, f))]
    return out


def test_parse_obs_handles_labels_cor_and_missing_label():
    now = T0 + 600
    a = race.parse_obs(OLD, now)
    assert (a["st"], a["grp"], a["kind"], a["temp_c"], a["has_t"], a["cor"]) == ("KLGA", "111251Z", "METAR", 6.1, True, False)
    b = race.parse_obs(NEW, now)                                    # tgftp / NWS: no METAR label
    assert b["kind"] == "?" and b["temp_c"] == 11.1 and b["obs_t"] == datetime.datetime(2026, 12, 11, 13, 51, tzinfo=datetime.timezone.utc).timestamp()
    m = race.parse_obs("KLGA 111350Z AUTO 36007KT 10SM SCT070 07/01 A2964 RMK T00700010 MADISHF", now)
    assert m["kind"] == "MADIS" and m["temp_c"] == 7.0
    c = race.parse_obs("SPECI EGLL 111320Z AUTO 34006KT 9999 BKN028 07/01 Q1021=", now)
    assert c["kind"] == "SPECI" and c["temp_c"] == 7 and c["st"] == "EGLL"
    d = race.parse_obs("METAR COR LFPG 111300Z 20008KT 9999 SCT040 08/04 Q1018 NOSIG", now)
    assert d["st"] == "LFPG" and d["cor"] is True
    assert race.parse_obs("garbage", now) is None and race.norm_line("METAR EGLL 111350Z AUTO 06/00 Q1020=") == "EGLL 111350Z AUTO 06/00 Q1020"


def test_routine_minutes_and_windows():
    lines = [f"METAR EGLL 11{h:02d}{m:02d}Z AUTO 06/00 Q1020" for h in range(6, 12) for m in (20, 50)] + ["SPECI EGLL 111033Z 06/00 Q1020"]
    assert race.routine_minutes(lines) == (20, 50) and race.routine_minutes([]) == ()
    at = lambda hh, mm: datetime.datetime(2026, 12, 11, hh, mm, tzinfo=datetime.timezone.utc).timestamp()  # noqa: E731
    assert race.in_window(at(13, 49), (51,)) and race.in_window(at(14, 0), (51,)) and not race.in_window(at(14, 1), (51,))
    assert race.near_minute(53, (51,)) and race.near_minute(1, (59,)) and not race.near_minute(58, (51,))
    assert not race.in_window(at(13, 40), (51,)) and race.in_window(at(14, 1), (0,)) and race.in_window(at(13, 58), (0,))


def test_dead_buckets_follow_the_day_maximum():
    names = lambda old, new: [b["label"] for b in race.dead_buckets(EVENT, old, new)]  # noqa: E731
    assert names(None, 50) == ["47°F or below", "48-49°F"]           # the first report of the day kills what is below it
    assert names(43, 52) == ["47°F or below", "48-49°F", "50-51°F"]  # "52°F or higher" never dies by this rule
    assert names(48, 52) == ["48-49°F", "50-51°F"]                   # "47 or below" was dead before (its top 47 < 48)
    assert names(50, 52) == ["50-51°F"]                              # the maximum left the 50-51 bucket
    assert names(50, 51) == [] and names(50, 50) == []               # still inside 50-51: nothing dies


def test_flow_first_sighting_death_and_book_samples(tmp_path):
    def setup(net):
        net.add(OLD, awc=T0 - 3000)                                   # history: 43 F so far today
        net.add("METAR " + NEW, awc=T0 + 16 * 60 + 20)                # 13:56:20: the public API
        net.add(NEW, tgftp=T0 + 13 * 60 + 10)                         # 13:53:10: the NOAA file, 190 s earlier
        net.add(NEW, iem=T0 + 14 * 60 + 30)

    rec, clock, net = make(tmp_path, setup)
    run(rec, clock, T0 + 25 * 60)
    r = rows(tmp_path)
    obs = [x for x in r if x["type"] == "obs" and x["grp"] == "111351Z"]
    first = {x["src"]: x for x in obs}
    assert set(first) == {"awc", "tgftp", "iem"} and [x["src"] for x in obs if x["first"]] == ["tgftp"]
    assert first["tgftp"]["t"] < first["iem"]["t"] < first["awc"]["t"] and first["awc"]["t"] - first["tgftp"]["t"] > 150
    assert first["tgftp"]["prev"] is not None and first["tgftp"]["kind"] == "?" and first["awc"]["kind"] == "METAR"
    deaths = [x for x in r if x["type"] == "death"]
    assert len(deaths) == 1 and deaths[0]["src"] == "tgftp" and (deaths[0]["old"], deaths[0]["new"]) == (43, 52)
    assert [b["label"] for b in deaths[0]["buckets"]] == ["47°F or below", "48-49°F", "50-51°F"]
    books = [x for x in r if x["type"] == "book"]
    assert sorted({x["off"] for x in books}) == list(race.OFFSETS) and len(books) == 3 * len(race.OFFSETS)
    assert {x["tok"] for x in books} == {"n0", "n1", "n2"}                              # the "No" tokens of the dead buckets only
    assert all(x["ask"] == 0.6 and x["ask_sz"] == 80.0 for x in books)
    assert rec.n["deaths"] == 1 and not any(x["type"] == "obs" and x["hist"] and x["grp"] == "111351Z" for x in r)
    d = race_summary.summarize(r)
    assert d["deaths"] == 1 and d["lead"]["tgftp"]["n"] == 1 and d["lead"]["tgftp"]["median"] > 120 and d["lead"]["iem"]["median"] >= 90
    assert d["lead60"] == 1 and d["gates"]["a_pass"] and d["gates"]["b_pass"]
    assert d["gates"]["c_pass"] and d["verdict"] == "мало данных"                        # 1 death of the 300 that are needed
    text = race_summary.render(d)
    assert "Смертей корзин" in text and "мало данных" in text


def test_report_already_in_the_history_is_not_a_death(tmp_path):
    def setup(net):
        net.add(OLD, awc=T0 - 3000)
        net.add("METAR " + NEW, awc=T0 - 120)                         # visible before the start: part of the day's maximum already
        net.add(NEW, tgftp=T0 - 100)

    rec, clock, net = make(tmp_path, setup)
    run(rec, clock, T0 + 8 * 60)
    assert [x for x in rows(tmp_path) if x["type"] == "death"] == [] and rec.n["obs"] > 0


def test_speci_and_unknown_station_make_no_death(tmp_path):
    def setup(net):
        net.add(OLD, awc=T0 - 3000)
        net.add("SPECI KLGA 111358Z 36006KT 10SM 14/01 A2964 RMK AO2 T01390006", awc=T0 + 19 * 60)   # a special: does not count
        net.add("KLGA 111355Z AUTO 36007KT 10SM 14/01 A2964 RMK T01390010 MADISHF", iem=T0 + 17 * 60)  # a 5-minute MADIS report: never routine
        net.add("METAR EGLL 111350Z AUTO 33005KT 9999 BKN027 30/00 Q1020", awc=T0 + 12 * 60)         # a station nobody trades

    rec, clock, net = make(tmp_path, setup)
    run(rec, clock, T0 + 25 * 60)
    r = rows(tmp_path)
    assert [x for x in r if x["type"] == "death"] == [] and not any(x["st"] == "EGLL" for x in r if x["type"] == "obs")
    assert any(x["type"] == "obs" and x["kind"] == "SPECI" for x in r) and any(x["type"] == "obs" and x["kind"] == "MADIS" for x in r)


def test_station_without_history_only_starts_its_maximum(tmp_path):
    def setup(net):
        net.add(NEW, tgftp=T0 + 13 * 60)                              # no AWC history at all for KLGA

    rec, clock, net = make(tmp_path, setup)
    run(rec, clock, T0 + 20 * 60)
    assert [x for x in rows(tmp_path) if x["type"] == "death"] == [] and rec.dm[("KLGA", "2026-12-11", "F")] == 52


def test_a_refused_source_is_paused_and_does_not_stop_the_others(tmp_path):
    def setup(net):
        net.add(OLD, awc=T0 - 3000)
        net.fail["tgftp"] = 429

    rec, clock, net = make(tmp_path, setup)
    run(rec, clock, T0 + 3 * 60)
    assert net.calls["tgftp"] <= 3 and rec.cool["tgftp"] > T0 and net.calls["awc"] >= 2 and rec.n["err_tgftp"] >= 1


def test_summary_gates_on_scripted_rows():
    rows_ = []
    for i in range(10):
        t = 1000.0 + i * 3600
        rows_ += [dict(type="obs", t=t + 90, t_req=t + 89.8, prev=t + 30, src="awc", st="KLGA", grp=f"11{i:02d}51Z", cor=False, kind="METAR", hist=False),
                  dict(type="obs", t=t + 10, t_req=t + 9.8, prev=t - 10, src="iem", st="KLGA", grp=f"11{i:02d}51Z", cor=False, kind="?", hist=False),
                  dict(type="death", t=t + 10, did=i, ev="e", st="KLGA", date="d", unit="F", old=40, new=50, src="iem",
                       grp=f"11{i:02d}51Z", kind="?", cor=False, has_t=True, buckets=[dict(label="48-49°F", hi=49, no="n1")]),
                  dict(type="book", t=t + 10, did=i, off=0, ev="e", label="48-49°F", tok="n1", bid=0.0, bid_sz=0.0, ask=0.90, ask_sz=60.0,
                       bid_depth=0.0, ask_depth=120.0),
                  dict(type="book", t=t + 90, did=i, off=90, ev="e", label="48-49°F", tok="n1", bid=0.9, bid_sz=5.0, ask=0.99, ask_sz=10.0,
                       bid_depth=5.0, ask_depth=20.0)]
    d = race_summary.summarize(rows_)
    assert d["lead"]["iem"]["n"] == 10 and d["lead"]["iem"]["median"] == 80.0 and d["lead"]["iem"]["share60"] == 1.0
    g = d["gates"]
    assert g["a_lead"] == 1.0 and g["b_buyable"] == 1.0 and d["buyable_at_awc"] == 0           # at the AWC's time the ask is 0.99
    assert d["money_day_first"] > 10 > d["money_day_awc"] and g["a_pass"] and g["b_pass"] and g["c_pass"] and not g["deaths_enough"]
    assert d["verdict"] == "мало данных" and race_summary.profit(dict(ask=0.99, ask_depth=20.0)) == 0.0
    # a first sighting at the start-up (prev unknown) is not a lead
    rows_[1]["prev"] = None
    assert race_summary.summarize(rows_)["lead"]["iem"]["n"] == 9


def test_export_copies_finished_days_only(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("rex", os.path.join(os.path.dirname(__file__), "..", "scripts", "research_export.py"))
    rex = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rex)
    src, out = tmp_path / "wxrace", tmp_path / "out"
    src.mkdir()
    now = datetime.datetime(2026, 12, 11, 15, 0, tzinfo=datetime.timezone.utc).timestamp()
    (src / "20261210.jsonl").write_text('{"type":"obs","text":"x"}\n')
    (src / "20261211.jsonl").write_text('{"type":"obs"}\n')            # today: not yet
    (src / "20261120.jsonl").write_text('{"type":"obs"}\n')            # older than 14 days: not exported
    (src / "summary.txt").write_text("s\n")
    assert rex.export_wxrace(str(src), str(out), now=now) == 2
    assert sorted(os.listdir(out)) == ["20261210.jsonl.gz", "summary.txt"]
    assert rex.export_wxrace(str(src), str(out), now=now) == 0                                      # nothing changed: nothing written


def test_unit_is_registered_everywhere():
    from pmbot import ops, notify
    assert "pmbot-wx-race" in ops.RESEARCH_UNITS and ops.STATUS_FILES["pmbot-wx-race"] == "data/wxrace/status.json"
    assert "pmbot-wx-race" in notify.UNIT_INFO if hasattr(notify, "UNIT_INFO") else True
    text = open("deploy/install_units.sh").read()
    assert text.count("pmbot-wx-race") == 2 and "pmbot-wx-race" in open("deploy/autoupdate.sh").read()
    unit = open("deploy/pmbot-wx-race.service").read()
    assert "--live" not in unit and "record_wx_race.py" in unit and "EnvironmentFile" not in unit        # no keys are read


def test_two_events_of_one_station_and_date_both_get_the_death(tmp_path):
    ev2 = dict(EVENT, slug="highest-temperature-in-nyc-on-december-11-2026-alt",
               markets=[dict(m, no=m["no"] + "b") for m in EVENT["markets"]])

    def setup(net):
        net.evs = [EVENT, ev2]
        net.add(OLD, awc=T0 - 3000)
        net.add(NEW, tgftp=T0 + 13 * 60)

    rec, clock, net = make(tmp_path, setup)
    run(rec, clock, T0 + 20 * 60)
    deaths = [x for x in rows(tmp_path) if x["type"] == "death"]
    assert sorted(x["ev"] for x in deaths) == sorted([EVENT["slug"], ev2["slug"]]) and rec.dm[("KLGA", "2026-12-11", "F")] == 52


def test_summary_drops_a_death_that_awc_calls_a_special():
    base = dict(type="obs", t=100.0, t_req=99.8, prev=50.0, st="KLGA", grp="111358Z", cor=False, hist=False)
    rows_ = [dict(base, src="iem", kind="?"), dict(base, src="awc", t=200.0, kind="SPECI"),
             dict(type="death", t=100.0, did=1, ev="e", st="KLGA", date="d", unit="C", old=1, new=9, src="iem", grp="111358Z", kind="?",
                  cor=False, has_t=True, buckets=[dict(label="8°C", hi=8, no="n1")])]
    d = race_summary.summarize(rows_)
    assert d["deaths"] == 0 and d["speci_excluded"] == 1


def test_iem_is_off_by_default(tmp_path):
    assert race.DEFAULT_SOURCES == ("awc", "tgftp")
    rec = race.Recorder(str(tmp_path), clock=Clock(T0), pool=ImmediatePool(), net=FakeNet(Clock(T0)), summary=False,
                        stations={"KLGA": {"tz": "America/New_York"}})
    assert rec.sources == ("awc", "tgftp")
