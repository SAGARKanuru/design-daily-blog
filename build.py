#!/usr/bin/env python3
"""Build the static blog into _site/.

A post is published only once its date has come: start_date + (day number - 1).
GitHub Actions runs this every morning, so a new post goes live each day
without anyone making a commit.

    python build.py                     # publish whatever is due today
    python build.py --all               # preview every post, ignoring dates
    python build.py --date 2026-12-10   # build as if today were that date
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import re
import shutil
import tomllib
from dataclasses import dataclass
from email.utils import format_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import markdown
from pygments.formatters import HtmlFormatter

ROOT = Path(__file__).resolve().parent
POSTS_DIR = ROOT / "posts"
ASSETS_DIR = ROOT / "assets"
OUT = ROOT / "_site"
FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def esc(text: str) -> str:
    return html.escape(text, quote=True)


@dataclass
class Post:
    day: int
    slug: str
    title: str
    summary: str
    topic: str
    body_md: str
    date: dt.date
    body_html: str = ""

    @property
    def url(self) -> str:
        return f"posts/{self.slug}.html"


def load_config() -> dict:
    with open(ROOT / "config.toml", "rb") as f:
        return tomllib.load(f)


def parse_post(path: Path, start: dt.date) -> Post:
    text = path.read_text(encoding="utf-8")
    match = FRONT_MATTER.match(text)
    if not match:
        raise SystemExit(f"{path.name}: missing front matter")
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip().strip('"')
    day_str, _, slug = path.stem.partition("-")
    day = int(day_str)
    return Post(
        day=day,
        slug=slug,
        title=meta["title"],
        summary=meta.get("summary", ""),
        topic=meta.get("topic", "General"),
        body_md=text[match.end():],
        date=start + dt.timedelta(days=day - 1),
    )


def render_markdown(source: str) -> str:
    md = markdown.Markdown(
        extensions=["fenced_code", "codehilite", "tables", "sane_lists", "toc"],
        extension_configs={"codehilite": {"css_class": "codehilite", "guess_lang": False}},
    )
    return md.convert(source)


def page(cfg: dict, title: str, body: str, prefix: str, description: str = "", path: str = "") -> str:
    year = dt.date.today().year
    desc = esc(description or cfg["tagline"])
    url = f"{cfg['base_url'].rstrip('/')}/{path}"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{desc}">
<meta property="og:type" content="article">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{url}">
<meta property="og:site_name" content="{esc(cfg['title'])}">
<meta name="twitter:card" content="summary">
<link rel="canonical" href="{url}">
<link rel="stylesheet" href="{prefix}assets/style.css">
<link rel="stylesheet" href="{prefix}assets/pygments.css">
<link rel="alternate" type="application/rss+xml" title="{esc(cfg['title'])}" href="{prefix}feed.xml">
</head>
<body>
<header class="site">
  <a class="brand" href="{prefix}index.html">{esc(cfg['title'])}</a>
  <nav><a href="{prefix}index.html">Latest</a><a href="{prefix}roadmap.html">Roadmap</a><a href="{prefix}feed.xml">RSS</a></nav>
</header>
<main>
{body}
</main>
<footer class="site">© {year} {esc(cfg['author'])} · A new post every day · <a href="{prefix}feed.xml">Subscribe via RSS</a></footer>
</body>
</html>
"""


def fmt_date(d: dt.date) -> str:
    return d.strftime("%a, %d %b %Y")


FOLLOW_LINKS = [
    ("newsletter_url", "📬 Get it by email"),
    ("linkedin_url", "LinkedIn"),
    ("x_url", "X / Twitter"),
    ("youtube_url", "YouTube"),
    ("github_url", "GitHub"),
    ("whatsapp_channel_url", "WhatsApp channel"),
]


def reading_minutes(md_text: str) -> int:
    return max(1, round(len(md_text.split()) / 200))


