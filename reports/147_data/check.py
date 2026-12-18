"""Offline consistency checks for the 18 December report. Requires only the standard library."""
import csv
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def read(name, n):
    with (ROOT / (name + ".csv")).open(encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == n
    return rows


def check():
    stats = read("coverage", 12)
    quotes = read("breakeven", 24)
    slots = read("slots", 384)
    exits = read("exit_models", 576)
    fresh = read("fresh", 12)
    for rows, field, loss in [(stats, "factor", "losses"), (slots, "pf", "loss"), (exits, "pf", "loss")]:
        for row in rows:
            gross, lost = float(row["gross"]), float(row["lost"])
            assert abs(gross - lost - float(row["net"])) < 2e-6
            assert int(row.get("wins", row.get("win"))) + int(row[loss]) + int(row.get("flat", 0)) == int(row["n"])
            if lost:
                assert math.isclose(float(row[field]), gross/lost, abs_tol=5e-6, rel_tol=5e-6)
            else:
                assert not row[field]
    totals = {r["sample"]: float(r["net"]) for r in stats}
    assert abs(totals["active"] + totals["old"] - totals["history"]) < 1e-6
    assert abs(totals["prior"] + totals["new"] - totals["today"]) < 1e-6
    assert totals["today"] == .812264
    for row in quotes:
        p, rate = float(row["price"]), float(row["rate"])
        cost = 5*(p + rate*p*(1-p))
        assert math.isclose(cost, float(row["cost5"]), abs_tol=1e-8)
        assert math.floor(cost/(5-cost)) + 1 == int(row["wins_to_exceed"])
    def main_period(r):
        return r["start"] == "2026-09-01" and r["stop"] == "2026-12-06"
    primary = {(r["age"], r["lag"], r["price"], r["style"]): r for r in slots
               if main_period(r) and r["sample"] == "portfolio"}
    pairs = [(k[:3], r) for k, r in primary.items() if k[3] == "base"]
    assert len(pairs) == 12
    assert sum(float(primary[k+("two",)]["dd"]) < float(b["dd"]) for k, b in pairs) == 10
    direct = [r for r in exits if main_period(r) and r["sample"] == "early" and r["sale"] == "delta"]
    assert len(direct) == 24 and all(float(r["gain"]) < 0 for r in direct)
    assert all(1 <= int(r["overlap"]) <= 2 and int(r["actual"]) == 7 for r in fresh)
    doc = ROOT.parent / "147_income_and_losses_18dec.md"
    for uri in re.findall(r"\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
        assert uri.startswith("https://") or (doc.parent / uri).is_file(), uri
    print("OK: 12 totals, 24 break-even rows, 384 slot scenarios, 576 exit scenarios, 12 proxy checks.")


if __name__ == "__main__":
    check()
