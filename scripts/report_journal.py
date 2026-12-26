"""Summarise a bot run from its journal (paper or live).

usage: python scripts/report_journal.py JOURNAL_RUN_DIR
"""
import glob
import json
import os
import sys
import time
from collections import Counter

import numpy as np
import pandas as pd

pd.set_option("display.width", 200)


def lock_orders(ev):
    """Taker orders of a lock bot: how many found their ask, how long the exchange took, why the others failed.
    (Until 9 Nov a rejected FAK was an `order_error` without details: 26 of 42 live orders, reports/52.)"""
    ent = [e for e in ev if e["type"] == "lock_entry" and not e.get("maker")]
    miss = [e for e in ev if e["type"] == "lock_miss"]
    err = [e for e in ev if e["type"] in ("order_error", "order_failed", "order_pending")]
    rej = [e for e in ev if e["type"] == "order_rejected"]
    sup = [e for e in ev if e["type"] == "order_suppressed"]
    if not (ent or miss or err or rej or sup):
        return
    clean = [e for e in miss if not e.get("error")]
    print(f"\nlock orders: sent {len(ent) + len(miss)}  filled {len(ent)}  ask gone {len(clean)}  "
          f"errors {len(miss) - len(clean)}")
    ms = sorted(e["ms"] for e in ent + clean if e.get("ms") is not None)
    if ms:
        print(f"  signal -> exchange answer, ms: median {ms[len(ms) // 2]:.0f}  p90 {ms[min(len(ms) - 1, int(0.9 * len(ms)))]:.0f}  "
              f"max {ms[-1]:.0f}")
    call = sorted(e["latency_ms"] for e in ev if e["type"] in ("order_filled", "order_rejected") and e.get("latency_ms") is not None)
    if call:                       # the exchange call alone: the rest of "signal -> answer" is spent inside our process
        print(f"  exchange call alone, ms: median {call[len(call) // 2]:.0f}  p90 {call[min(len(call) - 1, int(0.9 * len(call)))]:.0f}  "
              f"max {call[-1]:.0f}")
    q = sorted(e["queue_ms"] for e in ent + clean if e.get("queue_ms") is not None)
    if q:                          # decision -> the order task running (our own event loop)
        print(f"  decision -> order sent, ms: median {q[len(q) // 2]:.0f}  p90 {q[min(len(q) - 1, int(0.9 * len(q)))]:.0f}  max {q[-1]:.0f}")
    gcm = [e["stats"].get("gc_max_ms") for e in ev if e["type"] == "status" and isinstance(e.get("stats"), dict)]
    gcm = sorted(x for x in gcm if x is not None)
    if gcm:                        # the longest garbage-collector pause of each 30 s status
        print(f"  GC pause per 30 s, ms: median {gcm[len(gcm) // 2]:.0f}  p90 {gcm[min(len(gcm) - 1, int(0.9 * len(gcm)))]:.0f}  "
              f"max {gcm[-1]:.0f}")
    age = sorted(e["sig_age_ms"] for e in ent + clean if e.get("sig_age_ms") is not None)
    if age:                        # fair bots: how old the Binance tick was when the bot decided
        print(f"  signal age at the decision, ms: median {age[len(age) // 2]:.0f}  p90 {age[min(len(age) - 1, int(0.9 * len(age)))]:.0f}")
    warm = sorted(e["ms"] for e in ev if e["type"] == "prewarm" and e.get("ms") is not None)
    if warm:
        print(f"  market prewarm (2 lookups + signing), ms: median {warm[len(warm) // 2]:.0f}  max {warm[-1]:.0f}  n {len(warm)}")
    if ent:
        slip = [100 * (e["price"] - e["ask"]) for e in ent if e.get("ask") is not None and e.get("price") is not None]
        if slip:
            print(f"  fill price minus the ask we saw, cents: mean {sum(slip) / len(slip):+.2f}  worst {max(slip):+.1f}")
    if clean:
        left = [300 - e["rel"] for e in clean if e.get("rel") is not None]
        if left:
            print(f"  misses came {min(left):.0f}-{max(left):.0f} s before the end; model p {min(e.get('p', 0) for e in clean):.3f}-"
                  f"{max(e.get('p', 0) for e in clean):.3f}")
    codes = Counter(e.get("code", "?") for e in rej)
    if codes:
        print(f"  exchange rejections by code: {dict(codes)}")
    for e in err[-5:]:
        txt = e.get("error") or e.get("status") or ""
        print(f"  {e['type']} {e.get('key', '')}: {e.get('err', '')} {str(txt)[:160]}")
    if sup:                        # never posted: the signal, the budget and the stops are looked at once more right before the order
        print(f"  dropped before sending: {len(sup)}  {dict(Counter(e.get('reason') or '?' for e in sup))}")
        for e in sup[-8:]:
            now = "".join(f"  {k} {e['verified_' + k]}" for k in ("p", "ask", "limit") if e.get("verified_" + k) is not None)
            print(f"    {e.get('key', '')}: {e.get('reason') or '?'}{now}")


