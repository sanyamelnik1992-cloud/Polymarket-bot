import pickle, numpy as np, pandas as pd, math
data=pickle.load(open('/private/tmp/claude-501/s/439239089489/scratchpad/debate/skeptic/cache.pkl','rb'))
def F(u): return data[u][0]
def Q(u): return data[u][3]   # quoted windows key->first t
def v30(df, valid=True):
    """c/sh, se (cluster by window), shares, windows, t."""
    x=df[df['v30'].notna()] if valid else df
    if len(x)==0: return (np.nan,np.nan,0,0,np.nan)
    sh=x['size'].sum(); m=(x['v30']*x['size']).sum()/sh
    g=((x['v30']-m)*x['size']).groupby(x['key']).sum()
    se=math.sqrt((g**2).sum())/sh
    return (100*m,100*se,sh,x['key'].nunique(),m/se if se else np.nan)
def oc(df):
    x=df[df['oc'].notna()]
    if len(x)==0: return (np.nan,np.nan,0)
    sh=x['size'].sum(); m=(x['oc']*x['size']).sum()/sh
    g=((x['oc']-m)*x['size']).groupby(x['key']).sum()
    se=math.sqrt((g**2).sum())/sh
    return (100*m,100*se,sh)
def fmt(df,label):
    a=v30(df); o=oc(df)
    return f'{label:22s} win {a[3]:4d} sh {a[2]:7.0f} | v30 {a[0]:6.2f} (se {a[1]:5.2f} t {a[4]:5.1f}) | outcome {o[0]:6.2f} (se {o[1]:5.2f})'
if __name__=='__main__':
    for u in ['live','v2','v2h','v3h','v7','v7e','v7f']:
        df=F(u)
        print('==',u,'fills',len(df),'no mo30:',df['mo30'].isna().sum(),'no edge:',df['edge'].isna().sum(),'no sig:',df['sig'].isna().sum(), 'no outcome',df['won'].isna().sum())
        print(fmt(df,'all'))
        if u in ('live','v2'):
            for d,g in df.groupby('day'):
                print(fmt(g,d),' sigma med %.2f hot-share %.2f'%(g['sig'].median(), (g['sig']>=1.3).mean()))
