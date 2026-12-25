import pickle,sys,numpy as np
exec(open("ev1.py").read().split("for lag in (60,10,120):")[0])
from collections import defaultdict
q=L[10][:,0]; mar=q-px-fee; ok=np.isfinite(q)&(n>=5)
A=ok&(q>=.98)&(mar>=.01)&(px>=.90)&(px<=.985); C=ok&(q>=.99)&(mar>=.005)&(px>=.95)&(px<=.995); un=q<.9999; G=(A|C)&un
idx=defaultdict(list)
for i in np.where(G)[0]: idx[(base[i],kind[i],mi[i],side[i])].append(i)
fam={"winner":main,"totals":ty=="T","spreads":ty=="S","team totals":ty=="TT"}
for w in (0,30,60,90,120,180,300):
    pick=[]
    for k,v in idx.items():
        v.sort(key=lambda i:t[i])
        for j,i in enumerate(v):
            if w==0 or any(w<=t[i]-t[x]<=900 for x in v[:j]): pick.append(i); break
    m=np.zeros(len(t),bool); m[pick]=True
    print(f"offer already seen {w} s earlier")
    for nm,f in fam.items(): show("   "+nm+", one a game",bets(m&f),10); 
    for nm,f in fam.items(): show("   "+nm+", every market",bets(m&f,"m"),10)