def follow_box(cfg: dict, prefix: str) -> str:
    links = [f'<a class="btn" href="{esc(cfg[k])}">{label}</a>' for k, label in FOLLOW_LINKS if cfg.get(k)]
    links.append(f'<a class="btn ghost" href="{prefix}feed.xml">RSS feed</a>')
    return f"""<aside class="follow">
<h3>Don't miss tomorrow's post</h3>
<p>One design idea a day, explained with real code from a real app. Follow along and in 35 days you'll be able to read architecture diagrams and design reviews with confidence.</p>
<div class="btns">{''.join(links)}</div>
</aside>"""


def share_bar(cfg: dict, post: Post) -> str:
    from urllib.parse import quote
    url = quote(f"{cfg['base_url'].rstrip('/')}/{post.url}", safe="")
    text = quote(f"{post.title}: {post.summary}", safe="")
    return f"""<p class="share">Found this useful? Share it:
<a href="https://www.linkedin.com/sharing/share-offsite/?url={url}">LinkedIn</a>
<a href="https://twitter.com/intent/tweet?text={text}&amp;url={url}">X</a>
<a href="https://wa.me/?text={text}%20{url}">WhatsApp</a></p>"""


def post_page(cfg: dict, post: Post, prev: Post | None, nxt: Post | None, nxt_live: bool, total: int) -> str:
    nav = ['<nav class="pager">']
    nav.append(
        f'<a class="prev" href="{prev.slug}.html">← Day {prev.day}: {esc(prev.title)}</a>' if prev else "<span></span>"
    )
    if nxt and nxt_live:
        nav.append(f'<a class="next" href="{nxt.slug}.html">Day {nxt.day}: {esc(nxt.title)} →</a>')
    elif nxt:
        nav.append(f'<span class="next upcoming">Tomorrow: {esc(nxt.title)}</span>')
    else:
        nav.append('<span class="next upcoming">That was the final post. Thanks for reading!</span>')
    nav.append("</nav>")
    pct = round(post.day / total * 100)
    teaser = ""
    if nxt:
        teaser = f'<p class="cliff">🔔 <strong>Tomorrow, Day {nxt.day}:</strong> {esc(nxt.title)}. {esc(nxt.summary)}</p>'
    body = f"""<div class="progress-bar" title="Day {post.day} of {total}"><span style="width:{pct}%"></span></div>
<article class="post">
<p class="meta"><span class="topic">{esc(post.topic)}</span> Day {post.day} of {total} · {fmt_date(post.date)} · {reading_minutes(post.body_md)} min read</p>
<h1>{esc(post.title)}</h1>
<p class="lede">{esc(post.summary)}</p>
{post.body_html}
</article>
{share_bar(cfg, post)}
{teaser}
{follow_box(cfg, "../")}
{''.join(nav)}"""
    return page(cfg, f"{post.title} · {cfg['title']}", body, "../", post.summary, post.url)


def card(post: Post, prefix: str = "") -> str:
    return f"""<li class="card">
  <p class="meta"><span class="topic">{esc(post.topic)}</span> Day {post.day} · {fmt_date(post.date)} · {reading_minutes(post.body_md)} min</p>
  <h2><a href="{prefix}{post.url}">{esc(post.title)}</a></h2>
  <p>{esc(post.summary)}</p>
</li>"""


def index_page(cfg: dict, live: list[Post], upcoming: list[Post]) -> str:
    if not live:
        first = upcoming[0] if upcoming else None
        when = f" on {fmt_date(first.date)}" if first else ""
        body = f'<section class="hero"><h1>{esc(cfg["title"])}</h1><p>{esc(cfg["tagline"])}</p><p>The first post goes live{when}.</p></section>' + follow_box(cfg, "")
        return page(cfg, cfg["title"], body, "")
    newest = list(reversed(live))
    teaser = ""
    if upcoming:
        teaser = f'<p class="tomorrow">Coming tomorrow: <strong>{esc(upcoming[0].title)}</strong></p>'
    body = f"""<section class="hero">
<h1>{esc(cfg['title'])}</h1>
<p>{esc(cfg['tagline'])}</p>
<p class="progress">{len(live)} of {len(live) + len(upcoming)} posts published</p>
{teaser}
</section>
<ul class="cards">
{''.join(card(p) for p in newest)}
</ul>
{follow_box(cfg, "")}"""
    return page(cfg, cfg["title"], body, "")


