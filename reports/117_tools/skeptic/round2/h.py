import numpy as np, pandas as pd, math
rows=pd.read_pickle('/private/tmp/claude-501/s/439239089489/scratchpad/debate/skeptic/round2/rows.pkl')
rows['hot']=rows['sig_tool']>=1.3
rows['gapb']=rows['gap_tool']
def cl_mean(d,col):
    d=d[d[col].notna()]
    if len(d)==0: return (np.nan,np.nan,0,0)
    W=d['size'].sum(); m=(d['size']*d[col]).sum()/W; r=(d['size']*(d[col]-m)).groupby(d['key']).sum(); G=len(r)
    return (100*m,100*math.sqrt((r**2).sum())/W,G,W)
def cl_diff(d,mask,col):
    d=d[d[col].notna()]; m=mask.reindex(d.index).fillna(False).astype(bool); A=d[m]; B=d[~m]
    if len(A)==0 or len(B)==0: return (np.nan,np.nan,np.nan)
    WA,WB=A['size'].sum(),B['size'].sum(); mA=(A['size']*A[col]).sum()/WA; mB=(B['size']*B[col]).sum()/WB
    ua=(A['size']*(A[col]-mA)).groupby(A['key']).sum()/WA; ub=(B['size']*(B[col]-mB)).groupby(B['key']).sum()/WB
    u=ua.sub(ub,fill_value=0.0); se=math.sqrt((u**2).sum()); return (100*(mA-mB),100*se,(mA-mB)/se if se>0 else np.nan)
def samples():
    r=rows[rows['gapb'].notna()]
    S={}
    S['HON2 (v2h+v7)']=r[r.unit.isin(['v2h','v7'])]
    S['HONall']=r[r.unit.isin(['v2h','v3h','v7','v7e','v7f'])]
    v2=r[r.unit=='v2']; S['V2calm']=v2[v2.hot==False]; S['V2hot']=v2[v2.hot==True]
    S['LIVE']=r[r.unit=='live']
    return S
