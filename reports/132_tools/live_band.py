"""reports/132: our live early BTC windows of a tape period against the brother's BTC band (reports/127).

  python live_band.py SETTLES.csv TAPE_DIR [unit]

SETTLES.csv = server-reports settles.csv (or a union of its daily versions); TAPE_DIR from reports/107_tools/fetch_tape.py (15m).
For every live BTC window of the unit (default pmbot-lock-15-early-live) inside the tape: did a public purchase of OUR side at
0.991-0.995 happen 300-120 s before the end (what the band could have bought), and what 30 shares at that price would have earned.
Fee 0.07 p (1 - p) (the bot's own)."""
import json
import os
import sys

import numpy as np
import pandas as pd


def fee(p):
    return 0.07 * p * (1 - p)


def main(settles, tape, unit="pmbot-lock-15-early-live"):
    s = pd.read_csv(settles).drop_duplicates(["unit", "key"], keep="last")
    s = s[(s.unit == unit) & s.key.str.startswith("btc-")].copy()
    s["start"] = s.key.str.split("-").str[1].astype(int)
    TR = json.load(open(os.path.join(tape, "trades.json")))
    W = {w["slug"]: w for w in json.load(open(os.path.join(tape, "windows.json")))}
    rows = []
    for _, r in s.iterrows():
        slug = "btc-updown-15m-%d" % r.start
        if slug not in W:
            continue
        end = W[slug]["end"]
        side = "Up" if r.up > 0 else "Down"
        sh = r.up + r.down
        band = []
        for t, sd, oc, sz, pr, _w in TR.get(slug, []):
            if not 120 <= end - t <= 300:
                continue
            got = oc if sd == "B" else ("Down" if oc == "Up" else "Up")
            p = pr if sd == "B" else 1 - pr
            if got == side and 0.991 - 1e-9 <= p <= 0.995 + 1e-9:
                band.append((p, sz))
        rows.append((slug, sh, r.cost / sh, r.pnl, bool(band), sum(b[1] for b in band),
                     float(np.mean([b[0] for b in band])) if band else np.nan))
    d = pd.DataFrame(rows, columns=["slug", "sh", "px", "pnl", "band", "band_sh", "band_px"])
    k = d[d.band]
    print("live BTC windows in the tape: %d, real pnl $%.2f, avg price %.4f, avg shares %.1f" % (len(d), d.pnl.sum(), d.px.mean(), d.sh.mean()))
    print("with a seller of our side at 0.991-0.995 (300-120 s): %d of %d, median shares %.0f, avg price %.4f"
          % (len(k), len(d), k.band_sh.median(), k.band_px.mean()))
    print("30 shares at the band price on those windows: $%.2f" % (30 * (1 - k.band_px - fee(k.band_px))).sum())


if __name__ == "__main__":
    main(*sys.argv[1:])
