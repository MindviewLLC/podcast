#!/usr/bin/env python3
"""Check the site before publishing. Exits non-zero with a list of problems.

Covers the "Verify before finishing" list in AGENTS.md:
  - every page parses (tags nest and close)
  - links and assets are relative and resolve to files that exist
  - the only absolute-internal URLs are the intentional ones (canonical, og:,
    JSON-LD, share links)
  - every page has the full og:/twitter: set, a valid JSON-LD block and a
    share row
  - every referenced share image exists and is the right size
  - every <img> has width/height (no layout shift as it loads), and the
    above-the-fold hero images are not lazy-loaded
  - every referenced .jpg really is a JPEG
  - every episode thumbnail has its small copy (<slug>-sm.jpg), and the episode
    cards and the home page's .latest-art use it, not the 1280x720 original
  - every episode card's summary is its episode page's <meta name="description">
  - every topic icon (images/topics/<slug>.svg) belongs to a topic page and is
    shown on it and on its tag in the topics index
  - feed.xml parses and has one item per episode page, each linking to it
  - every link to this site in feed.xml and llms-full.txt is a file on disk
  - no URL uses www.happypathprogramming.com (it only redirects)
  - llms.txt links every episode, guest and topic page, and llms-full.txt has
    a section for every episode, and no llms.txt link text holds HTML
  - every page links favicon.ico and apple-touch-icon.png in its head
  - every page carries the banner banner.py would write (or none, if it's off)
  - every saved transcript belongs to an episode page that shows it, and
    feed.xml points at it
  - every count written on a page (home stats and "All N episodes" / "Browse N
    guests", the list pages' description and kicker, each topic page's
    description and lede, the topics index's tag counts) matches the pages on disk
  - the guests index lists every guest page once, in its JSON-LD ItemList's
    order, under the right letter and sorted by first name within each letter

    python3 .scripts/verify.py
"""
from __future__ import annotations

import json
import os
import re
import struct
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

import banner
import hpp
from hpp import SITE

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
        "meta", "param", "source", "track", "wbr"}
REQUIRED_META = [
    "og:type", "og:site_name", "og:locale", "og:title", "og:description",
    "og:url", "og:image", "og:image:type", "og:image:width", "og:image:height",
    "og:image:alt", "twitter:card", "twitter:site", "twitter:creator",
    "twitter:title", "twitter:description", "twitter:image", "twitter:image:alt",
]
problems: list[str] = []


class Nesting(HTMLParser):
    def __init__(self, path):
        super().__init__(convert_charrefs=True)
        self.path, self.stack = path, []

    def handle_starttag(self, tag, attrs):
        if tag not in VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if not self.stack:
            problems.append(f"{self.path}: stray </{tag}>")
        elif self.stack[-1] != tag:
            problems.append(f"{self.path}: </{tag}> closes <{self.stack[-1]}>")
            if tag in self.stack:
                while self.stack and self.stack.pop() != tag:
                    pass
        else:
            self.stack.pop()


def jpeg_size(path: str) -> tuple[int, int] | None:
    with open(path, "rb") as f:
        d = f.read()
    if d[:2] != b"\xff\xd8":
        return None
    i = 2
    while i < len(d) - 9:
        if d[i] != 0xFF:
            i += 1
            continue
        marker = d[i + 1]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3):
            h, w = struct.unpack(">HH", d[i + 5:i + 9])
            return w, h
        i += 2 if (marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7) else \
            2 + struct.unpack(">H", d[i + 2:i + 4])[0]
    return None


def check_feed() -> None:
    """feed.xml lists every episode page, linked by its absolute URL."""
    try:
        root = ET.parse("feed.xml").getroot()
    except (OSError, ET.ParseError) as e:
        problems.append(f"feed.xml: {e}")
        return
    links = {(i.findtext("link") or "") for i in root.iterfind("./channel/item")}
    want = {f"{SITE}/episodes/{s}.html" for s in hpp.episode_slugs().values()}
    for url in sorted(want - links):
        problems.append(f"feed.xml: no item for {url}")
    for url in sorted(links - want):
        problems.append(f"feed.xml: item links to a missing page {url}")


