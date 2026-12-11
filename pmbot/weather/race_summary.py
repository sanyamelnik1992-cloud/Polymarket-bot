"""Summary of the weather race recorder (reports/130): the three gates of reports/129 section 5.3, from the journal files.

    python -m pmbot.weather.race_summary DIR            # prints the summary
    (the recorder rewrites DIR/summary.txt and DIR/summary.json every 30 minutes with write_summary)

Rows read (pmbot/weather/race.py): `obs` (first sighting of a report per source), `death` (a routine report lifted the day's maximum
above buckets), `book` (the dead buckets' "No" book `off` seconds after the first sighting in any source).

Gates (all three, and >= 300 deaths, else weather is closed):
  (a) a source shows the report >= 60 s before the AWC API (the public one) in >= 50 % of the deaths;
  (b) at that moment "No" costs <= 0.97 with >= 50 shares at the best price in >= 1/3 of the dead buckets;
  (c) the upper bound of the money at 100 shares is >= $10 a day (every dead bucket bought at the first sighting at the book's
      ask, size = min(100, the size within 5 c), fee 0.05 p (1 - p): an upper bound, nobody fills all of them).
A lead is measured between first sightings (poll cadence 6-20 s inside the windows), only for reports that were absent in the
previous successful poll of BOTH sources (`prev` set): the first poll after a restart says nothing about when a report appeared.
"""
import glob
import json
import os
import statistics
import time

FEE = 0.05
ASK_MAX, MIN_SIZE, SHARES, LEAD_S = 0.97, 50.0, 100.0, 60.0
MIN_DEATHS = 300


def load(out):
    rows = []
    for path in sorted(glob.glob(os.path.join(out, "[0-9]" * 8 + ".jsonl"))):
        with open(path, errors="replace") as f:
            for line in f:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
    return rows


