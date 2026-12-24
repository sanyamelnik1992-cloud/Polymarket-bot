"""reports/165: PAPER log of the "slow index" rule on the GPU rental perpetuals (H100, B300, B200, H200) of Polymarket Perps. No orders, no keys, public data only.

Why it may earn: the index of these markets is the mean of the last 24 hourly prints, so each hour one print enters it and one leaves, and its drift over the next hours
is partly known in advance; in 1-23 Dec the perpetual's price followed that drift late. The rule was frozen on 24 Dec 2026 01:43 UTC, before this log started:

  every hour at hh:04 UTC: q = index now / index look_h (3) hours ago - 1;  q >= +thr (0.2 %) -> long, q <= -thr -> short, in between -> keep the position;
  1x, a third of the money on each of H100, B300 and B200; a market order at the $usd impact price of the book, `fee` a side, funding every full hour.

The index is read only from the exchange's own public ticker. It is one month of history (reports/165), so the exam is written here before the data: after EXAM_DAYS
complete UTC days the three exam chips together must be plus after costs, at least EXAM_PLUS of the days plus and H100 alone plus; otherwise the idea is closed.
The index series is not exported to the public server-reports branch (scripts/research_export.py): only the summary and the paper trades."""
import dataclasses
import json
import os
import time
import tomllib

EXAM_DAYS, EXAM_PLUS = 14, 9
H = 3600


@dataclasses.dataclass
class Cfg:
    chips: dict                       # name -> instrument id
    exam: list                        # the chips the exam counts (H200 is newer: only recorded)
    out_dir: str = "data/gpuidx"
    look_h: int = 3
    thr: float = 0.002
    usd: float = 100.0                # paper money on each chip
    fee: float = 0.00025              # taker, a side
    minute: int = 4                   # the hourly print is public at hh:02-hh:03


def load_cfg(path):
    d = tomllib.load(open(path, "rb"))
    c = Cfg(**d)
    if not c.chips or set(c.exam) - set(c.chips) or c.look_h < 1 or not 0 < c.thr < 0.05 or c.usd <= 0 or not 0 <= c.fee < 0.01 or not 0 <= c.minute < 60:
        raise ValueError("bad config")
    return c


def impact(levels, usd):
    """Mean price of a market order for `usd` dollars; None when the book is too thin. levels = [(price, quantity)], best first."""
    left, qty = usd, 0.0
    for p, q in levels:
        if p <= 0:
            return None
        take = min(left, p * q)
        qty += take / p
        left -= take
        if left <= 1e-9:
            return usd / qty
    return None


def want_of(idx, h, cfg, pos):
    """The position of the rule at hour h (hours since 1970) and the signal; unchanged when a print is missing."""
    a, b = idx.get(str(h)), idx.get(str(h - cfg.look_h))
    if not a or not b:
        return pos, None
    q = a / b - 1
    return (1 if q >= cfg.thr else -1 if q <= -cfg.thr else pos), q


def new_state():
    return {"chips": {}, "start": None}


