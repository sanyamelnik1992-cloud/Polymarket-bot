"""reports/101: the maker rule V2 (reports/95) with other quoting windows and a tighter underdog bid, on tape tables of BTC 5m.

  python window_variants.py TABLE.npz [TABLE2.npz ...]

Tables are built by reports/95_tools/tape_table.py (a tape of public trades + Binance 1 s). The simulator is reports/96_tools/window_sim.py:
absolute c/share is ~3-4 times the paper maker's (no queue, no latency), the RANKING of rules held for v2 vs v3 (sim 1.25x, paper 1.2x)."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "96_tools"))
import numpy as np
import window_sim as ws

A = ws.load(sys.argv[1:])
print("rows", len(A["t"]), "days", len(np.unique(A["day"])))
VARS = [
    ("V2 as deployed (100-230)", {}), ("from 60", {"rel_lo": 60}), ("from 30", {"rel_lo": 30}), ("from 10", {"rel_lo": 10}),
    ("to 260", {"rel_hi": 260}), ("30-260", {"rel_lo": 30, "rel_hi": 260}), ("10-280", {"rel_lo": 10, "rel_hi": 280}),
    ("30-260, underdog 5 c under", {"rel_lo": 30, "rel_hi": 260, "hd": 0.05}),
    ("100-230, underdog 5 c under", {"hd": 0.05}), ("100-230, underdog 3 c under", {"hd": 0.03}),
    ("100-230, 10 a side, 10 unpaired", {"max_side": 10, "max_unp": 10}),
    ("30-260 + k_time 1.5", {"rel_lo": 30, "rel_hi": 260, "k_time": 1.5}),
]
for fill in ("at", "thru"):
    print(f"\nfill model: {fill}")
    for label, rule in VARS:
        ws.summary(label, ws.simulate(A, rule, fill))
