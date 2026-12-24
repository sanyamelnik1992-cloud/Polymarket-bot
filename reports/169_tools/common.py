import pickle, re, os, sys, datetime as dt
import numpy as np, pandas as pd
D = "/tmp/claude-0/s/591621585521/scratchpad/night/agents/deadline/"
INV = re.compile(r"^\s*(?:will\s+(?:the\s+|there\s+)?(?:be\s+)?)?no\b(?! longer| cards?\b)|\bnot (?:ipo|be released|strike|raid|launch|occur|happen|meet|lower|sign|announce|announced|extradited|be arrested|be scheduled|return|be formed|be reached|close|end|invade|be confirmed|be out|leave|be held|be announced|release|visit|pass|be passed|be signed|complete|be reported|be scored|shake|be shut|be a new)\b|\bnot by\b|\bwithout failure\b|\bmake no\b|\bimpose no\b|\bhave no token\b|^No (?:release|airdrop|token|data)", re.I)


def inverted(q, form):
    return form == "through" or bool(INV.search(q))


def load():
    P = pd.read_pickle(D + "panel.pkl")
    F = {f["id"]: f for f in pickle.load(open(D + "fam.pkl", "rb"))}
    P["q"] = [F[i]["q"] for i in P["id"]]
    P["inv"] = [inverted(q, fo) for q, fo in zip(P["q"], P["form"])]
    # side "S" = the status quo (nothing happens), side "E" = the event happens
    P["pS"] = np.where(P["inv"], P["pY"], P["pN"]); P["pE"] = np.where(P["inv"], P["pN"], P["pY"])
    P["sS"] = np.where(P["inv"], P["sY"], P["sN"]); P["sE"] = np.where(P["inv"], P["sN"], P["sY"])
    P["tS"] = np.where(P["inv"], P["tY"], P["tN"]); P["tE"] = np.where(P["inv"], P["tN"], P["tY"])
    P["capS"] = np.where(P["inv"], P["capY"], P["capN"]); P["capE"] = np.where(P["inv"], P["capN"], P["capY"])
    for l in ("60s", "1h"):
        P["pS" + l] = np.where(P["inv"], P["pY" + l], P["pN" + l]); P["pE" + l] = np.where(P["inv"], P["pN" + l], P["pY" + l])
    P["happened"] = np.where(P["inv"], 1 - P["out"], P["out"])
    P["prevS"] = np.where(P["inv"], P["pb"], 1 - P["pb"])
    P["cl"] = P["theme"].str.slice(0, 40) + "|" + P["ym"]
    return P, F


def fee_now(P):
    """today's rate for the same kind of market (older markets had none)"""
    m = {"politics_fees": .01, "culture_fees": .01, "mentions_fees": .01, "tech_fees": .05, "finance_prices_fees": .05, "politics_elections_fees": .05, "economics_fees": .01, "crypto_fees_v2": .01, "zero_fees": 0., "general_fees": .05}
    t = {"mideast": 0., "ukraine": 0., "geopol": 0., "ai": .05, "crypto": .01, "courts": .01, "uspol": .01, "business": .05, "culture": .01, "other": .05}
    return np.array([m[a] if a in m else t.get(b, .01) for a, b in zip(P["feeType"], P["topic"])])


def stat(d, side="S", cl="cl"):
    """n, losses, mean price, win rate, edge in cents a share, profit per dollar, cluster t"""
    if not len(d):
        return None
    p = d["p" + side].to_numpy(float)
    w = (1 - d["happened"] if side == "S" else d["happened"]).to_numpy(float)
    fee = d["feer"].to_numpy(float) * p * (1 - p)
    e = w - p - fee
    r = e / (p + fee)
    g = pd.Series(e).groupby(d[cl].to_numpy()).sum()
    g2 = pd.Series(r).groupby(d[cl].to_numpy()).sum()
    n = len(d)
    # share of the clusters in the total is free: sandwich t with the mean removed
    ec = pd.Series(e - e.mean()).groupby(d[cl].to_numpy()).sum()
    rc = pd.Series(r - r.mean()).groupby(d[cl].to_numpy()).sum()
    se, sr = np.sqrt((ec ** 2).sum()) / n, np.sqrt((rc ** 2).sum()) / n
    return dict(n=n, cl=len(g), lost=int((w == 0).sum()), p=p.mean(), win=w.mean(), edge=100 * e.mean(), t=e.mean() / se if se > 0 else np.nan, roi=100 * r.mean(), t_roi=r.mean() / sr if sr > 0 else np.nan)
