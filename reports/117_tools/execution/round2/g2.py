# ROUND 2 task 2: hazard x value by (gap state, depth) at rung level (v7 family, honest paper, hot regime); plus the v7-family split correct/faulty price
import os, sys, math, pickle
os.chdir('/private/tmp/claude-501/s/439239089489/scratchpad/debate/execution'); sys.path.insert(0,'.')
import numpy as np, pandas as pd
from lib import EV, wstart, T_COMMON, wmean
pd.set_option('display.width',250); pd.set_option('display.max_columns',40)
F=pickle.load(open('fills2.pkl','rb')); E=pickle.load(open('episodes.pkl','rb')); UN=['maker-v7','maker-v7e','maker-v7f']
rng=np.random.default_rng(3)
def cl_diff(d,mask,col):
    d=d[d[col].notna()]; m=mask.reindex(d.index).fillna(False).astype(bool); A,B=d[m],d[~m]
    if len(A)<5 or len(B)<5: return (np.nan,np.nan,np.nan,np.nan)
    WA,WB=A.sz.sum(),B.sz.sum(); mA=(A.sz*A[col]).sum()/WA; mB=(B.sz*B[col]).sum()/WB
    ra=(A.sz*(A[col]-mA)).groupby(A.key).sum()/WA; rb=(B.sz*(B[col]-mB)).groupby(B.key).sum()/WB; r=ra.sub(rb,fill_value=0.0); G=len(r)
    se=math.sqrt((r**2).sum()*G/max(G-1,1)); return (mA-mB,se,(mA-mB)/se if se>0 else np.nan,WA/(WA+WB))
# ---- (0) v7 family: correct vs faulty bot price at the quote (tick-validated subset)
D=pd.read_pickle('round2/fill_flags_full.pkl'); V=D[D.unit.isin(UN)].copy()
print('=== v7 family on ticks: kept MINUS removed (c/sh), TRUE gap vs journal gap; correct-price vs faulty-price quotes')
for nm,d in (('correct price',V[~V.faulty_q]),('faulty price',V[V.faulty_q]),('all',V)):
    print(f'-- {nm}: fills {len(d)} shares {d.sz.sum():.0f} windows {d.key.nunique()} | mean mm30 {wmean(d.mm30.values,d.sz.values):.2f} out {wmean(d.out.values,d.sz.values):.2f}')
    for g,keep in (('G1 journal',d.gap_j>=4),('G1 TRUE',d.gap_t>=4),('G2 journal',d.gap_j.abs()>=4),('G2 TRUE',d.gap_t.abs()>=4)):
        r=[cl_diff(d,keep,c) for c in ('mm30','out','v30c')]
        print(f'   {g:10s} kept {100*r[0][3]:4.1f}% | mm30 {r[0][0]:6.2f} (t {r[0][2]:4.1f}) | out {r[1][0]:6.2f} (t {r[1][2]:4.1f}) | v30 {r[2][0]:6.2f} (t {r[2][2]:4.1f})')
# ---- (1) rung cells
eps=[];fl=[]
for u in UN:
    q=EV[u]['mm_quote'][['t','key','side','rung','p','bb','ba']].copy(); q['rung']=q.rung.astype(int)
    ep=E[u].merge(q.rename(columns={'t':'tq'}),on=['tq','key','side','rung'],how='left'); ep['unit']=u; eps.append(ep)
    f=F[u]; f=f[f.depth.notna()&f.p_q.notna()&f.bb_q.notna()&f.ba_q.notna()].copy(); f['unit']=u; fl.append(f)
