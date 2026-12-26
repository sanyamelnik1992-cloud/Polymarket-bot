def ends(slug, s): return s == 1 and any(k in slug for k in ("total", "points", "rebounds", "assists", "threes", "steals", "blocks", "double", "first-", "to-score", "anytime"))
