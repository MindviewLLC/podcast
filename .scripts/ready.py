#!/usr/bin/env python3
"""Check that every recent episode has everything the site shows for it.

    python3 .scripts/ready.py

Run it after `update.py`. Spotify, Apple and YouTube each publish their part
of a new episode on their own schedule: Spotify's transcript reaches the feed
some time after the audio, Apple's episode page after Apple polls the feed,
and YouTube's thumbnail after it finishes processing the upload. A page built
before they arrive goes out without them. For every episode that aired less
than WAIT_DAYS ago, this checks its page has

- the "Transcript" panel (`transcripts.py`, from the feed's SRT),
- the "Play on Apple Podcasts" pill (`episode_links.py`),
- from #CUTOFF on, the "Watch on YouTube" pill and its thumbnail
  (`episode_links.py`, `youtube.py --apply`).

It exits 1 when an episode that isn't on the published branch yet (origin/main)
is missing something, which means: don't publish it yet; the next run
re-checks. An episode that is already live is only reported, since publishing
the parts it gained can only help it. After WAIT_DAYS an episode counts as settled even with parts
missing (not every episode gets a transcript or a video: #117 and #123 have
neither a video nor, for #123, a transcript), so this never blocks forever.
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hpp  # noqa: E402
from youtube import CUTOFF  # noqa: E402

WAIT_DAYS = 7
PUBLISHED = "origin/main"


def is_live(slug: str) -> bool:
    """True when the published branch already has the page. If git can't
    tell, treat the episode as new, so the check errs toward waiting."""
    return subprocess.run(["git", "cat-file", "-e", f"{PUBLISHED}:episodes/{slug}.html"],
                          capture_output=True).returncode == 0


def missing(num: int, slug: str) -> list[str]:
    doc = open(f"episodes/{slug}.html", encoding="utf-8").read()
    out = []
    if "<!-- transcript -->" not in doc:
        out.append("transcript")
    if "pill--apple" not in doc:
        out.append("Apple Podcasts link")
    if num >= CUTOFF:
        if "pill--youtube" not in doc:
            out.append("YouTube video")
        if not os.path.exists(f"images/episodes/{slug}.jpg"):
            out.append("YouTube thumbnail")
    return out


def main() -> None:
    hpp.require_root()
    now = datetime.now(timezone.utc)
    feed = hpp.episodes_from_feed()
    waiting = []
    for num, slug in sorted(hpp.episode_slugs().items()):
        published = feed.get(num, {}).get("published")
        if not published:
            continue
        aired = datetime.strptime(published, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        if now - aired >= timedelta(days=WAIT_DAYS):
            continue
        gaps = missing(num, slug)
        hours = (now - aired).total_seconds() / 3600
        if gaps and is_live(slug):
            print(f"#{num} (aired {hours:.0f}h ago, already live): still no {', '.join(gaps)}")
        elif gaps:
            waiting.append(f"#{num} (aired {hours:.0f}h ago): no {', '.join(gaps)}")
        else:
            print(f"#{num} (aired {hours:.0f}h ago): complete")
    if waiting:
        print("\n".join("NOT READY: " + w for w in waiting))
        print(f"Don't publish yet: re-run update.py later. An episode counts as settled "
              f"{WAIT_DAYS} days after it aired, with whatever it has by then.")
        sys.exit(1)
    print("OK")


if __name__ == "__main__":
    main()
