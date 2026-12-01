"""reports/100: the Binance bookTicker gate of pmbot.bot.feeds (size-only updates skipped without json.loads)."""
import json

from pmbot.bot.feeds import BookTickerGate, _between


def msg(sym, b, a, bq="1.0", aq="2.0"):
    return json.dumps({"stream": f"{sym.lower()}@bookTicker",
                       "data": {"u": 1, "s": sym, "b": b, "B": bq, "a": a, "A": aq}}, separators=(",", ":"))


def test_between_reads_the_quoted_value():
    m = msg("BTCUSDT", "90000.01", "90000.02")
    assert _between(m, '"s":"') == "BTCUSDT" and _between(m, '"b":"') == "90000.01" and _between(m, '"a":"') == "90000.02"
    assert _between(m, '"x":"') is None


def test_size_only_updates_are_skipped_but_one_is_parsed_every_refresh():
    g = BookTickerGate(refresh_ms=100)
    assert g.skip(msg("BTCUSDT", "1", "2"), 1000) is None                     # the first one is parsed
    assert g.skip(msg("BTCUSDT", "1", "2", bq="5"), 1050) == "BTCUSDT"        # size only, 50 ms later: skipped
    assert g.skip(msg("BTCUSDT", "1", "2", aq="7"), 1099) == "BTCUSDT"
    assert g.skip(msg("BTCUSDT", "1", "2"), 1100) is None                     # 100 ms after the last parsed one: parsed
    assert g.skip(msg("BTCUSDT", "1", "3"), 1110) is None                     # the ask moved: parsed at once
    assert g.skip(msg("BTCUSDT", "1", "2"), 1120) is None                     # ... and moved back: parsed too
    assert g.skip(msg("ETHUSDT", "1", "2"), 1121) is None                     # every symbol on its own
    assert g.skip(msg("ETHUSDT", "1", "2"), 1122) == "ETHUSDT"


def test_odd_messages_are_never_skipped():
    g = BookTickerGate()
    assert g.skip('{"result":null,"id":1}', 1) is None
    assert g.skip("not json at all", 2) is None
    assert g.skip("not json at all", 3) is None


def test_every_bot_socket_is_opened_without_compression():
    import inspect
    from pmbot.bot import feeds
    src = inspect.getsource(feeds)
    for fn in (feeds.binance_feed, feeds.binance_futures_feed):
        assert "compression=None" in inspect.getsource(fn), fn.__name__
    assert src.count("compression=None") >= 3                                  # + the CLOB book socket
