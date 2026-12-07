#!/usr/bin/env python3
"""Write the announcement banner at the top of every page.

    python3 .scripts/banner.py

To change the banner, edit BANNER below and re-run (or run update.py). To
remove it, set BANNER = None. Once the day after `until` arrives, the banner is
removed on the next run, so an event's banner doesn't outlive the event.

The banner sits right after the site header (`</header>`), between `<!-- banner -->` and
`<!-- /banner -->`, which is how a re-run finds and replaces its own output.
verify.py fails on a page whose banner differs from what this would write.
"""
from __future__ import annotations

import datetime
import html
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hpp  # noqa: E402

BANNER: dict | None = {
    "title": "Winter Tech Forum",
    "details": "March 1–5, 2027 · Crested Butte, Colorado · "
               "An open-spaces conference organized by Bruce Eckel",
    "cta": "Learn more",
    "url": "https://www.wintertechforum.com/",
    "until": "2027-03-05",   # last day to show it (ISO date); None = no end
}

START, END = "<!-- banner -->", "<!-- /banner -->"
ANCHOR = "</header>\n"   # the banner goes right after the site header
RE_OWN = re.compile(re.escape(START) + r".*?" + re.escape(END) + r"\n?", re.S)


def active(today: datetime.date | None = None) -> dict | None:
    """BANNER, or None when there is none or its `until` date has passed."""
    if not BANNER:
        return None
    until = BANNER.get("until")
    today = today or datetime.date.today()
    if until and today > datetime.date.fromisoformat(until):
        return None
    return BANNER


def render() -> str:
    """The banner block as it goes on every page ('' when there is none)."""
    b = active()
    if not b:
        return ""
    e = html.escape
    return (f'{START}\n<aside class="banner" aria-label="Announcement"><div class="wrap">'
            f'<a class="banner-link" href="{e(b["url"])}" target="_blank" rel="noopener">'
            f'<strong class="banner-title">{e(b["title"])}</strong> '
            f'<span class="banner-details">{e(b["details"])}</span> '
            f'<span class="banner-cta">{e(b["cta"])} →</span></a></div></aside>\n{END}\n')


def current(doc: str) -> str:
    """The banner block a page has now ('' when none)."""
    m = RE_OWN.search(doc)
    return m.group(0) if m else ""


def apply(doc: str, block: str) -> str:
    doc = RE_OWN.sub("", doc)
    return doc.replace(ANCHOR, ANCHOR + block, 1)


def main() -> None:
    hpp.require_root()
    block = render()
    changed = 0
    for path in hpp.pages():
        doc = open(path, encoding="utf-8").read()
        if ANCHOR not in doc:
            sys.exit(f"{path}: no </header> line to put the banner after")
        new = apply(doc, block)
        if new != doc:
            with open(path, "w", encoding="utf-8") as f:
                f.write(new)
            changed += 1
    state = f"'{active()['title']}'" if block else "none"
    print(f"banner: {state}; {changed} page(s) updated")


if __name__ == "__main__":
    main()
