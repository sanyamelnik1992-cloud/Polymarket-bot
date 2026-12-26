"""DMarket maker economics by guessed fee class and liquidity, interval by bootstrap over titles; optional check with a real sales volume elsewhere.
usage: mm3.py FEE_LOW FEE_HIGH SPLIT(gross spread) FILE   (titles under SPLIT pay FEE_LOW, others FEE_HIGH)"""
import sys,json,statistics as st,collections,random
fl,fh,split=map(float,sys.argv[1:4]); S=collections.defaultdict(list); ts=[]
for l in open(sys.argv[4]):
    t,n,b,nb,a,na=json.loads(l); S[n].append((t,b,nb,a,na)); ts.append(t)
end=max(ts); hours=(end-min(ts))/3600; T={}
for k,x in S.items():
    x.append((end,)+x[-1][1:]); x=[r for r in x if r[1]>0 and r[3]>0]
    if len(x)<2: continue
    w=sum(x[i+1][0]-x[i][0] for i in range(len(x)-1)) or 1
    B=sum(x[i][1]*(x[i+1][0]-x[i][0]) for i in range(len(x)-1))/w; A=sum(x[i][3]*(x[i+1][0]-x[i][0]) for i in range(len(x)-1))/w; M=(A+B)/2
    fee=fl if A/B-1<split else fh; sales=[];hits=[]
    for i in range(1,len(x)):
        p,c=x[i-1],x[i]; later=[r for r in x[i:] if r[0]<=c[0]+90]
        if c[4]<p[4] and c[3]>p[3] and all(r[4]<p[4] for r in later): sales.append((p[3]*(1-fee)/M,p[3],p[3]*(1-fee)/p[1]-1,p[0]))
        if c[2]<p[2] and c[1]<p[1] and all(r[2]<p[2] for r in later): hits.append((p[1]/M,p[1],p[3]*(1-fee)/p[1]-1,p[0]))
    T[k]=dict(fee=fee,q=A*(1-fee)/B-1,M=M,s=sales,h=hits)
def marg(keys):
    s=[v[0] for k in keys for v in T[k]["s"]]; h=[v[0] for k in keys for v in T[k]["h"]]
    return st.mean(s)/st.mean(h)-1 if len(s)>=3 and len(h)>=3 else None
def paired(keys):
    """equal weight inside titles that had both a sale and a hit"""
    r=[(st.mean(v[1] for v in T[k]["s"])*(1-T[k]["fee"])/st.mean(v[1] for v in T[k]["h"])-1,k) for k in keys if T[k]["s"] and T[k]["h"]]
    return r
rnd=random.Random(1)
def line(lab,keys):
    s=[v for k in keys for v in T[k]["s"]]; h=[v for k in keys for v in T[k]["h"]]; m=marg(keys); td=len(keys)*hours/24
    if m is None: print(f"  {lab:34s} titles {len(keys):4d}: too few (sales {len(s)}, hits {len(h)})"); return
    B=[]; 
    for _ in range(500):
        z=marg([rnd.choice(keys) for _ in keys]); 
        if z is not None: B.append(z)
    B.sort(); pr=paired(keys)
    print(f"  {lab:34s} titles {len(keys):4d} quoted {st.median(T[k]['q'] for k in keys)*100:+.1f}% | sales {len(s):3d} = {len(s)/td:.2f} a title-day, ${sum(v[1] for v in s)/100/hours*24:,.0f} a day; hits {len(h):3d} = {len(h)/td:.2f} | margin after the fee {m*100:+.1f}% ({B[int(.05*len(B))]*100:+.1f}..{B[int(.95*len(B))]*100:+.1f}) | quote at the sales {st.median(v[2] for v in s)*100:+.1f}%, at the hits {st.median(v[2] for v in h)*100:+.1f}% | same-title pairs {len(pr)}"+(f", mean {st.mean(v for v,_ in pr)*100:+.1f}%, median {st.median(v for v,_ in pr)*100:+.1f}%" if pr else ""))
K=list(T); print(f"titles {len(K)}, hours {hours:.2f}, title-days {len(K)*hours/24:.0f}, fee {fl:.0%} under {split:.0%} gross spread, else {fh:.0%}")
line("all",K); L=[k for k in K if T[k]["fee"]==fl]; line("narrow (low fee)",L); line("wide (high fee guessed)",[k for k in K if T[k]["fee"]==fh]) if fh!=fl else None
for lo,hi in ((100,200),(200,500),(500,1500),(1500,99999)): line(f"narrow, ${lo//100}-{hi//100}",[k for k in L if lo<=T[k]["M"]<hi])
for lo,hi in ((-1,0),(0,.02),(.02,.04),(.04,.06),(.06,9)): line(f"quoted net margin {lo*100:.0f}..{hi*100:.0f}%",[k for k in K if lo<=T[k]["q"]<hi])
