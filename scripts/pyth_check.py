"""reports/160: watch how exact the Pyth prices are: the two tools of reports/159 on the server, where the data lie, their numbers in the
hourly report (branch server-reports, pyth/check.txt).

    python scripts/pyth_check.py OUT_DIR [--roots DIR ...] [--until 2026-12-31T00:00:00]

The recording of all Pyth prices since 22 Dec 19:11 UTC and the journal of the paper twin were started by hand, so their folders are looked
for: a folder with raw-*.jsonl of the recorder (rows ["p", coin, ts, rx, value, "pyth"]) and the journals of 15m Ступени (duration 900, zone
close) whose status lines carry stats.pyth, only their runs on Pyth. Then the report's own two tools run on them, unchanged:
reports/159_tools/paper_check.py and replay.py --basis on, the latter also on the prints the paper twin journals itself (execution.pyth_journal:
`pyth_prints`, and the strikes of `pyth_gap`), so the watch goes on when the recording has ended. It decides nothing: the one look of the rule was
on 23 Dec 12:34 UTC (816 windows, one point of four failed) and the owner switched the 15m steps on. Read it before 15 shares are proposed.

Read only, no orders, no keys, no network. The output branch is public: it gets numbers only, never a folder, a price series or anything
of the environment. After --until it does nothing. Never fails the report."""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOTS = ("/tmp", "/var/tmp", "/dev/shm", "/root", "/home", "/opt", "/srv", ROOT)
SKIP = {".git", ".venv", "venv", "node_modules", "site-packages", "server-reports", "__pycache__", ".cache", "proc", "sys", "snap"}
FRESH_S = 3 * 86400
WALK_S = 40
TOOL_S = 100


def walk(roots, limit_s=WALK_S):
    """(folder, file names) under the roots, every real folder once, unreadable ones skipped, at most limit_s seconds."""
    seen, end = set(), time.monotonic() + limit_s
    for root in roots:
        for d, dirs, files in os.walk(root, onerror=lambda e: None):
            if time.monotonic() > end:
                return
            real = os.path.realpath(d)
            if real in seen:
                dirs[:] = []
                continue
            seen.add(real)
            dirs[:] = [x for x in dirs if x not in SKIP and not x.startswith("pytest-of-")]      # the test files of the auto-update
            yield real, files


def is_recording(folder, files, now):
    """A folder of the raw recorder with fresh Pyth prints: the newest raw-*.jsonl holds a row of the vendor "pyth"."""
    raw = [os.path.join(folder, f) for f in files if f.startswith("raw-") and f.endswith(".jsonl")]
    try:
        raw = [f for f in raw if now - os.path.getmtime(f) < FRESH_S]
        for f in sorted(raw, key=os.path.getmtime, reverse=True)[:2]:
            with open(f, errors="ignore") as h:
                for _, line in zip(range(500), h):
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(r, list) and len(r) > 5 and r[0] == "p" and str(r[5]).startswith("pyt"):
                        return True
    except OSError:
        pass
    return False


def is_steps_run(path, now, tail=400_000):
    """An events.jsonl written lately by a 15m Ступени (duration 900, zone close) on Pyth: stats.pyth in its last status lines."""
    try:
        if now - os.path.getmtime(path) > FRESH_S:
            return False
        with open(path, "rb") as h:
            head = [h.readline() for _ in range(20)]
            h.seek(max(0, os.path.getsize(path) - tail))
            if re.search(rb'"pyth": ?\{', h.read()) is None:
                return False
        start = next((json.loads(x) for x in head if b'"start"' in x), {})
        c = (start.get("config") or {}).get("lock") or {}
        return c.get("duration") == 900 and c.get("zone", "close") == "close"
    except (OSError, ValueError, AttributeError):
        return False


