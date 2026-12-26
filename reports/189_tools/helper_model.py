"""win probability of the radiant side from minute, gold lead, xp lead, buildings and strength before the game: logistic regression whose weights move with the minute (plain numpy)."""
import numpy as np
KN=np.array([0,6,12,18,24,30,36,43,52,65.]); KC=np.array([0,15,25,35,50.])
def hats(m,K):
    m=np.clip(m,K[0],K[-1]); H=np.zeros((len(m),len(K))); i=np.clip(np.searchsorted(K,m,side="right")-1,0,len(K)-2); f=(m-K[i])/(K[i+1]-K[i]); r=np.arange(len(m)); H[r,i]=1-f; H[r,i+1]=f; return H
def feats(m,g,x,M,pr,use_x=True,use_b=True):
    """M: columns 0-4 = radiant lost T1 T2 T3 T4 barracks, 5-9 = dire lost"""
    a,c=hats(m,KN),hats(m,KC); g=g/1e4; x=x/1e4; D=M[:,5:]-M[:,:5]; F=[a*g[:,None],c*(g*np.abs(g))[:,None],c*pr[:,None],c]
    if use_x: F+=[a*x[:,None],c*(x*np.abs(x))[:,None]]
    if use_b:
        F+=[c*D[:,[4]],D[:,[0]],D[:,[1]],D[:,[2]],D[:,[3]]/2,((M[:,9]>=6)*1.-(M[:,4]>=6)*1.)[:,None],((M[:,9]>=1)*1.-(M[:,4]>=1)*1.)[:,None]]
    return np.concatenate(F,1)
def fit(F,y,w=None,l2=2.,it=12):
    w=np.ones(len(y)) if w is None else w; b=np.zeros(F.shape[1])
    for _ in range(it):
        z=np.clip(F@b,-30,30); p=1/(1+np.exp(-z)); G=F.T@(w*(y-p))-l2*b; H=(F*(w*p*(1-p))[:,None]).T@F+l2*np.eye(len(b)); s=np.linalg.solve(H,G); b+=s
        if np.abs(s).max()<1e-5: break
    return b
def prob(F,b): return 1/(1+np.exp(-np.clip(F@b,-30,30)))
def clock(g,t):
    """game second at wall time t (array); before the horn negative"""
    s=t-g["W0"]; e=0.; out=np.array(s,float)
    for a,q in g["pa"]:
        if a<0: continue
        w=a+e; out=np.where(s>w+q,s-e-q,np.where(s>w,a,out)); e+=q
    return out
