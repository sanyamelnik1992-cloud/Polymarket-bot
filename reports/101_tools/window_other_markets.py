"""reports/101: the maker rule V2 on BTC 15m and on ETH / SOL / XRP 5m tape tables.

  python window_other_markets.py btc15=TABLE.npz eth5=TABLE.npz sol5=TABLE.npz xrp5=TABLE.npz   (any subset)
"""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "96_tools"))
import numpy as np
import window_sim as ws

VARS = {"btc15": [("V2 300-870", {"rel_lo": 300, "rel_hi": 870}), ("V2 300-800", {"rel_lo": 300, "rel_hi": 800}),
                  ("V2 150-870", {"rel_lo": 150, "rel_hi": 870}), ("V2 300-870, underdog 5 c", {"rel_lo": 300, "rel_hi": 870, "hd": 0.05}),
                  ("V2 300-870 + k_time 1.5", {"rel_lo": 300, "rel_hi": 870, "k_time": 1.5})]}
for coin in ("eth5", "sol5", "xrp5"):
    VARS[coin] = [("V2 100-230", {}), ("V2 30-260, underdog 5 c", {"rel_lo": 30, "rel_hi": 260, "hd": 0.05})]
for arg in sys.argv[1:]:
    name, path = arg.split("=", 1)
    A = ws.load([path])
    print(f"\n{name}: rows {len(A['t'])}, days {len(np.unique(A['day']))}, windows {len(np.unique(A['start']))}")
    for fill in ("at", "thru"):
        for label, rule in VARS[name]:
            ws.summary(f"[{fill}] {label}", ws.simulate(A, rule, fill), per_day=50)