def check_transcripts() -> None:
    """transcripts/<slug>.srt: an episode page shows it and feed.xml links it."""
    if not os.path.isdir("transcripts"):
        return
    try:
        root = ET.parse("feed.xml").getroot()
    except (OSError, ET.ParseError):
        return  # check_feed reports it
    in_feed = {t.get("url") for t in root.iter(hpp.PODCAST + "transcript")}
    slugs = set(hpp.episode_slugs().values())
    for name in sorted(os.listdir("transcripts")):
        slug, ext = os.path.splitext(name)
        path = f"transcripts/{name}"
        if ext != ".srt" or slug not in slugs:
            problems.append(f"{path}: not an episode's .srt transcript")
            continue
        doc = open(f"episodes/{slug}.html", encoding="utf-8").read()
        if f'href="../{path}" download' not in doc or 'id="transcript"' not in doc:
            problems.append(f"episodes/{slug}.html: doesn't show {path} "
                            "(run .scripts/transcripts.py)")
        if f"{SITE}/{path}" not in in_feed:
            problems.append(f"feed.xml: no <podcast:transcript> for {path}")
    for url in sorted(in_feed):
        if not (url or "").startswith(SITE + "/") or not os.path.exists(url[len(SITE) + 1:]):
            problems.append(f"feed.xml: <podcast:transcript> for a missing file {url}")


def check_llms() -> None:
    """llms.txt links every page it should; llms-full.txt covers every episode."""
    try:
        index = open("llms.txt", encoding="utf-8").read()
        full = open("llms-full.txt", encoding="utf-8").read()
    except OSError as e:
        problems.append(f"llms: {e}")
        return
    linked = set(re.findall(r"\]\((" + re.escape(SITE) + r"/[^)\s]+)\)", index))
    want = {f"{SITE}/{p}" for p in hpp.pages()
            if hpp.classify(p)[0] in ("episode", "guest", "topic")}
    for url in sorted(want - linked):
        problems.append(f"llms.txt: no link to {url}")
    for url in sorted(linked):
        if not os.path.exists(url[len(SITE) + 1:]):
            problems.append(f"llms.txt: links to a missing file {url}")
    for text in re.findall(r"^- \[(.*?)\]\(", index, re.M):
        if re.search(r"<[a-zA-Z/][^>]*>", text):  # markup scraped with a name
            problems.append(f"llms.txt: HTML in link text: {text[:80]}")
    sections = set(re.findall(r"^- Page: (\S+)$", full, re.M))
    for url in sorted(u for u in want - sections if "/episodes/" in u):
        problems.append(f"llms-full.txt: no section for {url}")


def check_absolute_links() -> None:
    """Every link to this site in feed.xml and llms-full.txt is a file on disk."""
    for path in ("feed.xml", "llms-full.txt"):
        if not os.path.exists(path):
            continue  # check_feed / check_llms report it
        doc = open(path, encoding="utf-8").read()
        for url in sorted(set(re.findall(re.escape(SITE) + r"/([^\s\"<>)#?]+)", doc))):
            if not os.path.exists(url):
                problems.append(f"{path}: links to a missing file {SITE}/{url}")


def check_small_thumbnails() -> None:
    """Every images/episodes/<slug>.jpg has the <slug>-sm.jpg that youtube.py writes."""
    for f in sorted(os.listdir("images/episodes")):
        if f.endswith(".jpg") and not f.endswith("-sm.jpg"):
            small = f"images/episodes/{f[:-4]}-sm.jpg"
            if not os.path.exists(small):
                problems.append(f"{small} missing (python3 .scripts/youtube.py --apply)")


