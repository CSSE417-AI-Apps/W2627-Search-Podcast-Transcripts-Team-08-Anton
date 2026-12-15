"""Stage 2: Download.

For each episode in data/{podcast}/episodes.json (newest first):
  1. transcripts/{filename}.json already exists -> skip (a teammate already made it)
  2. the feed has a VTT transcript             -> save raw_transcripts/{filename}.vtt
  3. otherwise                                  -> save audio/{filename}.mp3 (for Whisper)

Downloads go to a .part file that is renamed only when complete, so after a
crash or Ctrl-C you can just run it again: finished files are skipped.

Run from the project root:
    python phase_0_command_line_search/s2_download.py [--podcast NAME] [--limit N] [--force]
"""

import argparse
import json
import shutil
import urllib.request
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
PODCASTS_FILE = DATA_DIR / "podcasts.json"

USER_AGENT = "podcast-transcript-search/0.1 (student project)"  # same as s1


def download(url, dest, force=False):
    """Stream url to dest via a .part file. Return False if dest was already there."""
    if dest.exists() and not force:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    # urlopen follows the tracking redirects (podtrac, etc.) to the real file.
    with urllib.request.urlopen(request, timeout=120) as response, open(part, "wb") as out:
        shutil.copyfileobj(response, out, length=1024 * 1024)  # 1 MB at a time, not all in memory
    part.replace(dest)  # only a complete download gets the real name
    return True


def download_episode(folder, episode, force=False):
    """Download one episode's VTT or audio. Return what happened, as a short word."""
    name = episode["filename"]
    if (folder / "transcripts" / f"{name}.json").exists():
        return "skipped"  # check first: transcripts are committed, audio isn't
    if episode.get("vtt_url"):
        url, dest, kind = episode["vtt_url"], folder / "raw_transcripts" / f"{name}.vtt", "vtt"
    elif episode.get("audio_url"):
        url, dest, kind = episode["audio_url"], folder / "audio" / f"{name}.mp3", "audio"
    else:
        return "missing"  # nothing to download: count it and move on
    if not download(url, dest, force):
        return "skipped"
    size_mb = dest.stat().st_size / 1_000_000
    print(f"    {kind:5} {size_mb:6.1f} MB  {episode['title'][:60]}")
    return kind


def download_podcast(podcast, limit=None, force=False):
    """Run stage 2 for one podcast entry from podcasts.json and print a summary."""
    folder = DATA_DIR / podcast["folder_name"]
    episodes = json.loads((folder / "episodes.json").read_text(encoding="utf-8"))
    if limit:
        episodes = episodes[:limit]  # episodes.json is newest first

    counts = {"skipped": 0, "vtt": 0, "audio": 0, "missing": 0, "failed": 0}
    for episode in episodes:
        try:
            counts[download_episode(folder, episode, force)] += 1
        except Exception as error:  # one bad episode must not stop the run
            counts["failed"] += 1
            print(f"    FAILED {episode['title'][:60]}: {error}")
    print("  " + ", ".join(f"{n} {kind}" for kind, n in counts.items()))


def main():
    parser = argparse.ArgumentParser(description="Stage 2: download each episode's VTT or audio.")
    parser.add_argument("--podcast", help="only this podcast (its folder_name)")
    parser.add_argument("--limit", type=int, help="only the newest N episodes of each podcast")
    parser.add_argument("--force", action="store_true", help="download again even if the file exists")
    args = parser.parse_args()

    podcasts = json.loads(PODCASTS_FILE.read_text(encoding="utf-8"))
    if args.podcast:
        podcasts = [p for p in podcasts if p["folder_name"] == args.podcast]
        if not podcasts:
            parser.error(f"no podcast with folder_name '{args.podcast}' in podcasts.json")

    for podcast in podcasts:
        print(f"{podcast['title']} -> data/{podcast['folder_name']}/")
        download_podcast(podcast, limit=args.limit, force=args.force)


if __name__ == "__main__":
    main()
