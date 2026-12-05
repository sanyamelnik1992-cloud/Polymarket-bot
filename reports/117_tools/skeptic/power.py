import pickle, numpy as np, pandas as pd, math
from stats import *
from decomp import per_window, qk, boot_ratio_diff, sigma_at, wsig, compare
rng=np.random.default_rng(2)
print('\n######## PAIRED v7 / v7e / v7f on common windows')
common=sorted(qk['v7']&qk['v7e']&qk['v7f']); print('common windows (all three quoting):',len(common))
P={}
for u in ('v7','v7e','v7f','v2h','v2'):
    ks=common
    X,S,O,So=per_window(u,ks); P[u]=(X,S,O,So)
    print(f'{u:4s} windows with fills {int((So>0).sum()):3d}/{len(ks)} shares {S.sum():6.0f} ${X.sum():7.2f} v30 {100*X.sum()/S.sum():5.2f} c/sh | per-window $ mean {X.mean():6.3f} sd {X.std(ddof=1):5.2f} | outcome $ {O.sum():7.2f}')
for u in ('v7e','v7f','v2h'):
    d=P[u][0]-P['v7'][0]; r=np.corrcoef(P[u][0],P['v7'][0])[0,1]
    t=d.mean()/(d.std(ddof=1)/math.sqrt(len(d)))
    dO=P[u][2]-P['v7'][2]; tO=dO.mean()/(dO.std(ddof=1)/math.sqrt(len(dO)))
    print(f'{u} - v7 : per-window $ diff mean {d.mean():+.3f} (paired t {t:+.2f}); window corr of v30$ {r:.2f}; total ${d.sum():+.2f} over {len(d)} win | outcome-$ diff {dO.sum():+.2f} (paired t {tO:+.2f})')
    # per share (ratio) paired boot
    print('   per-share diff (paired boot):',np.round(boot_ratio_diff(P[u][0],P[u][1],P['v7'][0],P['v7'][1]),2))
# unpaired tool-style se vs paired se for the same
Xa,Sa=P['v7e'][0],P['v7e'][1]; Xb,Sb=P['v7'][0],P['v7'][1]
def se_ratio(X,S):
    m=X.sum()/S.sum(); g=X-m*S; return 100*math.sqrt((g**2).sum())/S.sum()
print('tool-style unpaired se(v7e-v7) = %.2f c; paired-bootstrap se = %.2f c'%(math.hypot(se_ratio(Xa,Sa),se_ratio(Xb,Sb)), boot_ratio_diff(Xa,Sa,Xb,Sb)[1]))
Xa,Sa=P['v7f'][0],P['v7f'][1]
print('tool-style unpaired se(v7f-v7) = %.2f c; paired-bootstrap se = %.2f c'%(math.hypot(se_ratio(Xa,Sa),se_ratio(Xb,Sb)), boot_ratio_diff(Xa,Sa,Xb,Sb)[1]))

print('\n######## POWER: windows needed (per-window v30 cluster sd, ratio estimator)')
def per_window_stats(u,ks):
    X,S,_,_=per_window(u,ks); m=X.sum()/S.sum(); g=X-m*S
    return X,S,m,g.std(ddof=1)
for u,ks in (('v7',sorted(qk['v7'])),('v2h',sorted(qk['v2h'])),('v7e',sorted(qk['v7e'])),('v7f',sorted(qk['v7f'])),('v3h',sorted(qk['v3h']))):
    X,S,m,sg=per_window_stats(u,ks)
    # se (c/sh) with N quoted windows = 100*sg/(meanS*sqrt(N))  where meanS = shares per QUOTED window
    mS=S.mean(); k=100*sg/mS
    fw=(S>0).mean()
    print(f'{u:4s} quoted win {len(ks):4d} frac with fills {fw:.2f}  shares/quoted-win {mS:5.2f}  sd g {sg:5.2f}$  => se(c/sh) = {k:5.1f}/sqrt(Nq)  [now: {k/math.sqrt(len(ks)):.2f}]')
    for eff in (1.0,1.5,2.0):
        # N quoted windows needed: median t = 2.5 and 80 % power
        n50=(2.5*k/eff)**2; n80=((2.5+0.84)*k/eff)**2
        print(f'      true edge {eff:.1f} c/sh: Nq for 50 % power {n50:6.0f} ({n50/288:4.1f} days of 288 win) ; 80 % power {n80:6.0f} ({n80/288:4.1f} days)')
