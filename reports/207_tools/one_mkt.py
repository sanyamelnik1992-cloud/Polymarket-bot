"""Quotes and trades of one market around a moment. python one_mkt.py SLUG "2026-12-26 10:39:43" SECONDS_BEFORE SECONDS_AFTER"""
import sys, time, calendar, numpy as np, ms_load
slug, at, a, b = sys.argv[1], calendar.timegm(time.strptime(sys.argv[2], "%Y-%m-%d %H:%M:%S")) * 1000, float(sys.argv[3]) * 1000, float(sys.argv[4]) * 1000
M, Q, T = ms_load.load(at / 1000 - 7200)
for k, m in M.items():
    if m[0] != slug or k not in Q: continue
    q = Q[k]; print(m, len(q), "quotes", len(T.get(k, [])), "trades; first quote", time.strftime("%H:%M:%S", time.gmtime(q[0][0] / 1000)), "last", time.strftime("%H:%M:%S", time.gmtime(q[-1][0] / 1000)))
    E = [(x[0], "q", x[1], x[2]) for x in q if at - a <= x[0] <= at + b] + [(x[0], "t", *x[1:]) for x in T.get(k, []) if at - a <= x[0] <= at + b]
    for x in sorted(E, key=lambda x: x[0]): print(time.strftime("%H:%M:%S", time.gmtime(x[0] / 1000)) + f".{int(x[0]) % 1000:03d}", *x[1:])
