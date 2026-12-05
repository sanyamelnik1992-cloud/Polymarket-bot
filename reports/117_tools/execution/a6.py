import numpy as np, pandas as pd, math
z=np.load('ticks/d3.npz'); t=z['t']/1000.0; p=z['p']; q=z['q']; m=z['m']
step=0.1; t0=math.floor(t[0]); n=int((t[-1]-t0)/step)
grid=t0+step*np.arange(n)
idx=np.searchsorted(t,grid,side='right')-1; S=p[np.clip(idx,0,len(p)-1)]
# signed taker volume per bin: taker buy (m==0) +q, taker sell (m==1) -q
b=((t-t0)/step).astype(int); b=np.clip(b,0,n-1)
sv=np.bincount(b,weights=np.where(m==0,q,-q),minlength=n)[:n]; av=np.bincount(b,weights=q,minlength=n)[:n]
lr=np.log(S)*1e4
# rolling 30-min sigma of 1 s returns (bp per sqrt s)
r1=np.zeros(n); r1[10:]=lr[10:]-lr[:-10]
cs=np.cumsum(r1**2); W=18000
sig=np.full(n,np.nan); sig[W:]=np.sqrt((cs[W:]-cs[:-W])/W)  # bp per sqrt(s) approx (overlapping 1s returns -> variance per second)
print('day sigma bp/sqrt(s): median',np.nanmedian(sig),'p10',np.nanquantile(sig,.1),'p90',np.nanquantile(sig,.9))
H={2:0.2,5:0.5,7:0.7,10:1.0}
def fut(h): 
    out=np.full(n,np.nan); out[:-h]=lr[h:]-lr[:-h]; return out
def past(k):
    out=np.full(n,np.nan); out[k:]=lr[k:]-lr[:-k]; return out
cum_sv=np.cumsum(sv); cum_av=np.cumsum(av)
def ofi(k):
    out=np.full(n,np.nan); out[k:]=(cum_sv[k:]-cum_sv[:-k]); a=(cum_av[k:]-cum_av[:-k]); out[k:]=np.where(a>0,out[k:]/a,0.0); return out   # in [-1,1]
ok=np.isfinite(sig)
print('=== micro-momentum: after a past k-bin move of a sigma-units (a = |r|/(sig*sqrt(k*0.1))), the CONTINUATION of the next h (same sign), in bp and in units of sigma*sqrt(h)')
rows=[]
for k in (1,2,3,5):
    rp=past(k); sk=sig*math.sqrt(k*step)
    for a in (1.0,2.0,3.0):
        for hk,h in ((5,0.5),(7,0.7),(10,1.0)):
            rf=fut(hk); sel=ok&np.isfinite(rp)&np.isfinite(rf)&(np.abs(rp)>=a*sk)
            # thin: take at most one event per 1 s to limit overlap
            ii=np.where(sel)[0]; 
            if len(ii)<50: continue
            sgn=np.sign(rp[ii]); cont=sgn*rf[ii]; sh=sig[ii]*math.sqrt(h)
            base=np.where(ok&np.isfinite(rf))[0]; 
            rows.append(dict(past_ms=k*100,a_sigma=a,fut_s=h,n=len(ii),per_hour=round(len(ii)/ (n*step/3600),1),mean_cont_bp=round(cont.mean(),2),mean_cont_in_sig=round((cont/sh).mean(),3),P_cont_gt_1sig=round((cont>=sh).mean(),3),P_cont_lt_m1sig=round((cont<=-sh).mean(),3),P_base_gt_1sig=round(0.5*(np.abs(rf[base])>=sig[base]*math.sqrt(h)).mean(),3)))
print(pd.DataFrame(rows).to_string(index=False))
print('=== order-flow imbalance (signed taker volume share over last k bins) vs future return over the next 0.7 s, conditioned or not on a past move')
rows=[]
rf=fut(7)
for k in (2,5,10):
    o=ofi(k); rp=past(k); sk=sig*math.sqrt(k*step)
    for thr in (0.5,0.8):
        for cond in ('any','move<1sig'):
            sel=ok&np.isfinite(o)&np.isfinite(rf)&(np.abs(o)>=thr)
            if cond!='any': sel&=(np.abs(rp)<sk)
            ii=np.where(sel)[0]
            if len(ii)<100: continue
            cont=np.sign(o[ii])*rf[ii]; sh=sig[ii]*math.sqrt(0.7)
            rows.append(dict(ofi_ms=k*100,thr=thr,cond=cond,n=len(ii),mean_cont_bp=round(cont.mean(),3),mean_cont_in_sig=round((cont/sh).mean(),3),P_cont_gt_1sig=round((cont>=sh).mean(),3),P_cont_lt_m1sig=round((cont<=-sh).mean(),3)))
print(pd.DataFrame(rows).to_string(index=False))
print('=== jump anatomy: events = 2 s move >= 3 sigma_2s (first threshold crossing, 5 s refractory); share of the final 2 s move done by time since the 0.5-sigma_1s mark')
r2=past(20); big=np.where(ok&(np.abs(r2)>=3*sig*math.sqrt(2.0)))[0]
ev=[];last=-999
for i in big:
    if i-last>=50: ev.append(i)
    last=i
print('jump events',len(ev),'per hour',round(len(ev)/(n*step/3600),2))
prof=[]
for i in ev:
    s=np.sign(r2[i]); j0=i-20
    # onset = last bin before i where move from j0 is below 0.5*sigma*sqrt(0.1s)...: use first time in [j0,i] where s*(lr-lr[j0])>=0.5*sig*sqrt(1.0)
    path=s*(lr[j0:i+1]-lr[j0]); thr=0.5*sig[i]
    k=np.argmax(path>=thr) if (path>=thr).any() else 20
    on=j0+k
    tot=s*(lr[min(n-1,i+10)]-lr[j0])      # move up to 1 s after detection
    prof.append(((i-on)*step, path[-1]/max(1e-9,abs(r2[i]))*0+ (s*(lr[on]-lr[j0])), s*(lr[min(n-1,on+3)]-lr[on]), s*(lr[min(n-1,on+5)]-lr[on]), s*(lr[min(n-1,on+7)]-lr[on]), s*(lr[min(n-1,on+10)]-lr[on]), sig[i]))
pr=np.array(prof); 
print('time from 0.5-sigma onset to the 3-sigma_2s mark (s): quantiles 10/25/50/75/90',np.round(np.quantile(pr[:,0],[.1,.25,.5,.75,.9]),2))
for j,nm in ((2,'+0.3 s'),(3,'+0.5 s'),(4,'+0.7 s'),(5,'+1.0 s')):
    print('after onset',nm,': further move in the same direction, bp: mean',round(pr[:,j].mean(),2),'median',round(np.median(pr[:,j]),2),' in units of sigma_1s:',round((pr[:,j]/pr[:,6]).mean(),2))
