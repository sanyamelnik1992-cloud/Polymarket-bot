"""How late does the stream reach us? received minus exchange ms, per 10 minutes. python lag.py [LAST N FILES]"""
import glob, gzip, sys, zlib, collections, time, numpy as np
n = int(sys.argv[1]) if len(sys.argv) > 1 else 1; D = collections.defaultdict(list)
for f in sorted(glob.glob("data/*.csv.gz"))[-n:]:
    d, buf = zlib.decompressobj(31), b""
    raw = open(f, "rb").read(); out = d.decompress(raw)
    for l in out.split(b"\n")[:-1]:
        if l[:2] == b"q,":
            x = l.split(b",")
            try: a, b = int(x[1]), int(x[2])
            except ValueError: continue
            if b: D[a // 600000].append(a - b)
for k, v in sorted(D.items()): v = np.array(v); print(time.strftime("%H:%M", time.gmtime(k * 600)), len(v), "quotes, ms late: median", int(np.median(v)), "95 %", int(np.quantile(v, .95)), "99 %", int(np.quantile(v, .99)), "worst", v.max())
