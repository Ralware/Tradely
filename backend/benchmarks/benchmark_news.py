"""Small synthetic World feed benchmark. Grades 3 major, 2 relevant, 1 minor, 0 noise."""

from datetime import UTC, datetime, timedelta
from math import log2
from statistics import median

from app.services.news_analysis import analyze, deduplicate
from app.services.news_ranking import rank

# Independent of generated labels: grade, age in hours, event, publisher, headline.
LABELS = [
    (3, 1, "vote", "Reuters", "Kenya election results confirmed by parliament"),
    (3, 2, "ceasefire", "AP", "Sudan ceasefire agreement opens humanitarian corridors"),
    (3, 3, "quake", "NHK", "Japan earthquake triggers tsunami emergency"),
    (3, 2, "rates", "Reuters", "Federal Reserve cuts interest rates as inflation eases"),
    (3, 4, "grid", "Wire", "Ukraine power grid shutdown after missile strikes"),
    (3, 5, "policy", "Wire", "EU approves sanctions on Russian oil exports"),
    (3, 1, "flood", "Radio", "Brazil declares emergency after widespread floods"),
    (2, 4, "payroll", "Journal", "Canada employment report shows payrolls declined"),
    (2, 3, "breach", "Newsroom", "France investigates ransomware attack on hospitals"),
    (2, 8, "currency", "Markets", "Japan central bank announces monetary policy decision"),
    (2, 6, "deal", "Dispatch", "India and Australia sign bilateral trade agreement"),
    (2, 5, "chips", "Tech", "Taiwan raises semiconductor exports forecast"),
    (2, 5, "outage", "Technology", "Cyberattack disrupts European payment infrastructure"),
    (2, 9, "gas", "Business", "OPEC outlook for natural gas demand revised"),
    (2, 3, "digital", "Journal", "Bitcoin exchange reports customer data breach"),
    (2, 8, "strike", "Local", "Port strike disrupts shipping in Argentina"),
    (1, 0.1, "gossip", "Opinion", "Opinion: government minister denies election rumours"),
    (1, 0.2, "game", "Newsroom", "Political parties debate cabinet appointments"),
    (1, 0.5, "calendar", "Business", "Analysts preview the week in financial markets"),
    (1, 0.5, "stocks", "Journal", "Stock index little changed as trading opens"),
    (0, 0.2, "directory", "Portal", "Bitcoin (BTC-USD) Live Price, News, Chart & Price History"),
    (0, 0.1, "recipe", "Recipes", "Who fed the team after the vote on apple pie?"),
    (0, 0.3, "sport", "Sport", "President congratulates gold medal winner"),
    (0, 240, "old", "Reuters", "United Nations approves emergency sanctions after war in Syria"),
    (
        0,
        165,
        "oldvote",
        "BBC",
        "United States election results spark political crisis and market collapse",
    ),
    (
        0,
        192,
        "oldrate",
        "Wire",
        "European Central Bank cuts interest rates after energy price collapse",
    ),
    (
        0,
        360,
        "oldquake",
        "AP",
        "Indonesia earthquake triggers emergency and infrastructure shutdown",
    ),
    (0, 0.1, "promo", "Ad", "Sponsored technology stocks to buy now"),
    (3, 1.2, "vote", "Syndicate", "Kenya election results confirmed by parliament!"),
    (
        3,
        2.3,
        "ceasefire",
        "Syndicate",
        "Sudan ceasefire agreement opens humanitarian corridors - AP",
    ),
    (3, 3.1, "quake", "Regional", "Japan earthquake triggers tsunami emergency - Reuters"),
    (3, 2.2, "rates", "Regional", "Federal Reserve cuts interest rates as inflation eases"),
]
NOW = datetime(2026, 10, 1, tzinfo=UTC)


def evaluate(k=10):
    target = dict(topic="world", entity="World news", asset_class="world")
    rows = []
    for i, (_, hours, _, publisher, title) in enumerate(LABELS):
        stamp = NOW - timedelta(hours=hours)
        raw = dict(
            title=title,
            publisher=publisher,
            published_at=stamp.isoformat(),
            article_url=f"https://news.example/{i}",
        )
        article = analyze(raw, target, NOW)
        if article:
            rows.append(
                {
                    **article,
                    **article["analysis"],
                    "id": str(i),
                    "related_symbols": [],
                    "published_at_us": int(stamp.timestamp() * 1e6),
                }
            )
    top = rank(deduplicate(rows), "world", NOW, {}, "relevance")[:k]
    grades = {story: grade for grade, _, story, _, _ in LABELS}
    seen = set()
    gains = []
    ages = []
    for row in top:
        grade, age, story, _, _ = LABELS[int(row["id"])]
        gains.append(0 if story in seen else grade)
        seen.add(story)
        ages.append(age)

    def dcg(values):
        return sum((2**v - 1) / log2(i + 2) for i, v in enumerate(values))

    hits = sum(v >= 2 for v in gains)
    return dict(
        k=k,
        precision=hits / k,
        recall=hits / sum(v >= 2 for v in grades.values()),
        ndcg=round(dcg(gains) / dcg(sorted(grades.values(), reverse=True)[:k]), 4),
        duplicates=(k - len(seen)) / k,
        sources=len({r["publisher"] for r in top}),
        topics=len({r["primary_category"] for r in top}),
        countries=len({c for r in top for c in r["countries"]}),
        median_hours=median(ages),
        ids=[r["id"] for r in top],
    )


if __name__ == "__main__":
    for cutoff in (5, 10, 20):
        print(evaluate(cutoff))
