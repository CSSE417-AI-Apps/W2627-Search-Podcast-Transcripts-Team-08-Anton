"""Stage 1: Discovery.

For each podcast in data/podcasts.json:
  1. download its RSS feed to data/{podcast}/feed.xml (skipped if already there)
  2. write data/{podcast}/show.json: the channel info, its image, and trimmed items
  3. write data/{podcast}/episodes.json: one dict per episode for the later stages

Run from the project root:
    python -m phase_0_command_line_search.s1_discover [--limit 10] [--force]
"""

import argparse
import hashlib
import html
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
PODCASTS_FILE = DATA_DIR / "podcasts.json"

# XML namespaces used by podcast feeds. ElementTree needs the full URI.
NS = {
    "itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd",
    "podcast": "https://podcastindex.org/namespace/1.0",
    "content": "http://purl.org/rss/1.0/modules/content/",
}

USER_AGENT = "podcast-transcript-search/0.1 (student project)"


def download_feed(feed_url, dest, force=False):
    """Save the RSS feed to dest unless it is already there (or force is set)."""
    if dest.exists() and not force:
        print(f"  feed.xml already downloaded, skipping (use --force to refresh)")
        return
    request = urllib.request.Request(feed_url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        dest.write_bytes(response.read())
    print(f"  downloaded feed.xml ({dest.stat().st_size:,} bytes)")


def text_of(element, path):
    """Return the stripped text at path under element, or None if missing/empty."""
    found = element.find(path, NS)
    if found is None or found.text is None:
        return None
    return found.text.strip() or None


def html_to_text(raw):
    """Turn an HTML show-notes string into plain text."""
    if not raw:
        return ""
    text = re.sub(r"<br\s*/?>|</p>|</li>", "\n", raw, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)          # drop remaining tags
    text = html.unescape(text)                     # &amp; -> &, &nbsp; -> nbsp
    text = re.sub(r"[ \t ]+", " ", text)      # collapse spaces
    text = re.sub(r"\s*\n\s*", "\n", text)         # collapse blank lines
    return text.strip()


def to_iso_date(rss_date):
    """Convert an RSS date ('Mon, 7 Dec 2026 05:05:00 +0000') to '2026-12-07'."""
    if not rss_date:
        return None
    try:
        return parsedate_to_datetime(rss_date).date().isoformat()
    except (TypeError, ValueError):
        return rss_date  # keep the original rather than lose it


def slugify(title):
    """Make a filesystem-safe slug from an episode title."""
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug[:80].rstrip("-") or "episode"


def guid_to_filename(guid):
    """Hash an episode's guid into a short, stable, filesystem-safe name."""
    return hashlib.sha256(guid.encode("utf-8")).hexdigest()[:16]


def find_vtt_url(item):
    """Return the URL of the item's VTT transcript, or None if it has none."""
    for transcript in item.findall("podcast:transcript", NS):
        if transcript.get("type") == "text/vtt":
            return transcript.get("url")
    return None


def parse_image(channel):
    """Return the show image as {link, title, url}, falling back to itunes:image."""
    image = channel.find("image")
    if image is not None:
        return {
            "link": text_of(image, "link"),
            "title": text_of(image, "title"),
            "url": text_of(image, "url"),
        }
    itunes_image = channel.find("itunes:image", NS)
    return {
        "link": text_of(channel, "link"),
        "title": text_of(channel, "title"),
        "url": itunes_image.get("href") if itunes_image is not None else None,
    }


def parse_item(item):
    """Return a trimmed dict of the useful fields in one RSS <item>."""
    enclosure = item.find("enclosure")
    episode_image = item.find("itunes:image", NS)
    description = text_of(item, "content:encoded") or text_of(item, "description")
    return {
        "guid": text_of(item, "guid"),
        "title": text_of(item, "title"),
        "link": text_of(item, "link"),
        "pubDate": text_of(item, "pubDate"),
        "description": html_to_text(description),
        "duration": text_of(item, "itunes:duration"),
        "episode": text_of(item, "itunes:episode"),
        "episodeType": text_of(item, "itunes:episodeType"),
        "image": episode_image.get("href") if episode_image is not None else None,
        "enclosure": {
            "url": enclosure.get("url"),
            "type": enclosure.get("type"),
            "length": enclosure.get("length"),
        } if enclosure is not None else None,
        "transcript_vtt": find_vtt_url(item),
    }


def build_show(channel, items):
    """Build the show.json dict: channel info, image, and trimmed items."""
    return {
        "title": text_of(channel, "title"),
        "link": text_of(channel, "link"),
        "description": html_to_text(text_of(channel, "description")),
        "image": parse_image(channel),
        "items": items,
    }


def build_episodes(items):
    """Build the episodes.json list from the trimmed items, giving each a unique slug."""
    episodes = []
    used_slugs = set()
    for item in items:
        if item["enclosure"] is None:
            continue  # no audio means nothing to transcribe or play
        slug = slugify(item["title"] or item["guid"])
        base, n = slug, 2
        while slug in used_slugs:  # two episodes with the same title
            slug = f"{base}-{n}"
            n += 1
        used_slugs.add(slug)
        episodes.append({
            "slug": slug,
            "guid": item["guid"],
            "filename": guid_to_filename(item["guid"]),
            "title": item["title"],
            "date": to_iso_date(item["pubDate"]),
            "description": item["description"],
            "audio_url": item["enclosure"]["url"],
            "vtt_url": item["transcript_vtt"],
        })
    return episodes


def write_json(path, data):
    """Write data to path as pretty-printed UTF-8 JSON."""
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def discover(podcast, limit=None, force=False):
    """Run stage 1 for one podcast entry from podcasts.json."""
    folder = DATA_DIR / podcast["folder_name"]
    folder.mkdir(parents=True, exist_ok=True)
    feed_path = folder / "feed.xml"

    download_feed(podcast["feed_url"], feed_path, force)

    channel = ET.parse(feed_path).getroot().find("channel")
    items = [parse_item(item) for item in channel.findall("item")]
    if limit:
        items = items[:limit]

    show = build_show(channel, items)
    episodes = build_episodes(items)
    write_json(folder / "show.json", show)
    write_json(folder / "episodes.json", episodes)

    with_vtt = sum(1 for e in episodes if e["vtt_url"])
    print(f"  {len(episodes)} episodes: {with_vtt} with VTT, "
          f"{len(episodes) - with_vtt} audio only")


def main():
    parser = argparse.ArgumentParser(description="Stage 1: read each podcast's RSS feed.")
    parser.add_argument("--limit", type=int, help="only keep the newest N episodes")
    parser.add_argument("--force", action="store_true", help="re-download feed.xml")
    args = parser.parse_args()

    podcasts = json.loads(PODCASTS_FILE.read_text(encoding="utf-8"))
    for podcast in podcasts:
        print(f"{podcast['title']} -> data/{podcast['folder_name']}/")
        discover(podcast, limit=args.limit, force=args.force)


if __name__ == "__main__":
    main()
