"""T2 on an offers file: the bets, sizes, what a wallet earns; also when the first standing offer goes to another"""
import pickle,sys,numpy as np,heapq,time
exec(open("ev1.py").read().split("for lag in (60,10,120):")[0])
from collections import defaultdict
WAIT=float(sys.argv[2]) if len(sys.argv)>2 else 60
q=L[10][:,0]; mar=q-px-fee; ok=np.isfinite(q)&(n>=5)
A=ok&(q>=.98)&(mar>=.01)&(px>=.90)&(px<=.985); C=ok&(q>=.99)&(mar>=.005)&(px>=.95)&(px<=.995); un=q<.9999; G=(A|C)&un&(ty=="T")
idx=defaultdict(list)
for i in np.where(G)[0]: idx[(base[i],kind[i],mi[i],side[i])].append(i)
def picks(skip):
    P=[]
    for k,v in idx.items():
        v.sort(key=lambda i:t[i]); c=0
        for j,i in enumerate(v):
            if any(WAIT<=t[i]-t[x]<=900 for x in v[:j]):
                c+=1
                if c==1: t1=t[i]
                if c>skip and (skip==0 or t[i]>t1): P.append(i); break
    m=np.zeros(len(t),bool); m[P]=True; return bets(m)
def wallet(b,W,frac=.05,cap=100):
    cash=W; eq=W; back=[]; low=0; top=W; tot=0; nb=0
    for i in b[np.argsort(t[b])]:
        while back and back[0][0]<=t[i]:
            _,x,c=heapq.heappop(back); cash+=x; eq+=x-c; top=max(top,eq); low=min(low,eq-top)
        s=int(min(frac*max(eq,0)/px[i],n[i],cap)); c=s*(px[i]+fee[i])
        if s<5 or c>cash: continue
        cash-=c; heapq.heappush(back,(t[i]+3*3600,s*win[i],c)); nb+=1
    while back: _,x,c=heapq.heappop(back); eq+=x-c; top=max(top,eq); low=min(low,eq-top)
    d=(t[b].max()-t[b].min())/86400; return f"wallet ${W}: {(eq-W)/d:+.2f} a day ({nb/d:.1f} bets a day), deepest fall ${low:.0f}"
for skip in (0,1):
    b=picks(skip); show("T2"+(" second offer" if skip else ""),b,10); r=100*(win[b]-px[b]-fee[b])
    print("   shares offered, quantiles 10 25 50 75 90:",np.percentile(n[b],[10,25,50,75,90]).round(0),"; $ at the offer, mean of min(shares,100)*c:",round((np.minimum(n[b],100)*r/100).sum()/((t[b].max()-t[b].min())/86400),2),"a day")
    for W in (300,1000): print("   ",wallet(b,W))
    if skip==0:
        mo=defaultdict(list)
        for i,x in zip(b,r): mo[time.strftime("%Y-%m",time.gmtime(t[i]))].append((x,win[i]))
        print("   by month",{k:(len(v),int(sum(1-y for _,y in v)),round(np.mean([x for x,_ in v]),2)) for k,v in sorted(mo.items())})
        for nm,x,cuts in (("minute",L[10][b,1],(0,20,30,35,40,45,47,50,60)),("line",line[b],(0,2,3,4,5,6,9)),("price",px[b],(.9,.93,.95,.96,.97,.98,.99,.996)),("chance",q[b],(.98,.985,.99,.995,.9999)),("volume k$",vol[b]/1e3,(0,20,50,100,300,1000,1e6)),("shares",n[b],(5,10,20,50,100,300,1e9))):
            s=[]
            for lo,hi in zip(cuts,cuts[1:]):
                k=(x>=lo)&(x<hi)
                if k.sum(): s.append(f"{lo}-{hi}: {k.sum()}/{int((1-win[b][k]).sum())} {r[k].mean():+.1f}")
            print("   ",nm," | ".join(s))
