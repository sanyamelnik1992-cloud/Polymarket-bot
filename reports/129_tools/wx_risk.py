"""Model risk of the METAR race (MODEL role, round 2): over raw AWC METARs (any JSON with 'rawOb'), the share of SPECI, COR,
reports with a T group, and how often the body's whole degree C gives another qualifying degree than the T group (F and C).
python3 -I wx_risk.py FILE.json ..."""
import json
import math
import re
import sys

TG = re.compile(r"\bT([01])(\d{3})([01])(\d{3})\b")
BODY = re.compile(r"\s(M?\d{2})/(M?\d{2}|//)?(?=\s)")


def rhu(x):
    return math.floor(x + 0.5 + 1e-9)


seen = set()
n = nT = nS = nC = nTB = dF = dC = 0
for p in sys.argv[1:]:
    try:
        stack = [json.load(open(p))]
    except Exception:
        continue
    while stack:
        x = stack.pop()
        if isinstance(x, list):
            stack.extend(x)
        elif isinstance(x, dict):
            r = x.get("rawOb")
            if not isinstance(r, str):
                stack.extend(v for v in x.values() if isinstance(v, (dict, list)))
                continue
            k = (x.get("icaoId"), x.get("obsTime"), r)
            if k in seen:
                continue
            seen.add(k)
            n += 1
            nS += r.startswith("SPECI") or x.get("metarType") == "SPECI"
            nC += " COR " in f" {r} "
            body, _, rmk = r.partition(" RMK ")
            m, b = TG.search(rmk), BODY.search(" " + body + " ")
            nT += bool(m)
            if m and b:
                t = int(m.group(2)) / 10 * (-1 if m.group(1) == "1" else 1)
                bt = b.group(1)
                bv = -int(bt[1:]) if bt.startswith("M") else int(bt)
                nTB += 1
                dF += rhu(t * 9 / 5 + 32) != rhu(bv * 9 / 5 + 32)
                dC += rhu(t) != bv
print(f"METARs {n}: SPECI {nS} ({100 * nS / max(n, 1):.1f}%), COR {nC} ({100 * nC / max(n, 1):.2f}%), with T group {nT} "
      f"({100 * nT / max(n, 1):.1f}%); T+body {nTB}: F from body != F from T {dF} ({100 * dF / max(nTB, 1):.1f}%), "
      f"C body != round(T) {dC} ({100 * dC / max(nTB, 1):.2f}%)")
