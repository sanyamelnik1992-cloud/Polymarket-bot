"""Weather race recorder (reports/130, reports/129 section 5.3): NO orders, no keys, public data only.

The temperature markets ("Highest temperature in CITY on DATE", ~90 a day, 11 buckets) are decided by the ROUTINE METAR observations of
one airport. When an observation lifts the day's maximum above the top of a bucket, the "No" of that bucket wins for certain. The
race is who sees the observation first. This recorder measures, with data and before any money, whether an allowed source shows
an observation earlier than the public API (aviationweather.gov) and what the dead bucket's "No" book looks like then:

* every observation's FIRST sighting per source: our receive time `t`, the request time `t_req` and `prev` = the previous successful
  poll of that source for that station (the observation appeared between `prev` and `t`);
* a `death` row when a routine observation of the event's local date raises the day's maximum above buckets of that event;
* `book` rows: the dead buckets' "No" books at OFFSETS seconds after the first sighting in any source (best bid / ask, sizes,
  size within 5 c).

Sources (all public, polite, a neutral User-Agent without any contact data): the AWC API (the baseline, one request for every
station), NOAA tgftp station files (one request a station), the Iowa Environmental Mesonet `asos.py` (one request for every station: it
returns the raw METAR texts, the routine ones and the 5-minute MADIS reports, `kind = "MADIS"`, which never count; measured on 11 Dec
it is 5-10 minutes behind AWC, so it is OFF by default: `sources=`). The NWS API was tried and dropped: its `latest` observation has an
empty `rawMessage` (no tenths of a degree) and was 30 minutes old. Cadence: a base
poll every minute, a fast poll inside the window around each station's routine observation minute (learned from the last day of AWC
reports). NWWS-OI and FAA SWIM need a registration (the owner decides), Ogimet and paid feeds are not used.

Output (OUT): YYYYmmdd.jsonl (rows `ev`, `obs`, `death`, `book`, `status`), status.json (the /status note), summary.txt / summary.json
(`pmbot.weather.race_summary`, every 30 minutes). A death needs an exact reading of the day's maximum: the reading is the T group
of the remarks if present, else the whole degree of the body (`rules.metar_temp`); `has_t` is logged so the analysis can drop
doubtful °F cases (reports/129: the body alone gives another whole °F in 43 % of the reports that have a T group).
All state is changed in the main thread only; the workers just call the network and put the answer on a queue.
"""
import datetime
import hashlib
import heapq
import json
import logging
import os
import queue
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import requests

from . import rules
from . import sources as src

log = logging.getLogger("wx-race")
UA = "pmbot-wx-race/1.0 (public data research recorder; no orders)"
AWC_URL = "https://aviationweather.gov/api/data/metar"
TGFTP_URL = "https://tgftp.nws.noaa.gov/data/observations/metar/stations/{st}.TXT"
IEM_URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
STATIONS_FILE = os.path.join(os.path.dirname(__file__), "..", "..", "config", "weather_stations.json")

OFFSETS = (0, 1, 2, 3, 5, 8, 12, 20, 30, 45, 60, 90, 120, 180, 300)   # seconds after the first sighting
EVERY = {"awc": (60.0, 6.0), "iem": (60.0, 10.0), "tgftp": (90.0, 30.0)}  # (base, fast) seconds; awc, iem: one request for all stations
MAX_INFLIGHT = {"awc": 1, "iem": 1, "tgftp": 4}
ALL_AT_ONCE = ("awc", "iem")                                                # sources that answer for every station in one request
DEFAULT_SOURCES = ("awc", "tgftp")          # IEM measured on 11 Dec: 5-10 minutes behind AWC (and a 429 at a 10 s cadence): off by default
HIST_AGE_S = 2400            # an observation older than this at its first sighting is history (start-up back-fill): never a trigger
HIST_HOURS = 30              # AWC history used to learn the routine minutes and to start the day's maximum
WIN_BEFORE_MIN, WIN_AFTER_MIN = 2, 9
DEFAULT_MINUTES = (50, 20)
EVENTS_EVERY_S, CITIES_EVERY_S, STATUS_EVERY_S, SUMMARY_EVERY_S = 1800, 6 * 3600, 60, 1800
KEEP_DAYS = 30
HEAD = re.compile(r"^(?:COR\s+)?([A-Z0-9]{4})\s+\d{6}Z\b")
PREFIX = re.compile(r"^(METAR|SPECI)\s+")


