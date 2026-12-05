from h import *
import pickle, numpy as np
exec(open('gate2.py').read().split("print('### (5)")[0].split("S=samples()")[1].replace("rng=np.random.default_rng(21)","")) if False else None
def wls_cl(d,y,xs):
    d=d.dropna(subset=[y]+xs); X=np.column_stack([np.ones(len(d))]+[d[x].values for x in xs]); w=d['size'].values; Y=d[y].values
    W=np.sqrt(w); b=np.linalg.lstsq(X*W[:,None],Y*W,rcond=None)[0]; r=(Y-X@b)*W; A=np.linalg.pinv((X*W[:,None]).T@(X*W[:,None]))
    cl=pd.factorize(d['key'])[0]; G=cl.max()+1; sc=np.zeros((G,X.shape[1])); np.add.at(sc,cl,(X*W[:,None])*r[:,None]); M=sc.T@sc*G/(G-1)
    V=A@M@A; se=np.sqrt(np.diag(V)); return b,se,len(d),G
qw=pickle.load(open('qwin.pkl','rb'))
print('### (a) CONTROLS for the post-fill drift (c): drift30 ~ gp + depth_proxy + price + price^2 + sigma_start + rel   (WLS by size, cluster by window; gp = clip(gap,0,12))')
for nm,d in (('HON2',rows[rows.unit.isin(['v2h','v7'])]),('V2 all',rows[rows.unit=='v2']),('V2 calm',rows[(rows.unit=='v2')&(rows.hot==False)]),('V2 hot',rows[(rows.unit=='v2')&(rows.hot==True)]),('LIVE',rows[rows.unit=='live'])):
    d=d[d.gapb.notna()].copy(); d['gp']=d.gapb.clip(lower=0,upper=12); d['dep']=(d.bbmid-d.price)*100; d['pc']=d.price*100; d['p2']=d.pc**2/100; d['sg']=d.sig_tool.fillna(1.0)
    for y in ('drift30','out'):
        dy=d.copy(); dy[y]=dy[y]*100
        b0,s0,n,G=wls_cl(dy,y,['gp']); b,s,n,G=wls_cl(dy,y,['gp','dep','pc','p2','sg','rel'])
        print(f'  {nm:7s} {y:8s} n={n:5d} win={G:4d} gp slope raw {b0[1]:+5.2f} (t{b0[1]/s0[1]:+4.1f}) -> with controls {b[1]:+5.2f} (t{b[1]/s[1]:+4.1f}) ; price coef {b[3]:+5.2f} (t{b[3]/s[3]:+4.1f})')
print('\n### (b) selection checks in HON2 hot: missing mid30, notification lag, price level, by kept (G1) / removed')
d=rows[rows.unit.isin(['v2h','v7'])&rows.gapb.notna()].copy(); keep=d.gapb>=4
for lab,m in (('kept G1',keep),('removed',~keep)):
    x=d[m]; print(f'  {lab:8s} n={len(x):4d} sh {x["size"].sum():6.0f} | mm30 missing {x.mm30.isna().mean():.3f} | drift missing {x.drift30.isna().mean():.3f} | lag_ms median {x.lag_ms.median():.0f} mean {x.lag_ms.mean():.0f} | price mean {100*np.average(x.price,weights=x["size"]):.1f} c | rel mean {x.rel.mean():.0f}s | bad book {((x.crossed==True)|(x.spread_c>=10)).mean():.3f}')
print('\n### (c) v2h vs v7 head-to-head on COMMON hot quoted windows, per-window dollars (zeros for no fill), paired t')
cm=sorted(set(k for k,(a,b) in qw['v2h'].items() if a and a>=1.3)&set(k for k,(a,b) in qw['v7'].items() if a and a>=1.3))
def pwd(u,col):
    x=rows[(rows.unit==u)&rows[col].notna()&rows.key.isin(cm)]; return (x['size']*x[col]).groupby(x['key']).sum().reindex(cm).fillna(0).values, x['size'].groupby(x['key']).sum().reindex(cm).fillna(0).values
for col in ('full','mm30','out'):
    A,SA=pwd('v2h',col); B,SB=pwd('v7',col); dl=A-B
    print(f'  common windows {len(cm)} | {col:5s}: v2h ${A.sum():7.2f} ({100*A.sum()/SA.sum():+5.2f} c/sh, {SA.sum():5.0f} sh) | v7 ${B.sum():7.2f} ({100*B.sum()/SB.sum():+5.2f} c/sh, {SB.sum():5.0f} sh) | v2h-v7 per window ${dl.mean():+.3f}, paired t {dl.mean()/(dl.std(ddof=1)/np.sqrt(len(dl))):+.2f}')
print('\n### (d) power note: share of per-fill variance due to the faulty-feed group (Execution: 20 % of v7 shares at -1.01 vs +3.29 c): between-group variance =',round(0.2*0.8*4.3**2,2),'c^2 vs per-share variance of v30 ~',round((12.2*np.sqrt(184)/np.sqrt(1)/8.4)**2,0) if False else 'small (<3 %)')
