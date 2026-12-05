"""Fair-value move exposure per product: how often does the bot's fair value move more than d cents in 1 s (and 3 s), by time left."""
import os, sys, math
import numpy as np
from scipy.stats import norm
B=np.load('/Users/maksym/Projects/Polymarket-strategy/research-2026-12-03/work/bn1s.npz'); px=B['BTCUSDT'].astype(float); t0=int(B['t0'])
lp=np.log(px)
sq=np.full(len(px),np.nan); sq[10:]=(lp[10:]-lp[:-10])**2
sig=np.full(len(px),np.nan)
for c in range(10):
    idx=np.arange(c,len(px),10); v=np.where(np.isnan(sq[idx]),0.0,sq[idx]); cs=np.cumsum(v); roll=cs.copy(); roll[360:]=cs[360:]-cs[:-360]
    sig[idx[360:]]=np.sqrt(roll[360:]/3600.0)
# jump stats from 1 s returns
r1=np.diff(lp)*1e4
print('Binance 1-s return bp: rms %.2f  P(|r|>1) %.4f P(>2) %.4f P(>3) %.4f P(>5) %.5f  per hour: >2bp %.1f >3bp %.1f >5bp %.2f'%(np.nanstd(r1),np.mean(abs(r1)>1),np.mean(abs(r1)>2),np.mean(abs(r1)>3),np.mean(abs(r1)>5),3600*np.mean(abs(r1)>2),3600*np.mean(abs(r1)>3),3600*np.mean(abs(r1)>5)))
print('sigma (bp per sqrt s) quantiles 10/50/90:', np.nanpercentile(sig[3700:]*1e4,[10,50,90]).round(2))
def starts(dur):
    base=1796083200  # 2026-12-01 00:00 UTC
    lo=t0+3700; hi=t0+len(px)-dur-5
    if dur==14400: return [s for s in range(base-86400, base+3*86400, 3600) if (s%86400)//3600 in (1,5,9,13,17,21) and lo<=s<=hi]
    return [s for s in range((lo//dur+1)*dur, hi, dur)]
def run(dur, name, quote_from=20, tail=10):
    rows=[]
    for st in starts(dur):
        a=px[st-62-t0: st-2-t0]; K=a.mean()
        end_tw=st+dur-62
        ts=np.arange(st+quote_from, end_tw-tail-3)
        idx=ts-t0-1
        s=sig[idx]; tau0=end_tw-ts
        z=np.log(px[idx]/K)/(s*np.sqrt(tau0+19.5)); p=norm.cdf(z)
        z1=np.log(px[idx+1]/K)/(s*np.sqrt(tau0-1+19.5)); p1=norm.cdf(z1)
        z3=np.log(px[idx+3]/K)/(s*np.sqrt(tau0-3+19.5)); p3=norm.cdf(z3)
        rows.append(np.column_stack([ts-st, tau0, p, p1-p, p3-p, s*1e4, z]))
    R=np.vstack(rows); R=R[np.isfinite(R).all(axis=1)]
    return R
print('\nproduct | windows | frac time within 0.1 of 0.5 | E|dp1| c | P(|dp1|>1c) | >2c | >3c | >5c | stale cost per rung-hour (c) at depth 2/3/5 (bids, 1-s exposure) | bn sigma')
res={}
for dur,name in [(300,'5m'),(900,'15m'),(3600,'1h'),(14400,'4h')]:
    R=run(dur,name); res[name]=R
    p=R[:,2]; d1=R[:,3]*100; n=len(R); near=np.abs(p-0.5)<0.2
    cost=lambda d: 3600*np.mean(np.maximum(0,-d1-d))   # c per rung-hour if every 1-s adverse move beyond depth d were filled stale
    print(f'{name:4s} | {len(starts(dur))} | near-50% {near.mean():.2f} | {np.mean(abs(d1)):.2f} | {np.mean(abs(d1)>1):.4f} | {np.mean(abs(d1)>2):.4f} | {np.mean(abs(d1)>3):.4f} | {np.mean(abs(d1)>5):.4f} | {cost(2):.0f} / {cost(3):.0f} / {cost(5):.0f} | {np.mean(R[:,5]):.2f}')
print('\nnear the money only (0.3<p<0.7): per-second exposure of a 5-share bid, by time left (s) -- sens = E|dp1| in cents')
for name in ['5m','15m','1h','4h']:
    R=res[name]; p=R[:,2]; m=(p>0.3)&(p<0.7)
    out=[]
    for lo,hi in [(10,30),(30,60),(60,120),(120,240),(240,500),(500,1000),(1000,2000),(2000,4000),(4000,9000),(9000,15000)]:
        mm=m&(R[:,1]>=lo)&(R[:,1]<hi)
        if mm.sum()<500: continue
        d1=R[mm,3]*100
        out.append(f'T[{lo},{hi}) E|dp1|={np.mean(abs(d1)):.2f}c P(<-2c)={np.mean(d1<-2):.4f} P(<-3c)={np.mean(d1<-3):.4f} n={mm.sum()}')
    print(name); print('   '+'\n   '.join(out))
# theory check: sens ~ 0.8*phi(z)/sqrt(T+19.5)*sigma_1s... E|dp1| at z=0
print('\ntheory E|dp1| ~ sqrt(2/pi)*0.399/sqrt(tau0+19.5) *100 c (z=0, sigma cancels because z moves by sigma_1s/(sigma sqrt(tau+19.5)) = 1/sqrt(tau+19.5) per second):')
for tau in [30,60,150,240,450,900,1800,3600,7200]:
    print('  tau0',tau,'-> %.2f c'%(math.sqrt(2/math.pi)*0.3989/math.sqrt(tau+19.5)*100))
