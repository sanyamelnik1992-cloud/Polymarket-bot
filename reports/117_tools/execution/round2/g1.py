# ROUND 2 task 1: the gap gate recomputed with the TRUE Binance price (ticks), kept-minus-removed on correct-price vs faulty-price fills
import os, sys, math, pickle, glob
os.chdir('/private/tmp/claude-501/s/439239089489/scratchpad/debate/execution'); sys.path.insert(0,'.')
import numpy as np, pandas as pd
from scipy.stats import norm
from tk import load_ticks, S_at
from lib import EV, wstart, T_COMMON, wmean
pd.set_option('display.width',250); pd.set_option('display.max_columns',40)
F=pickle.load(open('fills2.pkl','rb')); tt,pp,qq,mm=load_ticks()
print('ticks',len(tt),pd.to_datetime(tt[0],unit='s'),pd.to_datetime(tt[-1],unit='s'))
def tick_ok(t):                      # a tick within 2 s before and 2 s after t (no download gap)
    i=np.searchsorted(tt,t,side='right')-1; i=np.clip(i,0,len(tt)-2)
    return (t-tt[i]<2.0)&(tt[i+1]-t<3.0)&(t>tt[0])&(t<tt[-1])
DEL=0.15
def calibK(u):
    fv=EV[u]['fv']; fv=fv[fv.p.between(0.05,0.95)]; sg=EV[u]['sigma']; sgt=sg.t.values; sgv=sg.sg.values; out={}
    for key,g in fv.groupby('key'):
        ts=g.t.values; ok=tick_ok(ts)
        if ok.sum()<6: continue
        w=wstart(key); ts=ts[ok]; p=g.p.values[ok]
        i=np.clip(np.searchsorted(sgt,ts,side='right')-1,0,len(sgv)-1); sig=sgv[i]*1e-4; tau=np.maximum(w+238-ts,1.0)
        z=norm.ppf(p); m=np.abs(z)>0.15
        if m.sum()<6: continue
        out[key]=float(np.median(S_at(tt,pp,ts[m]-DEL)/np.exp(z[m]*sig[m]*np.sqrt(tau[m]+19.5))))
    return out
rows=[]
for u in ['maker-v7','maker-v7e','maker-v7f','maker-v2h','maker-v3h']:
    f=F[u]; f=f[f.has_out&f.tq.notna()&f.rel_q.notna()&f.p_q.notna()&f.bb_q.notna()&f.ba_q.notna()&f.v30m.notna()].copy()
    if len(f)==0: continue
    Kw=calibK(u); sg=EV[u]['sigma']; sgt=sg.t.values; sgv=sg.sg.values
    f['Kw']=f.key.map(Kw); f=f[f.Kw.notna()]
    f['w']=f.key.map(wstart); f['td']=f.w+f.rel_q
    f=f[tick_ok(f.td.values)&tick_ok(f.t.values)]
    if len(f)==0: continue
    for tag,tcol in (('q','td'),('f','t')):
        t=f[tcol].values; i=np.clip(np.searchsorted(sgt,t,side='right')-1,0,len(sgv)-1); sig=sgv[i]*1e-4; tau=np.maximum(f.w.values+238-t,0.0)
        S=S_at(tt,pp,t-DEL); z_t=np.log(S/f.Kw.values)/(sig*np.sqrt(tau+19.5)); pu_t=norm.cdf(z_t)
        pj=(f.p_q.values if tag=='q' else f.p.values); pj_u=np.where(f.side.values=='U',pj,1-pj); pj_u=np.clip(pj_u,1e-4,1-1e-4)
        Sb=f.Kw.values*np.exp(norm.ppf(pj_u)*sig*np.sqrt(tau+19.5))
        f['dS_'+tag]=1e4*np.log(Sb/S)
        f['pt_'+tag]=np.where(f.side.values=='U',pu_t,1-pu_t)
    f['mid_q']=(f.bb_q+f.ba_q)/2
    f['gap_j']=(f.p_q-f.mid_q)*100; f['gap_t']=(f.pt_q-f.mid_q)*100
    f['unit']=u; rows.append(f)