def pct(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def fee(p):
    return FEE * p * (1 - p)


def profit(b, ask_max=ASK_MAX, shares=SHARES):
    """Money of buying the "No" of a dead bucket at the sampled ask: shares x (1 - ask - fee); 0 if there is no ask under the cap."""
    if not b or b.get("ask") is None or b["ask"] > ask_max:
        return 0.0
    sh = min(shares, b.get("ask_depth") or b.get("ask_sz") or 0.0)
    return sh * (1 - b["ask"] - fee(b["ask"]))


def summarize(rows, ask_max=ASK_MAX, min_size=MIN_SIZE, shares=SHARES):
    obs = [r for r in rows if r.get("type") == "obs" and not r.get("hist")]
    by = {}
    for r in obs:
        by.setdefault((r["st"], r["grp"], r["cor"]), {})[r["src"]] = r
    ts = [r["t"] for r in rows if r.get("type") in ("obs", "death", "book")]
    days = max((max(ts) - min(ts)) / 86400.0, 1e-9) if ts else 0.0
    d = dict(days=round(days, 2), obs={s: sum(1 for r in obs if r["src"] == s) for s in sorted({r["src"] for r in obs})})
    # lead of every source over AWC
    leads = {}
    for key, per in by.items():
        a = per.get("awc")
        if not a or a.get("prev") is None:
            continue
        for s, r in per.items():
            if s != "awc" and r.get("prev") is not None:
                leads.setdefault(s, []).append(a["t"] - r["t"])
    d["lead"] = {s: dict(n=len(v), median=round(statistics.median(v), 1), p10=round(pct(v, 0.1), 1), p90=round(pct(v, 0.9), 1),
                         share60=round(sum(1 for x in v if x >= LEAD_S) / len(v), 3)) for s, v in sorted(leads.items())}
    # deaths and their books
    books = {}
    for r in rows:
        if r.get("type") == "book":
            books.setdefault(r["did"], {}).setdefault(r["label"], {})[r["off"]] = r
    deaths = [r for r in rows if r.get("type") == "death" and r.get("kind") != "SPECI"]
    n_lead = n_lead60 = n_buckets = n_ok = n_ok_awc = n_doubt = n_speci = 0
    kept = []
    money = money_awc = 0.0
    for r in deaths:
        per = by.get((r["st"], r["grp"], r["cor"]), {})
        if (per.get("awc") or {}).get("kind") == "SPECI":                # a label-less first sighting that AWC calls a special: not a death
            n_speci += 1
            continue
        kept.append(r)
        a, doubt = per.get("awc"), r["unit"] == "F" and not r.get("has_t")
        n_doubt += bool(doubt)
        lead = None
        if a is not None:
            lead = max(0.0, a["t"] - r["t"])
            n_lead += 1
            n_lead60 += lead >= LEAD_S
        for b in r["buckets"]:
            samples = books.get(r["did"], {}).get(b["label"], {})
            s0 = samples.get(0)
            if s0 is None:
                continue
            n_buckets += 1
            n_ok += s0.get("ask") is not None and s0["ask"] <= ask_max and (s0.get("ask_sz") or 0) >= min_size
            money += profit(s0, ask_max, shares)
            if lead is not None and samples:
                near = samples[min(samples, key=lambda o: abs(o - lead))]
                n_ok_awc += near.get("ask") is not None and near["ask"] <= ask_max and (near.get("ask_sz") or 0) >= min_size
                money_awc += profit(near, ask_max, shares)
    d.update(deaths=len(kept), speci_excluded=n_speci, doubtful_F_without_T=n_doubt, deaths_with_awc=n_lead, lead60=n_lead60, dead_buckets_sampled=n_buckets,
             buyable_at_first=n_ok, buyable_at_awc=n_ok_awc, money_day_first=round(money / days, 2) if days else None,
             money_day_awc=round(money_awc / days, 2) if days else None)
    a = n_lead60 / n_lead if n_lead else None
    b = n_ok / n_buckets if n_buckets else None
    d["gates"] = dict(a_lead=None if a is None else round(a, 3), b_buyable=None if b is None else round(b, 3),
                      c_money_day=d["money_day_first"], deaths_enough=len(deaths) >= MIN_DEATHS,
                      a_pass=bool(a is not None and a >= 0.5), b_pass=bool(b is not None and b >= 1 / 3),
                      c_pass=bool(d["money_day_first"] is not None and d["money_day_first"] >= 10))
    g = d["gates"]
    d["gates"]["deaths_enough"] = len(kept) >= MIN_DEATHS
    d["verdict"] = ("мало данных" if not g["deaths_enough"] else
                    "ВОРОТА ПРОЙДЕНЫ" if g["a_pass"] and g["b_pass"] and g["c_pass"] else "НЕ ПРОШЛО: погоду закрываем")
    return d


def render(d):
    g = d["gates"]
    lines = [f"Гонка сводок METAR: запись {d['days']} дн.; первых появлений сводок по источникам: {d['obs']}"]
    for s, v in d["lead"].items():
        lines.append(f"  {s}: раньше AWC на {v['median']} с (медиана), p10 {v['p10']}, p90 {v['p90']}; ≥ 60 с в {100 * v['share60']:.0f} % "
                     f"из {v['n']}")
    lines.append(f"Смертей корзин (рутинная сводка подняла максимум): {d['deaths']} (нужно ≥ {MIN_DEATHS}); °F без группы T: "
                 f"{d['doubtful_F_without_T']}")
    pc = lambda x: "нет данных" if x is None else f"{100 * x:.0f} %"  # noqa: E731
    lines.append(f"(а) лучший источник опережает AWC ≥ {LEAD_S:.0f} с: {pc(g['a_lead'])} из {d['deaths_with_awc']} (нужно ≥ 50 %): "
                 f"{'да' if g['a_pass'] else 'нет'}")
    lines.append(f"(б) «Нет» ≤ {ASK_MAX} на ≥ {MIN_SIZE:.0f} акций в момент первого появления: {pc(g['b_buyable'])} из "
                 f"{d['dead_buckets_sampled']} мёртвых корзин (нужно ≥ 33 %): {'да' if g['b_pass'] else 'нет'}")
    lines.append(f"    то же в момент появления в AWC: {d['buyable_at_awc']} корзин")
    lines.append(f"(в) верхняя оценка при {SHARES:.0f} акциях: ${g['c_money_day']} в день в момент первого появления, "
                 f"${d['money_day_awc']} в день в момент AWC (нужно ≥ $10): {'да' if g['c_pass'] else 'нет'}")
    lines.append(f"Итог: {d['verdict']}")
    return "\n".join(lines)


def write_summary(out, now=None):
    d = summarize(load(out))
    d["t"] = round(now if now is not None else time.time())
    for name, text in (("summary.txt", render(d) + "\n"), ("summary.json", json.dumps(d, ensure_ascii=False, indent=1) + "\n")):
        tmp = os.path.join(out, name + ".tmp")
        with open(tmp, "w") as f:
            f.write(text)
        os.replace(tmp, os.path.join(out, name))
    return d


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    print(render(summarize(load(sys.argv[1]))))
