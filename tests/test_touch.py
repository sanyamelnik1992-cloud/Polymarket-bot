"""reports/120: the touch-ladder paper bot (pmbot/bot/touch.py TouchBot, zone "touch"). Times are synthetic (fixed epochs only as
data, never compared with today's calendar)."""
import asyncio
import json
import os
import re

import pytest

from pmbot import notify, ops
from pmbot.bot import touch as T
from pmbot.bot.lock import load_lock_config
from pmbot.bot.state import Book

ROOT = os.path.join(os.path.dirname(__file__), "..")


class J:
    def __init__(self):
        self.ev = []

    def log(self, kind, **kw):
        assert "kind" not in kw
        self.ev.append({"type": kind, **kw})

    def of(self, kind):
        return [e for e in self.ev if e["type"] == kind]


def _event(slug="what-price-will-bitcoin-hit-on-december-5-2026", end="2026-12-06T05:00:00Z", closed=False, prices=None,
           extra=None):
    ms = [{"groupItemTitle": "↑ 52,000", "question": "Will Bitcoin reach $52,000 on December 5?", "conditionId": "c-up",
           "outcomes": '["Yes", "No"]', "clobTokenIds": '["y-up", "n-up"]', "startDate": "2026-12-05T05:00:14Z",
           "endDate": end, "orderPriceMinTickSize": 0.001, "orderMinSize": 5, "closed": closed,
           "outcomePrices": json.dumps(prices or ["0.5", "0.5"])},
          {"groupItemTitle": "↓ 44,000", "question": "Will Bitcoin dip to $44,000 on December 5?", "conditionId": "c-dn",
           "outcomes": '["Yes", "No"]', "clobTokenIds": '["y-dn", "n-dn"]', "startDate": "2026-12-04T17:00:00Z",
           "endDate": end, "closed": False, "outcomePrices": '["0.5", "0.5"]'},
          {"groupItemTitle": "flat", "question": "?", "conditionId": "c-x", "outcomes": '["Yes", "No"]',
           "clobTokenIds": '["a", "b"]', "endDate": end}]
    return {"slug": slug, "endDate": end, "markets": ms + (extra or [])}


def test_parse_ladder_directions_strikes_and_periods():
    ms = T.parse_touch_event(_event())
    assert [(m["k"], m["down"], m["kind"]) for m in ms] == [(52000.0, False, "d"), (44000.0, True, "d")]
    end = T.iso_ts("2026-12-06T05:00:00Z")
    assert ms[0]["start"] == T.iso_ts("2026-12-05T05:00:14Z")             # the market's own listing (a few s after the period start)
    assert ms[1]["start"] == end - T.DAY                                   # listed before the period: the period's start counts
    assert ms[0]["token_yes"] == "y-up" and ms[0]["token_no"] == "n-up" and ms[0]["winner"] is None
    done = T.parse_touch_event(_event(closed=True, prices=["1", "0"]))
    assert done[0]["winner"] == "Yes"
    assert T.kind_of("what-price-will-bitcoin-hit-november-30-december-6-2026") == "w"
    assert T.kind_of("what-price-will-bitcoin-hit-in-december-2026") == "m"
    m_end = T.iso_ts("2027-01-01T05:00:00Z")
    assert T.period_start("m", m_end) == T.iso_ts("2026-12-01T05:00:00Z")
    assert T.period_start("w", end) == end - 7 * T.DAY
    assert T.hits({"k": 100.0, "down": False}, 100.0) and not T.hits({"k": 100.0, "down": False}, 99.99)
    assert T.hits({"k": 100.0, "down": True}, 100.0) and not T.hits({"k": 100.0, "down": True}, 100.01)


def _bot(tmp_path, exec_ms=0, **lock):
    cfg = load_lock_config(os.path.join(ROOT, "config", "touch.toml"),
                           {"risk": {"state_file": str(tmp_path / "state.json")}, "execution": {"paper_exec_ms": exec_ms},
                            "lock": {"assets": ["btc"], **lock}})
    j = J()
    bot = T.TouchBot(cfg, j)
    return bot, j


def _add(bot, now, k=52000.0, down=False, start_off=-3600, end_off=3600, cid="c1"):
    m = {"slug": "what-price-will-bitcoin-hit-on-x", "kind": "d", "condition_id": cid, "k": k, "down": down,
         "token_yes": "Y" + cid, "token_no": "N" + cid, "start": now + start_off, "end": now + end_off, "tick": 0.001,
         "min_size": 5.0, "closed": False, "accepting": True, "winner": None}
    return bot._register("btc", m, now)


