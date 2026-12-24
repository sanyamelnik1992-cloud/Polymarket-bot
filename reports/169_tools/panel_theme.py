import re
def theme(f):
    t = (f["title"] or f["q"]).lower()
    t = re.sub(r"\b(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b\.?", " ", t)
    t = re.sub(r"\b20\d\d\b|\d+(st|nd|rd|th)?\b", " ", t)
    t = re.sub(r"[^a-z ]", " ", t)
    t = re.sub(r"\b(by|before|end|of|in|the|a|an|will|on|or|prior|to|et|pm|this|week|month|year|who|which|what|when|next|x)\b", " ", t)
    return re.sub(r"\s+", " ", t).strip()
