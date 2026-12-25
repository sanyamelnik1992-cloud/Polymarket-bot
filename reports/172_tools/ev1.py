import pickle,sys,numpy as np
from collections import defaultdict
R=pickle.load(open(sys.argv[1],"rb"))
# columns
base=np.array([r[0] for r in R]); kind=np.array([r[1] for r in R]); mi=np.array([r[2] for r in R]); ty=np.array([r[3] for r in R]); line=np.array([r[4] for r in R],float); side=np.array([r[6] for r in R]); t=np.array([r[7] for r in R]); px=np.array([r[8] for r in R]); n=np.array([r[9] for r in R]); win=np.array([r[11] for r in R]); vol=np.array([r[13] for r in R]); en=np.array([r[14] for r in R])
L={lag:np.array([r[16+k] for r in R],float) for k,lag in enumerate((60,10,120))}
fee=.05*px*(1-px)
def bets(mask,key="game",lag=60):
    """first qualifying offer of a game (or of a market)"""
    o=np.lexsort((t,)); seen=set(); out=[]
    for i in o[mask[o]]:
        k=base[i] if key=="game" else (base[i],kind[i],mi[i],side[i])
        if k in seen: continue
        seen.add(k); out.append(i)
    return np.array(out,int)
def show(name,b,lag=60):
    if len(b)<3: print(f"{name:40s} {len(b)}"); return
    r=100*(win[b]-px[b]-fee[b]); g=defaultdict(float)
    for x,y in zip(base[b],r-r.mean()): g[x]+=y
    se=np.sqrt(sum(x*x for x in g.values()))/len(b); pr=(1-L[lag][b,0]).sum()
    print(f"{name:40s} {len(b):6d} lost {int((1-win[b]).sum()):4d} (promised {pr:.1f})  {r.mean():+.2f} c  t {r.mean()/max(se,1e-9):5.1f}  paid {px[b].mean():.3f}  games {len(set(base[b]))}")
main=kind=="main"; 
for lag in (60,10,120):
    q=L[lag][:,0]; mar=q-px-fee; ok=np.isfinite(q)&(n>=5)
    A=ok&(q>=.98)&(mar>=.01)&(px>=.90)&(px<=.985); C=ok&(q>=.99)&(mar>=.005)&(px>=.95)&(px<=.995); 
    un=q<.9999   # not decided yet
    print("LAG",lag)
    for nm,f in (("winner markets",main),("totals",ty=="T"),("team totals",ty=="TT"),("spreads",ty=="S"),("both to score",ty=="B")):
        for rn,X in (("A",A),("C",C),("A+C",A|C)): show(f"{nm} {rn}, open",bets(X&f&un),lag)
        show(f"{nm} A+C, open, every market",bets((A|C)&f&un,"m"),lag)
        show(f"{nm} A+C, already decided",bets((A|C)&f&~un,"m"),lag)
