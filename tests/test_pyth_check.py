"""reports/160: scripts/pyth_check.py finds the recording and the journal of the bots on Pyth and publishes numbers only."""
import importlib.util
import json
import math
import os
import re
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("pyth_check", os.path.join(ROOT, "scripts", "pyth_check.py"))
pc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pc)


def price(s):
    return 45_000 * (1 + 6e-4 * math.sin(s / 170.0) + 1e-5 * math.sin(s * 1.7))


def make_recording(folder, T0, hours=0.75):
    """One coin the way the raw recorder writes it: Pyth prints 0.6 bp above Chainlink, the published strike of every 5-minute window."""
    folder.mkdir(parents=True)
    with open(folder / "raw-20261222-19.jsonl", "w") as f:
        for s in range(T0, T0 + int(hours * 3600)):
            f.write(json.dumps(["p", "btc", s * 1000, s * 1000 + 180, price(s) * math.exp(0.6e-4), "pyth"]) + "\n")
            if s % 300 == 24:
                T = s - 24
                f.write(json.dumps(["k", f"btc-updown-5m-{T}", "priceToBeat", s, sum(price(x) for x in range(T - 62, T - 2)) / 60]) + "\n")
        f.write('["p", "btc", 17')                                    # a line cut by a kill


def make_journal(folder, T0):
    run = folder / "2026-run"
    run.mkdir(parents=True)
    rows = [{"t": T0, "type": "start"}]
    rows += [{"t": T0 + 30 * i, "type": "status", "stats": {"pyth": {"btc": [0.6, 0.23]}, "pyth_frozen": [], "cl_ages_ms": {"btc": 300}}} for i in range(1, 80)]
    key = f"btc-{T0 + 900}"
    rows += [{"t": T0 + 905, "type": "strike", "key": key, "K": 45_000.0, "src": "published"},
             {"t": T0 + 1750, "type": "lock_entry", "key": key, "side": "U", "p": 0.97, "ask": 0.93, "price": 0.93, "shares": 5, "rel": 250.1,
              "dist_bp": 3.1, "basis_bp": 0.23, "order_id": "0x" + "ab" * 32},
             {"t": T0 + 1900, "type": "settle", "key": key, "pnl": 0.33}]
    with open(run / "events.jsonl", "w") as f:
        for r in sorted(rows, key=lambda r: r["t"]):
            f.write(json.dumps(r, separators=(",", ":")) + "\n")


def test_check_finds_the_data_and_publishes_numbers_only(tmp_path):
    T0 = int(time.time()) // 900 * 900 - 3600
    make_recording(tmp_path / "secret-place" / "pythrec", T0)
    make_journal(tmp_path / "secret-place" / "journal-twin", T0)
    (tmp_path / "secret-place" / "other").mkdir()
    (tmp_path / "secret-place" / "other" / "raw-1.jsonl").write_text('["p", "btc", 1, 2, 3.0, "chainlink"]\n')      # another recorder
    out = tmp_path / "out"
    assert pc.main([str(out), "--roots", str(tmp_path / "secret-place"), "--until", "2100-01-01T00:00:00"]) == 0
    text = (out / "pyth" / "check.txt").read_text()
    assert "Found: 1 recording(s) with Pyth prints, 1 journal(s) of bots on Pyth" in text
    assert "btc: offset known 100.0%" in text and "settled 1, lost 0, result +0.33 $" in text                       # paper_check.py ran
    assert re.search(r"entry btc-\d+ U p 0.97 ask 0.93 price 0.93 shares 5 .*-> \+0.33", text)
    assert "5m windows with a published strike: 9" in text and "btc 100.0%" in text
    assert re.search(r"all +p >= 0.95: windows +[1-9]\d* .* lost +\d+ = ", text) and "error / claimed noise" in text          # replay.py ran
    assert "exit code" not in text and "secret-place" not in text and "0x" + "ab" * 8 not in text and str(ROOT) not in text


def test_nothing_found_and_the_end_date(tmp_path):
    out = tmp_path / "out"
    (tmp_path / "in").mkdir()
    assert pc.main([str(out), "--roots", str(tmp_path / "in"), "--until", "2100-01-01T00:00:00"]) == 0
    assert "Found: 0 recording(s) with Pyth prints, 0 journal(s)" in (out / "pyth" / "check.txt").read_text()
    assert pc.main([str(tmp_path / "late"), "--roots", str(tmp_path), "--until", "2020-01-01T00:00:00"]) == 0
    assert not (tmp_path / "late").exists()


def test_paths_and_ids_are_cut_out():
    t = pc.clean("FileNotFoundError: '/root/research/x/raw-1.jsonl' id 0x" + "0f" * 32 + " errors 1 / 2 / 3, btc/usd", ["/root/research/x"])
    assert "research" not in t and "0f0f" not in t and "1 / 2 / 3, btc/usd" in t
    assert pc.clean("in /home/someone/pm/data/x.txt") == "in <path>"
