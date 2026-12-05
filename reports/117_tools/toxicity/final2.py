import sys; sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity')
from ana import *
df = load()
base = df[df['v30'].notna()].copy(); base['hon'] = base['unit'].isin(HON)
for c in ['v30','mo30','pnl_out_ps','mm30','edge']: base[c+'c'] = base[c]*100
base['z2'] = base['bn2']/(base['sigma']*np.sqrt(2)); base['stale'] = (base['edge']<0)*1.0
hon = base[base['hon']]; live = base[base['unit']=='maker-live']; v2c = base[(base['unit']=='maker-v2') & (~base['hot'])]
S = {'HON': hon, 'HON-even': hon[hon['wpar']==0], 'HON-odd': hon[hon['wpar']==1], 'HON-3Dec': hon[hon['day']=='12-03'], 'HON-4Dec': hon[hon['day']=='12-04'],
     'HON-v2h': hon[hon['unit']=='maker-v2h'], 'HON-ladder': hon[hon['unit'].isin(['maker-v7','maker-v7e','maker-v7f'])],
     'LIVE': live, 'LIVE-26Nov': live[live['day']=='11-26'], 'LIVE-1Dec': live[live['day']=='12-01'], 'LIVE-2Dec': live[live['day']=='12-02'], 'LIVE-even': live[live['wpar']==0], 'LIVE-odd': live[live['wpar']==1],
     'V2calm': v2c}
print('=== P1: remove fills after adverse Binance flow of >= x sigma (z2 = bn2/(sigma*sqrt2) <= -x)  [fill-time diagnostic = what a pull_sigmas=x trigger would avoid IF the cancel landed in time]')
for x in (0.5, 1.0, 1.5, 2.0, 2.5):
    print(f'-- threshold z2 <= -{x}')
    for sn, d in S.items():
        m = (d['z2'] <= -x).fillna(False); R, K = d[m], d[~m]
        if R['size'].sum() < 30 or len(K) < 5: continue
        rv, rse, _, Wr = cl_mean(R, 'v30c'); ro, rose, _, _ = cl_mean(R, 'pnl_out_psc'); kv, _, _, Wk = cl_mean(K, 'v30c'); av, _, _, Wa = cl_mean(d, 'v30c'); rm, _, _, _ = cl_mean(R, 'mm30c')
        print(f'   {sn:11s} removed {100*Wr/Wa:5.1f}% sh | removed v30 {rv:6.2f} (t {rv/rse:5.1f}) mid-mk {rm:6.2f} out {ro:6.2f} (t {ro/rose:5.1f}) | kept v30 {kv:5.2f} vs all {av:5.2f} | gain $/1000 orig sh {-(Wr*rv/100)/Wa*1000:6.2f}')
print('\n=== were the adverse-flow fills already inside a pull window?  (z2<=-1 fills): share with a mm_pull in the last 30 s, and median since_pull')
for n, d in [('HON', hon), ('HON-v2h', hon[hon['unit']=='maker-v2h']), ('LIVE', live)]:
    a = d[d['z2'] <= -1]; b = d[d['z2'] > -1]
    print(f'   {n:9s} z2<=-1: pulls30>=1 {100*(a["pulls30"]>=1).mean():4.1f}% (rest {100*(b["pulls30"]>=1).mean():4.1f}%), median since_pull {a["since_pull"].median():6.1f}s (rest {b["since_pull"].median():6.1f}s); lag_ms median {a["lag_ms"].median():6.0f} (rest {b["lag_ms"].median():6.0f})')
print('\n=== HON v30 by sigma split (regime inside the "hot" group): sigma<2.3 vs >=2.3, by unit family')
for n, d in [('HON', hon)]:
    for lab, m in [('sigma<2.3', d['sigma']<2.3), ('sigma>=2.3', d['sigma']>=2.3)]:
        x = d[m]; v, se, G, W = cl_mean(x, 'v30c'); mm, mse, _, _ = cl_mean(x, 'mm30c'); o, ose, _, _ = cl_mean(x, 'pnl_out_psc')
        print(f'   {lab:11s} win {G:4d} sh {W:6.0f} | v30 {v:5.2f} (se {se:4.2f}) mid-mk {mm:5.2f} out {o:5.2f} (se {ose:4.2f}) stale {100*x.loc[x["stale"]==1,"size"].sum()/W:4.1f}%')
    dd, se, t = cl_diff(d, d['sigma']>=2.3, 'v30c'); print(f'   diff (>=2.3 minus <2.3) v30 {dd:5.2f} se {se:4.2f} t {t:4.1f}')
