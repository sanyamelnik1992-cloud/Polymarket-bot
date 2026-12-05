import numpy as np, pandas as pd
pd.set_option('display.width', 250); pd.set_option('display.max_columns', 80); pd.set_option('display.max_rows', 400)
OUTD = '/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity'
HON = ['maker-v2h', 'maker-v3h', 'maker-v7', 'maker-v7e', 'maker-v7f']


def load():
    df = pd.read_pickle(f'{OUTD}/tox_fills.pkl')
    df = df[df['coin'] == 'btc'].copy()
    df['hot'] = (df['sigma'] >= 1.3)
    df['ts'] = df['t_utc']
    df['u'] = df['unit'].str.replace('maker-', '')
    # signed (side-relative) flow: positive = favourable to our side
    df['bn2s'] = df['bn2']          # to be verified; sign handled in explore
    return df


def cl_mean(d, col, w='size', cl='win'):
    """size-weighted mean of col with cluster-robust se (clusters = market windows)."""
    d = d[d[col].notna() & d[w].notna()]
    if len(d) == 0: return (np.nan, np.nan, 0, 0.0)
    W = d[w].sum(); m = (d[w] * d[col]).sum() / W
    r = (d[w] * (d[col] - m)).groupby(d[cl]).sum()
    G = len(r)
    se = np.sqrt((r ** 2).sum() * G / max(G - 1, 1)) / W if G > 1 else np.nan
    return (m, se, G, W)


def cl_total(d, col, w='size', cl='win'):
    """sum_i w_i x_i with cluster-robust se (in $)"""
    d = d[d[col].notna()]
    s = (d[w] * d[col]).groupby(d[cl]).sum()
    G = len(s)
    return s.sum(), np.sqrt(((s - s.mean()) ** 2).sum() * G / max(G - 1, 1)) if G > 1 else np.nan, G


def cl_diff(d, mask, col, w='size', cl='win'):
    """mean(col | mask) - mean(col | ~mask), cluster-robust se (clusters shared)"""
    d = d[d[col].notna()]
    m1 = mask.reindex(d.index).fillna(False).astype(bool)
    A, B = d[m1], d[~m1]
    if len(A) == 0 or len(B) == 0: return (np.nan, np.nan, np.nan)
    WA, WB = A[w].sum(), B[w].sum()
    mA = (A[w] * A[col]).sum() / WA; mB = (B[w] * B[col]).sum() / WB
    ra = (A[w] * (A[col] - mA)).groupby(A[cl]).sum() / WA
    rb = (B[w] * (B[col] - mB)).groupby(B[cl]).sum() / WB
    r = ra.sub(rb, fill_value=0.0)
    G = len(r)
    se = np.sqrt((r ** 2).sum() * G / max(G - 1, 1))
    return (mA - mB, se, (mA - mB) / se if se > 0 else np.nan)


def line(d, tag='', cols=('edge', 'mo30', 'v30', 'pnl_out_ps')):
    """one-line summary in c/share"""
    out = {}
    for c in cols:
        m, se, G, W = cl_mean(d, c)
        out[c] = (100 * m, 100 * se)
    nw = d['win'].nunique()
    return nw, d['size'].sum(), out


def fmt(d, tag='', base=None):
    nw, sh, out = line(d)
    s = f'{tag:28s} win {nw:4d} sh {sh:7.0f} | edge {out["edge"][0]:6.2f} | mo30 {out["mo30"][0]:6.2f} | v30 {out["v30"][0]:6.2f} (se {out["v30"][1]:4.2f}) | out {out["pnl_out_ps"][0]:6.2f} (se {out["pnl_out_ps"][1]:4.2f})'
    return s


def table(d, by, bins=None, labels=None, minsh=0, tag=''):
    d = d.copy()
    if bins is not None:
        d['_b'] = pd.cut(d[by], bins, right=False, labels=labels)
    else:
        d['_b'] = d[by]
    print(f'--- {tag} by {by}')
    for b, g in d.groupby('_b', observed=True):
        if g['size'].sum() < minsh: continue
        print(fmt(g, str(b)))


def wls_cl(d, y, xs, w='size', cl='win'):
    """weighted LS of y on xs (list of columns) + const; cluster-robust (by cl). returns dict name->(coef, se, t)"""
    d = d.dropna(subset=[y] + xs)
    X = np.column_stack([np.ones(len(d))] + [d[x].values for x in xs]); Y = d[y].values; W = d[w].values
    XtWX = X.T @ (X * W[:, None]); beta = np.linalg.solve(XtWX, X.T @ (W * Y)); e = Y - X @ beta
    S = X * (W * e)[:, None]
    g = pd.DataFrame(S).groupby(d[cl].values).sum().values
    G = g.shape[0]; meat = g.T @ g * G / max(G - 1, 1)
    inv = np.linalg.inv(XtWX); V = inv @ meat @ inv
    se = np.sqrt(np.diag(V)); names = ['const'] + xs
    return {n: (b, s, b / s) for n, b, s in zip(names, beta, se)}, len(d), G
