"""reports/158: PolyBolt wants a Chainlink API key for Chainlink prices (since 21 Dec 2026); the outage alert of the live fleet."""
import asyncio
import sys
from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from pmbot import notify
from pmbot.bot import alerts, feeds, lock
from pmbot.bot.state import State


def test_key_from_env():
    assert feeds.chainlink_key({}) is None
    assert feeds.chainlink_key({feeds.CHAINLINK_KEY_ENV: "  "}) is None
    assert feeds.chainlink_key({feeds.CHAINLINK_KEY_ENV: " user-1 \n"}) == "user-1"


def test_sdk_auth_frame_carries_the_key(monkeypatch):
    rt = pytest.importorskip("polymarket._internal.streams.realtime.socket")
    from polymarket.models.clob.api_key import ApiKeyCreds
    cls = rt.PriceConnection
    monkeypatch.setattr(cls, "authorize", cls.authorize)          # restored after the test
    if hasattr(cls, "_pmbot_chainlink_key"):
        monkeypatch.delattr(cls, "_pmbot_chainlink_key")
    conn = cls(url="wss://example.invalid/ws", credentials=ApiKeyCreds(apiKey="k", secret="s", passphrase="p"))
    sent = []

    async def request(frame, op, channels):
        sent.append((frame, op, channels))
        return []

    conn._request = request
    asyncio.run(conn.authorize())                                  # the SDK's own frame: no key
    assert "chainlink_api_key" not in sent[-1][0]
    assert feeds.install_chainlink_key("user-1") is True
    assert feeds.install_chainlink_key("user-1") is True           # idempotent
    asyncio.run(conn.authorize())
    frame, op, channels = sent[-1]
    assert frame == {"op": "auth", "auth": {"apiKey": "k", "secret": "s", "passphrase": "p"}, "chainlink_api_key": "user-1"}
    assert op == "authed" and channels == []


def test_spec_uses_the_sdk_field_when_it_has_one(monkeypatch):
    @dataclass
    class NewSpec:                       # newer SDKs: CryptoPriceSpec(provider_api_key=...)
        symbols: list
        provider: str = None
        provider_api_key: str = None

    installed = []
    monkeypatch.setattr(feeds, "install_chainlink_key", lambda k: installed.append(k) or True)
    s = feeds.chainlink_spec(NewSpec, ["btcusd"], "user-1")
    assert s.provider == "chainlink" and s.provider_api_key == "user-1" and installed == []
    s = feeds.chainlink_spec(SimpleNamespace, ["btcusd"], "user-1")     # SDK 0.16: no field -> the auth frame
    assert s.provider == "chainlink" and not hasattr(s, "provider_api_key") and installed == ["user-1"]
    s = feeds.chainlink_spec(SimpleNamespace, ["btcusd"], None)         # no key: as before
    assert s.provider == "chainlink" and installed == ["user-1"]


def test_polybolt_feed_installs_the_key_from_env(monkeypatch):
    state = State(["btc"])
    installed, calls = [], []
    monkeypatch.setattr(feeds, "install_chainlink_key", lambda k: installed.append(k) or True)
    monkeypatch.setitem(sys.modules, "polymarket.streams", SimpleNamespace(CryptoPriceSpec=SimpleNamespace))
    real_sleep = asyncio.sleep
    monkeypatch.setattr(feeds.asyncio, "sleep", lambda s: real_sleep(0))

    async def subscribe(specs):
        calls.extend(specs)
        raise TimeoutError                # what SDK 0.16 does on chainlink_key_required

    env = {feeds.CHAINLINK_KEY_ENV: "user-1"}
    asyncio.run(feeds.polybolt_feed(state, alive=lambda: len(calls) < 2, client=SimpleNamespace(subscribe=subscribe), env=env))
    assert installed and set(installed) == {"user-1"} and calls[0].provider == "chainlink"


def test_blind_step_reports_once_and_the_return():
    t0 = 1_797_872_400_000
    since, ev = lock.cl_blind_step(None, t0, t0 + 60_000)
    assert since is None and ev is None                                     # 60 s: not yet
    since, ev = lock.cl_blind_step(None, t0, t0 + lock.CL_BLIND_S * 1000)
    assert since == t0 and ev == ("cl_blind", {"age_s": lock.CL_BLIND_S})
    since2, ev = lock.cl_blind_step(since, t0, t0 + 3_600_000)              # still blind: no repeat
    assert since2 == t0 and ev is None
    since3, ev = lock.cl_blind_step(since2, t0 + 3_700_000, t0 + 3_701_000)  # a fresh print: back
    assert since3 is None and ev == ("cl_back", {"after_s": 3700})


def test_blind_messages_and_alert_types():
    assert {"cl_blind", "cl_back"} <= alerts.ALERT_TYPES and {"cl_blind", "cl_back"} <= alerts.LIVE_ONLY
    no_key = notify.event_message("cl_blind", {"age_s": 150, "key_set": False}, mode="live")
    assert "Chainlink" in no_key and "PMBOT_CHAINLINK_API_KEY" in no_key and "150" in no_key
    with_key = notify.event_message("cl_blind", {"age_s": 150, "key_set": True}, mode="live")
    assert "PolyBolt" in with_key and "PMBOT_CHAINLINK_API_KEY" not in with_key
    assert "~62 мин" in notify.event_message("cl_back", {"after_s": 3700}, mode="live")


def test_only_one_live_unit_alerts():
    import glob
    import tomllib
    on = []
    for path in sorted(glob.glob("config/*.toml")):
        with open(path, "rb") as f:
            cfg = tomllib.load(f)
        if (cfg.get("execution") or {}).get("cl_blind_alert"):
            on.append(path)
    assert on == ["config/lock15_live.toml"]