def roadmap_page(cfg: dict, posts: list[Post], live_days: set[int]) -> str:
    rows, current = [], None
    for p in posts:
        if p.topic != current:
            if current is not None:
                rows.append("</ol>")
            current = p.topic
            rows.append(f'<h2>{esc(current)}</h2><ol class="roadmap">')
        if p.day in live_days:
            rows.append(f'<li><span class="day">Day {p.day}</span> <a href="{p.url}">{esc(p.title)}</a></li>')
        else:
            rows.append(
                f'<li class="upcoming"><span class="day">Day {p.day}</span> {esc(p.title)} <em>({fmt_date(p.date)})</em></li>'
            )
    rows.append("</ol>")
    body = '<section class="hero"><h1>Roadmap</h1><p>The whole series. Each topic builds on the one before it.</p></section>' + "".join(rows)
    return page(cfg, f"Roadmap · {cfg['title']}", body, "")


def feed(cfg: dict, live: list[Post], tz: ZoneInfo) -> str:
    base = cfg["base_url"].rstrip("/")
    items = []
    for p in reversed(live[-20:]):
        when = dt.datetime.combine(p.date, dt.time(6, 0), tzinfo=tz)
        items.append(
            f"""<item><title>{esc(p.title)}</title><link>{base}/{p.url}</link><guid>{base}/{p.url}</guid>
<pubDate>{format_datetime(when)}</pubDate><category>{esc(p.topic)}</category><description>{esc(p.summary)}</description></item>"""
        )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
<title>{esc(cfg['title'])}</title><link>{base}/</link><description>{esc(cfg['tagline'])}</description>
{''.join(items)}
</channel></rss>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--all", action="store_true", help="publish every post regardless of date (preview)")
    parser.add_argument("--date", help="build as if today were this date (YYYY-MM-DD)")
    args = parser.parse_args()

    cfg = load_config()
    tz = ZoneInfo(cfg.get("timezone", "UTC"))
    start = dt.date.fromisoformat(cfg["start_date"])
    today = dt.date.fromisoformat(args.date) if args.date else dt.datetime.now(tz).date()

    posts = sorted((parse_post(p, start) for p in POSTS_DIR.glob("*.md")), key=lambda p: p.day)
    days = [p.day for p in posts]
    if days != list(range(1, len(posts) + 1)):
        raise SystemExit(f"Post numbers must run 1..N with no gaps or duplicates, got {days}")

    live = posts if args.all else [p for p in posts if p.date <= today]
    upcoming = posts[len(live):]
    live_days = {p.day for p in live}

    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "posts").mkdir(parents=True)
    shutil.copytree(ASSETS_DIR, OUT / "assets")
    (OUT / "assets" / "pygments.css").write_text(
        HtmlFormatter(style="github-dark").get_style_defs(".codehilite"), encoding="utf-8"
    )
    (OUT / ".nojekyll").write_text("")

    for i, post in enumerate(live):
        post.body_html = render_markdown(post.body_md)
        prev = live[i - 1] if i > 0 else None
        nxt = posts[i + 1] if i + 1 < len(posts) else None
        html_out = post_page(cfg, post, prev, nxt, nxt is not None and nxt.day in live_days, len(posts))
        (OUT / post.url).write_text(html_out, encoding="utf-8")

    (OUT / "index.html").write_text(index_page(cfg, live, upcoming), encoding="utf-8")
    (OUT / "roadmap.html").write_text(roadmap_page(cfg, posts, live_days), encoding="utf-8")
    (OUT / "feed.xml").write_text(feed(cfg, live, tz), encoding="utf-8")

    print(f"Built {len(live)}/{len(posts)} posts for {today.isoformat()} → {OUT.relative_to(ROOT)}/")
    if upcoming:
        print(f"Next up: Day {upcoming[0].day} '{upcoming[0].title}' on {upcoming[0].date.isoformat()}")


if __name__ == "__main__":
    main()
