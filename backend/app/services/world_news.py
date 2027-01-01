"""Topic discovery and evidence extraction, independent of the instrument catalogue."""

import re
import unicodedata
from typing import Any

TOPICS = {
    "general": "General news",
    "technology": "Technology",
    "world": "World news",
    "politics": "Politics",
    "geopolitics": "Geopolitics",
    "conflict": "Wars and conflicts",
    "economics": "Economics",
    "finance": "Financial markets",
}
# The core query remains active while the regional and specialist query rotates.
QUERIES = {
    "general": (
        "environment OR education OR disaster OR health OR science OR infrastructure",
        "weather OR emergency OR transport OR society OR culture OR space OR medical",
    ),
    "technology": (
        'technology OR "artificial intelligence" OR semiconductor OR cybersecurity',
        "cyberattack OR ransomware OR software OR microchips OR robotics",
    ),
    "politics": (
        'election OR parliament OR legislation OR "government policy" OR "prime minister" OR president OR "public policy"',
        'cabinet OR impeachment OR "political crisis" OR referendum OR government OR congress',
    ),
    "geopolitics": (
        'sanctions OR tariffs OR diplomacy OR "trade dispute" OR "international relations" OR "trade restrictions"',
        'treaty OR "strategic alliance" OR "trade agreement" OR "security summit" OR "export ban"',
    ),
    "conflict": (
        'ceasefire OR airstrike OR invasion OR "peace talks" OR "armed conflict"',
        'military OR refugees OR "humanitarian crisis" OR "forced displacement" OR blockade OR "regional security"',
    ),
    "economics": (
        'inflation OR GDP OR unemployment OR "central bank" OR "interest rates"',
        'budget OR recession OR employment OR payrolls OR "fiscal policy" OR "monetary policy" OR "international trade"',
    ),
    "finance": (
        "equities OR cryptocurrency OR forex OR bonds OR commodities OR ETF OR earnings",
        'stocks OR "stock index" OR yields OR "securities regulator" OR IPO',
    ),
    "world": (
        'election OR sanctions OR ceasefire OR inflation OR earthquake OR epidemic OR technology OR energy OR "stock market"',
        "cyberattack OR flood OR wildfire OR infrastructure OR scientific OR climate OR merger OR outage OR breakthrough",
    ),
}
REGIONS = (
    'Africa OR Nigeria OR Kenya OR "African Union"',
    "Europe OR France OR Ukraine OR NATO",
    "Asia OR India OR China OR Japan",
    "Brazil OR Argentina OR Mexico OR Colombia",
    'Canada OR "United States" OR Washington',
    '"Middle East" OR Iran OR Israel OR Gaza',
    "Pacific OR Australia OR Indonesia OR Philippines",
    '"United Nations" OR WHO OR IMF OR WTO',
)


