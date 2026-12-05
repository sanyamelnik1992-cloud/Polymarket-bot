"""Fill-level table builder for the TOXICITY debate.  Read-only on d5/j.
Output: tox_fills.pkl  (pandas DataFrame, one row per mm_fill)
"""
import json, glob, os, bisect, collections, math, pickle
import numpy as np, pandas as pd

D5 = '/private/tmp/claude-501/s/439239089489/scratchpad/d5'
OUT = '/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity'
UNITS = ['maker-live', 'maker-v2', 'maker-v2h', 'maker-v3h', 'maker-v7', 'maker-v7e', 'maker-v7f']
outcomes = json.load(open(f'{D5}/outcomes.json'))


def parse_session(unit, sess):
    path = f'{D5}/j/{unit}/{sess}/events.jsonl'
    quotes = collections.defaultdict(list)     # (key, side) -> [(t, price, rec)]
    fv = collections.defaultdict(list)         # key -> [(t, mid, p)]
    pulls = []                                 # (t, move_bp, key)
    sig = []                                   # (t, sigma_bp)
    fills = []
    pend = collections.defaultdict(list)
    settle = {}
    ncancel = collections.Counter()
    t_first = None; t_last = None
    for line in open(path):
        try:
            r = json.loads(line)
        except Exception:
            continue
        ty = r.get('type'); t = r.get('t')
        if t is not None:
            if t_first is None: t_first = t
            t_last = t
        if ty == 'mm_quote':
            quotes[(r['key'], r['side'])].append((t, r['price'], r))
        elif ty == 'fv':
            fv[r['key']].append((t, r['mid'], r['p']))
        elif ty == 'mm_pull':
            pulls.append((t, r.get('move_bp'), r.get('key')))
        elif ty == 'status':
            s = (r.get('sigma_bp') or {}).get('btc')
            if s is not None: sig.append((t, s))
        elif ty == 'mm_fill':
            f = dict(unit=unit, sess=sess, key=r['key'], side=r['side'], price=r['price'], size=r['size'], p=r.get('p'),
                     edge=r.get('edge'), rel=r.get('rel'), up=r.get('up'), dn=r.get('dn'), bn2=r.get('bn2'),
                     lag_ms=r.get('lag_ms'), t=t, mo5=np.nan, mo30=np.nan)
            fills.append(f)
            pend[(r['key'], r['side'], round(r['price'], 4), round(r['size'], 4))].append(f)
        elif ty == 'mm_markout':
            k = (r['key'], r['side'], round(r['price'], 4), round(r['size'], 4))
            for f in pend.get(k, []):
                nm = 'mo%d' % r['h']
                if nm in f and ('_a' + nm) not in f and 0 <= r['t'] - f['t'] < r['h'] + 4:
                    f[nm] = r['d'] if r.get('d') is not None else np.nan; f['_a' + nm] = 1; break
        elif ty == 'settle':
            settle[r['key']] = r
        elif ty == 'mm_cancel':
            ncancel[(r['key'], r['side'], r.get('why'))] += 1
    pulls_t = np.array([p[0] for p in pulls]) if pulls else np.array([])
    pulls_m = np.array([p[1] or 0 for p in pulls]) if pulls else np.array([])
    sig_t = np.array([s[0] for s in sig]); sig_v = np.array([s[1] for s in sig])
    fvi = {k: (np.array([x[0] for x in v]), np.array([x[1] for x in v]), np.array([x[2] for x in v])) for k, v in fv.items()}
    rows = []
    for f in fills:
        key, side, t = f['key'], f['side'], f['t']
        # ---- join with the resting quote (last quote at same price before the fill)
        ql = quotes.get((key, side), [])
        qr = None
        for (tq, pq, rec) in reversed(ql):
            if tq <= t + 1e-6 and abs(pq - f['price']) < 1e-9:
                qr = rec; qt = tq; break
        if qr is not None:
            f.update(rung=qr.get('rung', 0), depth=qr.get('depth'), q=qr.get('q'), bb=qr.get('bb'), ba=qr.get('ba'),
                     eff=qr.get('eff'), ref=qr.get('ref'), qrel=qr.get('rel'), qage=t - qt, qp=qr.get('p'))
        else:
            f.update(rung=np.nan, depth=np.nan, q=np.nan, bb=np.nan, ba=np.nan, eff=np.nan, ref=np.nan, qrel=np.nan, qage=np.nan, qp=np.nan)
        # ---- fv path
        if key in fvi:
            ft, fm, fp = fvi[key]
            i = bisect.bisect_right(ft, t) - 1
            if i >= 0:
                f['fv_mid_up'] = fm[i]; f['fv_p_up'] = fp[i]; f['fv_age'] = t - ft[i]
                for hh in (5, 10, 30, 60):
                    j = bisect.bisect_right(ft, t - hh) - 1
                    f['dpu%d' % hh] = (fp[i] - fp[j]) if j >= 0 else np.nan     # change of Up fair over last hh s
                    f['dmu%d' % hh] = (fm[i] - fm[j]) if j >= 0 else np.nan     # change of Up mid over last hh s
                # forward p (for a check of mo30 and for 10 s)
                for hh in (10, 30, 60):
                    j = bisect.bisect_right(ft, t + hh) - 1
                    ok = (j >= 0 and ft[j] > t + hh - 8)
                    f['fpu%d' % hh] = fp[j] - fp[i] if ok else np.nan
                    f['fmu%d' % hh] = fm[j] if ok else np.nan      # Up mid at t+hh
        # ---- pulls
        if len(pulls_t):
            j = bisect.bisect_right(pulls_t, t) - 1
            f['since_pull'] = t - pulls_t[j] if j >= 0 else np.nan
            f['pulls60'] = int(((pulls_t > t - 60) & (pulls_t <= t)).sum())
            f['pulls30'] = int(((pulls_t > t - 30) & (pulls_t <= t)).sum())
        else:
            f['since_pull'] = np.nan; f['pulls60'] = 0; f['pulls30'] = 0
        # ---- sigma (nearest status before)
        if len(sig_t):
            j = bisect.bisect_right(sig_t, t) - 1
            f['sigma'] = sig_v[j] if j >= 0 else np.nan
        else:
            f['sigma'] = np.nan
        f.pop('_amo5', None); f.pop('_amo30', None)
        s = settle.get(key)
        f['settle_winner'] = s['winner'] if s else None
        rows.append(f)
    return rows, dict(unit=unit, sess=sess, t0=t_first, t1=t_last, nfill=len(rows))