def check_topic_icons() -> None:
    """images/topics/<slug>.svg is optional; when it exists, both places show it."""
    cloud = open("topics/index.html", encoding="utf-8").read()
    for f in sorted(os.listdir("images/topics")):
        slug = f[:-4]
        img = f'<img class="topic-icon'
        src = f'src="../images/topics/{f}"'
        if not os.path.exists(f"topics/{slug}.html"):
            problems.append(f"images/topics/{f}: no topics/{slug}.html")
            continue
        if not re.search(rf'<a class="topic-tag" href="\.\./topics/{re.escape(slug)}\.html">'
                         rf'{img}[^>]*{re.escape(src)}', cloud):
            problems.append(f"topics/index.html: the {slug} tag doesn't show images/topics/{f}")
        if not re.search(rf'{img} topic-icon--lg" {re.escape(src)}',
                         open(f"topics/{slug}.html", encoding="utf-8").read()):
            problems.append(f"topics/{slug}.html: doesn't show images/topics/{f}")


CARD_SUMMARY = re.compile(
    r'<a href="(?:\.\./)?episodes/([^"]+)\.html">(?:(?!<article).)*?'
    r'<p class="ep-card-summary">(.*?)</p>', re.S)


def expect_count(path: str, doc: str, what: str, pattern: str, want: int) -> None:
    """The number `pattern` captures on the page must be `want`."""
    m = re.search(pattern, doc, re.S)
    if not m:
        problems.append(f"{path}: can't find {what} (update check_counts in verify.py "
                        f"if the wording changed)")
    elif int(m.group(1)) != want:
        problems.append(f"{path}: {what} says {m.group(1)}, but there are {want}")


def check_counts() -> None:
    """Hand-written counts drift when a run adds an episode or guest and misses one."""
    episodes = len(hpp.episode_slugs())
    guests = len([f for f in os.listdir("guests")
                  if f.endswith(".html") and f != "index.html"])
    topics = {f[:-5] for f in os.listdir("topics")
              if f.endswith(".html") and f != "index.html"}
    desc = r'<meta name="description" content="'

    doc = open("index.html", encoding="utf-8").read()
    expect_count("index.html", doc, "the Episodes stat",
                 r'<span class="stat-num">(\d+)</span><span class="stat-label">Episodes<', episodes)
    expect_count("index.html", doc, "the Guests stat",
                 r'<span class="stat-num">(\d+)</span><span class="stat-label">Guests<', guests)
    expect_count("index.html", doc, '"All N episodes"', r'>All (\d+) episodes', episodes)
    expect_count("index.html", doc, '"Browse N guests"', r'>Browse (\d+) guests', guests)

    for section, n in (("episodes", episodes), ("guests", guests)):
        path = f"{section}/index.html"
        doc = open(path, encoding="utf-8").read()
        expect_count(path, doc, "the meta description", desc + rf'[^"]*?(\d+) {section}', n)
        expect_count(path, doc, "the kicker", rf'<span class="kicker">(\d+) {section}</span>', n)

    path = "topics/index.html"
    doc = open(path, encoding="utf-8").read()
    expect_count(path, doc, "the kicker", r'<span class="kicker">(\d+) topics</span>', len(topics))
    tags = dict(re.findall(r'<a class="topic-tag" href="\.\./topics/([^"]+)\.html">'
                           r'.*?<span class="topic-count">(\d+)</span>', doc))
    for slug in sorted(topics):
        tpath = f"topics/{slug}.html"
        tdoc = open(tpath, encoding="utf-8").read()
        n = len(hpp.appearances(tdoc))
        if slug not in tags:
            problems.append(f"{path}: no tag for {tpath}")
        elif int(tags[slug]) != n:
            problems.append(f"{path}: {slug} tag count says {tags[slug]}, "
                            f"but {tpath} lists {n}")
        expect_count(tpath, tdoc, "the meta description", desc + r'(\d+) ', n)
        expect_count(tpath, tdoc, "the lede", r'<p class="muted">(\d+) episodes? about', n)


