import numpy as np, pandas as pd, glob, math, pickle
from scipy.stats import norm
from lib import EV, wstart
def load_ticks():
    T=[];P=[];Q=[];M=[]
    for f in sorted(glob.glob('ticks/*.npz')):
        z=np.load(f); 
        if len(z['t']): T.append(z['t']);P.append(z['p']);Q.append(z['q']);M.append(z['m'])
    t=np.concatenate(T); o=np.argsort(t,kind='stable'); 
    t=t[o]; p=np.concatenate(P)[o]; q=np.concatenate(Q)[o]; m=np.concatenate(M)[o]
    keep=np.concatenate([[True],np.diff(t)>=0]) 
    return t/1000.0,p,q,m
def S_at(tt,pp,x):
    i=np.searchsorted(tt,x,side='right')-1
    return pp[np.clip(i,0,len(pp)-1)]
def strikes(u):
    e=EV[u]; K={}
    for nm in ('bn_strike','strike'):
        if nm in e:
            for r in e[nm].itertuples(): K.setdefault(r.key,{})[nm]=r.K
    return K