def main():
    allrows = []; meta = []
    for u in UNITS:
        for sd in sorted(glob.glob(f'{D5}/j/{u}/*')):
            sess = os.path.basename(sd)
            if not os.path.exists(f'{sd}/events.jsonl'): continue
            rows, m = parse_session(u, sess)
            allrows += rows; meta.append(m)
    df = pd.DataFrame(allrows)
    df['t_utc'] = pd.to_datetime(df['t'], unit='s')
    df['win'] = df['key'].str.split('-').str[1].astype(int)
    df['coin'] = df['key'].str.split('-').str[0]
    df['out_up'] = df['key'].map(outcomes)
    df['won'] = np.where(df['out_up'].isna(), np.nan, ((df['out_up'] == 1.0) == (df['side'] == 'U')).astype(float))
    df['pnl_out'] = (df['won'] - df['price']) * df['size']
    df['pnl_out_ps'] = df['won'] - df['price']
    df['v30'] = df['edge'] + df['mo30']
    df['v5'] = df['edge'] + df['mo5']
    df['tleft'] = 300 - df['rel']
    df['day'] = df['t_utc'].dt.strftime('%m-%d')
    df['wpar'] = (df['win'] // 300) % 2
    df['hist_same'] = np.where(df['side'] == 'U', df['up'], df['dn']) - df['size']   # same-side inventory before this fill
    df['hist_opp'] = np.where(df['side'] == 'U', df['dn'], df['up'])              # opposite-side inventory
    df['p_side_mid'] = np.where(df['side'] == 'U', df['fv_mid_up'], 1 - df['fv_mid_up'])
    df['gap'] = df['p'] - df['p_side_mid']
    for hh in (10, 30, 60):
        fm_side = np.where(df['side'] == 'U', df['fmu%d' % hh], 1 - df['fmu%d' % hh])
        df['mm%d' % hh] = fm_side - df['price']          # mid-based markout (no model): mid_side(t+hh) - fill price
    sgn = np.where(df['side'] == 'U', 1.0, -1.0)
    for hh in (5, 10, 30, 60):
        df['dps%d' % hh] = sgn * df['dpu%d' % hh]          # change of OUR token's fair over the last hh s (neg = adverse)
        df['dms%d' % hh] = sgn * df['dmu%d' % hh]                                      # fair - mid for the bought token
    df.to_pickle(f'{OUT}/tox_fills.pkl')
    pd.DataFrame(meta).to_csv(f'{OUT}/sessions.csv', index=False)
    return df, pd.DataFrame(meta)


if __name__ == '__main__':
    df, meta = main()
    pd.set_option('display.width', 250); pd.set_option('display.max_columns', 60)
    meta['t0'] = pd.to_datetime(meta['t0'], unit='s'); meta['t1'] = pd.to_datetime(meta['t1'], unit='s')
    print(meta.to_string())
    print(df.groupby('unit').agg(n=('size', 'size'), shares=('size', 'sum'), wins=('key', 'nunique'), mo30_nan=('mo30', lambda s: s.isna().mean()),
                                  out_nan=('won', lambda s: s.isna().mean()), qmatch=('q', lambda s: s.notna().mean()),
                                  fvmatch=('fv_mid_up', lambda s: s.notna().mean())))