def step(cfg, st, now, data):
    """One hourly pass. data = {chip: {"index", "bids", "asks", "funding": [(t s, rate)]}}; returns the paper trades [(t, chip, "open"/"close", pos, price)]."""
    h, day, out = int(now // H), time.strftime("%Y-%m-%d", time.gmtime(now)), []
    for s in cfg.chips:
        d = data.get(s)
        if not d:
            continue
        c = st["chips"].setdefault(s, {"idx": {}, "pos": 0, "px": None, "real": 0.0, "eq": 0.0, "days": {}, "trades": 0, "fund": 0.0, "fund_t": now, "sig": None, "since": None})
        if d.get("index"):
            c["idx"][str(h)] = float(d["index"])
            c["idx"] = {k: v for k, v in c["idx"].items() if int(k) >= h - 48}
        for t, r in sorted(d.get("funding") or []):          # a positive rate is paid by the longs to the shorts
            if c["fund_t"] < t <= now:
                if c["pos"]:
                    c["real"] -= c["pos"] * r
                    c["fund"] -= c["pos"] * r
                c["fund_t"] = t
        bid, ask = impact(d["bids"], cfg.usd), impact(d["asks"], cfg.usd)
        if bid is None or ask is None:
            continue
        want, c["sig"] = want_of(c["idx"], h, cfg, c["pos"])
        if want != c["pos"]:
            if c["pos"]:
                p = bid if c["pos"] > 0 else ask
                c["real"] += c["pos"] * (p / c["px"] - 1) - cfg.fee
                out.append((int(now), s, "close", c["pos"], p))
            p = ask if want > 0 else bid
            c.update(pos=want, px=p, trades=c["trades"] + 1, since=int(now))
            c["real"] -= cfg.fee
            st["start"] = st["start"] or day
            out.append((int(now), s, "open", want, p))
        mid = (d["bids"][0][0] + d["asks"][0][0]) / 2
        eq = c["real"] + (c["pos"] * (mid / c["px"] - 1) if c["pos"] else 0.0)
        if c["trades"]:
            c["days"][day] = c["days"].get(day, 0.0) + eq - c["eq"]
        c["eq"], c["mid"] = eq, mid
    return out


def exam(cfg, st, now):
    """(complete days, total return of the exam chips together, days plus, H100 alone, verdict)"""
    today = time.strftime("%Y-%m-%d", time.gmtime(now))
    ch = [st["chips"].get(s) or {} for s in cfg.exam]
    days = sorted({d for c in ch for d in c.get("days", {}) if st["start"] and st["start"] < d < today})
    by = [sum(c.get("days", {}).get(d, 0.0) for c in ch) / len(cfg.exam) for d in days]
    h100 = sum((st["chips"].get("H100") or {}).get("days", {}).get(d, 0.0) for d in days)
    n, plus = len(days), sum(x > 0 for x in by)
    v = None
    if n >= EXAM_DAYS:
        v = "сдан" if sum(by) > 0 and plus >= EXAM_PLUS * n / EXAM_DAYS and h100 > 0 else "не сдан"
    return n, sum(by), plus, h100, v


def note(cfg, st, now):
    n, tot, plus, h100, v = exam(cfg, st, now)
    pos = ", ".join(f"{s} {'лонг' if c['pos'] > 0 else 'шорт'}" for s, c in st["chips"].items() if c["pos"])
    allp = sum((st["chips"].get(s) or {}).get("eq", 0.0) for s in cfg.exam) / len(cfg.exam)
    return (f"бумага: {100 * allp:+.1f} % с начала, полных дней {n} из {EXAM_DAYS} (в плюсе {plus})" + (f", экзамен {v}" if v else "") + f" · {pos or 'позиций нет'}")


def summary(cfg, st, now):
    n, tot, plus, h100, v = exam(cfg, st, now)
    L = [f"Видеокарты · медленный индекс (reports/165), бумага, без заявок и ключей; {time.strftime('%d %b %Y %H:%M', time.gmtime(now))} UTC",
         f"правило заморожено 24 Dec 01:43 UTC: индекс сейчас против {cfg.look_h} ч назад, порог {100 * cfg.thr:.1f} %, ${cfg.usd:.0f} на рынок, 1x, комиссия {1e4 * cfg.fee:.1f} б.п. за сторону",
         f"экзамен ({', '.join(cfg.exam)}): полных дней {n} из {EXAM_DAYS}, итог {100 * tot:+.2f} %, дней в плюсе {plus} (нужно {EXAM_PLUS}), H100 {100 * h100:+.2f} %" + (f": {v}" if v else "")]
    for s in cfg.chips:
        c = st["chips"].get(s)
        if c:
            sig = "нет" if c["sig"] is None else f"{100 * c['sig']:+.2f} %"
            L.append(f"{s}: {'лонг' if c['pos'] > 0 else 'шорт' if c['pos'] < 0 else 'нет позиции'}, итог {100 * c['eq']:+.2f} % (из них funding {100 * c['fund']:+.2f} %), сделок {c['trades']}, сигнал {sig}")
    days = sorted({d for c in st["chips"].values() for d in c["days"]})
    if days:
        L.append("день        вместе   " + "  ".join(f"{s:>6s}" for s in cfg.chips))
    for d in days:
        r = [(st["chips"].get(s) or {}).get("days", {}).get(d, 0.0) for s in cfg.chips]
        e = [(st["chips"].get(s) or {}).get("days", {}).get(d, 0.0) for s in cfg.exam]
        L.append(f"{d}  {100 * sum(e) / len(e):+6.2f}   " + "  ".join(f"{100 * x:+6.2f}" for x in r))
    return "\n".join(L) + "\n"


def save_json(path, d):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(d, f)
    os.replace(tmp, path)
