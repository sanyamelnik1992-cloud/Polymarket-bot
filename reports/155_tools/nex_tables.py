"""reports/155: the honest paper broker's latency tables from the latency probe's own rows (data/latprobe-nex/rows.jsonl).

    python3 -I reports/155_tools/nex_tables.py data/latprobe-nex/rows.jsonl [more rows.jsonl ...]

Same buckets and quantiles as pmbot/bot/paper.py (HONEST_STRESS_BP: |spot move of the 2 s before the request|, HONEST_Q). Per bucket the
element-wise MAX of the bucket's own quantiles and the pooled ones: on NEX the time hardly depends on the move and the small buckets are
noisy, so no bucket is made faster than all the data together. Prints the two tuples to paste into paper.py. Read only.
"""
import bisect
import json
import sys

Q = (0.05, 0.25, 0.5, 0.75, 0.9, 0.97, 0.995)        # = paper.HONEST_Q
EDGES = (0.25, 0.6, 1.2, 2.5)                         # = paper.HONEST_STRESS_BP


def quantile(v, p):
    v = sorted(v)
    i = p * (len(v) - 1)
    lo = int(i)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (i - lo)


def tables(rows):
    out = {}
    for k in ("place", "cancel"):
        rs = [r for r in rows if r.get("k") == k and r.get("lat") is not None and (k != "place" or r.get("ok"))]
        pooled = [round(quantile([r["lat"] for r in rs], p)) for p in Q]
        per = []
        for b in range(len(EDGES) + 1):
            v = [r["lat"] for r in rs if bisect.bisect_right(EDGES, abs(r.get("mv_spot_2s") or 0.0)) == b]
            own = [round(quantile(v, p)) for p in Q] if v else pooled
            per.append(tuple(max(a, c) for a, c in zip(own, pooled)))
        out[k] = (len(rs), tuple(per))
    return out


if __name__ == "__main__":
    rows = []
    for path in sys.argv[1:]:
        with open(path) as f:
            rows += [json.loads(line) for line in f if line.strip()]
    for k, (n, per) in tables(rows).items():
        print(f"# {k}: n {n}")
        print(f"HONEST_{k.upper()}_MS_NEX = {per}")
