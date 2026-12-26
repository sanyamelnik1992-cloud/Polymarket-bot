"""rule of report 173 on every market of the series that the state decides. python rule2.py FROM TO [D,D..] [gap]"""
import numpy as np, pickle, sys, time, calendar, collections
CH=2.5; MIN=5; STEP=5
def load(A,B):
    A,B=(calendar.timegm(time.strptime(x,"%Y-%m-%d")) for x in(A,B)); return [s for s in pickle.load(open("../dl/series.pkl","rb")) if A<=s["t0"]<B]
def r173(q,p,f): net=q-p-f*p*(1-p); return ((q>=.98)&(p>=.90)&(p<=.985)&(net>=.01))|((q>=.99)&(p>=.95)&(p<=.995)&(net>=.005))
def bets(S,D,rule=r173,types=None,gap=0,buy_only=False,start=60,per_game=False):
    """(series index, market index, type, on-chain time, price, chance, won, net, shares within 60 s, all shares, fee, end of the series)"""
    R=[]
    for n,s in enumerate(S):
        for j,m in enumerate(s["mk"]):
            if types and m["ty"] not in types: continue
            o=m["o"]; k=np.floor((o[:,0]-CH-D-s["W"])/STEP).astype(int); q0=np.where((k>=0)&(k<len(m["P"])),m["P"][np.clip(k,0,len(m["P"])-1)],np.where(k>=len(m["P"]),m["P"][-1],np.nan)); q=np.where(o[:,1]==0,q0,1-q0); p=o[:,2]
            z=np.where(np.isfinite(q)&(o[:,3]>=MIN)&(o[:,0]-CH-D>=s["t0"]+start)&rule(np.nan_to_num(q),p,m["fee"])&((o[:,4]==1)|(not buy_only)))[0]
            if not len(z): continue
            i=z[0]
            if gap:
                z2=z[(o[z,0]>=o[i,0]+gap)&(o[z,1]==o[i,1])]
                if not len(z2): continue
                i=z2[0]
            same=z[o[z,1]==o[i,1]]; won=float(o[i,1]==m["win"]); R.append((n,j,m["ty"],o[i,0],p[i],q[i],won,won-p[i]-m["fee"]*p[i]*(1-p[i]),o[same[(o[same,0]>=o[i,0])&(o[same,0]<=o[i,0]+60)],3].sum(),o[same,3].sum(),m["fee"],s["T"][-1]))
    return R
def line(nm,R):
    if not R: print(f"{nm:42s} nothing"); return
    g=np.array([r[7] for r in R]); c=np.array([r[0] for r in R]); u,inv=np.unique(c,return_inverse=True); se=np.sqrt((np.bincount(inv,weights=g-g.mean())**2).sum())/len(g); p=np.array([r[4] for r in R])
    d=collections.Counter(int(r[3]//86400) for r in R)
    print(f"{nm:42s} {len(R):4d} bets in {len(u):3d} series, {sum(r[6]<.5 for r in R):2d} lost (said {sum(1-r[5] for r in R):.1f}), paid {p.mean():.3f}, {100*g.mean():+5.2f} c (t {g.mean()/se if se>0 else 0:+.1f}); shares in 60 s 25/50/75 %: {np.quantile([r[8] for r in R],[.25,.5,.75]).round()}")
if __name__=="__main__":
    S=load(*sys.argv[1:3]); DD=[int(x) for x in (sys.argv[3] if len(sys.argv)>3 else "60,120").split(",")]; days=(max(s["t0"] for s in S)-min(s["t0"] for s in S))/86400; print(len(S),"series on",round(days),"days")
    for D in DD:
        for gap in(0,20):
            for ty in(["game"],["moneyline"],["map_handicap"],["totals"],None): line(f"{D} s old, buyer +{gap} s, {'+'.join(ty) if ty else 'ALL'}",bets(S,D,types=ty,gap=gap))
