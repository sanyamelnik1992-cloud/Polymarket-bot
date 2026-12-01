"""reports/101: the live maker's journal split by test session: order latency, edge at fill vs markout, fills after a pull, PnL by band.
Run from the repo root on the server:  .venv/bin/python reports/101_tools/live_maker_split.py data/journal-maker-live
Read-only. Journals older than the first test are absent after a cleanup: the glob just finds what is there."""
import collections, glob, json, statistics as st, sys, time

root = sys.argv[1] if len(sys.argv) > 1 else "data/journal-maker-live"


def load(pat):
    ev = []
    for f in sorted(glob.glob(pat)):
        for line in open(f):
            try:
                ev.append(json.loads(line))
            except ValueError:
                pass
    return sorted(ev, key=lambda d: d["t"])


def q(a, f):
    return sorted(a)[int(f * (len(a) - 1))] if a else float("nan")


def run(name, ev):
    fills = [d for d in ev if d["type"] == "mm_fill"]
    sett = {d["key"]: d for d in ev if d["type"] == "settle"}
    pulls = [d for d in ev if d["type"] == "mm_pull"]
    pl = [d["latency_ms"] for d in ev if d["type"] == "order_placed"]
    cl = [d["latency_ms"] for d in ev if d["type"] == "order_cancelled"]
    marks = collections.defaultdict(dict)
    for d in ev:
        if d["type"] == "mm_markout":
            marks[(d["key"], d["side"], round(d["price"], 4), d["size"], round(d["p0"], 4))][d["h"]] = d["d"]
    print("==", name, "| fills", len(fills), "| settled windows", len(sett), "| pnl %.2f" % sum(s["pnl"] for s in sett.values()))
    if pl:
        print(" place  p50/p90/p99 %.0f/%.0f/%.0f ms; cancel %.0f/%.0f/%.0f ms" % (q(pl, .5), q(pl, .9), q(pl, .99), q(cl, .5), q(cl, .9), q(cl, .99)))
    if not fills:
        return
    sz = sum(f["size"] for f in fills)
    print(" size-weighted model edge at fill %+.2f c" % (100 * sum(f["edge"] * f["size"] for f in fills) / sz))
    for h in (5, 30):
        v = [(marks[k][h], k[3]) for k in marks if marks[k].get(h) is not None]
        if v:
            print(" markout %2d s: %+.2f c (n %d)" % (h, 100 * sum(x * s for x, s in v) / sum(s for x, s in v), len(v)))
    late = [f for f in fills if any(p["key"] == f["key"] and 0 <= f["t"] - p["t"] <= 5 for p in pulls)]
    print(" fills within 5 s after a pull trigger: %d of %d" % (len(late), len(fills)))
    win = {k: s["winner"] for k, s in sett.items()}
    band = collections.defaultdict(lambda: [0, 0.0])
    for f in fills:
        if f["key"] not in win:
            continue
        won = (win[f["key"]] == "Up") == (f["side"] == "U")
        pnl = f["size"] * ((1 if won else 0) - f["price"])
        p = f["price"]
        k = "price <0.30" if p < .3 else "price 0.30-0.50" if p < .5 else "price 0.50-0.65" if p < .65 else "price >=0.65"
        band[k][0] += 1
        band[k][1] += pnl
        k2 = "rel <130 s" if f["rel"] < 130 else "rel 130-180 s" if f["rel"] < 180 else "rel >=180 s"
        band[k2][0] += 1
        band[k2][1] += pnl
    for k in sorted(band):
        print("  %-16s fills %2d  pnl %+.2f" % (k, band[k][0], band[k][1]))


def hourly(ev):
    d = collections.defaultdict(lambda: {"p": [], "c": []})
    for e in ev:
        if e["type"] in ("order_placed", "order_cancelled"):
            d[time.strftime("%m-%d %H", time.gmtime(e["t"]))]["p" if e["type"] == "order_placed" else "c"].append(e["latency_ms"])
    print("== order latency by UTC hour")
    for k in sorted(d):
        p, c = d[k]["p"], d[k]["c"]
        print(" %s place n %3d p50 %4.0f p90 %4.0f | cancel n %3d p50 %4.0f p90 %4.0f" % (k, len(p), q(p, .5), q(p, .9), len(c), q(c, .5), q(c, .9)))


sessions = sorted({f.split("/")[-2][:8] for f in glob.glob(root + "/*/events.jsonl")})
for day in sessions:
    run("sessions starting " + day, load("%s/%s-*/events.jsonl" % (root, day)))
hourly(load(root + "/*/events.jsonl"))
