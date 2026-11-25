#!/usr/bin/env python3
"""Print a ready-to-paste LinkedIn / X post for today's article (or a given day).

    python social.py            # today's post
    python social.py --day 12   # a specific day
"""
import argparse
import datetime as dt
import re
from zoneinfo import ZoneInfo

from build import POSTS_DIR, load_config, parse_post

HOOK = re.compile(r'<p class="hook">(.*?)</p>', re.S)
TAKEAWAY = re.compile(r"> \*\*Today's takeaway:\*\* (.*)")
TAGS = {
    "SOLID": "#SOLID #CleanCode",
    "DRY & KISS": "#CleanCode #SoftwareEngineering",
    "Design Patterns": "#DesignPatterns #GoF",
    "Clean Architecture": "#CleanArchitecture",
    "Hexagonal Architecture": "#HexagonalArchitecture #PortsAndAdapters",
    "Domain-Driven Design": "#DDD #DomainDrivenDesign",
    "Event-Driven Architecture": "#EventDriven #Microservices",
    "CQRS & Event Sourcing": "#CQRS #EventSourcing",
}


def strip_html(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text).strip()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--day", type=int)
    args = parser.parse_args()

    cfg = load_config()
    start = dt.date.fromisoformat(cfg["start_date"])
    posts = sorted((parse_post(p, start) for p in POSTS_DIR.glob("*.md")), key=lambda p: p.day)
    today = dt.datetime.now(ZoneInfo(cfg.get("timezone", "UTC"))).date()
    day = args.day or max(1, min(len(posts), (today - start).days + 1))
    post = posts[day - 1]

    hook = HOOK.search(post.body_md)
    takeaway = TAKEAWAY.search(post.body_md)
    url = f"{cfg['base_url'].rstrip('/')}/{post.url}"
    tags = TAGS.get(post.topic, "") + " #Python #SoftwareArchitecture"

    print(f"""📅 Day {post.day}/{len(posts)}: {post.title}

{strip_html(hook.group(1)) if hook else post.summary}

Today's post covers:
📘 the theory, in plain words
🍛 a real FoodDash incident, with before/after Python code
🧠 a quick quiz to test yourself

💡 {strip_html(takeaway.group(1)) if takeaway else post.summary}

Read it here 👉 {url}

Follow along: a new design concept every day for {len(posts)} days.
{tags}""")


if __name__ == "__main__":
    main()