def find(roots, now):
    """(recording folders, the newest one first; {journal folder: its runs of 15m Ступени on Pyth})."""
    recs, runs = {}, {}
    for d, files in walk(roots):
        if any(f.startswith("raw-") for f in files) and is_recording(d, files, now):
            recs[d] = max(os.path.getmtime(os.path.join(d, f)) for f in files if f.startswith("raw-"))
        if "events.jsonl" in files and is_steps_run(os.path.join(d, "events.jsonl"), now):
            runs.setdefault(os.path.dirname(d), []).append(d)
    return sorted(recs, key=recs.get, reverse=True), {k: sorted(v) for k, v in sorted(runs.items())}


def mode_of(runs):
    """"live" (real money) or "paper": the newest run's start record."""
    try:
        with open(os.path.join(runs[-1], "events.jsonl"), errors="ignore") as h:
            for _, line in zip(range(20), h):
                if '"start"' in line:
                    e = json.loads(line)
                    return "live" if "live" in (e.get("mode"), ((e.get("config") or {}).get("execution") or {}).get("mode")) else "paper"
    except (OSError, ValueError, AttributeError, IndexError):
        pass
    return "paper"


def clean(text, folders=()):
    """Only what may be public: folders of this server and long hex strings are cut out."""
    for f in sorted(folders, key=len, reverse=True):
        text = text.replace(f, "<folder>")
    text = re.sub(r"0x[0-9a-fA-F]{16,}", "0x..", text)
    return re.sub(r"(?<![\w.])/(?:[\w.@+-]+/)*[\w.@+-]+", "<path>", text)


def run(cmd, folder):
    t = time.monotonic()
    try:
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=TOOL_S)
        out = p.stdout.strip()
        if p.returncode:
            out += f"\n(exit code {p.returncode}: {(p.stderr.strip().splitlines() or ['?'])[-1][:300]})"
    except subprocess.TimeoutExpired:
        out = f"(no answer in {TOOL_S} s)"
    return clean(out, [folder, ROOT]) + f"\n[{time.monotonic() - t:.0f} s]"


def span(folder):
    """First and last print of a recording, prints and published strikes, and the share of seconds with a print per coin."""
    P, strikes, lo, hi = {}, set(), None, None
    for f in sorted(glob.glob(os.path.join(folder, "raw-*.jsonl"))):
        with open(f, errors="ignore") as h:
            for line in h:
                try:
                    r = json.loads(line)
                    if r[0] == "p" and str(r[5]).startswith("pyt"):
                        s = int(r[2]) // 1000
                        P.setdefault(str(r[1]), set()).add(s)
                        lo, hi = min(lo or s, s), max(hi or s, s)
                    elif r[0] == "k" and "-updown-5m-" in r[1]:
                        strikes.add(r[1])
                except (ValueError, IndexError, TypeError, KeyError):
                    continue
    if lo is None:
        return "no prints"
    iso = [datetime.fromtimestamp(x, timezone.utc).strftime("%d %b %H:%M") for x in (lo, hi)]
    cover = ", ".join(f"{a} {len(s) / (hi - lo + 1):.1%}" for a, s in sorted(P.items()) if re.fullmatch(r"[a-z]{2,6}", a))
    return f"{iso[0]} - {iso[1]} UTC ({(hi - lo) / 3600:.1f} h); 5m windows with a published strike: {len(strikes)}; seconds with a print: {cover}"


def trades(folder):
    """The orders of a bot on Pyth, one line each (no order ids)."""
    out, pnl = [], {}
    rows = []
    for f in sorted(glob.glob(os.path.join(folder, "*", "events.jsonl"))):
        with open(f, errors="ignore") as h:
            for line in h:
                if '"lock_entry"' in line or '"lock_miss"' in line or '"settle"' in line:
                    try:
                        rows.append(json.loads(line))
                    except ValueError:
                        continue
    for r in rows:
        if r.get("type") == "settle":
            pnl[r.get("key")] = r.get("pnl")
    for r in sorted((r for r in rows if r.get("type") in ("lock_entry", "lock_miss")), key=lambda r: r.get("t", 0)):
        p = pnl.get(r.get("key"))
        out.append(f"  {datetime.fromtimestamp(r.get('t', 0), timezone.utc).strftime('%d %b %H:%M:%S')} {r['type'][5:]:5s} {r.get('key')} {r.get('side')}"
                   f" p {r.get('p')} ask {r.get('ask')} price {r.get('price')} shares {r.get('shares')} rel {r.get('rel')} dist {r.get('dist_bp')} bp"
                   f" basis {r.get('basis_bp')} -> {'' if r['type'] == 'lock_miss' else 'open' if p is None else f'{p:+.2f}'}")
    return "\n".join(clean(x) for x in out[-60:]) or "  none"