D=pd.concat(rows,ignore_index=True)
D['faulty_q']=D.dS_q.abs()>0.5; D['faulty_f']=D.dS_f.abs()>0.5
D['hon']=True; D['mm30']=D.v30m*100; D['out']=D.pnl_sh*100; D['v30c']=D.v30*100; D['sz']=D['size']
D.to_pickle('round2/fill_flags_full.pkl')
D[['unit','key','side','price','size','t','td','dS_q','dS_f','faulty_q','faulty_f','gap_j','gap_t','mm30','out','v30c']].to_pickle('round2/fill_flags.pkl')
print('fills with ticks at quote time AND fill time:',len(D),'shares',round(D.sz.sum()),'windows',D.key.nunique(),'| faulty at quote %.1f%% of shares, at fill %.1f%%'%(100*(D.sz*D.faulty_q).sum()/D.sz.sum(),100*(D.sz*D.faulty_f).sum()/D.sz.sum()))
print(D.groupby('unit').apply(lambda d: pd.Series(dict(fills=len(d),shares=d.sz.sum(),windows=d.key.nunique(),faulty_q_pct=100*(d.sz*d.faulty_q).sum()/d.sz.sum(),faulty_f_pct=100*(d.sz*d.faulty_f).sum()/d.sz.sum())),include_groups=False).round(1).to_string())
def cl_diff(d,mask,col):
    d=d[d[col].notna()]; m=mask.reindex(d.index).fillna(False).astype(bool); A,B=d[m],d[~m]
    if len(A)<5 or len(B)<5: return (np.nan,np.nan,np.nan,np.nan)
    WA,WB=A.sz.sum(),B.sz.sum(); mA=(A.sz*A[col]).sum()/WA; mB=(B.sz*B[col]).sum()/WB
    ra=(A.sz*(A[col]-mA)).groupby(A.key).sum()/WA; rb=(B.sz*(B[col]-mB)).groupby(B.key).sum()/WB; r=ra.sub(rb,fill_value=0.0); G=len(r)
    se=math.sqrt((r**2).sum()*G/max(G-1,1)); return (mA-mB,se,(mA-mB)/se if se>0 else np.nan,WA/(WA+WB))
def show(name,d):
    out=[]
    for gname,keep in (('G1(4) journal gap',d.gap_j>=4),('G2(4) journal gap',d.gap_j.abs()>=4),('G1(4) TRUE gap',d.gap_t>=4),('G2(4) TRUE gap',d.gap_t.abs()>=4)):
        cols=[]
        for c in ('mm30','out','v30c'):
            a=cl_diff(d,keep,c); cols.append(f'{c} {a[0]:6.2f} (t {a[2]:5.1f})')
        k=cl_diff(d,keep,'mm30')[3]
        out.append(f'   {gname:19s} kept {100*k:4.1f}% sh | '+' | '.join(cols))
    print(f'-- {name}: fills {len(d)}, shares {d.sz.sum():.0f}, windows {d.key.nunique()}, mean mm30 {wmean(d.mm30.values,d.sz.values):.2f}, outcome {wmean(d.out.values,d.sz.values):.2f}, v30 {wmean(d.v30c.values,d.sz.values):.2f}'); print('\n'.join(out))
print('\n===== kept MINUS removed (c/sh), window-clustered; mm30 = mid of the bought token 30 s later minus price; out = settle - price')
show('ALL fills in ticks (pooled HON units)',D)
show('correct bot price at the QUOTE (|dS|<=0.5 bp)',D[~D.faulty_q])
show('faulty bot price at the QUOTE',D[D.faulty_q])
show('correct at quote AND at fill',D[~D.faulty_q&~D.faulty_f])
show('v7 family only (v7,v7e,v7f), correct at quote',D[D.unit.isin(['maker-v7','maker-v7e','maker-v7f'])&~D.faulty_q])
show('v2h+v3h only, correct at quote',D[D.unit.isin(['maker-v2h','maker-v3h'])&~D.faulty_q])
# does a faulty bot price create false gaps?
f=D[D.faulty_q]; print('\nfaulty quotes: gate flips (shares): gap_j>=4 but gap_t<4: %.2f ; gap_j<4 but gap_t>=4: %.2f ; |gap_j|>=4 but |gap_t|<4: %.2f ; reverse: %.2f ; corr(gap_j,gap_t) %.2f (correct quotes %.2f)'%(
  (f.sz*((f.gap_j>=4)&(f.gap_t<4))).sum()/f.sz.sum(),(f.sz*((f.gap_j<4)&(f.gap_t>=4))).sum()/f.sz.sum(),(f.sz*((f.gap_j.abs()>=4)&(f.gap_t.abs()<4))).sum()/f.sz.sum(),(f.sz*((f.gap_j.abs()<4)&(f.gap_t.abs()>=4))).sum()/f.sz.sum(),f.gap_j.corr(f.gap_t),D[~D.faulty_q].gap_j.corr(D[~D.faulty_q].gap_t)))
# threshold curve on the correct-price fills
print('\nthreshold curve (correct price at quote), kept-minus-removed mm30 / out, G1 and G2, true gap:')
c=D[~D.faulty_q]
for th in (2,3,4,5,6,8):
    g1=[cl_diff(c,c.gap_t>=th,x) for x in ('mm30','out')]; g2=[cl_diff(c,c.gap_t.abs()>=th,x) for x in ('mm30','out')]
    print(f'  th {th}: G1 kept {100*g1[0][3]:4.1f}% mm30 {g1[0][0]:6.2f} (t {g1[0][2]:4.1f}) out {g1[1][0]:6.2f} (t {g1[1][2]:4.1f}) | G2 kept {100*g2[0][3]:4.1f}% mm30 {g2[0][0]:6.2f} (t {g2[0][2]:4.1f}) out {g2[1][0]:6.2f} (t {g2[1][2]:4.1f})')
