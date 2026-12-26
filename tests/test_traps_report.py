"""The hourly run text of the "Ловушки" bots (scripts/report_journal.py: trap_report): quiet markets, before the games, during the games."""
import importlib.util
import json
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOW = 1_798_200_000.0


@pytest.fixture()
def rj():
    spec = importlib.util.spec_from_file_location("rj_traps", os.path.join(ROOT, "scripts", "report_journal.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def write(folder, run, rows):
    os.makedirs(folder / run)
    with open(folder / run / "events.jsonl", "w") as f:
        f.writelines(json.dumps(r) + "\n" for r in rows)
    return str(folder / run)


def fill(t, key, side="U", first=True, **kw):
    return {"t": t, "type": "fill", "mode": "paper", "key": key, "side": side, "price": .30, "size": 5, "target": .50, "best": .31, "first": first, "fam": "quiet", "rank": 7, "to_end_h": 960.0, "depth": .2, **kw}


def settle(t, key, pnl, how="ask", side="U", **kw):
    return {"t": t, "type": "settle", "mode": "paper", "key": key, "side": side, "pnl": pnl, "shares": 5, "how": how, "held_h": 2.0, "cost": 1.5, **kw}


def test_quiet_markets_on_paper(tmp_path, capsys, rj):
    """The keys of this bot are questions, not windows: the common part of the report would stop at the first purchase."""
    d = tmp_path / "journal-traps"
    write(d, "20261225-100000", [{"t": NOW, "type": "start", "mode": "paper", "depth": .2, "max_bids": 100000}, {"t": NOW + 1, "type": "trap_rank", "expect": 12.0, "chosen": 200},
                                 {"t": NOW + 600, "type": "status", "resting": 100, "chosen": 200}, {"t": NOW + 1200, "type": "status", "resting": 200, "chosen": 200, "resting_usd": 90.0},
                                 fill(NOW + 700, "will-x-visit-china", size=3), fill(NOW + 701, "will-x-visit-china", first=False, size=2), settle(NOW + 900, "will-x-visit-china", 1.0),
                                 fill(NOW + 1000, "will-x-visit-china", to_end_h=957.6), settle(NOW + 1100, "will-x-visit-china", -.5, "time"),
                                 {"t": NOW + 1100, "type": "trap_through", "slug": "nobody-bought", "side": 0, "ours": .3, "trade": .29}])
    run = write(d, "20261225-110000", [{"t": NOW + 3600, "type": "start", "mode": "paper", "depth": .2, "max_bids": 100000}, fill(NOW + 3700, "ipo-before-july", "D", fam="finance", to_end_h=72.0),
                                       fill(NOW + 3800, "tiny", fam="small", rank=None), fill(NOW + 3900, "far-down-the-list", rank=1500), {"t": NOW + 3950, "type": "trap_error", "where": "sale"},
                                       {"t": NOW + 4200, "type": "status", "resting": 150, "chosen": 200, "resting_usd": 70.0, "positions": 3, "marks": -1.2, "why": "",
                                        "latency": {"place": {"n": 3, "med": 151.0}, "cancel": {"n": 0}}}])
    rj.main(run)
    out = capsys.readouterr().out
    assert "заявки стояли 0.2 ч, рейтинг ждал за это время 0.1 покупок, пришло 3" in out                   # 600 s x 12 a day with all bids; the first status of a run covers nothing
    assert "в зачёт: куплено 3, закрыто 2 (в минус 1), на акцию +5.0 ц, итог +0.50$ на 3.00$" in out
    assert "меньше 7 дней: куплено 1" in out and "финансы: куплено 1" in out and "мелкие события, крипта, сезон; на бумаге и места после 1000-го): куплено 2" in out
    assert "сейчас: заявок 150 из 200 на 70$, позиций 3, по лучшей цене -1.20$, постановка 151 мс" in out and "снятие" not in out
    assert "чужих сделок ниже нашей заявки: 1, из них без нашей покупки: 1" in out and "'trap_error sale': 1" in out and "{'ask': 1, 'time': 1}" in out
    assert "will-x-visit-china · Yes" in out and "ipo-before-july · No" in out and "no fills" not in out and "лесенки" not in out
    assert rj.trap_report(run, [{"t": 1, "type": "start"}]) is False


def test_during_the_games_every_bid_of_the_ladder_has_its_own_result(tmp_path, capsys, rj):
    d = tmp_path / "journal-traps-ingame-live"
    f = lambda t, key, price, size, first, **kw: fill(t, key, first=first, price=price, size=size, depth=price, mode="live", fam="soccer", rank=None, best=.55, target=1.0, **kw)
    run = write(d, "20261225-174930", [
        {"t": NOW, "type": "start", "mode": "live", "rungs": [[.12, 1.0], [.06, 1.0], [.03, 1.0]]}, {"t": NOW + 1, "type": "trap_rank", "expect": 0.0, "chosen": 900}, {"t": NOW + 5, "type": "trap_mass_gone", "n": 400},
        {"t": NOW + 600, "type": "status", "resting": 500, "chosen": 900}, {"t": NOW + 1200, "type": "status", "resting": 0, "chosen": 900, "wants": 610, "why": "positions_full"},
        f(NOW + 700, "epl-a-b-total-2pt5", .12, 8, True), f(NOW + 700.1, "epl-a-b-total-2pt5", .06, 16, False), f(NOW + 5000, "epl-a-b-total-2pt5", .03, 30, False),       # the third one an hour later: the same purchase
        settle(NOW + 9000, "epl-a-b-total-2pt5", 54 - 2.82, "result", shares=54, cost=2.82, mode="live"),
        f(NOW + 800, "epl-c-d-spread", .12, 8, True), settle(NOW + 9100, "epl-c-d-spread", -.96, "result", shares=8, cost=.96, mode="live"), f(NOW + 9200, "epl-e-f-win", .12, 8, True)])
    rj.main(run)
    out = capsys.readouterr().out
    assert "во время матчей): заявки стояли 0.0 ч, покупок 3" in out and "заявок нет: positions_full" in out and "рейтинг" not in out
    assert "сейчас: заявок 0 из 610 нужных на 0$" in out            # a side whose price is too low for a bid is only watched
    assert "все: куплено 3, закрыто 2 (в минус 1), на акцию +81.0 ц, итог +50.22$ на 3.78$" in out and "  soccer: куплено 3" in out
    assert "по заявкам лесенки: 12 ц 3 на 2.88$ (закрыто 2, +6.08$), 6 ц 1 на 0.96$ (закрыто 1, +15.04$), 3 ц 1 на 0.90$ (закрыто 1, +29.10$)" in out
    assert "54 x 0.05 (была 0.55)  +51.18$ result" in out and "'trap_mass_gone': 1" in out and "просим" not in out


def test_during_the_games_the_last_hour_tells_whether_the_server_is_quick_enough(tmp_path, capsys, rj):
    """26 Dec 2026: the load of the server was in the report, but not whether our bids still left in time."""
    st = lambda t, resting, **kw: {"t": NOW + t, "type": "status", "mode": "live", "resting": resting, "chosen": 6000, "resting_usd": 9.0, "positions": 0, "marks": 0.0, "why": "", **kw}
    run = write(tmp_path / "journal-traps-mid-live", "20261226-110000", [{"t": NOW, "type": "start", "mode": "live"}, {"t": NOW + 1, "type": "trap_rank", "expect": 0.0, "chosen": 6000},
        st(600, 9000, wants=9000, pull_ms=[900.0] * 4, loop_ms=[900.0] * 4, orders_left=0), st(4300, 1000, wants=2100, pull_ms=[80.0, 150.0, 210.0, 400.0], loop_ms=[1.0, 5.0, 20.0, 90.0], orders_left=31),
        st(4900, 1400, wants=2300, pull_ms=None, loop_ms=[1.0, 6.0, 45.0, 60.0], orders_left=None), st(5500, 1500, wants=2500, pull_ms=[100.0, 170.0, 260.0, 310.0], loop_ms=None, orders_left=12)])
    rj.main(run)
    out = capsys.readouterr().out
    assert "сейчас: заявок 1500 из 2500 нужных на 9$" in out
    assert ("за последний час (3 замеров): заявок в среднем 1300 из 2300; снятие при падении цены 90 мс (в худшие десять минут 95 % за 170, 99 % за 260, самое долгое 400); "
            "опоздания цикла: 99 % до 45 мс, худшее 90; запас новых заявок у биржи не ниже 12") in out


def test_before_the_games(tmp_path, capsys, rj):
    d = tmp_path / "journal-traps-games-live"
    run = write(d, "20261225-175311", [{"t": NOW, "type": "start", "mode": "live"}, {"t": NOW + 1, "type": "trap_rank", "expect": 6.0, "chosen": 3000},
                                       fill(NOW + 20, "nba-a-b", mode="live", fam="basketball", depth=.2), fill(NOW + 20.2, "nba-a-b", first=False, mode="live", price=.20, size=25, depth=.3),
                                       settle(NOW + 900, "nba-a-b", 30 * .5 - 6.5, mode="live", shares=30, cost=6.5)])
    rj.main(run)
    out = capsys.readouterr().out
    assert "до начала матчей): заявки стояли 0.0 ч, рейтинг ждал за это время 0.0 покупок, пришло 1" in out and "basketball: куплено 1, закрыто 1 (в минус 0)" in out
    assert "по заявкам лесенки: 30 ц 1 на 5.00$ (закрыто 1, +7.50$), 20 ц 1 на 1.50$ (закрыто 1, +1.00$)" in out
