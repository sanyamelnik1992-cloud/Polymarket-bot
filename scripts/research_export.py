"""reports/119: copy the outputs of the release recorder, the finance daily paper logger and the latency probe into the hourly
server report (branch server-reports, deploy/push_reports.sh), so they can be analysed off the server.

    python scripts/research_export.py DATA_DIR OUT_DIR

  DATA_DIR/release/<name>/   -> OUT_DIR/release/<name>/   once done.json is there: summary.txt, summary.json, rec.jsonl.gz and
                                                          trades.jsonl.gz (each only under MAX_BYTES)
  DATA_DIR/findaily/         -> OUT_DIR/findaily/         summary.txt, summary.json, entries.csv; books/<UTC date>.jsonl.gz of the
                                                          days that are over
  DATA_DIR/latprobe/         -> OUT_DIR/latprobe/         summary.txt, summary.json, rows.jsonl as rows.jsonl.gz (old engine, 7 Dec)
  DATA_DIR/latprobe-nex/     -> OUT_DIR/latprobe-nex/     the same for the run on the NEX engine (reports/153)
  DATA_DIR/hoops/            -> OUT_DIR/hoops/            summary.txt, summary.json, positions.csv; games/<UTC date>.pub.jsonl.gz of the days
                                                          that are over (the exchange's public books and trades and our paper orders; no
                                                          wallets; the score rows of ESPN stay on the server) (reports/173)
  DATA_DIR/soccer/           -> OUT_DIR/soccer/           the same files of the soccer totals (reports/172); the score rows stay on the server too
  DATA_DIR/dota/             -> OUT_DIR/dota/             the same files of the Dota 2 games (reports/187); the states of the games stay on the server
  DATA_DIR/dates/            -> OUT_DIR/dates/            summary.txt, summary.json, positions.csv; rows/<UTC date>.jsonl.gz of the days that
                                                          are over (public books, our paper purchases; no wallets) (reports/169)
  DATA_DIR/stocks/           -> OUT_DIR/stocks/           the same files of the stock bot (reports/170); its minute prices of the stocks
                                                          (state.json) stay on the server
  DATA_DIR/dips/             -> OUT_DIR/dips/             the same files of the bot of the sudden dips (reports/171)
  DATA_DIR/gpuidx/           -> OUT_DIR/gpuidx/           summary.txt and trades.csv (the paper trades at the exchange's prices); the index
                                                          series itself (rows.csv, state.json) stays on the server (reports/165)

A file is written only when its content changed (gzip with mtime 0), so an unchanged hour adds no commit. Nothing here holds a wallet
address or a key: the release trades carry a short hash of the wallet (pmbot/release.py wallet_tag), the probe's rows its own timings,
the broker's journal (events.jsonl, order ids) is NOT exported. The branch is public like the repository. Never fails the report.
"""
import gzip
import io
import os
import re
import sys
import time

MAX_BYTES = 30_000_000
HEX_RE = re.compile(rb"0x[0-9a-fA-F]{40,}")        # an address (40), an order id or a key (64): never into the public branch


def _read(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


def put(dst, data):
    """Write bytes to dst unless it holds them already. True = written."""
    if data is None or _read(dst) == data:
        return False
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, dst)
    return True


def gz(data):
    """Deterministic gzip (mtime 0): the same content gives the same bytes."""
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0, compresslevel=6) as f:
        f.write(data)
    return buf.getvalue()


def copy(src, dst, max_bytes=MAX_BYTES):
    try:
        if os.path.getsize(src) > max_bytes:
            return False
    except OSError:
        return False
    return put(dst, _read(src))


def export_release(src, out):
    n = 0
    try:
        names = sorted(os.listdir(src))
    except OSError:
        return 0
    for name in names:
        d = os.path.join(src, name)
        if not os.path.isdir(d) or not os.path.exists(os.path.join(d, "done.json")):
            continue
        for f in ("summary.txt", "summary.json", "rec.jsonl.gz", "trades.jsonl.gz"):
            n += copy(os.path.join(d, f), os.path.join(out, name, f))
    return n


def export_findaily(src, out, now=None):
    n = 0
    for f in ("summary.txt", "summary.json", "entries.csv"):
        n += copy(os.path.join(src, f), os.path.join(out, f))
    today = time.strftime("%Y-%m-%d", time.gmtime(now if now is not None else time.time()))
    try:
        books = sorted(os.listdir(os.path.join(src, "books")))
    except OSError:
        books = []
    for f in books:
        if f.endswith(".jsonl.gz") and f[:10] < today:            # a day still being written is copied the next day
            n += copy(os.path.join(src, "books", f), os.path.join(out, "books", f))
    return n


def export_latprobe(src, out):
    n = 0
    for f in ("summary.txt", "summary.json"):
        n += copy(os.path.join(src, f), os.path.join(out, f))
    rows = _read(os.path.join(src, "rows.jsonl"))
    if rows and len(rows) <= 4 * MAX_BYTES:
        rows = HEX_RE.sub(b"0x..", rows)                         # error texts of the SDK may quote an address
        dst = os.path.join(out, "rows.jsonl.gz")
        old = _read(dst)
        try:
            same = old is not None and gzip.decompress(old) == rows
        except (OSError, EOFError):
            same = False
        if not same:
            n += put(dst, gz(rows))
    return n


def export_gpuidx(src, out):
    return sum(copy(os.path.join(src, f), os.path.join(out, f)) for f in ("summary.txt", "trades.csv"))


def export_hoops(src, out, now=None):
    n = sum(copy(os.path.join(src, f), os.path.join(out, f)) for f in ("summary.txt", "summary.json", "positions.csv"))
    today = time.strftime("%Y-%m-%d", time.gmtime(now if now is not None else time.time()))
    try:
        games = sorted(os.listdir(os.path.join(src, "games")))
    except OSError:
        games = []
    for f in games:
        if f.endswith(".pub.jsonl.gz") and f[:10] < today:        # packed by the logger when the day is over
            n += copy(os.path.join(src, "games", f), os.path.join(out, "games", f))
    return n


def export_dates(src, out):
    n = sum(copy(os.path.join(src, f), os.path.join(out, f)) for f in ("summary.txt", "summary.json", "positions.csv"))
    try:
        rows = sorted(os.listdir(os.path.join(src, "rows")))
    except OSError:
        rows = []
    return n + sum(copy(os.path.join(src, "rows", f), os.path.join(out, "rows", f)) for f in rows if f.endswith(".jsonl.gz"))   # packed by the bot when the day is over


def main(data_dir, out_dir, now=None):
    n = 0
    for name, fn in (("release", export_release), ("findaily", export_findaily), ("latprobe", export_latprobe),
                     ("latprobe-nex", export_latprobe), ("gpuidx", export_gpuidx), ("hoops", export_hoops), ("soccer", export_hoops), ("dota", export_hoops), ("dates", export_dates), ("stocks", export_dates), ("dips", export_dates)):
        src = os.path.join(data_dir, name)
        if not os.path.isdir(src):
            continue
        try:
            n += fn(src, os.path.join(out_dir, name), now) if fn in (export_findaily, export_hoops) else fn(src, os.path.join(out_dir, name))
        except Exception as e:  # noqa: BLE001  (the hourly report must go out whatever happens here)
            print(f"{name}: {type(e).__name__}: {e}", file=sys.stderr)
    return n


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    print(main(sys.argv[1], sys.argv[2]))