def discovery(scope: str, slot: int) -> tuple[list[str], str]:
    core, secondary = QUERIES[scope]
    # Offset each complete rotation to avoid permanently pairing a specialist
    # with only half of the regions when the cycle lengths share a divisor.
    region = REGIONS[(slot + slot // len(REGIONS)) % len(REGIONS)]
    specialist = secondary if scope != "world" else list(QUERIES.values())[slot % len(QUERIES)][1]
    # Long nested RSS queries frequently yield empty responses. Keep a
    # short rolling group of primary terms, and send geography to DOC.
    terms = core.split(" OR ")
    extra = specialist.split(" OR ")
    picks = [terms[slot % len(terms)], terms[(slot + 1) % len(terms)], extra[slot % len(extra)]]
    # DOC treats adjacent groups as AND. Do not require an unrelated
    # geography on targeted queries. Include core terms even in specialist slots.
    terms_doc = picks + [extra[(slot + 1) % len(extra)]]
    if scope == "world":
        terms_doc.append(region.split(" OR ")[slot % len(region.split(" OR "))])
    return [" OR ".join(picks)], "(" + " OR ".join(dict.fromkeys(terms_doc)) + ")"


RULES = {
    "Politics": r"elect(?:ion|ions|ed|oral)|vot(?:es?|ing)|referendum|parliament\w*|president\w*|prime minister|legislat\w*|lawmaker\w*|senate|cabinet|government|congress|white house|downing street|foreign ministry|opposition|resigns?|impeachment|protests?|coup|political|coalition",
    "Geopolitics": r"geopolitic\w*|sanctions?|tariffs?|trade (?:war|dispute|agreement|deal)|diploma(?:cy|ts?|tic\w*)|treaty|(?:military|security|strategic|defen[cs]e) alliances?|(?:security|peace|NATO|G[78]|G20|BRICS|EU|international|bilateral) summit|regional security|embargo|energy security|export (?:controls?|ban)|international relations|nato|united nations|bilateral",
    "Wars and conflicts": r"war(?! on\b)|armed conflict|conflict|military|missiles?|cease[ -]?fire|peace (?:deal|talks|negotiations)|invasion|troops?|air[ -]?strikes?|humanitarian (?:crisis|situation|disaster|aid|relief|corridor|pause|access|emergency|suffering)|refugees?|blockade|fighting (?:in|between|near|along)|shelling|truce|hostages?|army|navy|forced displacement|displaced (?:people|families|civilians)|peacekeeping",
    "Economics": r"econom\w*|inflation|central bank\w*|monetary|interest rates?|rate (?:hikes?|cuts?|decision)|bank of (?:england|japan|canada)|labou?r market|nonfarm|job growth|GDP|CPI|payrolls?|employment|unemployment|jobless|fiscal|budget|recession|sovereign debt|exports?|imports?|tariffs?|fed(?:eral reserve)?|ECB|RBI",
    "Financial markets": r"stocks?|share prices?|shares(?!\s+(?:his|her|their|its|a|an|the)\b)|equities|forex|currenc\w*|bonds?|yields?|ETF\w*|index|indices|earnings|IPO|securities|securities regulation|markets?|investors?|crypto\w*|bitcoin|ethereum",
    "Energy": r"energy|(?<!olive )oil|petroleum|natural gas|LNG|OPEC\w*|refiner\w*|electricity|renewables?|solar power",
    "Commodities": r"commodit\w*|crude|(?<!olive )oil|petroleum|bullion|wheat|copper|gold (?:price|future)\w*|natural gas",
    "Technology": r"technology|artificial intelligence|AI|software|semiconductor\w*|microchips?|robot\w*|chipmakers?|data cent\w*",
    "Cybersecurity": r"cyber\w*|ransomware|data breach\w*|malware|hacking|phishing|security vulnerabilit\w*",
    "Disasters": r"disaster\w*|earthquake\w*|flood\w*|wildfires?|hurricane\w*|cyclone\w*|typhoon\w*|tsunami|drought|landslide\w*",
    "Public health": r"public health|health (?:crisis|emergency|alert|officials|agency)|outbreak\w*|pandemic|epidemic|disease\w*|vaccin\w*|virus|hospitals?",
    "Science": r"science|scientific|discover\w*|researchers?|scientists?|spacecraft|astronom\w*|breakthrough|NASA|satellite\w*",
    "Infrastructure": r"infrastructure|ports?|shipping|pipeline\w*|railway\w*|bridges?|power grid|blackout\w*|supply chain\w*|outage\w*|canal|airport\w*",
    "Business": r"merger\w*|acquisition\w*|companies|company|business\w*|bankruptcy|layoffs?|factory|manufactur\w*|industry|industries",
    "Society": r"education|schools?|universit\w*|society|culture|museums?|heritage|housing|public safety",
    "Environment": r"weather|climate|environment\w*|carbon|emissions?|pollution|conservation|biodiversity|deforestation",
}
PATTERNS = {k: re.compile(rf"(?<!\w)(?:{v})(?!\w)", re.I) for k, v in RULES.items()}
COUNTRIES = "India|China|Russia|Ukraine|Israel|Iran|Lebanon|Syria|Japan|Pakistan|Brazil|Indonesia|Australia|Germany|France|Canada|Mexico|Nigeria|Kenya|Egypt|Sudan|Turkey|South Korea|North Korea|Saudi Arabia|Argentina|Colombia|Philippines|United States|United Kingdom|Bangladesh|Taiwan|Spain|Italy|Venezuela|South Africa|Poland|Portugal|Netherlands|Belgium|Greece|Vietnam|Thailand|Malaysia|Myanmar|Afghanistan|Iraq|Yemen|Jordan|Qatar|United Arab Emirates|Ethiopia|Somalia|Morocco|Algeria|Chile|Peru|New Zealand|Sweden|Norway|Finland|Denmark|Ireland|Switzerland|Nepal|Sri Lanka|Cuba"
REGION_NAMES = "Middle East|Africa|South Asia|Southeast Asia|East Asia|Asia|Europe|Latin America|North America|South America|Pacific|Caribbean|Sahel|Gaza|Red Sea|Strait of Hormuz|Eurozone"
ENTITIES = {
    "United Nations": r"United Nations|UN",
    "European Union": r"EU|European Union",
    "NATO": "NATO",
    "World Health Organization": r"World Health Organization|WHO",
    "IMF": "IMF|International Monetary Fund",
    "Federal Reserve": r"Federal Reserve|FOMC|Fed",
    "European Central Bank": "European Central Bank|ECB",
    "Reserve Bank of India": "Reserve Bank of India|RBI",
    "Bank of England": "Bank of England|BoE",
    "Bank of Japan": "Bank of Japan|BoJ",
    "Bank of Canada": "Bank of Canada",
    "UN Security Council": "UN Security Council|UNSC",
    "European Commission": "European Commission",
    "African Union": "African Union",
    "White House": "White House",
    "US Congress": r"US Congress|U\.S\. Congress",
    "Crude oil": r"Brent crude|WTI|[Cc]rude oil",
    "Natural gas": r"[Nn]atural gas|LNG",
    "World Bank": "World Bank",
    "WTO": "WTO|World Trade Organization",
    "OPEC": "OPEC",
    "NASA": "NASA",
    "Bitcoin": "Bitcoin|BTC",
    "Ethereum": "Ethereum|ETH",
    "Apple": r"Apple Inc\.?|Apple (?=shares|stock|earnings|iPhone|announces)|AAPL",
    "Microsoft": "Microsoft|MSFT",
    "NVIDIA": "Nvidia|NVIDIA|NVDA",
    "Tesla": "Tesla|TSLA",
    "S&P 500": "S&P 500",
    "NIFTY 50": "NIFTY 50|Nifty 50",
}
LABELS = [
    ("correction", r"correction|corrected|retraction|retracts?"),
    ("disputed", r"disputed|denies|denied|refutes?|contradicts?"),
    ("opinion", r"opinion|editorial|commentary|column"),
    ("unverified", r"unverified|unconfirmed|rumou?rs?|reportedly|sources say"),
    ("allegation", r"alleg\w*|accuse\w*|claims?"),
    ("official statement", r"ministry says|government announces|official statement|president says"),
]


def names(text: str, choices: str) -> list[str]:
    return sorted({m.title() for m in re.findall(rf"\b(?:{choices})\b", text, re.I)})


def classify_world(raw: dict, title: str, summary: str | None, scope: str) -> dict | None:
    text = unicodedata.normalize("NFKC", title + " " + (summary or ""))
    if re.search(
        r"\b(?:sponsored|promo code|buy now|advertorial|presale|coupon code)\b", title, re.I
    ):
        return None
    weights = {k: 3 if p.search(title) else 1 for k, p in PATTERNS.items() if p.search(text)}
    if re.search(r"\bsummit\b", text, re.I) and re.search(
        r"\b(?:foreign ministers?|world leaders?|heads of state|diplomacy|presidents?|prime ministers?)\b",
        text,
        re.I,
    ):
        weights.setdefault("Geopolitics", 1)
    if re.search(r"\b(?:trade war|price war|war on|war of words)\b", text, re.I) and not PATTERNS[
        "Wars and conflicts"
    ].search(re.sub(r"\bwar\b", "", text, flags=re.I)):
        weights.pop("Wars and conflicts", None)
    if (
        "Economics" in weights
        and re.search(r"\bfed\b", text)
        and not PATTERNS["Economics"].search(re.sub(r"\bfed\b", "", text))
    ):
        weights.pop("Economics")
    if raw.get("provider_topic") in RULES:
        topic = raw["provider_topic"]
        weights[topic] = weights.get(topic, 0) + 3
    if "Politics" in weights and re.search(
        r"\b(?:gold medal|championship|tournament|sports team)\b", title, re.I
    ):
        political = re.sub(r"\bpresident\w*\b", "", text, flags=re.I)
        if not PATTERNS["Politics"].search(political):
            weights.pop("Politics")
    # Secondary subjects require concrete context. A trade war alone is not armed conflict.
    if re.search(r"\b(?:sanctions?|trade restrictions?|export controls?)\b", text, re.I):
        for label in ("Geopolitics", "Politics", "Economics"):
            weights.setdefault(label, 1)
    if re.search(r"\b(?:cease[ -]?fire|peace (?:talks|negotiations|treaty))\b", text, re.I):
        for label in ("Wars and conflicts", "Geopolitics", "Politics"):
            weights.setdefault(label, 1)
    if (
        "Economics" in weights
        and re.search(r"\b(?:rates?|monetary policy|bond purchases)\b", text, re.I)
        and re.search(
            r"\b(?:central bank|bank of (?:england|japan|canada)|fed|federal reserve|ecb|rbi|fomc)\b",
            text,
            re.I,
        )
    ):
        weights.setdefault("Financial markets", 1)
    if "Energy" in weights and re.search(
        r"\b(?:embargo|blockade|supply disruption|export ban)\b", text, re.I
    ):
        for label in ("Economics", "Commodities", "Geopolitics"):
            weights.setdefault(label, 1)
    if "Cybersecurity" in weights and scope == "technology":
        weights.setdefault("Technology", 1)
    if "Wars and conflicts" in weights and re.search(
        r"\b(?:cease[ -]?fire|air[ -]?strike|invasion|armed conflict|peace talks|hostages?|humanitarian crisis)\b",
        title,
        re.I,
    ):
        weights["Wars and conflicts"] += 1
    countries = names(text, COUNTRIES)
    for alias, country in [
        (r"USA?|U\.S|White House", "United States"),
        (r"UK|U\.K|Downing Street", "United Kingdom"),
        (r"DR Congo|Congolese", "Democratic Republic of the Congo"),
        ("Cuban", "Cuba"),
        ("Russian", "Russia"),
        ("Ukrainian", "Ukraine"),
        ("Chinese", "China"),
        ("Japanese", "Japan"),
        ("Israeli", "Israel"),
        ("Iranian", "Iran"),
        ("French", "France"),
        ("German", "Germany"),
        ("British", "United Kingdom"),
    ]:
        if re.search(rf"\b(?:{alias})\b", text) and country not in countries:
            countries.append(country)
    regions = names(text, REGION_NAMES)
    entities = [
        name
        for name, pattern in ENTITIES.items()
        if re.search(rf"(?<!\w)(?:{pattern})(?!\w)", text)
    ]
    if not weights and not re.search(
        r"\b(?:emergency|evacuat\w*|crisis|catastrophe|missing|fatalities|rescue|historic)\b",
        text,
        re.I,
    ):
        return None
    if scope == "general" and not set(weights).intersection(
        {
            "Society",
            "Public health",
            "Infrastructure",
            "Environment",
            "Science",
            "Disasters",
            "Technology",
            "Cybersecurity",
        }
    ):
        return None
    if scope not in ("world", "general") and TOPICS[scope] not in weights:
        return None
    topics = sorted(weights, key=lambda k: -weights[k]) or ["World news"]
    labels = [name for name, pattern in LABELS if re.search(rf"\b(?:{pattern})\b", title, re.I)]
    if raw.get("official") and "official statement" not in labels:
        labels.append("official statement")
    if not labels:
        labels = ["reported"]
    significant = bool(
        re.search(
            r"\b(?:declares?|approves?|passes|emergency|results?|shutdown|invasion|earthquake|ceasefire|sanctions?|outbreak|blockade|cuts?|hikes?|collapse|breakthrough|state of emergency)\b",
            title,
            re.I,
        )
    )
    # Scheduled releases carry information even without a policy change,
    # but should not receive the full emergency/decision bonus.
    release = bool(
        re.search(
            r"\b(?:employment report|nonfarm payrolls|inflation report|GDP (?:data|report)|rate decision)\b",
            title,
            re.I,
        )
    )
    links = []
    if "Energy" in topics and (
        "Geopolitics" in topics or "Wars and conflicts" in topics or "Infrastructure" in topics
    ):
        links += ["Crude oil", "Energy equities", "CAD", "NOK"]
    if "Economics" in topics:
        for entity, assets in {
            "Federal Reserve": ["USD", "US Treasuries", "S&P 500"],
            "European Central Bank": ["EUR", "Eurozone bonds"],
            "Reserve Bank of India": ["INR", "NIFTY 50"],
        }.items():
            if entity in entities or (
                raw.get("official") and str(raw.get("publisher")).startswith(entity)
            ):
                links.extend(assets)
    if ("Technology" in topics or "Cybersecurity" in topics) and (
        "Business" in topics or "Financial markets" in topics
    ):
        links.append("Technology equities")
    if "Infrastructure" in topics and "Wars and conflicts" in topics:
        links.append("Shipping")
    basis = min(
        1.0,
        0.25
        + 0.12 * max(weights.values(), default=0)
        + 0.1 * bool(entities)
        + 0.1 * bool(countries)
        + 0.1 * bool(raw.get("provider_topic")),
    )
    return dict(
        categories=topics,
        classification_signals=weights,
        primary_category=topics[0],
        countries=countries,
        regions=regions,
        related_entities=sorted(set(entities + countries + regions)),
        classification_confidence=round(basis, 2),
        evidence=labels,
        significance=min(
            1.0, 0.3 + (0.35 if significant else 0.15 if release else 0) + 0.1 * min(len(topics), 3)
        ),
        research_hypotheses=sorted(set(links + entities_intersection(entities))),
        language=raw.get("language"),
        publisher_country=raw.get("publisher_country"),
        provider_seen_at=raw.get("provider_seen_at"),
        occurred_at=raw.get("occurred_at") if raw.get("official") else None,
        provider_updated_at=raw.get("provider_updated_at"),
        update_status="correction"
        if "correction" in labels
        else "updated"
        if re.search(r"\bupdated?\b", title, re.I)
        else None,
    )


def entities_intersection(entities: list[str]) -> list[str]:
    return sorted(
        set(entities)
        & {"Bitcoin", "Ethereum", "Apple", "Microsoft", "NVIDIA", "Tesla", "S&P 500", "NIFTY 50"}
    )


def targets(db: Any, configured: dict) -> dict:
    """Only explicitly linked local listings. Never resolve via an external search."""
    mapping = {
        "Bitcoin": ["crypto:BINANCE:BTCUSDT"],
        "Ethereum": ["crypto:BINANCE:ETHUSDT"],
        "Apple": ["global:NASDAQ:AAPL"],
        "Microsoft": ["global:NASDAQ:MSFT"],
        "NVIDIA": ["global:NASDAQ:NVDA"],
        "Tesla": ["global:NASDAQ:TSLA"],
        **configured,
    }
    result: dict[str, list[dict]] = {}
    for label, ids in list(mapping.items())[:40]:
        for iid in ids[:4]:
            row = db.get_instrument(iid)
            if row and row["market"] in {"crypto", "global", "india"}:
                result.setdefault(label, []).append(
                    dict(
                        instrument_id=iid,
                        symbol=row["symbol"],
                        asset_class="crypto" if row["market"] == "crypto" else "equity",
                    )
                )
    return result
