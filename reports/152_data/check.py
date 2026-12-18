"""Check matched scenarios and compare decisions with the current ranking rule."""
from pathlib import Path
from collections import defaultdict
import csv

cases = defaultdict(dict)
with Path(__file__).with_name("rank152.csv").open() as stream:
    for row in csv.DictReader(stream):
        key = tuple(row[k] for k in ("start", "stop", "age", "lag", "price"))
        assert row["style"] not in cases[key]
        cases[key][row["style"]] = row
assert len(cases) == 48
changes = defaultdict(list)
for key, group in cases.items():
    assert set(group) == {"current", "cheap", "roi", "limit_roi", "conf"}
    for name, r in group.items():
        delta = float(r["net"]) - float(group["current"]["net"])
        assert r["loss"] == group["current"]["loss"]
        if name in ("roi", "limit_roi") or key[0] == "2026-12-06":
            assert int(r["changed"]) == 0 and delta == 0
        if key[:2] == ("2026-09-01", "2026-12-06"):
            changes[name].append(delta)
assert max(changes["conf"]) < 0 < min(changes["cheap"])
for name, vals in changes.items():
    assert len(vals) == 12
    print(name, round(min(vals), 4), round(max(vals), 4))