def check_guest_order() -> None:
    """The guests index: A-Z by first name, grouped by first letter, every guest once."""
    path = "guests/index.html"
    doc = open(path, encoding="utf-8").read()
    listed = hpp.guest_index_items()
    slugs = [s for s, _ in listed]
    on_disk = sorted(f[:-5] for f in os.listdir("guests")
                     if f.endswith(".html") and f != "index.html")
    if sorted(slugs) != on_disk or len(set(slugs)) != len(slugs):
        missing = sorted(set(on_disk) - set(slugs))
        extra = sorted(s for s in set(slugs) if slugs.count(s) > 1 or s not in on_disk)
        problems.append(f"{path}: doesn't list each guest page once "
                        f"(missing {missing}, extra or repeated {extra})")
    names = [n for _, n in listed]
    if names != sorted(names, key=str.casefold):
        bad = next(b for a, b in zip(names, names[1:]) if a.casefold() > b.casefold())
        problems.append(f"{path}: guests aren't sorted by first name ({bad} is out of place)")
    for letter, group in re.findall(
            r'<h2 class="letter">(.*?)</h2>(.*?)(?=<h2 class="letter">|</section>)', doc, re.S):
        for name in re.findall(r'<span class="guest-name">(.*?)</span>', group):
            if not hpp.unesc(name).upper().startswith(letter):
                problems.append(f"{path}: {hpp.unesc(name)} is under {letter}")
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', doc, re.S):
        for node in json.loads(block).get("@graph", []):
            lst = node.get("mainEntity") or {}
            if lst.get("@type") == "ItemList":
                ld = [item.get("name") for item in lst.get("itemListElement", [])]
                if ld != names:
                    problems.append(f"{path}: JSON-LD ItemList order differs from the page "
                                    f"(python3 .scripts/social.py)")


def meta_descriptions() -> dict[str, str]:
    """episode slug -> its page's <meta name="description">, unescaped."""
    return {slug: hpp.unesc(hpp.field(
                open(f"episodes/{slug}.html", encoding="utf-8").read(),
                r'<meta name="description" content="(.*?)">'))
            for slug in hpp.episode_slugs().values()}


