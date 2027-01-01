"""Headline-only event evidence, on top of discovery's instrument relevance gate."""

import re
from difflib import SequenceMatcher

from app.services.news_analysis import contains, headline

RULES = {
    "Crypto": {
        "ETF rejection": r"(?=.*\betfs?\b).*\b(?:reject\w*|denie[sd]|denial)",
        "ETF approval": r"(?=.*\betfs?\b).*\b(?:approv\w*|greenlight\w*)",
        "Delisting": r"delist\w*",
        "Listing": r"lists|listed|listings?|adds trading",
        "Protocol upgrade": r"upgrades?|hard fork|mainnet launch|network update",
        "Security breach": r"hack\w*|exploit\w*|breach\w*|stolen|cyberattack",
        "Network outage": r"outage\w*|network (?:halts?|down)|halts? (?:blocks|transactions)",
        "Token unlock": r"unlocks?|unlocked",
        "Token burn": r"burns?|burned|burnt",
        "Institutional adoption": r"institutional (?:adoption|investment|buying)|adopts?|treasury (?:purchase|holdings)|pension fund",
        "Partnership": r"partner\w*|collaborat\w*|teams up|joint venture",
        "Legal proceedings": r"lawsuit|sues?|sued|court|litigation|settlement",
        "Governance": r"governance|dao vote|votes? (?:for|against|on)|proposal passes",
        "Depeg": r"de-?peg\w*|loses (?:its )?peg",
        "Insolvency": r"insolven\w*|bankrupt\w*|chapter 11|liquidation filing",
        "Regulatory announcement": r"regulat\w*|legislation|sec|sebi|crypto ban",
    },
    "Equity": {
        "Guidance": r"guidance|(?:revenue|earnings|sales|profit) outlook",
        "Analyst downgrade": r"downgrad\w*|cuts? (?:price target|rating)",
        "Analyst upgrade": r"upgrad\w*|raises? (?:price target|rating)",
        "M&A": r"merg\w+|acquir\w+|acquisitions?|takeover|buyout|to buy",
        "Dividend": r"dividends?",
        "Buyback": r"buybacks?|repurchas\w+|share buy.back",
        "Stock split": r"(?:stock|share|reverse) split|splits? (?:stock|shares)",
        "Management change": r"(?:ceo|cfo|cto|chair\w*|chief executive).{0,32}(?:resign\w*|steps? down|retires?|ousted|departs?)|appoint\w*|names? (?:a )?new",
        "Regulatory investigation": r"investigat\w+|probe\w*|antitrust|subpoena\w*",
        "Restructuring": r"restructur\w+|layoffs?|job cuts?|spin.off|cuts? jobs",
        "Product announcement": r"unveil\w*|launch\w*|introduces?|new product",
        "Earnings": r"earnings|quarterly (?:results|profit)|eps|reports? .{0,32}(?:revenue|profit|loss)|q[1-4] results",
    },
    "Macro": {
        "Rate decision": r"rate (?:cuts?|hikes?|decision|pause)|(?:cuts?|hikes?|holds?|raises?|keeps?|leaves?|lowers?) (?:interest |key |policy )?rates?",
        "Inflation": r"inflation|cpi|pce|producer prices",
        "Employment": r"payrolls?|jobs? report|unemployment|jobless claims|employment data",
        "GDP": r"gdp|gross domestic product",
        "Monetary policy": r"monetary policy|quantitative (?:easing|tightening)|bond buying",
        "Fiscal policy": r"fiscal|budget|stimulus|tax (?:cut|hike|reform)\w*",
        "Trade restriction": r"tariffs?|sanctions?|export controls?|trade (?:ban|restrictions?)",
        "Conflict and security": r"cease[ -]?fire|armed conflict|air[ -]?strikes?|blockade|peace talks|invasion",
        "Supply disruption": r"opec\w*|supply (?:disruption|shock|cut|shortage)\w*|oil output|pipeline outage",
        "Central bank statement": r"central bank|fomc|fed|ecb|rbi|bank of england",
    },
}


def classify(title: str, analysis: dict, publisher: str | None) -> dict | None:
    kind = analysis["asset_class"]
    groups = ["Macro"]
    if kind in ("crypto", "market"):
        groups.insert(0, "Crypto")
    if kind in ("equity", "etf", "index", "market"):
        groups.insert(0, "Equity")
    match = next(
        (
            (g, name)
            for g in groups
            for name, pattern in RULES[g].items()
            if contains(title, pattern)
        ),
        None,
    )
    if not match:
        return None
    issuer = any(
        (publisher or "").casefold() == name.casefold()
        for name in analysis["related_entities"]
        if name
    )
    status, confidence = "reported", 0.7
    if contains(
        title, r"rumou?r\w*|unconfirmed|unverified|speculat\w*|allegedly|reportedly|sources say"
    ):
        status, confidence = "rumour", 0.35
    elif contains(title, r"opinion|editorial|i think|my view|column"):
        status, confidence = "opinion", 0.3
    elif "?" in title or contains(
        title,
        r"if|may|might|could|would|should|will|can|weighs?|considering|proposed|eyes|aims?|hoping|expects?|expected|likely|possible|potential|forecast\w*|predict\w*|preview|ahead of|poised|plans? to|set to|seeks?|hopes?|bets?|odds",
    ):
        status, confidence = "forecast", 0.4
    elif contains(
        title, r"analysis|explainer|explained|commentary|why|how|what it means|takeaways"
    ):
        status, confidence = "commentary", 0.4
    elif (
        issuer
        and contains(title, r"announces|confirms|declares|reports|completes|publishes")
        and not contains(title, r"not|no|denies|consider\w*|propos\w*|talks")
    ):
        status, confidence = "confirmed", 0.9
    return dict(category=match[0], subtype=match[1], confirmation=status, confidence=confidence)


def same_event(a: str, b: str, subtype: str) -> bool:
    """Candidates already share a listing, subtype and bounded publication window."""
    left, right = headline(a), headline(b)
    if left == right:
        return True
    quarters = [set(re.findall(r"\b(?:q[1-4]|20\d\d)\b", t)) for t in (left, right)]
    for prefix in ("q", "20"):
        a_periods, b_periods = ({q for q in values if q.startswith(prefix)} for values in quarters)
        if a_periods and b_periods and a_periods.isdisjoint(b_periods):
            return False
    if subtype in {"Earnings", "Stock split", "Dividend", "Buyback"}:
        return True
    stop = {
        "the",
        "a",
        "to",
        "for",
        "of",
        "and",
        "as",
        "in",
        "on",
        "at",
        "by",
        "after",
        "with",
        "is",
        "its",
        "new",
    }
    x, y = (set(t.split()) - stop for t in (left, right))
    return (len(x & y) >= 2 and len(x & y) >= 0.5 * min(len(x), len(y))) or SequenceMatcher(
        None, left, right
    ).ratio() >= 0.83
