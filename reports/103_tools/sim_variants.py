"""reports/103: the maker's quoting rules on the public tape, old and fresh days apart (reports/96_tools/window_sim.py).

  python sim_variants.py 5m TABLE.npz [TABLE.npz ...]      (tables from reports/95_tools/tape_table.py)
  python sim_variants.py 15m TABLE15.npz [...]

The simulator's absolute numbers are ~3-4x the paper bot's (reports/101 section 3.1); the ORDER of the rules held for v2 / v3. Every rule
is shown with the two fill models ("at": a trade at our price fills us, "thru": only a trade through our price) and per UTC day."""
import sys

import numpy as np

sys.path.insert(0, __file__.rsplit("/", 2)[0] + "/96_tools")
import window_sim as ws  # noqa: E402

V5 = [
    ("v2 as live (100-230, fav 1.5 c, dog 10 c, 5 sh)", {}),
    ("v4: 30-260, dog 5 c", {"rel_lo": 30, "rel_hi": 260, "hd": 0.05}),
    ("v4 + from second 10", {"rel_lo": 10, "rel_hi": 260, "hd": 0.05}),
    ("v4, dog 3 c", {"rel_lo": 30, "rel_hi": 260, "hd": 0.03}),
    ("v4, fav 1 c, dog 3 c", {"rel_lo": 30, "rel_hi": 260, "hf": 0.01, "hd": 0.03}),
    ("v4, 20 a side, 10 unpaired", {"rel_lo": 30, "rel_hi": 260, "hd": 0.05, "max_side": 20, "max_unp": 10}),
    ("v4 at 10 shares (20 a side, 10 unpaired)", {"rel_lo": 30, "rel_hi": 260, "hd": 0.05, "shares": 10, "max_side": 20, "max_unp": 10}),
    ("v4, gate seen 1 s late (slow server)", {"rel_lo": 30, "rel_hi": 260, "hd": 0.05, "gate_col": "pre_12"}),
    ("v4, no Binance gate", {"rel_lo": 30, "rel_hi": 260, "hd": 0.05, "gate": 99.0}),
    ("v4, fair only (no market min)", {"rel_lo": 30, "rel_hi": 260, "hd": 0.05, "ref": "fair"}),
]
V15 = [
    ("15m v2 300-870", {"rel_lo": 300, "rel_hi": 870}),
    ("15m v2 300-870, dog 5 c", {"rel_lo": 300, "rel_hi": 870, "hd": 0.05}),
    ("15m 60-870, dog 5 c", {"rel_lo": 60, "rel_hi": 870, "hd": 0.05}),
    ("15m 60-870, fav 1 c, dog 3 c", {"rel_lo": 60, "rel_hi": 870, "hf": 0.01, "hd": 0.03}),
    ("15m 300-870, dog 5 c, 20 a side", {"rel_lo": 300, "rel_hi": 870, "hd": 0.05, "max_side": 20, "max_unp": 10}),
    ("15m 300-870, dog 5 c, gate 1 s late", {"rel_lo": 300, "rel_hi": 870, "hd": 0.05, "gate_col": "pre_12"}),
]

if __name__ == "__main__":
    kind = sys.argv[1]
    A = ws.load(sys.argv[2:])
    print("rows", len(A["t"]), "days", np.unique(A["day"]))
    for fill in ("at", "thru"):
        print(f"fill model: {fill}  (win = windows with a fill; c/sh; $/win; lost windows; unpaired shares; 5 % worst window; chance of the -$5 stop in 50 windows; c/sh by day)")
        for label, rule in (V5 if kind == "5m" else V15):
            ws.summary(label, ws.simulate(A, rule, fill))