def norm_line(line):
    """The report text without its METAR / SPECI label and the end sign (tgftp and IEM may leave the label out)."""
    s = " ".join(str(line).replace("=", " ").split())
    return PREFIX.sub("", s)


def parse_obs(line, now):
    """One raw report -> dict(st, kind, grp, obs_t, temp_c, has_t, has_rmk, cor, h, text) or None."""
    raw = str(line).strip()
    body = norm_line(raw)
    h = HEAD.match(body)
    m = rules.OBS_TIME.search(body)
    if not h or not m:
        return None
    kind = "SPECI" if raw.startswith("SPECI") else "METAR" if raw.startswith("METAR") else "?"
    if "MADISHF" in body:                                    # a 5-minute MADIS report (IEM): never a routine observation
        kind = "MADIS"
    return dict(st=h.group(1), kind=kind, grp=m.group(0), obs_t=rules.obs_time(body, now), temp_c=rules.metar_temp(body),
                has_t=bool(rules.TGRP.search(body.partition(" RMK ")[2])), has_rmk=" RMK " in body, cor=" COR " in f" {body} ",
                h=hashlib.md5(body.encode()).hexdigest()[:10], text=body)


def routine_minutes(lines):
    """Minutes of the hour in which a station files its routine reports, from the raw lines of ONE station (a minute that holds at
    least 25 % of them, at most three); () = not learned (fewer than two routine reports)."""
    c = Counter()
    for line in lines:
        if str(line).lstrip().startswith("SPECI"):
            continue
        m = rules.OBS_TIME.search(line)
        if m:
            c[int(m.group(0)[4:6])] += 1
    total = sum(c.values())
    keep = [mm for mm, n in c.most_common(3) if n >= max(2, 0.25 * total)]
    return tuple(sorted(keep))


def near_minute(minute, learned, tol=3):
    """True when `minute` is within `tol` minutes of one of the learned routine minutes (the exact minute of a station drifts a little)."""
    return any(abs((minute - m + 30) % 60 - 30) <= tol for m in learned)


def in_window(now, minutes):
    """True while `now` is within [m - WIN_BEFORE_MIN, m + WIN_AFTER_MIN] minutes of a routine minute m."""
    mm = (now % 3600) / 60.0
    for m in minutes:
        d = (mm - m + 30) % 60 - 30            # signed distance in minutes, -30 .. 30
        if -WIN_BEFORE_MIN <= d <= WIN_AFTER_MIN:
            return True
    return False


def dead_buckets(ev, old_q, new_q):
    """Buckets of the event that die when the day's maximum goes from old_q (None: no routine report yet) to new_q: the top edge is
    at or above the old maximum and below the new one. A bucket without a top edge ("X or higher") never dies by this rule."""
    out = []
    for b in ev["markets"]:
        hi = b.get("hi")
        if hi is None or b.get("closed") or not b.get("no"):
            continue
        if (old_q is None or hi >= old_q) and hi < new_q:
            out.append(b)
    return out


class FirstSeen:
    """First sighting of every observation (st, grp, cor) per source: {src: (t, prev)}."""

    def __init__(self):
        self.seen = {}

    def note(self, source, obs, t, prev):
        """-> (key, first_overall, first_in_source)."""
        key = (obs["st"], obs["grp"], obs["cor"])
        d = self.seen.setdefault(key, {})
        first_any = not d
        if source in d:
            return key, False, False
        d[source] = (t, prev)
        return key, first_any, True

    def purge(self, now, horizon=48 * 3600):
        for k in [k for k, d in self.seen.items() if min(t for t, _ in d.values()) < now - horizon]:
            del self.seen[k]


# ---------------------------------------------------------------- network (every call: one try, short timeout, never raises)

def _get(session, url, params=None, headers=None, timeout=12):
    t0 = time.time()
    try:
        r = session.get(url, params=params, headers=headers, timeout=timeout)
        return r.status_code, r.text, t0, time.time()
    except requests.RequestException as e:
        return type(e).__name__, "", t0, time.time()


