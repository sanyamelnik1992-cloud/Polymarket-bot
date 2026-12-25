import pickle,sys,numpy as np
exec(open("ev1.py").read().split("main=kind")[0])
q=L[60][:,0]; mar=q-px-fee; ok=np.isfinite(q)&(n>=5)&(ty=="T")
A=ok&(q>=.98)&(mar>=.01)&(px>=.90)&(px<=.985); C=ok&(q>=.99)&(mar>=.005)&(px>=.95)&(px<=.995); un=q<.9999
b=bets((A|C)&un); r=100*(win[b]-px[b]-fee[b])
print("open totals: over/under",{s:(int((side[b]==s).sum()),round(r[side[b]==s].mean(),2),int((1-win[b][side[b]==s]).sum())) for s in (0,1) if (side[b]==s).any()})
print("size quantiles",np.percentile(n[b],[10,25,50,75,90]),"usd",np.percentile(n[b]*px[b],[10,25,50,75,90]).round(0))
for nm,x,cuts in (("minute",L[60][b,1],(0,20,30,35,40,45,47,50,60)),("line",line[b],(0,1,2,3,4,5,6,9)),("price",px[b],(.9,.93,.95,.96,.97,.98,.99,.995)),("chance",q[b],(.98,.985,.99,.995,.9999)),("volume k$",vol[b]/1e3,(0,20,50,100,300,1000,1e6)),("size",n[b],(5,10,20,50,100,300,1e9)),("min since goal",L[60][b,3],(0,3,6,15,30,998,1000))):
    s=[]
    for lo,hi in zip(cuts,cuts[1:]):
        k=(x>=lo)&(x<hi)
        if k.sum(): s.append(f"{lo}-{hi}: {k.sum()}/{int((1-win[b][k]).sum())} {r[k].mean():+.1f}")
    print(nm," | ".join(s))
# later offers of the same market: how long can one buy
D={}
for i in np.where((A|C)&un)[0]: D.setdefault((base[i],mi[i],side[i]),[]).append((t[i],n[i],px[i]))
print("markets",len(D),"offers a market",np.mean([len(v) for v in D.values()]),"shares a market, quantiles",np.percentile([sum(x[1] for x in v) for v in D.values()],[10,25,50,75,90]).round(0),"seconds from first to last",np.percentile([v[-1][0]-v[0][0] for v in map(sorted,D.values())],[25,50,75,90]))
# another buyer 30 s or more later at the same price or better
z=[any(x[0]>=v[0][0]+30 and x[2]<=v[0][2]+.002 and x[1]>=5 for x in v) for v in map(sorted,D.values())]; print("second buyer 30 s later at the same price",np.mean(z))
# phantom goals: Over offered at .95-.985 while the recorded score does not pass the line and the chance is small
k=(ty=="T")&(side==0)&(px>=.95)&(px<=.985)&(n>=5)&np.isfinite(L[10][:,0])&(L[10][:,0]<.6)
K=(ty=="T")&(side==0)&(px>=.95)&(px<=.985)&(n>=5)&np.isfinite(L[10][:,0])&(L[10][:,0]>.9999)
f=bets(k,"m"); g=bets(K,"m"); print("over at .95-.985 without the goal in the data:",len(f),"lost",int((1-win[f]).sum()),"; with the goal:",len(g),"lost",int((1-win[g]).sum()))
for i in f[:12]: print("  ",base[i],line[i],"min",round(L[10][i,1],1),"chance",round(L[10][i,0],2),"px",px[i],"win",win[i])
