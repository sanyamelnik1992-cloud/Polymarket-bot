"""Group of a sport by the first word of the slug (from top2.py)"""
ESP = {"cs2", "dota2", "lol", "val", "hok", "mlbb", "r6siege", "rl", "ow", "sc2", "codmw", "wildrift", "pubg", "ea", "efoot", "cod", "sc", "overwatch"}
BASK = {"cbb", "cwbb", "wnba", "bnk", "bkcba", "euroleague", "bkaba", "bkjpn", "bkkbl", "bknbl", "bkcl", "bkfr1", "bkligend", "bkseriea", "bkarg", "bkgr1"}
OTH = {"nfl", "cfb", "nhl", "khl", "atp", "wta", "itf", "itsb", "ttt", "f1", "crint", "ipl", "ahl", "shl", "ruprem", "mlb"}
def grp(sp):
    if sp in ESP: return "esports"
    if sp in ("nfl", "nhl", "cfb", "atp", "wta", "itf", "khl", "f1", "cbb", "itsb"): return sp
    if sp in BASK or sp.startswith("bk") or sp.startswith("cw") or "nba" in sp: return "basketball"
    if sp.startswith("cr") or sp in ("ipl", "bbl", "sa20", "wbbl", "psl", "t20"): return "cricket"
    return "soccer+rest"
