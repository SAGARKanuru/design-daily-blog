# Design Daily

A blog that **publishes one post every day, automatically**, teaching software design through a single running story: rebuilding **FoodDash**, a food-delivery app, in Python.

**35 posts are ready:** SOLID → DRY/KISS/YAGNI → 14 GoF design patterns → Clean Architecture → Hexagonal Architecture → Domain-Driven Design → Event-Driven Architecture → CQRS & Event Sourcing (including when *not* to use them).

Every post has the same reader-friendly structure:

1. **A hook:** a real-feeling FoodDash incident in two sentences
2. **📘 The theory:** the definition, key ideas, a structure diagram, and a benefits/costs table
3. **🍛 A real-time example:** the "before" code that caused the incident and the "after" code that fixes it
4. **🌍 Where you've seen it** and **⚠️ When NOT to use it**
5. **🧠 Quick check** (a quiz with a hidden answer) and **🏋️ Try it yourself** (a challenge)
6. A one-line takeaway, a **"Tomorrow:" cliffhanger**, share buttons and a **follow box**

## How the daily publishing works

- Each post file is numbered: `posts/07-dry-dont-repeat-yourself.md` is **Day 7**.
- Day N goes live on `start_date + (N − 1)` days (set in `config.toml`).
- A GitHub Action rebuilds the site **every morning at 06:05 IST** and deploys it to GitHub Pages. Posts that aren't due yet are left out, and they appear as "coming soon" on the roadmap page.
- **No daily commits are needed.** Push once and the series publishes itself.
- Before every deploy, `check_code.py` **runs every code example in every post** and checks that the printed output matches what the post shows. A broken example blocks the deploy.

## Setup (about 10 minutes)

1. **Create a GitHub repository** (public, e.g. `design-daily`) and push this folder to it:
   ```bash
   git init && git add . && git commit -m "Design Daily: 35-day series"
   git branch -M main
   git remote add origin https://github.com/<you>/design-daily.git
   git push -u origin main
   ```
2. In the repo, go to **Settings → Pages → Build and deployment → Source** and choose **GitHub Actions**.
3. Edit **`config.toml`**:
   - `base_url`: `https://<you>.github.io/design-daily`
   - `start_date`: the date Day 1 should go live
   - Your follow links (`newsletter_url`, `linkedin_url`, `x_url`, ...). Any you fill in appear as buttons in the "Don't miss tomorrow's post" box.
4. Commit and push. The **Actions** tab shows the first deploy, and your site is live at `base_url`.

You can also run the workflow by hand from **Actions → Publish daily post → Run workflow**.

## Working locally

```bash
pip install -r requirements.txt
python check_code.py            # run every code example (or: python check_code.py 12 13)
python build.py                 # build only what's due today
python build.py --all           # preview all 35 posts
python build.py --date 2026-12-10   # build as if it were that day
python -m http.server -d _site 8000 # then open http://localhost:8000
```

## Growing your audience

The site already has social preview cards, share buttons, an RSS feed and a follow box on every post. To promote each day's post:

```bash
python social.py           # prints today's ready-to-paste LinkedIn / X post
python social.py --day 12  # or any day
```

Tips: post at the same time every day, put the hook in the first line, and reply to comments with the "Quick check" question.

## Writing or editing posts

Posts are Markdown with a small header:

```markdown
---
title: "Strategy: Rain Surge, Gold Members and Late-Night Fees"
summary: One or two sentences shown on cards, previews and the RSS feed.
topic: Design Patterns
---

<p class="hook">Two punchy sentences that make people want to read on.</p>

## 📘 The theory
...
```

- Use ` ```python ` blocks for runnable code. Blocks in the same post share one namespace, so later blocks can use earlier classes.
- Put the exact expected output in an ` ```output ` block right after the code. `check_code.py` verifies it.
- Use ` ```text ` for diagrams and anything that shouldn't run.
- Use `<details><summary>Show answer</summary> ... </details>` for quiz answers.
- To add Day 36, create `posts/36-your-slug.md`. Numbers must run 1..N with no gaps.

## Project layout

```
config.toml                  site settings, start date, follow links
posts/NN-slug.md             the 35 posts
build.py                     static site generator (Markdown → HTML, RSS, roadmap)
check_code.py                runs and verifies every code example
social.py                    ready-to-paste social media post for each day
assets/style.css             the site's styles (light and dark mode)
.github/workflows/publish.yml   daily build and deploy to GitHub Pages
```

## Notes

- GitHub may run scheduled workflows a few minutes late at busy times.
- GitHub pauses scheduled workflows in a repository that has had no commits for 60 days. The series lasts 35 days, so this won't affect it, but if you extend it, push a commit at least every couple of months.
- To pause the series, move `start_date` later. To restart it, set `start_date` to a new date.