EP=pd.concat(eps,ignore_index=True); FL=pd.concat(fl,ignore_index=True)
EP=EP[EP.p.notna()&EP.bb.notna()&EP.ba.notna()].copy(); EP['gap']=(EP.p-(EP.bb+EP.ba)/2)*100; EP['dc']=EP.depth*100; EP['hrs']=EP.dur/3600
FL['gap']=(FL.p_q-(FL.bb_q+FL.ba_q)/2)*100; FL['dc']=FL.depth*100; FL['sz']=FL['size']; FL['mm30']=FL.v30m*100; FL['out']=FL.pnl_sh*100; FL['v30c']=FL.v30*100
FL=FL[FL.has_out]
def st(g): return np.where(g>=4,'A cheap(gap>=+4)',np.where(g<=-4,'C rich(gap<=-4)','B neutral'))
def db(d): return np.where(d<3.5,'d<3.5',np.where(d<5.5,'3.5-5.5','>5.5'))
EP['st']=st(EP.gap.values); EP['db']=db(EP.dc.values); FL['st']=st(FL.gap.values); FL['db']=db(FL.dc.values)
EP['win']=EP.key; FL['win']=FL.key
print('\n=== rung cells (v7+v7e+v7f pooled, all history): quotes/episodes, rest-hours, hazard, value per share, EV per rest-hour')
rows=[]
for s in sorted(EP.st.unique()):
    for d_ in ('d<3.5','3.5-5.5','>5.5'):
        e=EP[(EP.st==s)&(EP.db==d_)]; f=FL[(FL.st==s)&(FL.db==d_)]
        if len(e)==0: continue
        hrs=e.hrs.sum(); sh=e.shares_filled.sum(); haz=sh/hrs if hrs>0 else np.nan
        fm=f[f.mm30.notna()]; mm=wmean(fm.mm30.values,fm.sz.values) if len(fm) else np.nan; ou=wmean(f.out.values,f.sz.values) if len(f) else np.nan; v3=wmean(f.v30c.values,f.sz.values) if len(f) else np.nan
        rows.append(dict(state=s,depth=d_,episodes=len(e),rest_h=round(hrs,1),fill_shares=round(sh),sh_per_rest_h=round(haz,1),fills=len(f),mm30_c=round(mm,2),out_c=round(ou,2),v30_c=round(v3,2),EVmm_usd_per_rest_h=round(haz*mm/100,3),EVout_usd_per_rest_h=round(haz*ou/100,3)))
CELL=pd.DataFrame(rows); print(CELL.to_string(index=False))
print('share of v7-family rest hours by state:',(EP.groupby('st').hrs.sum()/EP.hrs.sum()).round(3).to_dict())
# ---- bootstrap by window of EV per rest-hour in each cell (mid-marked and outcome)
keys=EP.key.unique(); idx={k:i for i,k in enumerate(keys)}
cells=[(s,d_) for s in sorted(EP.st.unique()) for d_ in ('d<3.5','3.5-5.5','>5.5')]
def cellsums(df,valcol=None):
    out=np.zeros((len(keys),len(cells)))
    for j,(s,d_) in enumerate(cells):
        x=df[(df.st==s)&(df.db==d_)]
        if valcol is None: g=x.groupby('key').hrs.sum()
        elif valcol=='sh': g=x.groupby('key').shares_filled.sum()
        else: g=x.groupby('key')[valcol].sum()
        for k,v in g.items(): out[idx[k],j]=v
    return out
H=cellsums(EP); SH=cellsums(EP,'sh')
FL['vmm']=FL.sz*FL.mm30/100; FL['vout']=FL.sz*FL.out/100; FL['szmm']=FL.sz*FL.mm30.notna(); FL['hrs']=0
FL=FL[FL.key.isin(idx)]
VM=cellsums(FL,'vmm'); VO=cellsums(FL,'vout'); SZ=cellsums(FL,'szmm'); SZA=cellsums(FL,'sz')
nW=len(keys); B=400; res_mm=np.zeros((B,len(cells))); res_out=np.zeros((B,len(cells)))
for b in range(B):
    ii=rng.integers(0,nW,nW); h=H[ii].sum(0); 
    with np.errstate(all='ignore'):
        res_mm[b]=np.where(h>0,VM[ii].sum(0)/h,np.nan); res_out[b]=np.where(h>0,VO[ii].sum(0)/h,np.nan)
print('\nEV per rest-hour ($), bootstrap by window (400): [cell: mid-marked mean (95% CI) | outcome mean (95% CI)]')
h0=H.sum(0)
for j,(s,d_) in enumerate(cells):
    if h0[j]<=0: continue
    a=np.nanquantile(res_mm[:,j],[.025,.975]); o=np.nanquantile(res_out[:,j],[.025,.975])
    print(f'  {s:18s} {d_:8s} rest_h {h0[j]:6.1f}  mid {VM[:,j].sum()/h0[j]:7.3f} ({a[0]:6.3f},{a[1]:6.3f}) | outcome {VO[:,j].sum()/h0[j]:7.3f} ({o[0]:6.3f},{o[1]:6.3f})')
# ---- gate scenarios: $ per observed hour of the v7 family units (each unit on its own windows), with holdouts
print('\n=== gate scenarios, total value of the kept cells / observed hours (all 3 units pooled, $ per observed hour); halves = alternating 5-min windows; days = 3 Dec / 4 Dec')
obs=EP.groupby('unit').key.nunique()*300/3600; print('observed hours per unit (windows with quotes x 5 min):',obs.round(1).to_dict())
def scen(mask_e,mask_f,sel_key=None):
    e=EP[mask_e]; f=FL[mask_f]
    if sel_key is not None: e=e[e.key.isin(sel_key)]; f=f[f.key.isin(sel_key)]
    nk=EP[EP.key.isin(sel_key)].groupby('unit').key.nunique().sum() if sel_key is not None else EP.groupby('unit').key.nunique().sum()
    h=nk*300/3600
    fm=f[f.mm30.notna()]
    return (fm.sz*fm.mm30/100).sum()/h, (f.sz*f.out/100).sum()/h, (f.sz*f.v30c/100).sum()/h, f.sz.sum()/h
