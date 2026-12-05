from h import *
import numpy as np
exec(open('final2.py').read().split("qw=pickle")[0].split("def wls_cl")[1].join(["def wls_cl",""]) ) if False else None
def wls_cl(d,y,xs):
    d=d.dropna(subset=[y]+xs); X=np.column_stack([np.ones(len(d))]+[d[x].values for x in xs]); w=d['size'].values; Y=d[y].values
    W=np.sqrt(w); b=np.linalg.lstsq(X*W[:,None],Y*W,rcond=None)[0]; r=(Y-X@b)*W; A=np.linalg.pinv((X*W[:,None]).T@(X*W[:,None]))
    cl=pd.factorize(d['key'])[0]; G=cl.max()+1; sc=np.zeros((G,X.shape[1])); np.add.at(sc,cl,(X*W[:,None])*r[:,None]); M=sc.T@sc*G/(G-1)
    V=A@M@A; se=np.sqrt(np.diag(V)); return b,se,len(d),G
print('### sigma decay of the gap effect, per FEED: spot-feed units (v2h, v2) vs futures-feed ladder (v7)  [G1(4) kept-minus-removed drift30, c]')
for nm,d in (('v2h (spot)',rows[rows.unit=='v2h']),('v7 (futures)',rows[rows.unit=='v7']),('v2 plain hot (spot)',rows[(rows.unit=='v2')&(rows.hot==True)])):
    d=d[d.gapb.notna()].copy()
    out=[]
    for lab,lo,hi in (('1.3-2.3',1.3,2.3),('>=2.3',2.3,99)):
        x=d[(d.sig_tool>=lo)&(d.sig_tool<hi)]; keep=x.gapb>=4; r=cl_diff(x,keep,'drift30'); r2=cl_diff(x,keep,'out')
        out.append(f'sigma {lab}: drift {r[0]:+5.2f} (t{r[2]:+4.1f}, kept {x[keep].key.nunique()}w) out {r2[0]:+6.2f} (t{r2[2]:+4.1f})')
    dd=d.copy(); dd['gp']=dd.gapb.clip(lower=0,upper=12); dd['z']=np.log(dd.sig_tool.clip(lower=0.3)/1.3); dd['gz']=dd.gp*dd.z; dd['y']=dd.drift30*100
    b,s,n,G=wls_cl(dd,'y',['gp','z','gz'])
    print(f' {nm:20s} '+' | '.join(out)+f' | interaction gp*z {b[3]:+5.2f} (t{b[3]/s[3]:+4.1f})')
print('\n### effect sizes in c per 1 c of gap (continuous, controls as before) for the pooled paper evidence on OUTCOME: V2 calm period + HON2')
