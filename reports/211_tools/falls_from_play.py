"""The falls (pmbot/fallrec.py) of 26 Dec 2026 out of the recordings of rec_play.py: python falls_from_play.py CODE_DIR OUT_DIR"""
import glob, gzip, os, sys, time
sys.path.insert(0, sys.argv[1])
from pmbot import fallrec as F
from ms_load import RUNS
info = {}; st = F.Store(sys.argv[2], wall=lambda: 4e9); ex = F.Extract(info.get, st.add); n = 0
for f in sorted(glob.glob("data/*.gz"), key=lambda f: int(f.rsplit(".", 3)[1])):
    ex.new_file()
    try:
        for l in gzip.open(f, "rt"):
            x = l.rstrip("\n").split(",")
            if x[0] == "m": info[x[2]] = {"slug": x[2], "start": float(x[3]), "typ": x[4], "fam": x[5], "ev": x[6]}; ex.num[x[1]] = x[2]
            elif x[0] == "q": ex.line(f"Q,{x[2]},{x[1]},{x[3]},{x[4]},{x[5]}"); n += 1
            elif x[0] == "t": ex.line(f"T,{x[2]},{x[1]},{x[3]},{x[4]},{'SELL' if x[5] == 'S' else 'BUY'},{x[6]},{x[7]}"); n += 1
    except EOFError: pass
for e in list(ex.open.values()) + [d[3] for d in ex.due if d[2] == F.AFTER_S[-1]]: ex.done(e)
st.pack(wait_s=0); print(n, "lines", dict(ex.n), len(st.seen), "falls written", os.popen(f"du -sh {sys.argv[2]}").read().split()[0])