def fair_breakdown(ev):
    """Fair-value bots (reports/83 section 14): orders and entries by edge, ask size and signal age, with the outcome of every
    entry from its window's settle - which signals our speed still gets, and whether those earn."""
    ent = [e for e in ev if e["type"] == "lock_entry" and e.get("fair")]
    miss = [e for e in ev if e["type"] == "lock_miss" and e.get("fair") and not e.get("error")]
    if not ent and not miss:
        return
    win = {e["key"]: e.get("winner") for e in ev if e["type"] == "settle"}

    def bucket(x, edges):
        if x is None:
            return "?"
        for lo, hi in zip(edges, edges[1:]):
            if lo <= x < hi:
                return f"{lo:g}-{hi:g}"
        return f">={edges[-1]:g}"

    for name, field_, edges in (("edge, c", "edge", (0.15, 0.20, 0.25, 0.35)), ("ask size, shares", "ask_sz", (0, 10, 50, 200)),
                                ("signal age, ms", "sig_age_ms", (0, 100, 300, 1000)),
                                ("what woke the decision (section 17)", "wake", None)):
        rows = {}
        for e in ent + miss:
            x = e.get(field_)
            if edges is None:      # a category: timer / due / move / level / book
                k = str(x) if x is not None else "?"
            else:
                k = bucket(x * 100 if (field_ == "edge" and x is not None) else x,
                           tuple(v * 100 for v in edges) if field_ == "edge" else edges)
            r = rows.setdefault(k, {"orders": 0, "filled": 0, "settled": 0, "won": 0, "exp": 0.0, "pnl": 0.0})
            r["orders"] += 1
            if e["type"] == "lock_entry":
                r["filled"] += 1
                w = win.get(e["key"])
                if w and e.get("price") is not None:
                    won = (e["side"] == "U") == (w == "Up")
                    sh, px = float(e.get("shares") or 0), float(e["price"])
                    r["settled"] += 1
                    r["won"] += won
                    r["exp"] += px
                    r["pnl"] += sh * ((1.0 if won else 0.0) - px - 0.07 * px * (1 - px))
        if edges is None and set(rows) == {"?"}:
            continue               # journals from before the field existed
        print(f"\nfair entries by {name}: orders / filled / settled / won (expected at the paid prices) / pnl")
        for k in sorted(rows, key=lambda k: (k == "?", (float(k.split("-")[0].lstrip(">=")) if edges is not None else 0)
                                             if k != "?" else 0, k)):
            r = rows[k]
            print(f"  {k:>10s}: {r['orders']:4d} / {r['filled']:4d} ({100 * r['filled'] / max(r['orders'], 1):3.0f} %) / {r['settled']:4d} / "
                  f"{r['won']:4d} ({r['exp']:6.1f}) / {r['pnl']:+8.2f}")


def race_report(ev):
    """Fair bots (reports/83 section 17): the race for the asks we went for (lock_race). Share of the orders whose ask was still
    in our view of the book at each delay after the decision (paper: the fill rate a faster or slower order would get), and for
    the misses whether a public trade at or under our limit came before our answer (another taker was faster) or the ask went
    without one (its maker pulled it)."""
    rs = [e for e in ev if e["type"] == "lock_race" and e.get("avail")]
    if not rs:
        return
    offs = rs[0]["offs"]
    print(f"\nrace for the ask (reports/83 s. 17): orders whose ask is still in our book this long after the decision")
    print("  " + "".join(f"{o:>6d}" for o in offs) + "  ms")
    groups = (("all", rs), ("filled", [r for r in rs if (r.get("got") or 0) > 0]),
              ("missed", [r for r in rs if r.get("got") == 0 and not r.get("error")]))
    for name, grp in groups:
        if grp:
            share = [100.0 * sum(1 for r in grp if len(r["avail"]) > i and r["avail"][i] > 0) / len(grp) for i in range(len(offs))]
            print("  " + "".join(f"{x:5.0f}%" for x in share) + f"  {name} ({len(grp)})")
    miss = groups[2][1]
    if miss:
        firsts = []
        for r in miss:
            ans = r.get("ans_ms") or 0
            ts = [t[0] for t in r.get("trades", []) if t[2] == "m" and -200 <= t[0] <= ans]
            if ts:
                firsts.append(min(ts))
        firsts.sort()
        med = f", the first of them {firsts[len(firsts) // 2]} ms after our decision (median)" if firsts else ""
        print(f"  misses: {len(firsts)} of {len(miss)} had a public trade at or under our limit before our answer = another "
              f"taker was faster{med}; {len(miss) - len(firsts)} without one = the ask was pulled")
    ans = sorted(r["ans_ms"] for r in rs if r.get("ans_ms") is not None)
    if ans:
        print(f"  decision -> answer, ms: median {ans[len(ans) // 2]}  (paper: paper_exec_ms)")


def shock_breakdown(ev, fixed_bp=2.5):
    """Lock entries by the Binance jump of the last seconds (reports/88): the Sniper with the volatility pause enters up to
    max(2.5 bp, 3 sigma * sqrt(3)); entries above the fixed 2.5 bp are the ones only that pause allows."""
    ent = [e for e in ev if e["type"] == "lock_entry" and e.get("shock_bp") is not None]
    if not ent:
        return
    pnl = {e["key"]: e.get("pnl", 0.0) for e in ev if e["type"] == "settle"}
    print(f"\nentries by the Binance jump before them (fixed pause {fixed_bp} bp): entries / settled / lost / pnl")
    for name, sel in ((f"<= {fixed_bp} bp (the fixed pause allows too)", lambda x: x <= fixed_bp),
                      (f"> {fixed_bp} bp (only the volatility pause)", lambda x: x > fixed_bp)):
        es = [e for e in ent if sel(float(e["shock_bp"]))]
        done = [pnl[e["key"]] for e in es if e["key"] in pnl]
        print(f"  {name:45s}: {len(es):4d} / {len(done):4d} / {sum(1 for x in done if x < 0):3d} / {sum(done):+8.2f}")


def stop_report(ev):
    """lock.stop_price (reports/114 section 8, paper): the sales on a reversal, and each sold window against holding it to the end
    (`lock_stop_result.saved` = the window as it was minus held: > 0 the sale cut a loss, < 0 it sold a winner)."""
    sales = [e for e in ev if e["type"] == "lock_stop"]
    miss = [e for e in ev if e["type"] == "lock_stop_miss"]
    res = [e for e in ev if e["type"] == "lock_stop_result"]
    if not (sales or miss or res):
        return
    print(f"\nsales on a reversal (lock.stop_price): windows {len({e['key'] for e in sales})}, sales {len(sales)}, "
          f"tries that found no bid >= the floor {len(miss)}")
    if sales:
        sh = sum(e["shares"] for e in sales)
        px = sum(e["shares"] * e["price"] for e in sales) / sh
        left = [e["left_s"] for e in sales if e.get("left_s") is not None]
        print(f"  sold {sh:.0f} shares at {px:.3f} on average (asks at the signal {min(e['ask'] for e in sales):.2f}-"
              f"{max(e['ask'] for e in sales):.2f})" + (f", {min(left):.0f}-{max(left):.0f} s before the end" if left else "")
              + f"; partial (shares left after the sale) {sum(1 for e in sales if (e.get('left') or 0) > 0.01)}")
    if res:
        won = [r for r in res if r.get("won")]
        lost = [r for r in res if not r.get("won")]
        print(f"  settled sold windows {len(res)}: the side won after all {len(won)} (the sales cost "
              f"${-sum(r['saved'] for r in won):.2f}), it lost {len(lost)} (the sales saved ${sum(r['saved'] for r in lost):.2f}); "
              f"net against holding ${sum(r['saved'] for r in res):+.2f}")
        for r in res[-10:]:
            print(f"    {r['key']} {r.get('side')} sold {r.get('sold', 0):.0f} at {r.get('price')} -> {r['winner']}: window "
                  f"{r['pnl']:+.2f}, held {r['hold_pnl']:+.2f}, saved {r['saved']:+.2f}")