class Net:
    """The default I/O of the recorder; tests give the Recorder their own object with the same methods."""

    def __init__(self):
        self.s = requests.Session()
        self.s.headers["User-Agent"] = UA

    def awc(self, stations, hours=2):
        st, text, t0, t1 = _get(self.s, AWC_URL, {"ids": ",".join(stations), "format": "raw", "hours": hours})
        return st, ([ln for ln in text.splitlines() if ln.strip()] if st == 200 else []), t0, t1

    def tgftp(self, station):
        st, text, t0, t1 = _get(self.s, TGFTP_URL.format(st=station))
        lines = [ln for ln in text.splitlines() if ln.strip()]
        return st, (lines[1:2] if st == 200 and len(lines) >= 2 else []), t0, t1

    def iem(self, stations, hours=2):
        """IEM asos.py: station ids without the K of the US ones; rows "station,valid,metar" (the text may hold no comma)."""
        ids = [x[1:] if x.startswith("K") else x for x in stations]
        st, text, t0, t1 = _get(self.s, IEM_URL, [("station", i) for i in ids] + [("data", "metar"), ("tz", "Etc/UTC"),
                                                                                  ("format", "onlycomma"), ("hours", hours)], timeout=20)
        lines = []
        if st == 200:
            for row in text.splitlines()[1:]:
                parts = row.split(",", 2)
                if len(parts) == 3 and parts[2].strip():
                    lines.append(parts[2].strip())
        return st, lines, t0, t1

    def books(self, tokens):
        t0 = time.time()
        return src.books(tokens), t0, time.time()

    def events(self, cities, discover):
        if discover or not cities:
            cities = src.discover_cities() or cities
        return cities, src.events_for(cities, src.utc_dates_around(time.time())), discover


# ---------------------------------------------------------------- the recorder

