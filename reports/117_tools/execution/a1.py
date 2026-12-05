from lib import *
pd.set_option('display.width',250); pd.set_option('display.max_columns',40)
F={u:build_fills(u) for u in ['maker-v7','maker-v7e','maker-v7f','maker-v2h','maker-v3h']}
pickle.dump(F,open('fills.pkl','wb'))
print('rung inferred share:',{u:round(float(F[u].rung.notna().mean()),3) for u in F})
def row(name,df):
    m,se,nw,sh=cluster_stat(df,'v30'); o,seo,_,_=cluster_stat(df,'pnl_sh')
    return dict(set=name,fills=len(df),shares=round(sh,0),windows=nw,v30_c=round(100*m,2),se=round(100*se,2),t=round(m/se,2) if se>0 else np.nan,out_c=round(100*o,2))
rows=[]
for u,f in F.items():
    f=f[f.has_out]
    rows.append(row(u+' all',f))
    rows.append(row(u+' common(4Dec12:24+)',f[f.t>=T_COMMON]))
print(pd.DataFrame(rows).to_string(index=False))
# mechanism table on common period
print()
rows=[]
for u in ['maker-v7','maker-v7e','maker-v7f']:
    f=F[u]; f=f[(f.t>=T_COMMON)&f.has_out]
    nW=f.key.nunique()
    for nm,d in [('all',f),('edge<0',f[f.edge<0]),('edge>=0',f[f.edge>=0]),('by_cancel',f[f.by_cancel]),('not by_cancel',f[~f.by_cancel]),
                 ('bycancel&edge<0',f[f.by_cancel&(f.edge<0)]),('bycancel&edge>=0',f[f.by_cancel&(f.edge>=0)]),('nocancel&edge<0',f[~f.by_cancel&(f.edge<0)]),('nocancel&edge>=0',f[~f.by_cancel&(f.edge>=0)])]:
        r=row(nm,d); r['unit']=u; r['sh_per_win']=round(r['shares']/nW,2) if nW else np.nan; rows.append(r)
print(pd.DataFrame(rows)[['unit','set','fills','shares','sh_per_win','windows','v30_c','se','t','out_c']].to_string(index=False))