alln=pd.Series(True,index=EP.index); allf=pd.Series(True,index=FL.index)
par=lambda ks:[k for k in ks if (wstart(k)//300)%2==0]; par1=lambda ks:[k for k in ks if (wstart(k)//300)%2==1]
day3=[k for k in keys if wstart(k)<1796342400]; day4=[k for k in keys if wstart(k)>=1796342400]
gates={'all (v7 rule)':(alln,allf),'G1 gap>=4':(EP.gap>=4,FL.gap>=4),'G2 |gap|>=4':(EP.gap.abs()>=4,FL.gap.abs()>=4),'G1 gap>=3':(EP.gap>=3,FL.gap>=3),'G1 gap>=6':(EP.gap>=6,FL.gap>=6)}
print(f'{"gate":14s} | all: mid$/h out$/h v30$/h sh/h | alt A (mid, out) | alt B (mid, out) | 3 Dec (mid, out) | 4 Dec (mid, out)')
for nm,(me,mf) in gates.items():
    a=scen(me,mf); h0_=scen(me,mf,par(keys)); h1_=scen(me,mf,par1(keys)); d3=scen(me,mf,day3); d4=scen(me,mf,day4)
    print(f'{nm:14s} | {a[0]:6.2f} {a[1]:6.2f} {a[2]:6.2f} {a[3]:6.1f} | {h0_[0]:6.2f} {h0_[1]:6.2f} | {h1_[0]:6.2f} {h1_[1]:6.2f} | {d3[0]:6.2f} {d3[1]:6.2f} | {d4[0]:6.2f} {d4[1]:6.2f}')
# ---- value slope on depth inside each state (window-clustered WLS)
def wls(df,y,x):
    d=df[df[y].notna()&df[x].notna()]; X=np.column_stack([np.ones(len(d)),d[x].values]); yy=d[y].values; w=d.sz.values
    b=np.linalg.solve(X.T@(w[:,None]*X),X.T@(w*yy)); r=yy-X@b; g=pd.DataFrame(X*(w*r)[:,None]).groupby(d.key.values).sum().values
    br=np.linalg.inv(X.T@(w[:,None]*X)); Vv=br@(g.T@g)@br; return b[1],math.sqrt(Vv[1,1]),len(d),int(d.key.nunique())
print('\nvalue per share vs quote depth (c per +1 c), by gap state (pooled v7 family fills):')
for s in sorted(FL.st.unique()):
    d=FL[FL.st==s]
    print(f'  {s:18s} fills {len(d):4d} | mm30 slope %6.2f (se %.2f) | out slope %6.2f (se %.2f) | v30 slope %6.2f (se %.2f)'%(*wls(d,'mm30','dc')[:2],*wls(d,'out','dc')[:2],*wls(d,'v30c','dc')[:2]))
# hazard decay by state
print('hazard decay per +1 c of depth by state (Poisson on episodes, shares/5 per rest-hour):')
def pois(y,X,off):
    b=np.zeros(X.shape[1]); b[0]=math.log(max(1e-9,y.sum()/np.exp(off).sum()))
    for _ in range(60):
        mu=np.exp(X@b+off); g=X.T@(y-mu); Hh=X.T@(X*mu[:,None]); s_=np.linalg.solve(Hh,g); b+=s_
        if np.abs(s_).max()<1e-9: break
    mu=np.exp(X@b+off); return b,np.linalg.inv(Hh)
for s in sorted(EP.st.unique()):
    e=EP[(EP.st==s)&(EP.hrs>0)]; y=(e.shares_filled/5).values; X=np.column_stack([np.ones(len(e)),e.dc.values]); b,cv=pois(y,X,np.log(np.maximum(e.hrs.values,1e-9)))
    mu=np.exp(X@b+np.log(np.maximum(e.hrs.values,1e-9))); sc=X*(y-mu)[:,None]; g=pd.DataFrame(sc).groupby(e.key.values).sum().values; Vr=cv@(g.T@g)@cv
    print(f'  {s:18s} episodes {len(e):5d} fills {int(y.sum()):4d}: decay x{math.exp(b[1]):.2f} (95% CI x{math.exp(b[1]-1.96*math.sqrt(Vr[1,1])):.2f}..x{math.exp(b[1]+1.96*math.sqrt(Vr[1,1])):.2f}), hazard at 3 c {5*math.exp(b[0]+3*b[1]):.0f} / 5 c {5*math.exp(b[0]+5*b[1]):.0f} / 7 c {5*math.exp(b[0]+7*b[1]):.0f} sh per rest-h')
