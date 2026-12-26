"""all markets of a series that the state of the running game decides: game winner, series winner, map handicap, total maps. chance of every side on a 5 s wall-clock grid.
out ../dl/series.pkl: list of series {ev, W (grid start), n, mk: [{i, ty, P: chance of outcome 0 on the grid, o: offers}]}"""
import numpy as np, pickle, sys, re, collections, functools
sys.argv=[sys.argv[0]]+(sys.argv[1:] or ["gxb"]); MD=sys.argv[1]
from games import mk,offers,good                                    # (reads the raw files again)
Z=pickle.load(open("../dl/grid.pkl","rb")); by=collections.defaultdict(dict); STEP=5; EPS=.0005
for g in Z["G"]: by[g["ev"]][g["n"]]=g
Gm=pickle.load(open("../dl/map.pkl","rb"))["G"]
@functools.lru_cache(None)
def fut(need,a,b,r):
    """distribution of the final map score from (a,b) when every later map is won with chance r: dict (a,b)->p"""
    if a==need or b==need: return {(a,b):1.}
    d=collections.Counter()
    for k,p in fut(need,a+1,b,r).items(): d[k]+=r*p
    for k,p in fut(need,a,b+1,r).items(): d[k]+=(1-r)*p
    return dict(d)
OUT=[]; why=collections.Counter()
for ev,gs in by.items():
    v=good[ev]; bo=v["bo"]
    if bo not in(1,3,5): why["best of ?"]+=1; continue
    need=(bo+1)//2; nmax=max(gs); 
    if 1 not in gs or sorted(gs)!=list(range(1,nmax+1)): why["a game is missing"]+=1; continue
    X=mk[v["ml"]]["outs"][0]; p1=gs[1]["p0"]; r=float(np.clip(p1 if np.isfinite(p1) else .5,.1,.9)); r=round(.5+(r-.5)*.8,2)
    # child markets list outcome 0 = the first name as well; games.py keeps "rad" relative to the child market
    W=gs[1]["W0"]-600; E=gs[nmax]["T"]+3600; t=np.arange(W,E,STEP); q=np.full(len(t),np.nan); a=np.zeros(len(t),int); b=np.zeros(len(t),int); run=np.zeros(len(t),int)
    score=(0,0); ok=True
    for n in range(1,nmax+1):
        g=gs[n]; xrad=(mk[g["i"]]["outs"][g["rad"]]==X); k=(t>=g["W0"])&(t<g["T"]); P=g["P_"+MD]; i=np.clip(((t[k]-g["gt"][0])//STEP).astype(int),0,len(P)-1); q[k]=P[i] if xrad else 1-P[i]
        run[k]=n; a[k],b[k]=score; xw=(g["rw"]==1)==xrad; score=(score[0]+xw,score[1]+(not xw)); a[t>=g["T"]],b[t>=g["T"]]=score
    if max(score)!=need: why["series not finished in the data"]+=1; ok=False
    mk0=[]
    def grid(f):
        """f(final score) -> 1/0 for outcome 0; mixes the running game and the later ones"""
        out=np.full(len(t),np.nan); key=collections.defaultdict(list)
        for u in {(x,y) for x,y in zip(a.tolist(),b.tolist())}:
            k=(a==u[0])&(b==u[1])
            if max(u)>=need: out[k]=np.clip(sum(p*f(s) for s,p in fut(need,u[0],u[1],r).items()),EPS,1-EPS); continue
            up=sum(p*f(s) for s,p in fut(need,u[0]+1,u[1],r).items()); dn=sum(p*f(s) for s,p in fut(need,u[0],u[1]+1,r).items()); w=np.where(np.isnan(q[k]),r,q[k]); out[k]=np.clip(w*up+(1-w)*dn,EPS,1-EPS)
        return out
    for i in Gm[ev]:
        m=mk[i]; ty=m["ty"]
        if ty=="moneyline" and bo>1: P=grid(lambda s:float(s[0]==need)) if m["outs"][0]==X else None
        elif ty=="totals" and m["line"] is not None and m["outs"]==["Over","Under"]: L=float(m["line"]); P=grid(lambda s:float(sum(s)>L))
        elif ty=="map_handicap" and m["line"] is not None and X in m["outs"]:
            L=float(m["line"]); o0=m["outs"][0]           # outcome 0 gets the line
            P=grid((lambda s:float(s[0]-s[1]+L>0)) if o0==X else (lambda s:float(s[1]-s[0]+L>0)))
        else: continue
        if P is None: why["order of names"]+=1; continue
        if m["px"][0] not in(0.,1.): continue
        e=P[-1]
        if ok and (e>.5)!=(m["px"][0]==1.): why["final result differs "+ty]+=1; continue
        mk0.append({"i":i,"ty":ty,"P":P,"o":offers(i),"win":int(m["px"][0]!=1.),"fee":float(m["fee"] or .05),"line":m["line"],"q":m["q"]})
    for n,g in gs.items():
        if g["dec"]: continue
        P=np.full(len(t),np.nan); k=(t>=g["W0"])&(t<g["T"]); pp=g["P_"+MD]; i=np.clip(((t[k]-g["gt"][0])//STEP).astype(int),0,len(pp)-1); P[k]=pp[i] if g["rad"]==0 else 1-pp[i]; P[t>=g["T"]]=1-EPS if g["win"]==0 else EPS
        mk0.append({"i":g["i"],"ty":"game","P":P,"o":g["o"],"win":g["win"],"fee":g["fee"],"line":n,"q":f"game {n}"})
    OUT.append({"ev":ev,"W":W,"t0":gs[1]["W0"],"T":[gs[n]["T"] for n in sorted(gs)],"W0s":[gs[n]["W0"] for n in sorted(gs)],"mk":mk0,"lg":gs[1]["lg"],"bo":bo,"run":run})
pickle.dump(OUT,open("../dl/series.pkl","wb")); print(len(OUT),"series",dict(why),collections.Counter(m["ty"] for s in OUT for m in s["mk"]))
