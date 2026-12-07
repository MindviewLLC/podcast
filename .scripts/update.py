#!/usr/bin/env python3
"""Run the whole post-regeneration pass in order, then verify.

Use this after the HTML pages have been (re)written from the RSS feed — it
draws cards for anything new, brings every page's social metadata back into
agreement, refreshes the sitemap, feed.xml and llms.txt, and checks the result.

    python3 .scripts/update.py
    python3 .scripts/update.py --refresh    # re-fetch the podcast feed first (stale-copy guarded)
    python3 .scripts/update.py --refresh --feed-behind-ok  # YouTube ahead of the feed is a warning
    python3 .scripts/update.py --skip-links # no network check of outbound links

It does NOT generate the site's pages; that is the AI's job, per AGENTS.md.
"""
import subprocess
import sys
import os

STEPS = [
    ("feed.py", "fetch the feed once, guard against a stale copy, find episodes without pages"),
    ("banner.py", "write the announcement banner at the top of every page"),
    ("episode_links.py", "add each episode's Apple Podcasts, YouTube video and Discord links"),
    ("transcripts.py", "save Spotify's transcripts and show them on the episode pages"),
    ("make_cards.py", "draw share cards for new episodes and guests"),
    ("social.py", "rewrite OpenGraph/Twitter/JSON-LD and share rows"),
    ("make_sitemap.py", "regenerate sitemap.xml"),
    ("make_feed.py", "regenerate feed.xml, the site's RSS feed of episodes"),
    ("make_llms.py", "regenerate llms.txt and llms-full.txt"),
    ("verify.py", "check the site"),
    ("check_links.py", "check that outbound links still resolve"),
]


def main() -> None:
    here = os.path.dirname(os.path.abspath(__file__))
    # Only feed.py fetches: one guarded download that every later step reads, so
    # no step can pick up a different (possibly stale) CDN copy of the feed.
    feed_args = [a for a in sys.argv[1:] if a in ("--refresh", "--feed-behind-ok")]
    for script, what in STEPS:
        if script == "check_links.py" and "--skip-links" in sys.argv[1:]:
            print(f"\n==> {script}: skipped (--skip-links)")
            continue
        print(f"\n==> {script}: {what}")
        args = feed_args if script == "feed.py" else []
        result = subprocess.run([sys.executable, os.path.join(here, script), *args])
        if result.returncode != 0:
            sys.exit(f"\n{script} failed ({result.returncode})")
    print("\nAll steps passed.")


if __name__ == "__main__":
    main()