def excess_report(ev):
    """execution.excess_sell (reports/133, live): a dollar-budget FAK bought more shares than planned (a fill far below the cap) and
    the excess was sold; `lock_excess_result.saved` = the window as it was minus holding every bought share to the end."""
    ex = [e for e in ev if e["type"] == "lock_excess"]
    done = [e for e in ev if e["type"] == "lock_excess_done"]
    res = [e for e in ev if e["type"] == "lock_excess_result"]
    if not (ex or done or res):
        return
    print(f"\nexcess of dollar-budget buys (execution.excess_sell): {len(ex)} fills bought "
          f"{sum(e['extra'] for e in ex):.0f} shares more than planned")
    for d in done[-10:]:
        print(f"  {d['key']} {d.get('side')}: extra {d['extra']:.0f} bought at {d.get('buy_price')}, sold {d.get('sold', 0):.0f} at "
              f"{d.get('price')} ({d.get('why')}, last answer {d.get('last') or '-'}, {d.get('tries')} tries, {d.get('ms', 0) / 1000:.1f} s)")
    bal = [e for e in ev if e["type"] == "sale_balance"]
    if bal:
        print(f"  balance read after the first 'not enough balance': {[(b.get('shares'), b.get('approved')) for b in bal[-5:]]}")
    if res:
        print(f"  settled: {len(res)} windows, against holding the excess ${sum(r['saved'] for r in res):+.2f} "
              f"(won {sum(1 for r in res if r.get('won'))}, lost {sum(1 for r in res if not r.get('won'))})")


MISS_ORDER = (("max_open", "сигнал был, но уже открыт вход (одно окно за раз)"),
              ("fak_miss", "заявка ушла, продажи уже не было"),
              ("bn_agree", "вторая цена (Binance) не подтвердила"),
              ("guard", "фильтр Binance (движение против нас / скачок / пауза)"),
              ("no_seller", "модель уверена, но продавца по нашей цене нет"),
              ("day_stop", "дневной стоп / файл STOP"))


def missed_report(ev):
    """Lock bots (reports/90): windows the model liked that ended without an entry, by what stopped them. A window counts once,
    by the strongest reason: an entry, else a blocked signal (max_open), a missed FAK, a Binance guard, no seller at our
    price (the model at or above theta), the day stop."""
    states = [e for e in ev if e["type"] == "lock_state"]
    if not states or any(e["type"] == "mm_quote" for e in ev):
        return
    start = next((e for e in ev if e["type"] == "start"), {}) or {}
    theta = ((start.get("config") or {}).get("lock") or {}).get("theta", 0.9)
    entered = {e["key"] for e in ev if e["type"] == "lock_entry"}
    fak = {e["key"] for e in ev if e["type"] == "lock_miss" and not e.get("error")}
    why = {}
    for e in states:
        why.setdefault(e["key"], []).append(e)
    cls = Counter()
    blocked = []
    for key, es in why.items():
        if key in entered:
            cls["entered"] += 1
            continue
        ws = [e.get("why") or "" for e in es]
        if "risk:max_open" in ws:
            cls["max_open"] += 1
            b = next(e for e in es if e.get("why") == "risk:max_open")
            blocked.append((key, b.get("side"), b.get("p"), b.get("ask")))
        elif key in fak:
            cls["fak_miss"] += 1
        elif any(w.startswith("bn_agree") for w in ws):
            cls["bn_agree"] += 1
        elif any(w in ("binance_against", "binance_jump", "shock") for w in ws):
            cls["guard"] += 1
        elif any(w == "ask_too_high" and (e.get("p") or 0) >= theta - 1e-9 for w, e in zip(ws, es)):
            cls["no_seller"] += 1
        elif any(w.startswith("risk:") for w in ws):
            cls["day_stop"] += 1
    if not sum(cls.values()):
        return
    print(f"\nокна, где модель была уверена (p >= {theta}): вход {cls['entered']}; без входа:")
    for k, name in MISS_ORDER:
        if cls[k]:
            print(f"  {cls[k]:4d}  {name}")
    for key, side, p_, ask in blocked[-10:]:
        print(f"    max_open: {key} {side} p {p_} ask {ask}")


def second_opinion_report(ev):
    """reports/167: entries by what Binance alone said (`p_bn`), and the signals lock.bn_agree blocked, for a check against the winners."""
    ent = [e for e in ev if e["type"] == "lock_entry" and "p_bn" in e]
    won = {e["key"]: e for e in ev if e["type"] == "settle"}
    if ent:
        print("\nвторая цена (Binance) при покупке: входов / закрыто / проиграно / результат")
        for name, sel in ((">= 0.90", lambda x: x is not None and x >= .9), ("< 0.90", lambda x: x is not None and x < .9),
                          ("неизвестна", lambda x: x is None)):
            es = [e for e in ent if sel(e["p_bn"])]
            done = [won[e["key"]].get("pnl", 0.0) for e in es if e["key"] in won]
            if es:
                print(f"  {name:11s} {len(es):4d} / {len(done):4d} / {sum(1 for x in done if x < 0):3d} / {sum(done):+8.2f}")
    seen = {}
    for e in ev:
        if e["type"] == "lock_state" and str(e.get("why")).startswith("bn_agree"):
            seen.setdefault(e["key"], e)
    if seen:
        print(f"сигналы, которые вторая цена не пустила: {len(seen)} (окно, сторона, p, продажа, p по Binance, секунда)")
        for k, e in list(seen.items())[-25:]:
            print(f"    bn_agree: {k} {e.get('side')} p {e.get('p')} ask {e.get('ask')} p_bn {e.get('p_bn')} rel {e.get('rel')}")


