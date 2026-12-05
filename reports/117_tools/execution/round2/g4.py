# v7 family only (futures-feed units): flips of the gate when the bot price was faulty, threshold curve on correct-price fills, holdouts
import os, sys, math
os.chdir('/private/tmp/claude-501/s/439239089489/scratchpad/debate/execution'); sys.path.insert(0,'.')
import numpy as np, pandas as pd
from lib import wstart
D=pd.read_pickle('round2/fill_flags_full.pkl'); V=D[D.unit.isin(['maker-v7','maker-v7e','maker-v7f'])].copy()
def cl_diff(d,mask,col):
    d=d[d[col].notna()]; m=mask.reindex(d.index).fillna(False).astype(bool); A,B=d[m],d[~m]
    if len(A)<5 or len(B)<5: return (np.nan,np.nan,np.nan,np.nan)
    WA,WB=A.sz.sum(),B.sz.sum(); mA=(A.sz*A[col]).sum()/WA; mB=(B.sz*B[col]).sum()/WB
    ra=(A.sz*(A[col]-mA)).groupby(A.key).sum()/WA; rb=(B.sz*B[col]-0).groupby(B.key).sum()/WB if False else (B.sz*(B[col]-mB)).groupby(B.key).sum()/WB
    r=ra.sub(rb,fill_value=0.0); G=len(r); se=math.sqrt((r**2).sum()*G/max(G-1,1)); return (mA-mB,se,(mA-mB)/se if se>0 else np.nan,WA/(WA+WB))
f=V[V.faulty_q]
print('v7 family, FAULTY-price quotes (%d fills, %.0f sh, %.1f%% of v7-family shares): gate flips by share of those shares'%(len(f),f.sz.sum(),100*f.sz.sum()/V.sz.sum()))
print('  gap_j>=4 & gap_t<4: %.2f | gap_j<4 & gap_t>=4: %.2f | |gap_j|>=4 & |gap_t|<4: %.2f | |gap_j|<4 & |gap_t|>=4: %.2f | corr(gap_j,gap_t) %.2f (correct-price quotes: %.2f)'%(
  (f.sz*((f.gap_j>=4)&(f.gap_t<4))).sum()/f.sz.sum(),(f.sz*((f.gap_j<4)&(f.gap_t>=4))).sum()/f.sz.sum(),(f.sz*((f.gap_j.abs()>=4)&(f.gap_t.abs()<4))).sum()/f.sz.sum(),(f.sz*((f.gap_j.abs()<4)&(f.gap_t.abs()>=4))).sum()/f.sz.sum(),f.gap_j.corr(f.gap_t),V[~V.faulty_q].gap_j.corr(V[~V.faulty_q].gap_t)))
c=V[~V.faulty_q]
print('threshold curve, v7 family, correct price, TRUE gap (kept MINUS removed, c/sh):')
for th in (2,3,4,5,6,8):
    g1=[cl_diff(c,c.gap_t>=th,x) for x in ('mm30','out')]; g2=[cl_diff(c,c.gap_t.abs()>=th,x) for x in ('mm30','out')]
    print(f'  th {th}: G1 kept {100*g1[0][3]:4.1f}% mm30 {g1[0][0]:6.2f} (t {g1[0][2]:4.1f}) out {g1[1][0]:6.2f} (t {g1[1][2]:4.1f}) | G2 kept {100*g2[0][3]:4.1f}% mm30 {g2[0][0]:6.2f} (t {g2[0][2]:4.1f}) out {g2[1][0]:6.2f} (t {g2[1][2]:4.1f})')
c=c.assign(half=c.key.map(lambda k:(wstart(k)//300)%2), day=c.key.map(lambda k:3 if wstart(k)<1796342400 else 4))
print('holdouts, v7 family, correct price, TRUE gap, th 4 (kept-minus-removed mm30 / out):')
for nm,sel in (('alt A',c.half==0),('alt B',c.half==1),('3 Dec',c.day==3),('4 Dec',c.day==4),('v7 only',c.unit=='maker-v7'),('v7e+v7f',c.unit.isin(['maker-v7e','maker-v7f']))):
    d=c[sel]; r1=[cl_diff(d,d.gap_t>=4,x) for x in ('mm30','out')]; r2=[cl_diff(d,d.gap_t.abs()>=4,x) for x in ('mm30','out')]
    print(f'  {nm:8s} n_sh {d.sz.sum():5.0f} win {d.key.nunique():3d} | G1 mm30 {r1[0][0]:6.2f} (t {r1[0][2]:4.1f}) out {r1[1][0]:6.2f} (t {r1[1][2]:4.1f}) | G2 mm30 {r2[0][0]:6.2f} (t {r2[0][2]:4.1f}) out {r2[1][0]:6.2f} (t {r2[1][2]:4.1f})')