class Recorder:
    def __init__(self, out, clock=time.time, pool=None, net=None, stations=None, offsets=OFFSETS, every=None, summary=True,
                 sources=DEFAULT_SOURCES):
        self.out, self.clock, self.net, self.sources = out, clock, net or Net(), tuple(sources)
        self.pool = pool or ThreadPoolExecutor(max_workers=6, thread_name_prefix="wx")
        self.offsets, self.every = tuple(offsets), dict(every or EVERY)
        if stations is None:
            with open(STATIONS_FILE) as f:
                stations = json.load(f)
        self.stations = stations
        self.q = queue.Queue()
        self.events, self.by_station, self.cities, self.ev_hash = {}, {}, [], {}
        self.minutes, self.hist_lines, self.hist_ok, self.dm, self.pending = {}, {}, set(), {}, {}
        self.fs = FirstSeen()
        self.last_req, self.last_ok, self.inflight, self.cool, self.errs = {}, {}, set(), {}, Counter()
        self.heap, self.seq, self.death_id = [], 0, 0
        self.n = Counter()
        self.ready, self.stop, self.want_summary = False, False, summary
        self.t_last = dict(events=-1e18, cities=-1e18, status=-1e18, summary=-1e18)
        os.makedirs(out, exist_ok=True)

    # ---- journal
    def write(self, row):
        day = datetime.datetime.fromtimestamp(self.clock(), datetime.timezone.utc).strftime("%Y%m%d")
        with open(os.path.join(self.out, f"{day}.jsonl"), "a") as f:
            f.write(json.dumps(row, separators=(",", ":"), ensure_ascii=False) + "\n")

    def write_json(self, name, obj):
        tmp = os.path.join(self.out, name + ".tmp")
        with open(tmp, "w") as f:
            json.dump(obj, f, ensure_ascii=False)
        os.replace(tmp, os.path.join(self.out, name))

    def tz_of(self, st):
        return (self.stations.get(st) or {}).get("tz")

    # ---- workers put their answer on the queue; the main thread handles it
    def submit(self, kind, key, fn, *args):
        if key is not None:
            self.inflight.add(key)

        def run():
            try:
                self.q.put((kind, fn(*args)))
            except Exception as e:  # noqa: BLE001  (a source can fail; the next poll tries again)
                self.q.put(("error", (kind, key, repr(e))))
        return self.pool.submit(run)

    def drain(self):
        while True:
            try:
                kind, payload = self.q.get_nowait()
            except queue.Empty:
                return
            getattr(self, "on_" + kind)(payload)

    def on_error(self, payload):
        kind, key, err = payload
        log.warning("%s task failed: %s", kind, err)
        self.n["task_error"] += 1
        self.inflight.discard(key)
        if kind in ("events", "hist"):                  # ask again in a minute
            self.t_last["events"] = self.clock() - EVENTS_EVERY_S + 60

    # ---- start-up: the events, then the AWC history of their stations
    def start_events(self, now):
        if ("events",) in self.inflight:
            return
        self.t_last["events"] = now
        discover = now - self.t_last["cities"] >= CITIES_EVERY_S
        self.submit("events", ("events",), self.net.events, self.cities, discover)

    def init_dm(self, e):
        """The day's maximum of an event from the stored AWC history (None = no routine report of that local date yet)."""
        key = (e["station"], e["date"], e["unit"])
        if key in self.dm or e["station"] not in self.hist_ok:
            return
        mx, _ = rules.day_max(self.hist_lines.get(e["station"], []), self.tz_of(e["station"]),
                              datetime.date.fromisoformat(e["date"]), now=self.clock())
        self.dm[key] = None if mx is None else rules.qualifying(mx, e["unit"])

    def on_events(self, payload):
        self.inflight.discard(("events",))
        cities, evs, discovered = payload
        now = self.clock()
        if cities:
            self.cities = cities
        if discovered and cities:
            self.t_last["cities"] = now
        keep = {}
        for e in evs:
            if e.get("closed") or not e.get("station") or not e.get("rules_ok"):
                continue
            if not self.tz_of(e["station"]):
                log.warning("no time zone for %s: add it to config/weather_stations.json", e["station"])
                continue
            keep[e["slug"]] = e
            h = hashlib.md5(json.dumps(e, sort_keys=True).encode()).hexdigest()
            if self.ev_hash.get(e["slug"]) != h:
                self.ev_hash[e["slug"]] = h
                self.write(dict(type="ev", t=round(now, 1), slug=e["slug"], st=e["station"], date=e["date"], unit=e["unit"],
                                tz=self.tz_of(e["station"]),
                                buckets=[dict(label=b["label"], lo=b["lo"], hi=b["hi"], no=b["no"], closed=b["closed"])
                                         for b in e["markets"]]))
        if not keep:                                   # nothing usable (a failed request): try again in a minute
            self.t_last["events"] = now - EVENTS_EVERY_S + 60
            return
        self.events = keep
        self.by_station = {}
        for e in keep.values():
            self.by_station.setdefault(e["station"], []).append(e)
        new = sorted(s for s in self.by_station if s not in self.hist_ok)
        if new and ("hist",) not in self.inflight:
            self.submit("hist", ("hist",), self.net.awc, new, HIST_HOURS)
        for e in keep.values():
            self.init_dm(e)

    def on_hist(self, payload):
        """AWC back-fill: learn each station's routine minutes and start the day's maximum of every event."""
        self.inflight.discard(("hist",))
        status, lines, t0, t1 = payload
        now = self.clock()
        if status != 200:
            self.n["hist_fail"] += 1
            log.warning("history failed: %s", status)
            self.t_last["events"] = now - EVENTS_EVERY_S + 60        # ask again in a minute
            return
        per = {}
        for line in lines:
            o = parse_obs(line, now)
            if o:
                per.setdefault(o["st"], []).append(line)
        for st in [s for s in self.by_station if s not in self.hist_ok]:
            if per.get(st):                           # a station without any report stays "unknown": no trigger on its first report
                self.hist_lines[st] = per[st]
                self.minutes[st] = routine_minutes(per[st])
                self.hist_ok.add(st)
        for e in self.events.values():
            self.init_dm(e)
        self.ready = True

    # ---- polling
    def stations_for(self, source):
        return sorted(self.by_station)

    def window(self, now, st):
        return in_window(now, self.minutes.get(st) or DEFAULT_MINUTES)

    def schedule_polls(self, now):
        for source in self.sources:
            if now < self.cool.get(source, 0):
                continue
            base, fast = self.every[source]
            room = MAX_INFLIGHT[source] - sum(1 for k in self.inflight if k[0] == source)
            if room <= 0:
                continue
            if source in ALL_AT_ONCE:
                sts = self.stations_for(source)
                every = fast if any(self.window(now, s) for s in sts) else base
                if sts and now - self.last_req.get((source, ""), -1e18) >= every:
                    self.last_req[(source, "")] = now
                    self.submit("poll", (source, ""), self._poll, source, "", sts)
                continue
            for st in self.stations_for(source):
                if room <= 0:
                    break
                key = (source, st)
                if key in self.inflight:
                    continue
                every = fast if self.window(now, st) else base
                if key not in self.last_req:           # spread the first requests of the stations over the base period
                    self.last_req[key] = now - every + int(hashlib.md5(st.encode()).hexdigest(), 16) % int(base)
                if now - self.last_req[key] >= every:
                    self.last_req[key] = now
                    self.submit("poll", key, self._poll, source, st, None)
                    room -= 1

    def _poll(self, source, st, sts):
        if source in ALL_AT_ONCE:
            status, lines, t0, t1 = getattr(self.net, source)(sts, 2)
        else:
            status, lines, t0, t1 = getattr(self.net, source)(st)
        return source, st, sts, status, lines, t0, t1

    def on_poll(self, payload):
        source, st, sts, status, lines, t0, t1 = payload
        self.inflight.discard((source, st))
        self.n[f"req_{source}"] += 1
        if status != 200:
            self.errs[source] += 1
            self.n[f"err_{source}"] += 1
            wait = min(300, 30 * self.errs[source]) if status in (403, 429) or (isinstance(status, int) and status >= 500) else 15
            self.cool[source] = t1 + wait
            log.warning("%s %s: %s, pause %ds", source, st, status, wait)
            return
        self.errs[source] = 0
        if source in ALL_AT_ONCE:
            grouped = {}
            for ln in lines:
                parts = norm_line(ln).split()
                grouped.setdefault(parts[0] if parts else None, []).append(ln)
            targets = [(s, grouped.get(s, [])) for s in sts]
        else:
            targets = [(st, lines)]
        for s, ls in targets:
            prev = self.last_ok.get((source, s))
            for line in ls:
                self.see(source, line, t0, t1, prev)
            self.last_ok[(source, s)] = t1

    def see(self, source, line, t_req, t, prev):
        obs = parse_obs(line, t)
        if obs is None or obs["st"] not in self.by_station:
            return
        key, first_any, first_src = self.fs.note(source, obs, t, prev)
        if not first_src:
            return
        age = None if obs["obs_t"] is None else round(t - obs["obs_t"], 1)
        hist = age is None or age > HIST_AGE_S
        self.n["obs"] += 1
        self.write(dict(type="obs", t=round(t, 2), t_req=round(t_req, 2), prev=None if prev is None else round(prev, 2), src=source,
                        st=obs["st"], grp=obs["grp"], kind=obs["kind"], cor=obs["cor"], h=obs["h"], obs_t=obs["obs_t"], age=age,
                        temp=obs["temp_c"], has_t=obs["has_t"], first=first_any, hist=hist, text=obs["text"]))
        if hist or obs["kind"] in ("SPECI", "MADIS") or obs["temp_c"] is None:
            return
        if first_any:
            self.new_observation(obs, t, source, key)
        elif source == "awc" and obs["kind"] == "METAR" and key in self.pending:     # the label confirms a report held back
            del self.pending[key]
            self.new_observation(obs, t, source, key, confirmed=True)

    # ---- a new routine observation: the day's maximum, dead buckets, book samples
    def new_observation(self, obs, t, source, key, confirmed=False):
        st = obs["st"]
        learned = self.minutes.get(st)
        if obs["kind"] == "?" and learned and not confirmed and not near_minute(int((obs["obs_t"] % 3600) // 60), learned):
            self.pending[key] = obs                       # no label and off the routine minutes: it may be a SPECI; AWC will label it
            self.n["held_back"] += 1
            return
        groups = {}
        for ev in self.by_station.get(st, []):                      # events of the same station, date and unit share one maximum
            if str(rules.local_dt(obs["obs_t"], self.tz_of(st)).date()) == ev["date"]:
                groups.setdefault((st, ev["date"], ev["unit"]), []).append(ev)
        for gk, evs in groups.items():
            q = rules.qualifying(obs["temp_c"], evs[0]["unit"])
            known = gk in self.dm
            old = self.dm.get(gk)
            if known and old is not None and q <= old:
                continue
            self.dm[gk] = q
            if not known:                                           # a station without history only starts its maximum
                continue
            for ev in evs:
                dead = dead_buckets(ev, old, q)
                if not dead:
                    continue
                self.death_id += 1
                did = self.death_id
                self.n["deaths"] += 1
                self.write(dict(type="death", t=round(t, 2), did=did, ev=ev["slug"], st=st, date=ev["date"], unit=ev["unit"], old=old,
                                new=q, src=source, grp=obs["grp"], kind=obs["kind"], cor=obs["cor"], has_t=obs["has_t"],
                                temp=obs["temp_c"], buckets=[dict(label=b["label"], hi=b["hi"], no=b["no"]) for b in dead]))
                for off in self.offsets:
                    self.seq += 1
                    heapq.heappush(self.heap, (t + off, self.seq, did, ev["slug"], off, [(b["label"], b["no"]) for b in dead]))

    # ---- book samples
    def schedule_samples(self, now):
        due = []
        while self.heap and self.heap[0][0] <= now:
            due.append(heapq.heappop(self.heap))
        if due:
            self.submit("books", None, self._books, sorted({tok for item in due for _, tok in item[5]}), due)

    def _books(self, tokens, due):
        got, t0, t1 = self.net.books(tokens)
        return got, t0, t1, due

    def on_books(self, payload):
        got, t0, t1, due = payload
        self.n["book_calls"] += 1
        for _, _, did, slug, off, items in due:
            for label, tok in items:
                b = got.get(tok)
                if b is None:
                    self.n["book_miss"] += 1
                    continue
                self.write(dict(type="book", t=round(t1, 2), did=did, off=off, ev=slug, label=label, tok=tok, **b))

    # ---- housekeeping
    def housekeeping(self, now):
        if now - self.t_last["status"] >= STATUS_EVERY_S:
            self.t_last["status"] = now
            self.write(dict(type="status", t=round(now, 1), n=dict(self.n), stations=len(self.by_station), events=len(self.events),
                            heap=len(self.heap), cool={k: round(v - now) for k, v in self.cool.items() if v > now}))
            errs = sum(v for k, v in self.n.items() if k.startswith("err_"))
            self.write_json("status.json", dict(t=round(now), note=f"сводок {self.n['obs']}, смертей корзин {self.n['deaths']}, "
                                                                   f"станций {len(self.by_station)}, ошибок запросов {errs}"))
            self.fs.purge(now)
            self.pending = {k: o for k, o in self.pending.items() if o["obs_t"] and now - o["obs_t"] < 7200}
        if self.want_summary and self.ready and now - self.t_last["summary"] >= SUMMARY_EVERY_S:
            self.t_last["summary"] = now
            self.submit("noop", None, self._summary)
        if now - self.t_last["events"] >= EVENTS_EVERY_S:
            self.start_events(now)

    def _summary(self):
        from . import race_summary
        race_summary.write_summary(self.out, now=self.clock())
        self.cleanup()

    def on_noop(self, payload):
        return

    def cleanup(self):
        cutoff = datetime.datetime.fromtimestamp(self.clock() - KEEP_DAYS * 86400, datetime.timezone.utc).strftime("%Y%m%d")
        for f in os.listdir(self.out):
            if re.fullmatch(r"\d{8}\.jsonl", f) and f[:8] < cutoff:
                os.remove(os.path.join(self.out, f))

    # ---- the loop
    def step(self):
        now = self.clock()
        self.drain()
        self.housekeeping(now)
        if self.ready:
            self.schedule_polls(now)
            self.schedule_samples(now)

    def run(self, minutes=None, tick=1.0):
        t0 = time.time()
        while not self.stop:
            try:
                self.step()
            except Exception:  # noqa: BLE001  (a bad row must not stop the recording; systemd would lose the in-memory state)
                log.exception("step failed")
                self.n["loop_error"] += 1
            if minutes and time.time() - t0 > minutes * 60:
                break
            time.sleep(tick)
        self.pool.shutdown(wait=True, cancel_futures=True)
        self.drain()
        log.info("written: %s", dict(self.n))
