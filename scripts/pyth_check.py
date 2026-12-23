"""reports/160: run the check of reports/159 section 4 (may the bots trade on Pyth prices?) on the server, where its data lie, and put the
numbers into the hourly report (branch server-reports, pyth/check.txt).

    python scripts/pyth_check.py OUT_DIR [--roots DIR ...] [--until 2026-12-26T00:00:00]

The recording of all Pyth prices since 22 Dec 19:11 UTC and the journal of the paper twin were started by hand, so their folders are looked
for: a folder with raw-*.jsonl of the recorder (rows ["p", coin, ts, rx, value, "pyth"]) and journal folders whose status lines carry
stats.pyth. Then the report's own two tools run on them, unchanged: reports/159_tools/paper_check.py and replay.py --basis on.

Read only, no orders, no keys, no network. The output branch is public: it gets numbers only, never a folder, a price series or anything
of the environment. After --until it does nothing. Never fails the report."""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOTS = ("/tmp", "/var/tmp", "/dev/shm", "/root", "/home", "/opt", "/srv", ROOT)
SKIP = {".git", ".venv", "venv", "node_modules", "site-packages", "server-reports", "__pycache__", ".cache", "proc", "sys", "snap"}
FRESH_S = 3 * 86400
WALK_S = 60
TOOL_S = 150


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
            dirs[:] = [x for x in dirs if x not in SKIP]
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


def is_pyth_run(path, now, tail=400_000):
    """An events.jsonl written lately by a bot on Pyth (stats.pyth in its last status lines)."""
    try:
        if now - os.path.getmtime(path) > FRESH_S:
            return False
        with open(path, "rb") as h:
            h.seek(max(0, os.path.getsize(path) - tail))
            return re.search(rb'"pyth": ?\{', h.read()) is not None
    except OSError:
        return False


def find(roots, now):
    """(recording folders, journal folders of bots on Pyth), each sorted."""
    recs, runs = set(), set()
    for d, files in walk(roots):
        if any(f.startswith("raw-") for f in files) and is_recording(d, files, now):
            recs.add(d)
        if "events.jsonl" in files and is_pyth_run(os.path.join(d, "events.jsonl"), now):
            runs.add(os.path.dirname(d))
    return sorted(recs), sorted(runs)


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
    """The paper orders of a bot on Pyth, one line each (paper money, no order ids)."""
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


def report(roots, now):
    """The text part by part (the caller saves after every part: a slow tool or the outer timeout loses only the rest)."""
    recs, runs = find(roots, now)
    yield (f"The check of reports/159 section 4, {datetime.fromtimestamp(now, timezone.utc).strftime('%d %b %Y %H:%M')} UTC (scripts/pyth_check.py)\n"
           "Rule: p >= 0.95 lost <= 1.0 %; p >= 0.99 lost <= 0.3 %; errors above 3 claimed ones <= 1 %; the twin's offset >= 95 % of the time\n"
           f"Found: {len(recs)} recording(s) with Pyth prints, {len(runs)} journal(s) of bots on Pyth")
    for i, d in enumerate(runs, 1):
        yield (f"\n=== paper journal {i}\n" + run([sys.executable, "-I", os.path.join("reports", "159_tools", "paper_check.py"), d], d)
               + "\norders:\n" + trades(d))
    for i, d in enumerate(recs, 1):
        yield (f"\n=== recording {i}: {span(d)}\n"
               + run([sys.executable, os.path.join("reports", "159_tools", "replay.py"), d, "--basis", "on", "--by-coin"], d))


def main(argv=None, now=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--roots", nargs="+", default=list(ROOTS))
    ap.add_argument("--until", default="2026-12-26T00:00:00")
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