def test_a_trade_at_the_strike_buys_yes_and_logs_the_race(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "RACE_MS", (0, 20))
    bot, j = _bot(tmp_path)
    now = T.time.time()

    async def go():
        key = _add(bot, now)
        far = _add(bot, now, k=60000.0, cid="c2")                         # far away: no book followed
        bot.on_trade("btc", 51000.0, int(now * 1000), int(now * 1000))     # sets the price; nothing touched
        bot._sync_windows(now)
        assert key in bot.st.windows and far not in bot.st.windows
        bot.st.books["Yc1"] = Book(bids={0.9: 10}, asks={0.95: 30.0, 0.985: 100.0, 0.995: 500.0})
        bot.st.books["Yc1"].last_rx = T.now_ms()
        t = T.now_ms()
        bot.on_trade("btc", 51999.99, t, t)                                # below the strike: no touch
        assert not j.of("touch")
        bot.on_trade("btc", 52000.0, t + 5, t + 9)                         # High >= K: the touch
        await asyncio.sleep(0.15)
        return key
    key = asyncio.run(go())
    tch = j.of("touch")[0]
    assert tch["key"] == key and tch["lat_ms"] == 4 and tch["sub"] and tch["cheap"] == 130.0 and tch["ladder"] == "d"
    ent = j.of("lock_entry")[0]
    assert ent["shares"] == pytest.approx(130.0) and ent["price"] == pytest.approx((30 * 0.95 + 100 * 0.985) / 130, abs=1e-4)
    e = bot.entries[key][0]
    assert e["slug"] == "what-price-will-bitcoin-hit-on-x" and e["cid"] == "c1"
    race = j.of("touch_race")[0]
    assert [x[0] for x in race["at"]] == [0, 20]
    assert bot.mk[key]["touched"] and key not in bot.by_asset["btc"]
    bot.on_trade("btc", 52100.0, T.now_ms(), T.now_ms())                  # a touched strike is never signalled again
    assert len(j.of("touch")) == 1
    bot._provisional_yes(key)
    assert bot.risk["provisional"][key] == pytest.approx(130 - e["cost"] - e["fee"])


def test_no_touch_outside_the_period_and_no_order_without_cheap_asks(tmp_path):
    bot, j = _bot(tmp_path)
    now = T.time.time()

    async def go():
        later = _add(bot, now, k=50000.0, start_off=600, cid="c3")         # re-listed later: touches count from its start only
        dn = _add(bot, now, k=50000.0, down=True, cid="c4")
        bot.on_trade("btc", 50000.5, int(now * 1000), int(now * 1000))
        bot._sync_windows(now)
        bot.st.books["Yc4"] = Book(asks={0.995: 50.0})                     # only asks above a_max
        bot.st.books["Yc4"].last_rx = T.now_ms()
        t = T.now_ms()
        bot.on_trade("btc", 50000.0, t, t)                                 # touches the down strike (Low <= K) and the up one is not active yet
        await asyncio.sleep(0.05)
        return later, dn
    later, dn = asyncio.run(go())
    assert [e["key"] for e in j.of("touch")] == [dn]
    assert bot.stats["touch_no_ask"] == 1 and not bot.entries
    assert later in bot.by_asset["btc"]


def test_a_strike_touched_before_we_saw_it_is_never_traded(tmp_path, monkeypatch):
    bot, j = _bot(tmp_path)
    now = T.time.time()
    monkeypatch.setattr(T, "fetch_extremes", lambda asset, start, end_ms=None: (52500.0, 49000.0))
    key = _add(bot, now)
    asyncio.run(bot._check_pre(key))
    assert j.of("touch_pre")[0]["key"] == key and key not in bot.by_asset["btc"]
    bot.on_trade("btc", 53000.0, T.now_ms(), T.now_ms())
    assert not j.of("touch")


def test_settles_by_gamma_into_the_day_of_the_entry(tmp_path):
    bot, j = _bot(tmp_path)
    key = "btc@52000ud-1796446800"
    bot.entries[key] = [{"side": "U", "shares": 100.0, "price": 0.97, "cost": 97.0, "fee": 0.03, "t": T.time.time(),
                         "limit": 0.99, "p": 1.0, "slug": "s", "cid": "c-up"}]
    bot._settle_touch([key], T.parse_touch_event(_event(closed=True, prices=["1", "0"])))
    st = j.of("settle")[0]
    assert st["winner"] == "Up" and st["pnl"] == pytest.approx(100 - 97.03)
    assert bot.risk["realized_by_day"][bot.today()] == pytest.approx(2.97)


def test_config_is_paper_only_and_wired():
    cfg = load_lock_config(os.path.join(ROOT, "config", "touch.toml"))
    assert cfg.lock.zone == "touch" and cfg.execution.mode == "paper" and cfg.lock.a_max <= 0.99
    with pytest.raises(ValueError):
        load_lock_config(os.path.join(ROOT, "config", "touch.toml"), {"execution": {"mode": "live"}})
    with pytest.raises(ValueError):
        load_lock_config(os.path.join(ROOT, "config", "touch.toml"), {"lock": {"touch_kinds": ["x"]}})
    with pytest.raises(ValueError):
        load_lock_config(os.path.join(ROOT, "config", "touch.toml"), {"lock": {"assets": ["doge"]}})
    text = open(os.path.join(ROOT, "deploy", "pmbot-lock-touch.service")).read()
    assert "--config config/touch.toml" in text and "--live" not in text
    assert "pmbot-lock-touch" in ops.BOT_UNITS and "pmbot-lock-touch" in notify.BOTS
    for f in ("install_units.sh", "autoupdate.sh"):
        assert " pmbot-lock-touch " in open(os.path.join(ROOT, "deploy", f)).read(), f
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    assert "pmbot-lock-touch" in re.search(r'(?m)^START_ONCE="([^"]*)"', inst).group(1).split()
    assert set(T.TOUCH_ASSETS) == {a for a, _ in T.TOUCH_SERIES}
