"""Compute perps: rebuild the hourly index from funding + 30 s impact prices (own solver), backtest 'far from the index and paid to wait'."""
import json,gzip,datetime,math,sys
import numpy as np
G=sys.argv[-1]+"/"; H=3600000; LAG=200000
def ld(n):
    with gzip.open(G+n,"rt") as f: return json.load(f)
def ut(t): return datetime.datetime.fromtimestamp(t/1000,datetime.timezone.utc).strftime("%d.%m %H:%M")
CH=("H100","B300","B200","H200"); IM={}; FU={}; IX={}
def inv(fr):
    """hourly rate -> 8h premium P (scale 0.5, clamp 5 bp, base 1 bp); None = inside the clamp"""
    F=fr*8/0.5
    if abs(fr-6.25e-6)<2e-7: return None
    return F+0.0005 if F>0.0001 else F-0.0005
for s in CH:
    IM[s]=np.array([[x if x is not None else np.nan for x in r] for r in ld(f"imp_{s}.json.gz")],float)   # ts,bb,ba,vb1000,va1000,depth bid $,depth ask $
    FU[s]={round(t/H)*H:r for t,r in ld(f"ph_{s}.json.gz")["funding"]}
    a=IM[s]; o={}; prev=None
    for w1,fr in sorted(FU[s].items()):
        w=w1-H; i,j=np.searchsorted(a[:,0],[w,w1]); b=a[i:j]; b=b[~np.isnan(b[:,3])&~np.isnan(b[:,4])]
        if len(b)<30: prev=None; continue
        first=b[:,0]<w+LAG
        ipd=lambda I,q: (np.maximum(q[:,3]-I,0)-np.maximum(I-q[:,4],0))/I
        def P(I): 
            v=ipd(I,b) if prev is None else np.concatenate([ipd(prev,b[first]),ipd(I,b[~first])]); return v.mean()
        p=inv(fr)
        lo,hi=np.nanmin(b[:,3])*0.8,np.nanmax(b[:,4])*1.25
        if p is None:
            # inside the clamp: P between -4 bp and +6 bp -> middle of the band
            t=[-0.0004,0.0006]
        else: t=[p]
        res=[]
        for q in t:
            l,h=lo,hi
            for _ in range(45):
                m=(l+h)/2
                if P(m)>q: l=m
                else: h=m
            res.append((l+h)/2)
        o[w]=(float(np.mean(res)),p is None); prev=o[w][0]
    IX[s]=o
def idx_at(s,t,mode="live"):
    """index a trader sees at time t: new print ~3.3 min after the hour; 'prev' = one hour older (his rule)"""
    w=int((t-LAG)//H*H); 
    if mode=="prev": w=int(t//H*H)-H
    r=IX[s].get(w); return r[0] if r else None
def run(s,x,delay=240000,hold=48,fee=0.00025,mode="live",xin=0.0,exit_delay=None,recheck=False,t0=0,t1=9e15,size_col=(3,4),sides=(1,-1),stop=None):
    a=IM[s]; F=FU[s]; ed=delay if exit_delay is None else exit_delay
    out=[]; pos=None; pend=None; pex=None; last=None; W=None; ix=None; n=len(a)
    for k in range(n):
        ts=a[k,0]
        w=(ts-LAG)//H if mode=="live" else ts//H
        if w!=W: W=w; ix=idx_at(s,ts,mode)
        h=ts//H*H
        if pos is not None and last is not None and h!=last:
            r=F.get(int(h)); 
            if r is not None and h>pos["t"]: pos["f"]-=pos["d"]*r
        last=h
        if ix is None or np.isnan(a[k,3]) or np.isnan(a[k,4]): continue
        vb,va=a[k,3],a[k,4]; mid=(a[k,1]+a[k,2])/2
        if pos is not None:
            pr=mid/ix-1; g=pos["d"]*((vb if pos["d"]>0 else va)/pos["p"]-1); pos["mae"]=min(pos["mae"],g+pos["f"])
            if pex is None:
                why="gap" if pr*pos["d"]>=-xin else ("time" if ts-pos["t"]>=hold*H else ("stop" if stop and g<=-stop else None))
                if why: pex=(ts+ed,why)
            if pex is not None and ts>=pex[0]:
                out.append(dict(s=s,d=pos["d"],t=pos["t"],p=pos["p"],ix=pos["ix"],te=ts,pe=(vb if pos["d"]>0 else va),ixe=ix,why=pex[1],g=g,f=pos["f"],net=g+pos["f"]-2*fee,mae=pos["mae"],dep=pos["dep"],depe=a[k,5] if pos["d"]>0 else a[k,6],spr=pos["spr"])); pos=None; pex=None
            continue
        if ts<t0 or ts>=t1: 
            pend=None; continue
        if pend is not None and ts>=pend[1]:
            d=pend[0]; p=va if d>0 else vb; ok=(not recheck) or (p/ix-1)*d<=-x
            if ok: pos=dict(d=d,t=ts,p=p,ix=ix,f=0.0,mae=0.0,dep=a[k,6] if d>0 else a[k,5],spr=(a[k,2]/a[k,1]-1)*1e4)
            pend=None; continue
        if pend is None:
            if va/ix-1<=-x and 1 in sides: pend=(1,ts+delay)
            elif vb/ix-1>=x and -1 in sides: pend=(-1,ts+delay)
    if pos is not None:
        g=pos["d"]*((vb if pos["d"]>0 else va)/pos["p"]-1); out.append(dict(s=s,d=pos["d"],t=pos["t"],p=pos["p"],ix=pos["ix"],te=ts,pe=(vb if pos["d"]>0 else va),ixe=ix,why="open",g=g,f=pos["f"],net=g+pos["f"]-2*fee,mae=pos["mae"],dep=pos["dep"],depe=np.nan,spr=pos["spr"]))
    return out
def st(v):
    v=np.array(v,float); n=len(v)
    if n==0: return "n 0"
    t=v.mean()/(v.std(ddof=1)/math.sqrt(n)) if n>2 and v.std()>0 else float("nan")
    return f"n {n:3d} mean {100*v.mean():+.2f}% t {t:+.1f} sum {100*v.sum():+.1f}% won {100*(v>0).mean():.0f}% worst {100*v.min():+.1f}%"