def main() -> None:
    hpp.require_root()
    paths = hpp.pages()
    ld_blocks = share_rows = 0
    descriptions = meta_descriptions()
    want_banner = banner.render()

    for path in paths:
        doc = open(path, encoding="utf-8").read()
        kind, _section, slug = hpp.classify(path)

        checker = Nesting(path)
        checker.feed(doc)
        checker.close()
        if checker.stack:
            problems.append(f"{path}: unclosed {checker.stack}")

        for rel, f in (("icon", "favicon.ico"), ("apple-touch-icon", "apple-touch-icon.png")):
            if not re.search(rf'<link rel="{rel}" href="(?:\.\./)*{re.escape(f)}"', doc):
                problems.append(f"{path}: no <link rel=\"{rel}\"> to {f}")

        if banner.current(doc) != want_banner:
            problems.append(f"{path}: banner is out of date (python3 .scripts/banner.py)")

        blocks = re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', doc, re.S)
        if not blocks:
            problems.append(f"{path}: no JSON-LD block")
        for block in blocks:
            try:
                data = json.loads(block)
            except json.JSONDecodeError as e:
                problems.append(f"{path}: bad JSON-LD ({e})")
                continue
            ld_blocks += 1
            if not data.get("@graph"):
                problems.append(f"{path}: empty JSON-LD @graph")

        if 'class="share-row"' in doc:
            share_rows += 1
        else:
            problems.append(f"{path}: no share row")

        for tag in REQUIRED_META:
            if f'"{tag}"' not in doc:
                problems.append(f"{path}: missing {tag}")

        # sized images keep the layout from shifting as they load (Lighthouse unsized-images)
        for img in re.findall(r"<img\b[^>]*>", doc):
            if not re.search(r'\swidth="\d+"', img) or not re.search(r'\sheight="\d+"', img):
                problems.append(f"{path}: <img> without width/height: {img[:80]}")
            # the hero art is above the fold (the page's LCP image): never lazy-load it
            if re.search(r'class="latest-art"', img) and 'loading="lazy"' in img:
                problems.append(f"{path}: above-the-fold <img> is lazy-loaded: {img[:80]}")
        for img in re.findall(r'<div class="ep-hero-art"><img\b[^>]*>', doc):
            if 'loading="lazy"' in img:
                problems.append(f"{path}: above-the-fold <img> is lazy-loaded: {img[:80]}")
        # cards show a thumbnail at most ~480px wide: use the small copy
        for img in re.findall(r'<a class="ep-card-art"[^>]*>\s*<img\b[^>]*>'
                              r'|<img class="latest-art"[^>]*>', doc):
            src = re.search(r'src="([^"]*)"', img).group(1)
            if "images/episodes/" in src and not src.endswith("-sm.jpg"):
                problems.append(f"{path}: card uses the full thumbnail {src}, "
                                f"not its -sm.jpg copy")
        for ep, summary in CARD_SUMMARY.findall(doc):
            if ep in descriptions and hpp.unesc(summary) != descriptions[ep]:
                problems.append(f"{path}: card summary for {ep} isn't that page's "
                                f'<meta name="description">')

        base = os.path.dirname(path)
        for m in re.finditer(r'(?:href|src)="([^"]+)"', doc):
            url = m.group(1)
            if url.startswith(("http://", "https://", "mailto:", "#", "data:")):
                if url.startswith(SITE):
                    tag = doc[doc.rfind("<", 0, m.start()):m.start()]
                    if not re.match(r'<link rel="(canonical|alternate)"', tag):
                        problems.append(f"{path}: absolute internal link {url}")
                continue
            target = os.path.normpath(os.path.join(base, url.split("#")[0]))
            if not os.path.exists(target):
                problems.append(f"{path}: missing link target {url}")
            elif target.endswith(".jpg") and jpeg_size(target) is None:
                problems.append(f"{path}: {url} is not a JPEG (wrong extension?)")

        # the page's own share card must exist and be exactly 1200x630
        card = re.search(r'<meta property="og:image" content="([^"]+)"', doc)
        if card:
            local = card.group(1).replace(SITE + "/", "")
            if not os.path.exists(local):
                problems.append(f"{path}: og:image missing {local}")
            elif jpeg_size(local) != (1200, 630):
                problems.append(f"{path}: og:image {local} is {jpeg_size(local)}, "
                                f"expected (1200, 630)")
            elif kind in ("episode", "guest"):
                want = f"images/og/{kind}s/{slug}.jpg"
                if local != want:
                    problems.append(f"{path}: og:image is {local}, expected {want}")

    check_small_thumbnails()
    check_topic_icons()
    check_counts()
    check_guest_order()
    check_feed()
    check_llms()
    check_absolute_links()
    check_transcripts()
    # www. only redirects to the bare domain (domains.pkl), so no URL may use it
    for path in [*paths, "feed.xml", "sitemap.xml", "robots.txt", "llms.txt", "llms-full.txt"]:
        if "www.happypathprogramming.com" in open(path, encoding="utf-8").read():
            problems.append(f"{path}: uses www.happypathprogramming.com, which redirects; "
                            f"use {SITE}")
    print(f"pages: {len(paths)}  json-ld: {ld_blocks}  share rows: {share_rows}")
    if problems:
        print(f"\n{len(problems)} problem(s):")
        for p in problems[:40]:
            print(" -", p)
        if len(problems) > 40:
            print(f" … and {len(problems) - 40} more")
        sys.exit(1)
    print("OK")


if __name__ == "__main__":
    main()
