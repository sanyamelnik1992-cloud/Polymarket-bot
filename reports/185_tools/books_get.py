#!/usr/bin/env python3
"""Real books of October 2025 - March 2026: best bid and ask of chosen markets out of the open data set vpcapitano/polymarket-genesis-liquidity (Hugging Face, CC-BY-4.0; Joernell, Perez, Saguillo,
"Opening Wide, Moving Fast", MARBLE 2026). The one parquet file (tens of GB) stays where it is: only four columns of every row group are read, by byte ranges, and only the rows of our tokens are kept.
~40 minutes with 10 connections; Hugging Face allows 3 000 link resolutions per 5 minutes, so the resolved link is used again for 25 minutes.

python books_get.py DIR TOKENS.json       TOKENS.json = [[token id of Yes, event id, condition id], ...]  (Gamma: clobTokenIds)
-> DIR/tokens.json (sorted), DIR/{t,c,b,a}.npy   time in ms, number of the token, best bid, best ask of Yes; one row for every change, sorted by token and time"""
import glob
import io
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

URL = "https://huggingface.co/datasets/vpcapitano/polymarket-genesis-liquidity/resolve/main/data/dome_polymarket_2025-10_2026-03.parquet"
UA = {"User-Agent": "Mozilla/5.0 (compatible; research-script)"}
COLS = ["timestamp_ms", "token_id", "token_side", "best_bid", "best_ask"]
link, lock, loc = {"url": None, "t": 0.0}, threading.Lock(), threading.local()


class Web(io.RawIOBase):
    """The end of the file (its table of contents) for pyarrow."""

    def __init__(self, url):
        self.c, self.url, self.p = httpx.Client(headers=UA, timeout=120, follow_redirects=True), url, 0
        self.n = int(self.c.get(url, headers={"Range": "bytes=0-3"}).headers["content-range"].split("/")[1])

    def seekable(self):
        return True

    readable = seekable

    def seek(self, o, whence=0):
        self.p = o if whence == 0 else self.p + o if whence == 1 else self.n + o
        return self.p

    def tell(self):
        return self.p

    def read(self, k=-1):
        k = self.n - self.p if k is None or k < 0 else k
        if not k:
            return b""
        r = self.c.get(self.url, headers={"Range": f"bytes={self.p}-{self.p + k - 1}"})
        r.raise_for_status()
        self.p += len(r.content)
        return r.content


class Piece(io.RawIOBase):
    """The bytes a - b of the file, already read, under their old addresses."""

    def __init__(self, a, data, n):
        self.a, self.data, self.n, self.p = a, data, n, 0

    seekable = readable = lambda self: True
    seek, tell = Web.seek, Web.tell

    def read(self, k=-1):
        d = self.data[self.p - self.a:self.p - self.a + k]
        assert self.p >= self.a and len(d) == k, "outside the piece that was read"
        self.p += k
        return d


def resolved():
    with lock:
        if time.time() - link["t"] > 1500:
            r = httpx.get(URL, headers={**UA, "Range": "bytes=0-0"}, timeout=60, follow_redirects=False)
            while r.status_code in (301, 302, 307, 308):
                u = str(r.url.join(r.headers["location"]))
                link.update(url=u, t=time.time())
                if "/resolve" not in u:
                    break
                r = httpx.get(u, headers={**UA, "Range": "bytes=0-0"}, timeout=60, follow_redirects=False)
        return link["url"]


def group(k, meta, size, number):
    """One row group -> (time, token number, bid, ask) of our tokens."""
    g, ix = meta.row_group(k), {meta.schema.column(i).path: i for i in range(meta.num_columns)}
    first, last = g.column(ix[COLS[0]]), g.column(ix[COLS[-1]])

    def start(c):
        return c.dictionary_page_offset if c.has_dictionary_page and c.dictionary_page_offset else c.data_page_offset
    a, z = start(first), start(last) + last.total_compressed_size
    if not hasattr(loc, "c"):
        loc.c = httpx.Client(headers=UA, timeout=120)
    for w in range(6):
        try:
            r = loc.c.get(resolved(), headers={"Range": f"bytes={a}-{z - 1}"})
            if r.status_code == 206 and len(r.content) == z - a:
                break
            if r.status_code in (400, 403):
                link["t"] = 0.0
        except httpx.HTTPError:
            pass
        time.sleep(1 + w)
    else:
        raise SystemExit(f"row group {k} cannot be read")
    t = pq.ParquetFile(pa.PythonFile(Piece(a, r.content, size)), metadata=meta).read_row_group(k, columns=COLS)
    side, tok = (t[c].combine_chunks().dictionary_encode() for c in ("token_side", "token_id"))
    yes = np.array([x == "YES" for x in side.dictionary.to_pylist()])[side.indices.to_numpy()]
    mine = np.array([number.get(x, -1) for x in tok.dictionary.to_pylist()], np.int64)[tok.indices.to_numpy()]
    m = (mine >= 0) & yes
    return t["timestamp_ms"].to_numpy()[m], mine[m].astype(np.int32), *(t[c].to_numpy()[m].astype(np.float32) for c in ("best_bid", "best_ask"))


if __name__ == "__main__":
    d = sys.argv[1]
    os.makedirs(d, exist_ok=True)
    with open(sys.argv[2]) as f:
        tokens = sorted(json.load(f))
    with open(os.path.join(d, "tokens.json"), "w") as f:
        json.dump(tokens, f)
    number, web, t0 = {x[0]: i for i, x in enumerate(tokens)}, Web(URL), time.time()
    meta = pq.ParquetFile(pa.PythonFile(web)).metadata
    todo = range(meta.num_row_groups)[:int(sys.argv[3])] if len(sys.argv) > 3 else range(meta.num_row_groups)
    with ThreadPoolExecutor(10) as ex:
        for k in range(0, len(todo), 300):
            f = os.path.join(d, f"part_{k:05d}.npz")
            if not os.path.exists(f):
                X = list(ex.map(lambda i: group(i, meta, web.n, number), todo[k:k + 300]))
                np.savez(f, **{n: np.concatenate([x[i] for x in X]) for i, n in enumerate("tcba")})
                print(k + len(X), "of", len(todo), round(time.time() - t0), "s", flush=True)
    X = [np.load(f) for f in sorted(glob.glob(os.path.join(d, "part_*.npz")))]
    t, c, b, a = (np.concatenate([x[n] for x in X]) for n in "tcba")
    o = np.lexsort((t, c))
    t, c, b, a = t[o], c[o], b[o], a[o]
    keep = np.ones(len(t), bool)
    keep[1:] = (c[1:] != c[:-1]) | (b[1:] != b[:-1]) | (a[1:] != a[:-1])
    keep[:-1] |= c[1:] != c[:-1]                                # the last row of a token says how long its book was watched
    for n, v in zip("tcba", (t, c, b, a)):
        np.save(os.path.join(d, n + ".npy"), v[keep])
    print(len(t), "rows,", keep.sum(), "changes")