def hour_report(d, ev):
    """reports/164 section 6: the exam of "Часовой порог" over ALL runs of this journal folder: share of the orders filled, result a share, and what
    the market paid for our side 10 s .. 15 min after the purchase (hour_mark), which says long before the results whether the price was good."""
    if not any(e["type"] == "hour_event" for e in ev):
        return
    ent, miss, marks, won = [], 0, [], {}
    for run in sorted(glob.glob(os.path.join(os.path.dirname(os.path.normpath(d)), "*", "events.jsonl"))):
        with open(run, errors="ignore") as f:
            for line in f:
                if any(x in line for x in ('"lock_entry"', '"lock_miss"', '"hour_mark"', '"settle"')):
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue                               # the last line of a killed process
                    if e["type"] == "lock_entry":
                        ent.append(e)
                    elif e["type"] == "lock_miss":
                        miss += 1
                    elif e["type"] == "hour_mark":
                        ask = e.get("ask_net", e["ask"])       # without the paper bot's own purchase, which the real book does not know of
                        if ask is not None:
                            marks.append({**e, "ask": ask})
                    elif e["type"] == "settle":
                        won[e["key"]] = e
    if not ent:
        return
    print(f"\nэкзамен «Часового порога» (все запуски): заявок {len(ent) + miss}, исполнено {len(ent)} ({100 * len(ent) / (len(ent) + miss):.0f} %)")

    def result(es):
        """Closed purchases of `es`: (number, shares, dollars, t by coin-hour)."""
        n = [e for e in es if e["key"] in won]
        by = {}
        for k in {e["key"] for e in n}:
            asset, start = k.split("@")[0], k.rsplit("-", 1)[1]
            by[(asset, start)] = by.get((asset, start), 0.0) + won[k]["pnl"]
        x = np.array(list(by.values()))
        t = x.mean() / x.std(ddof=1) * np.sqrt(len(x)) if len(x) > 2 and x.std(ddof=1) > 0 else float("nan")
        return len(n), sum(e["shares"] for e in n), float(x.sum()) if len(x) else 0.0, t

    half = sorted(e["t"] for e in ent)[len(ent) // 2]
    for name, es in (("все покупки", ent), ("первая половина", [e for e in ent if e["t"] < half]), ("вторая половина", [e for e in ent if e["t"] >= half])):
        n, sh, usd, t = result(es)
        if n:
            print(f"  {name:16s} с итогом {n:4d}: акций {sh:6.0f}, {usd:+8.2f}$, на акцию {100 * usd / sh:+5.1f} c, t по часам {t:+.1f}")
    print("  цена нашей стороны позже, центов к цене покупки: середина книги / за сколько её сразу купят (покупок)")
    for name, sel in (("все", lambda w: True), ("книга до 3 c", lambda w: w <= .0301)):         # in a wider book the middle is no price
        cells = []
        for off in sorted({m["off"] for m in marks}):
            ms = [(50 * (m["bid"] + m["ask"]) - 100 * m["price"], 100 * (m["bid"] - m["price"])) for m in marks if m["off"] == off and sel(m["ask"] - m["bid"])]
            if ms:
                cells.append(f"{off} с {np.mean([x[0] for x in ms]):+.1f} / {np.mean([x[1] for x in ms]):+.1f} ({len(ms)})")
        if cells:
            print(f"    {name:12s} " + "   ".join(cells))


def bids_report(d, ev):
    """reports/168: "Заявки заранее" (pmbot/bot/restbids.py) over ALL runs of this journal folder: its bets with their results, what its owner's
    stop rules count (3 lost of the first 60 bets; fewer than 0.7 bets a full day after 14 days), and the trouble it had with its orders."""
    if not any(e["type"] == "rb_day" for e in ev):
        return
    fills, won, bad, n = [], {}, Counter(), Counter()
    for run in sorted(glob.glob(os.path.join(os.path.dirname(os.path.normpath(d)), "*", "events.jsonl"))):
        with open(run, errors="ignore") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue                                   # the last line of a killed process
                n[e["type"]] += 1
                if e["type"] == "fill":
                    fills.append(e)
                elif e["type"] == "settle":
                    won[e["key"]] = e
                elif e["type"] in ("rb_error", "rb_refused", "order_rejected"):
                    bad[f"{e['type']} {e.get('where') or e.get('code') or e.get('reason') or ''}".strip()[:60]] += 1
    bets = [e for e in fills if e.get("first", True)]
    done = [e for e in bets if e["key"] in won]
    lost = sum(won[e["key"]]["winner"] != e["side"] for e in done)
    print(f"\nзаявки (все запуски): поставлено {n['order_placed']}, снято записей {n['order_cancelled']}; ставок {len(bets)}, закрыто {len(done)}, проиграно {lost}, "
          f"итог {sum(e.get('pnl') or 0 for e in won.values()):+.2f}$")
    if bad:
        print(f"  отказы и ошибки: {dict(bad.most_common(8))}")
    for e in fills[-25:]:
        w = won.get(e["key"])
        ch = f"{100 * e['chance']:.1f} %" if e.get("chance") is not None else "?"
        print(f"  {time.strftime('%d %b %H:%M', time.gmtime(e['t']))}  {e['key']} {e['side']}  {e['size']:g} x {e['price']:.3f}  шанс {ch}  "
              f"осталось {(e.get('left_s') or 0) / 3600:.1f} ч  {'открыта' if w is None else 'выиграла' if w['winner'] == e['side'] else 'ПРОИГРАЛА'}")


def mirror_report(d, ev):
    """reports/190: a bot that repeats the purchases of a paper bot with real money (pmbot/bot/mirror.py), over ALL runs of this journal folder: how many of them
    it could repeat, at which prices next to the paper ones, and what became of them. True = this journal is such a bot's (its keys are questions, not windows)."""
    if not any(e["type"] == "start" and e.get("mirror") for e in ev):
        return False
    seen, fills, done, bad, lag = Counter(), [], {}, Counter(), []
    for run in sorted(glob.glob(os.path.join(os.path.dirname(os.path.normpath(d)), "*", "events.jsonl"))):
        with open(run, errors="ignore") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue                                   # the last line of a killed process
                k = e["type"]
                if k == "mirror_seen":
                    seen[e["why"]] += 1
                elif k == "fill":
                    fills.append(e)
                    lag.append(e.get("ms") or 0)
                elif k == "settle":
                    done[e["id"]] = e
                elif k in ("mirror_error", "order_failed", "order_rejected", "order_unclear", "order_suppressed", "sale_failed", "sale_rejected"):
                    bad[f"{k} {e.get('where') or e.get('code') or e.get('why') or e.get('reason') or e.get('err') or ''}".strip()[:60]] += 1
    total, sent, st = sum(seen.values()), seen.pop("sent", 0), list(done.values())
    lost = sum(e["pnl"] < 0 for e in st)
    print(f"\nкопия бумажного бота (все запуски): его покупок {total}, отправлено заявок {sent}, исполнено {len(fills)}" + (f" ({100 * len(fills) / sent:.0f} %)" if sent else "")
          + (f"; не повторены: {dict(seen.most_common())}" if seen else ""))
    if fills:
        worse = [100 * (e["price"] - e["ask"]) for e in fills if e.get("ask")]
        print(f"  цена против лучшей бумажной: в среднем {np.mean(worse):+.1f} ц, медиана {np.median(worse):+.1f} ц; ответ биржи {np.median(lag):.0f} мс")
    print(f"  закрыто {len(st)}, в минус {lost}, итог {sum(e['pnl'] for e in st):+.2f}$"
          + (f", на акцию {100 * sum(e['pnl'] for e in st) / sum(e['shares'] for e in st):+.1f} ц" if st else ""))
    if bad:
        print(f"  отказы и ошибки: {dict(bad.most_common(8))}")
    for e in fills[-25:]:
        w = done.get(e.get("id"))
        print(f"  {time.strftime('%d %b %H:%M', time.gmtime(e['t']))}  {e['size']:.4g} x {e['price']:.3f} (бумага {e.get('ask') or 0:.3f})  "
              + (f"{w['pnl']:+.2f}$ {w['winner']}, {w['held_h']:g} ч" if w else "открыта") + f"  {e.get('g', '')}  {e['key'][:80]} · {e['side']}")
    return True


def trap_report(d, ev):
    """reports/174 - 178: "Ловушки" (pmbot/bot/traps.py) over ALL runs of this journal folder: what rests, how many purchases the ranking promised for the time the bids stood and how
    many came, what they earned, also by the bids of the ladder. On paper the exam of the quiet markets and of the games counts neither the small events, crypto and season markets nor
    a bid the live list would not have had. True = this journal is such a bot's (its keys are questions, not windows)."""
    if not any(e["type"].startswith("trap_") for e in ev):
        return False
    fills, done, bad, through, last, hoped, stood = [], [], Counter(), [], None, 0.0, 0.0
    folder = os.path.abspath(d)
    short = "traps-updown" in folder                           # the bids during games, in the short Up / Down markets (reports/182)
    wide = "traps-wide" in folder                              # and in the other kinds of markets in their last week (reports/183)
    mid = "traps-mid" in folder or "traps-top" in folder       # and the second and third ladder during games (reports/195, 196)
    weather = "traps-weather" in folder                        # and on "No" in the daily temperature markets (reports/208)
    what = "ingame" if "traps-ingame" in folder or short or wide or mid or weather else "games" if "traps-games" in folder else "quiet"
    most = {"quiet": 1000, "games": 3000}.get(what, 1e9)
    for run in sorted(glob.glob(os.path.join(os.path.dirname(os.path.normpath(d)), "*", "events.jsonl"))):
        expect, before = 0.0, None
        with open(run, errors="ignore") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue                                   # the last line of a killed process
                k = e["type"]
                if k == "trap_rank":
                    expect = e.get("expect") or 0.0
                elif k == "status" and "resting" in e:
                    if before is not None:
                        part = min(900.0, e["t"] - before) / 86400
                        hoped, stood = hoped + expect * part * min(1.0, e["resting"] / max(1, e.get("chosen") or 1)), stood + part * (e["resting"] > 0)
                    before, last = e["t"], e
                elif k == "fill":
                    fills.append(e)
                elif k == "settle":
                    done.append(e)
                elif k == "trap_through":
                    through.append(e)
                elif k in ("trap_error", "trap_refused", "trap_mass_gone", "trap_cap", "trap_rate", "order_failed", "order_unclear", "mm_live_error", "fill_failed"):
                    bad[f"{k} {e.get('where') or e.get('code') or e.get('reason') or e.get('error') or ''}".strip()[:60]] += 1
    bets, parts = [], {}                                       # a purchase = all the bids of one side of a market that were hit until it was over
    for f in fills:
        if f.get("first", True) or not any(b["key"] == f["key"] and b["side"] == f["side"] for b in bets):
            bets.append(f)
            parts[id(f)] = [f]
        else:
            parts[id(next(b for b in reversed(bets) if b["key"] == f["key"] and b["side"] == f["side"]))].append(f)
    res = {}
    for e in done:                                             # one position a market and side at a time: a result belongs to the last purchase before it
        b = next((b for b in reversed(bets) if b["key"] == e["key"] and b["side"] == e["side"] and b["t"] <= e["t"]), None)
        if b is not None:
            res[id(b)] = e
    paper = any(e.get("mode") == "paper" for e in ev if e["type"] == "start")
    exam = [b for b in bets if b.get("fam") not in ("small", "crypto", "season") and (not paper or b.get("rank") is None or b["rank"] < most)]

    def line(name, xs):
        r = [res[id(b)] for b in xs if id(b) in res]
        n, usd = sum(e["shares"] for e in r), sum(e.get("cost") or 0 for e in r)
        print(f"  {name}: куплено {len(xs)}, закрыто {len(r)}" + (f" (в минус {sum(e['pnl'] < 0 for e in r)}), на акцию {100 * sum(e['pnl'] for e in r) / n:+.1f} ц, итог "
              f"{sum(e['pnl'] for e in r):+.2f}$" + (f" на {usd:.2f}$" if usd else "") + f", держали {np.median([e['held_h'] for e in r]):.1f} ч" if n else ""))
    print(f"\nловушки (все запуски{ ', рынки «вверх/вниз»' if short else ', остальные рынки в последнюю неделю' if wide else ', температура в городах, только «Нет»' if weather else ', во время матчей, вторая лесенка' if mid else {'games': ', до начала матчей', 'ingame': ', во время матчей'}.get(what, '') }): заявки стояли {24 * stood:.1f} ч"
          + (f", покупок {len(bets)}" if what == "ingame" else f", рейтинг ждал за это время {hoped:.1f} покупок, пришло {len(exam)}"))
    if last:
        lat = last.get("latency") or {}
        many = f"{last['wants']} нужных" if what == "ingame" and last.get("wants") is not None else last.get("chosen")      # `chosen` also counts the sides that are only watched, their price is too low for a bid
        print(f"  сейчас: заявок {last['resting']} из {many} на {last.get('resting_usd') or 0:.0f}$, позиций {last.get('positions')}, по лучшей цене {last.get('marks') or 0:+.2f}$"
              + (f", заявок нет: {last['why']}" if last.get("why") else "") + "".join(f", {w} {lat[k]['med']:.0f} мс" for k, w in (("place", "постановка"), ("cancel", "снятие")) if (lat.get(k) or {}).get("n")))
    if last and what == "ingame":                              # is the server quick enough, are there orders enough? The last hour of this run (a status every ten minutes)
        hour = [e for e in ev if e["type"] == "status" and "resting" in e and e["t"] > last["t"] - 3600]
        late, loop, left = ([e[k] for e in hour if e.get(k) is not None] for k in ("pull_ms", "loop_ms", "orders_left"))
        bits = [f"заявок в среднем {np.mean([e['resting'] for e in hour]):.0f} из {np.mean([e.get('wants') or 0 for e in hour]):.0f}"]
        if late:
            bits.append(f"снятие при падении цены {np.median([v[0] for v in late]):.0f} мс (в худшие десять минут 95 % за {max(v[1] for v in late):.0f}, 99 % за {max(v[2] for v in late):.0f}, самое долгое {max(v[3] for v in late):.0f})")
        if loop:
            bits.append(f"опоздания цикла: 99 % до {max(v[2] for v in loop):.0f} мс, худшее {max(v[3] for v in loop):.0f}")
        if left:
            bits.append(f"запас новых заявок у биржи не ниже {min(left):.0f}")
        print(f"  за последний час ({len(hour)} замеров): " + "; ".join(bits))
    line("все" if what == "ingame" else "в зачёт", exam)
    for name, xs in (("  до конца рынка меньше 7 дней", [b for b in exam if what == "quiet" and (b.get("to_end_h") or 1e9) < 168]), ("  финансы", [b for b in exam if b.get("fam") == "finance"]),
                     (f"вне зачёта (мелкие события, крипта, сезон; на бумаге и места после {most}-го)" if what == "quiet" else f"вне зачёта (на бумаге места после {most:g}-го)", [b for b in bets if b not in exam])):
        if xs:
            line(name, xs)
    if what != "quiet":
        for fam in sorted({b.get("fam") for b in exam}, key=str):
            line(f"  {fam}", [b for b in exam if b.get("fam") == fam])
    rung = {}                                                  # depth of the bid (during a game: its price) -> [filled, closed, dollars]
    for b in exam:
        e = res.get(id(b))
        for f in parts[id(b)]:
            r = rung.setdefault(f.get("depth"), [0, 0, 0.0, 0.0])
            r[0] += 1
            r[3] += f["size"] * f["price"]
            if e and e.get("shares"):
                r[1], r[2] = r[1] + 1, r[2] + f["size"] * ((e["pnl"] + (e.get("cost") or 0)) / e["shares"] - f["price"])
    if len(rung) > 1:
        print("  по заявкам лесенки: " + ", ".join(f"{100 * k:.0f} ц {n} на {usd:.2f}$" + (f" (закрыто {m}, {v:+.2f}$)" if m else "") for k, (n, m, v, usd) in sorted(rung.items(), key=lambda x: -(x[0] or 0)) if k is not None))
    if done:
        print(f"  как закрыто: {dict(Counter(e.get('how') for e in done))}")
    if through:
        lone = sum(not any(f["key"] == e["slug"] and f["side"] == "UD"[e["side"]] and -5 <= f["t"] - e["t"] <= 60 for f in fills) for e in through)
        print(f"  чужих сделок ниже нашей заявки: {len(through)}, из них без нашей покупки: {lone}")
    if bad:
        print(f"  отказы и ошибки: {dict(bad.most_common(8))}")
    for b in bets[-25:]:
        w, ps = res.get(id(b)), parts[id(b)]
        n = sum(f["size"] for f in ps)
        print(f"  {time.strftime('%d %b %H:%M', time.gmtime(b['t']))}  {n:.4g} x {sum(f['size'] * f['price'] for f in ps) / n:.2f} (была {b.get('best') or 0:.2f}"
              + (")  " if what == "ingame" else f", просим {b.get('target') or 0:.2f})  ")
              + (f"{w['pnl']:+.2f}$ {w.get('how')}, {w['held_h']:g} ч" if w else "открыта") + f"  {b.get('fam') or ''}  {b['key'][:80]} · {'Yes' if b['side'] == 'U' else 'No'}")
    return True


def maker_report(ev):
    """Paper maker (reports/89): quotes, fills by our edge at the fill (fair value - price), the side's fair value 5 / 30 s later
    (markout: > 0 = the fill was not picked off), the outcome per share and the windows."""
    fills = [e for e in ev if e["type"] == "mm_fill"]
    quotes = [e for e in ev if e["type"] == "mm_quote"]
    if not quotes and not fills:
        return
    win = {e["key"]: e for e in ev if e["type"] == "settle"}
    mk = {}
    for e in ev:
        if e["type"] == "mm_markout" and e.get("d") is not None:
            mk.setdefault((e["key"], e["side"], e["price"], e["h"]), []).append(e["d"])
    why = Counter(e["why"] for e in ev if e["type"] == "mm_cancel")
    sh = sum(e["size"] for e in fills)
    print(f"\nmaker: quotes {len(quotes)} (moved {sum(1 for e in quotes if e.get('re'))}), pulls on a Binance jump "
          f"{sum(1 for e in ev if e['type'] == 'mm_pull')}, cancels {dict(why.most_common(6))}")
    print(f"  fills {len(fills)}: {sh:.0f} shares, ${sum(e['size'] * e['price'] for e in fills):.2f}")
    if not fills:
        return

    def row(name, fs):
        n = sum(f["size"] for f in fs)
        if not n:
            return
        edge = sum((f.get("edge") or 0) * f["size"] for f in fs) / n
        out = [name, f"{len(fs):5d}", f"{n:7.0f}", f"{100 * edge:+6.2f}"]
        for h in (5, 30):
            xs = [(mk[(f["key"], f["side"], f["price"], h)][0], f["size"]) for f in fs if (f["key"], f["side"], f["price"], h) in mk]
            w = sum(q for _, q in xs)
            out.append(f"{100 * sum(d * q for d, q in xs) / w:+6.2f}" if w else "     .")
        done = [f for f in fs if f["key"] in win]
        w = sum(f["size"] for f in done)
        res = sum(((1.0 if win[f["key"]]["winner"][0] == f["side"] else 0.0) - f["price"]) * f["size"] for f in done)
        out.append(f"{100 * res / w:+7.2f} ({w:.0f})" if w else "      .")
        print("  " + "  ".join(out))

    hdr = "fills  shares  edge c  mk5 c  mk30 c  by outcome c/share (settled shares)"
    print(f"  by our edge at the fill (fair - price):     {hdr}")
    for lo, hi in ((-1, 0), (0, 0.01), (0.01, 0.02), (0.02, 0.03), (0.03, 0.05), (0.05, 1)):
        row(f"{100 * lo:+4.0f}..{100 * hi:+4.0f} c" + " " * 30, [f for f in fills if f.get("edge") is not None and lo <= f["edge"] < hi])
    print(f"  by the Binance move of the 2 s before (bp): {hdr}")
    for name, sel in (("against us (< -0.5)", lambda v: v < -0.5), ("flat", lambda v: -0.5 <= v <= 0.5),
                      ("toward us (> 0.5)", lambda v: v > 0.5)):
        row(f"{name:42s}", [f for f in fills if f.get("bn2") is not None and sel(f["bn2"])])
    row(f"{'all':42s}", fills)
    # reports/103 (live): fills of an order whose cancel was already on its way (the exchange matched first, `order_cancelled.not_canceled`)
    # against the others: what a faster cancel (a closer or less loaded server) would have saved
    late = {oid for e in ev if e["type"] == "order_cancelled" for oid in (e.get("not_canceled") or {})}
    if late:
        oid_of, pend = {}, None
        for e in ev:
            if e["type"] == "fill":
                pend = e
            elif e["type"] == "mm_fill" and pend is not None:
                if (pend.get("key"), pend.get("side"), pend.get("price"), pend.get("size")) == (e["key"], e["side"], e["price"], e["size"]):
                    oid_of[id(e)] = pend.get("order_id")
                pend = None
        print(f"  by the cancel (live):                       {hdr}")
        row(f"{'filled while our cancel was on its way':42s}", [f for f in fills if oid_of.get(id(f)) in late])
        row(f"{'all other fills':42s}", [f for f in fills if oid_of.get(id(f)) not in late])
    # reports/105 section 9 (live): how long after the exchange's match we learn of a fill. A bid placed in that time is sized on a stale
    # position: 2 Dec 12:23 and 1 Dec 23:33 two such bids made 15 shares on a side under a 10-share cap; the side now waits for its fill.
    lags = sorted(f["lag_ms"] for f in fills if f.get("lag_ms") is not None)
    if lags and any(e["type"] == "order_placed" for e in ev):
        holds = sum(1 for e in ev if e["type"] == "mm_late_hold")
        print(f"  fill known after (ms from the exchange's match): median {lags[len(lags) // 2]:.0f}, p90 {lags[min(len(lags) - 1, int(0.9 * len(lags)))]:.0f}, "
              f"max {lags[-1]:.0f}; over 1 s {sum(1 for x in lags if x > 1000)} of {len(lags)}; sides held after a late cancel: {holds}")
    # reports/95: where the edge lives. Side at the quote = the model's fair value of the side (the favourite has >= 0.5); the
    # tape study says a symmetric bid loses on the underdog and the first 100 s of a window do not pay
    print(f"  by side at the quote and second of the window: {hdr}")
    row(f"{'favourite (model fair >= 0.5)':42s}", [f for f in fills if f.get("p_quote") is not None and f["p_quote"] >= 0.5])
    row(f"{'underdog (model fair < 0.5)':42s}", [f for f in fills if f.get("p_quote") is not None and f["p_quote"] < 0.5])
    for lo, hi in ((0, 100), (100, 140), (140, 180), (180, 300)):
        row(f"{f'second {lo}-{hi}':42s}", [f for f in fills if f.get("rel") is not None and lo <= f["rel"] < hi])
    # reports/104: the profitable makers earn ~0 in the centre of the book and most at 0.80-0.90; ours lost in the centre
    for lo, hi in ((0.0, 0.4), (0.4, 0.6), (0.6, 0.8), (0.8, 1.01)):
        row(f"{f'price {lo:.2f}-{min(hi, 1.0):.2f}':42s}", [f for f in fills if lo <= f["price"] < hi])
    ws = [e for e in win.values()]
    if ws:
        pnl = [e["pnl"] for e in ws]
        paired = sum(min(e["up"], e["down"]) for e in ws)
        unp = sum(abs(e["up"] - e["down"]) for e in ws)
        print(f"  windows settled {len(ws)}: pnl {sum(pnl):+.2f} (won {sum(1 for x in pnl if x > 0)}, lost "
              f"{sum(1 for x in pnl if x < 0)}, worst {min(pnl):+.2f}, best {max(pnl):+.2f}); shares paired {paired:.0f}, "
              f"unpaired {unp:.0f}")


def maker_live_report(ev):
    """Live maker test (reports/94): what the exchange did with our bids. Paper cannot show these numbers: the share of our
    orders that were filled at all, the place / cancel latency, refusals, the fills found only in the exchange's record,
    and the maker rebate the exchange credited for the day."""
    placed = [e for e in ev if e["type"] == "order_placed"]
    if not placed or not any(e["type"] == "mm_quote" for e in ev):
        return
    execs = [e for e in ev if e["type"] == "mm_exec"]
    filled = {e["order_id"] for e in execs}
    rej = Counter(e.get("code") for e in ev if e["type"] == "order_rejected")
    refused = Counter(e.get("why") for e in ev if e["type"] == "mm_refused")

    def q(xs, f):
        xs = sorted(x for x in xs if x is not None)
        return xs[min(len(xs) - 1, int(f * len(xs)))] if xs else None

    pl = [e.get("latency_ms") for e in placed]
    cl = [e.get("latency_ms") for e in ev if e["type"] == "order_cancelled"]
    print(f"\nmaker LIVE: orders placed {len(placed)}, filled at least partly {len(filled)} "
          f"({100 * len(filled) / len(placed):.1f} %), shares {sum(e['size'] for e in execs):.0f}")
    print(f"  place ms median {q(pl, 0.5)} p90 {q(pl, 0.9)}; cancel ms median {q(cl, 0.5)} p90 {q(cl, 0.9)}")

    def reported(op):
        """(n, mean of the interval medians, mean of the interval p95) of an op over the maker's own `mm_report` records."""
        rows = [x for e in ev if e["type"] == "mm_report" for x in [(e.get("lat") or {}).get(op)] if x and x.get("n")]
        n = sum(x["n"] for x in rows)
        return (n, sum(x["n"] * x["med"] for x in rows) / n, sum(x["n"] * x["p95"] for x in rows) / n) if n else None

    ping, hp, hc = reported("ping"), reported("http_place"), reported("http_cancel")
    if ping:                                   # reports/100, 102: the network's part of an order's time
        print(f"  ping ms {ping[1]:.0f} (p95 {ping[2]:.0f}) over {ping[0]} requests: the network; place / cancel minus this is the "
              f"exchange plus our own code")
    if hp or hc:                               # the SDK's own HTTP timing (the request alone, after the order is built and signed)
        print("  HTTP of the SDK: " + ", ".join(f"{name} {x[1]:.0f} ms" for name, x in (("place", hp), ("cancel", hc)) if x)
              + " (place / cancel minus this = our own code: building, signing, the event loop)")
    print(f"  refused by the exchange {dict(rej)}; by our own limits (records, 1 per 10 s) {dict(refused)}")
    late = sum(1 for e in ev if e["type"] == "order_cancelled" and e.get("not_canceled"))
    src = Counter("adopted" if e.get("adopted") else ("record" if e.get("status") == "RECONCILED" else "stream") for e in execs)
    print(f"  cancels that came too late (already matched) {late}; fills from {dict(src)}; failed trades "
          f"{sum(1 for e in ev if e['type'] == 'fill_failed')}; sweeps {sum(1 for e in ev if e['type'] == 'mm_sweep')}")
    reb = [e for e in ev if e["type"] == "mm_rebate" and e.get("usd") is not None]
    if reb:
        print(f"  maker rebate of {reb[-1].get('day')} (the exchange's number, our address): ${reb[-1]['usd']:.4f}")
    errs = Counter(e.get("where") for e in ev if e["type"] == "mm_live_error")
    if errs:
        print(f"  errors {dict(errs)}")
    go = sum(1 for e in ev if e["type"] == "mm_get_order_error")
    if go:
        print(f"  order reads that failed {go} (gave up on {sum(1 for e in ev if e['type'] == 'mm_get_order_giveup')}): benign, "
              f"the SDK reads open orders only")


def main(d):
    ev = [json.loads(line) for line in open(os.path.join(d, "events.jsonl")) if line.strip()]
    kinds = Counter(e["type"] for e in ev)
    start = next((e for e in ev if e["type"] == "start"), None)
    t0, t1 = ev[0]["t"], ev[-1]["t"]
    print(f"run: {d}\nmode: {start and start.get('mode')}  duration: {(t1 - t0) / 60:.1f} min  events: {dict(kinds)}")
    if mirror_report(d, ev) or trap_report(d, ev):
        return
    st = pd.DataFrame([e for e in ev if e["type"] == "settle"])
    fills = pd.DataFrame([e for e in ev if e["type"] == "fill"])
    quotes = pd.DataFrame([e for e in ev if e["type"] == "quote"])
    filt = pd.DataFrame([e for e in ev if e["type"] == "filters"])
    if not filt.empty:
        filt["asset"] = filt.key.str.split("-").str[0]
        r = Counter(x for rs in filt.reasons for x in rs)
        print("\nfilter reasons (state changes):", dict(r.most_common()))
    if not quotes.empty:
        print(f"quotes placed: {len(quotes)}")
    lock_orders(ev)
    fair_breakdown(ev)
    race_report(ev)
    shock_breakdown(ev)
    missed_report(ev)
    second_opinion_report(ev)
    stop_report(ev)
    excess_report(ev)
    hour_report(d, ev)
    bids_report(d, ev)
    maker_report(ev)
    maker_live_report(ev)
    if fills.empty:
        print("no fills")
        return
    fills["asset"] = fills.key.str.split("-").str[0]
    fills["notional"] = fills.price * fills["size"]
    ts = fills.ts / 1000 if "ts" in fills else fills.t                       # "Заявки заранее" journals no exchange time of its fills
    fills["rel"] = ts - fills.key.str.rsplit("-", n=1).str[-1].astype(int)
    print(f"\nfills: {len(fills)}  shares: {fills['size'].sum():.0f}  notional: ${fills.notional.sum():.2f}")
    print(fills.groupby("asset").agg(fills=("size", "size"), shares=("size", "sum"), notional=("notional", "sum"),
                                     avg_price=("price", "mean"), med_rel=("rel", "median")).round(3))
    if st.empty:
        print("no settled windows yet")
        return
    st["asset"] = st.key.str.split("-").str[0]
    if "rebate" not in st:                                                   # a unit that journals none
        st["rebate"] = 0.0
    st["pnl_ex_rebate"] = st.pnl - st.rebate
    g = st.groupby("asset")
    summ = pd.DataFrame({
        "windows": g.size(), "cost": g.cost.sum(), "pnl": g.pnl.sum(), "pnl_ex_rebate": g.pnl_ex_rebate.sum(),
        "rebate": g.rebate.sum(), "win_rate": g.pnl.apply(lambda x: (x > 0).mean()),
        "worst": g.pnl.min(), "best": g.pnl.max()})
    summ["roi"] = summ.pnl / summ.cost
    print("\nsettled windows:")
    print(summ.round(3).to_string())
    tot = st.pnl.sum()
    tstat = st.pnl.mean() / st.pnl.std() * np.sqrt(len(st)) if len(st) > 2 and st.pnl.std() > 0 else float("nan")
    print(f"\nTOTAL pnl ${tot:+.2f} (ex-rebate ${st.pnl_ex_rebate.sum():+.2f}) on cost ${st.cost.sum():.2f} "
          f"-> ROI {tot / st.cost.sum():+.2%}; windows {len(st)}, t-stat {tstat:+.2f}")
    st = st.sort_values("t")
    eq = st.pnl.cumsum()
    print(f"max drawdown ${(eq - eq.cummax()).min():.2f}; hedged windows (both sides filled): "
          f"{((st.up > 0) & (st.down > 0)).sum()}")


if __name__ == "__main__":
    main(sys.argv[1])
