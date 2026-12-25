"""T2 when the score we see is 10 / 60 / 120 s old, with a guard: the offer must not have become cheaper than the one seen 60-900 s before by more than DROP"""
import pickle,sys,numpy as np
exec(open("ev1.py").read().split("for lag in (60,10,120):")[0])
from collections import defaultdict
def run(lag,wait=60,drop=None,last=False,share=5):
    q=L[lag][:,0]; mar=q-px-fee; ok=np.isfinite(q)&(n>=share)
    A=ok&(q>=.98)&(mar>=.01)&(px>=.90)&(px<=.985); C=ok&(q>=.99)&(mar>=.005)&(px>=.95)&(px<=.995); G=(A|C)&(q<.9999)&(ty=="T")
    idx=defaultdict(list)
    for i in np.where(G)[0]: idx[(base[i],kind[i],mi[i],side[i])].append(i)
    P=[]
    for k,v in idx.items():
        v.sort(key=lambda i:t[i])
        for j,i in enumerate(v):
            w=[x for x in v[:j] if wait<=t[i]-t[x]<=900]
            if not w: continue
            if drop is not None and px[i]<(px[w[-1]] if last else max(px[x] for x in w))-drop: continue
            P.append(i); break
    m=np.zeros(len(t),bool); m[P]=True; return bets(m)
for lag in (10,60,120):
    for drop,last in ((None,False),(.03,True),(.02,True),(.01,True),(.005,True)):
        b=run(lag,60,drop,last); show(f"score {lag:3d} s old, max drop {drop}",b,lag)