def journal(runs):
    """paper_check.py and the orders on these runs only: the folder of a unit also holds its old runs on Chainlink."""
    with tempfile.TemporaryDirectory() as d:
        for i, r in enumerate(runs):
            os.symlink(r, os.path.join(d, f"{i:03d}"))
        return run([sys.executable, "-I", os.path.join("reports", "159_tools", "paper_check.py"), d], d) + "\norders:\n" + trades(d)


def own_prints(runs):
    """replay.py on the prints and strikes the twin journalled itself, "" when it has none."""
    with tempfile.TemporaryDirectory() as d:
        n = 0
        with open(os.path.join(d, "raw-journal.jsonl"), "w") as out:
            for r in runs:
                with open(os.path.join(r, "events.jsonl"), errors="ignore") as h:
                    for line in h:
                        if '"pyth_prints"' not in line and '"pyth_gap"' not in line:
                            continue
                        try:
                            e = json.loads(line)
                        except ValueError:
                            continue
                        if e.get("type") == "pyth_prints":
                            n += 1
                            for i, v in enumerate(e["v"]):
                                if v:
                                    out.write(json.dumps(["p", e["asset"], (e["s0"] + i) * 1000, 0, v, "pyth"]) + "\n")
                        elif e.get("type") == "pyth_gap":
                            out.write(json.dumps(["k", f"{e['asset']}-updown-5m-{e['T']}", "priceToBeat", e["T"], e["K"]]) + "\n")
        return f"=== the twin's own prints: {span(d)}\n" + replay(d) if n else ""


def replay(folder):
    return run([sys.executable, os.path.join("reports", "159_tools", "replay.py"), folder, "--basis", "on", "--by-coin"], folder)


def report(roots, now):
    """The text part by part (the caller saves after every part: a slow tool or the outer timeout loses only the rest)."""
    recs, runs = find(roots, now)
    yield (f"How exact are the Pyth prices, {datetime.fromtimestamp(now, timezone.utc).strftime('%d %b %Y %H:%M')} UTC (scripts/pyth_check.py)\n"
           "Limits of reports/159 section 4: p >= 0.95 lost <= 1.0 %; p >= 0.99 lost <= 0.3 %; errors above 3 claimed ones <= 1 %; the twin's offset\n"
           "known >= 95 % of the time. Only to watch: the one look was on 23 Dec 12:34 UTC (816 windows: p >= 0.99 lost 3 of 758 = 0.40 %, the\n"
           "other points passed), then the owner switched the live 15m steps on at 5 shares\n"
           f"Found: {len(recs)} recording(s) with Pyth prints, {len(runs)} journal(s) of 15m Ступени on Pyth")
    for i, rr in enumerate(runs.values(), 1):
        yield f"\n=== {mode_of(rr)} journal {i} ({len(rr)} run(s) on Pyth)\n" + journal(rr)
    for i, d in enumerate(recs, 1):
        yield f"\n=== recording {i}: {span(d)}\n" + replay(d)
    for rr in runs.values():
        text = own_prints(rr)
        if text:
            yield "\n" + text


def main(argv=None, now=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--roots", nargs="+", default=list(ROOTS))
    ap.add_argument("--until", default="2026-12-31T00:00:00")
    a = ap.parse_args(argv)
    now = time.time() if now is None else now
    if now > datetime.fromisoformat(a.until).replace(tzinfo=timezone.utc).timestamp():
        return 0
    os.makedirs(os.path.join(a.out, "pyth"), exist_ok=True)
    path, text = os.path.join(a.out, "pyth", "check.txt"), ""
    for part in report(a.roots, now):
        text += part + "\n"
        with open(path, "w") as f:
            f.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
