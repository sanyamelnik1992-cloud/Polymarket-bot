"""Exchange markets <-> ESPN matches.  python -I match.py -> dl_pairs.json"""
import json, re, collections, datetime
ev = [x for x in json.load(open("dl_ev.json")) if x["smt"] == "moneyline" and len(x["outcomes"]) == 2 and not {str(o).lower() for o in x["outcomes"]} & {"yes", "no"} and sorted(x["px"]) == ["0", "1"] and x["vol"] >= 500 and x["start"]]
import glob
D = list({x["id"]: x for f in sorted(glob.glob("dl_days/*.json")) for x in json.load(open(f))}.values()); ts = lambda s: datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
SYN = {"royal challengers bangalore": "royal challengers bengaluru", "united states of america": "united states", "usa": "united states", "uae": "united arab emirates", "u a e": "united arab emirates", "hong kong china": "hong kong", "p n g": "papua new guinea", "png": "papua new guinea", "st lucia kings": "saint lucia kings"}
def norm(s):
    s = (s or "").lower().replace("&", " and ").replace("'", "").replace("’", ""); w = bool(re.search(r"\b(women|w|wmn)\b", s)); s = re.sub(r"\b(women|womens|wmn|men|xi)\b", " ", s); s = re.sub(r"[^a-z0-9 ]", " ", s); s = re.sub(r"\s+", " ", s).strip()
    return SYN.get(s, s), w
days = collections.defaultdict(list)
for d in D:
    if len(d["teams"]) != 2: continue
    d["t"] = ts(d["date"]); n = [norm(t[0] or t[1]) for t in d["teams"]]; d["n"] = [x[0] for x in n]; d["w"] = any(x[1] for x in n) or "women" in d["lgname"].lower(); days[int(d["t"] // 86400)].append(d)
STOP = {"united", "kings", "royals", "super", "knight", "riders", "capitals", "north", "south", "west", "east", "and", "new", "the", "of", "city", "lions", "warriors", "tigers"}
out, why = [], collections.Counter()
for x in ev:
    t0 = ts(x["start"]); a, wa = norm(x["outcomes"][0]); b, wb = norm(x["outcomes"][1]); wom = wa or wb or bool(re.search(r"\bwom[ae]n", (x["title"] or "").lower())) or x["slug"].split("-")[0] in ("cricwbbl", "crichundredw", "crict20blastw", "crwpl20", "cricwncl", "criwwc", "crwncl")
    c = [d for k in range(int(t0 // 86400) - 1, int(t0 // 86400) + 2) for d in days[k] if abs(d["t"] - t0) < 20 * 3600]
    h = [d for d in c if {a, b} == set(d["n"])]
    if len(h) > 1: h = [d for d in h if d["w"] == wom] or h
    if len(h) > 1: h = sorted(h, key=lambda d: abs(d["t"] - t0))[:1] if sorted(abs(d["t"] - t0) for d in h)[1] > 3600 * 2.5 else h
    how = "both"
    if not h:
        wd = lambda s: set(s.split()) - STOP
        h = [d for d in c if abs(d["t"] - t0) < 4 * 3600 and d["w"] == wom and ((wd(a) & wd(d["n"][0]) and wd(b) & wd(d["n"][1])) or (wd(a) & wd(d["n"][1]) and wd(b) & wd(d["n"][0])))]; how = "words"
    if len(h) != 1: why["none" if not h else "several"] += 1; continue
    d = h[0]; first0 = (a == d["n"][0]) or (how == "words" and bool((set(a.split()) - STOP) & (set(d["n"][0].split()) - STOP)))
    why[how] += 1; out.append({"slug": x["slug"], "cid": x["cid"], "vol": x["vol"], "start": x["start"], "closed": x["closed"], "px": x["px"], "outcomes": x["outcomes"], "title": x["title"], "espn": d["id"], "lg": d["lg"], "lgname": d["lgname"], "date": d["date"], "teams": d["teams"], "sum": d["sum"], "cls": d["cls"], "w": d["w"], "first0": first0, "how": how})
json.dump(out, open("dl_pairs.json", "w")); print(len(ev), "markets", dict(why)); print(collections.Counter((p["cls"] or {}).get("generalClassCard") or (p["cls"] or {}).get("name") for p in out).most_common(12))
bad = [p for p in out if p["teams"][0][4] is not None and p["teams"][1][4] is not None and (str(p["teams"][0][4]).lower() == "true") != (p["px"][0 if p["first0"] else 1] == "1")]; print("winner differs or unknown:", len(bad)); [print("   ", p["slug"], p["outcomes"], p["px"], [(t[0], t[4], t[5]) for t in p["teams"]], p["sum"], p["how"]) for p in bad[:12]]
