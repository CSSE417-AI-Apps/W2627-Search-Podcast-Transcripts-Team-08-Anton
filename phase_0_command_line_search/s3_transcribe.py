"""Stage 3: Transcripts.

For each episode in data/{podcast}/episodes.json (newest first):
  1. transcripts/{filename}.json already exists -> skip (it may be a teammate's committed Whisper work)
  2. raw_transcripts/{filename}.vtt exists      -> convert it (about a second)
  3. audio/{filename}.mp3 exists                -> run Whisper on it (minutes)

Both paths write the same JSON: {guid, title, source, segments: [{start, end, text}]}.
Times are whole seconds and speaker names are dropped, so every transcript has the same shape.
Each podcast does its VTT episodes first, then the slow Whisper ones.

Run from the project root (Ctrl-C any time; rerun to continue):
    python phase_0_command_line_search/s3_transcribe.py [--podcast NAME] [--limit N] [--force]
"""

import argparse
import functools
import html
import json
import platform
import re
import time
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
PODCASTS_FILE = DATA_DIR / "podcasts.json"

WHISPER_MODEL = "large-v3-turbo"

TAG = re.compile(r"<[^>]+>")                                 # <v Michael Kennedy>, </v>, <i>, ...
SPEAKER_LABEL = re.compile(r"^[A-Z][A-Z0-9 .'\-]{0,30}:\s+")  # "JACK: " at the start of a cue


def vtt_seconds(stamp):
    """Convert a VTT time ('01:02:03.456' or '02:03.456') to seconds."""
    seconds = 0.0
    for part in stamp.replace(",", ".").split(":"):
        seconds = seconds * 60 + float(part)
    return seconds


def clean_text(text):
    """Remove tags and a leading speaker label, unescape HTML, and collapse spaces."""
    text = html.unescape(TAG.sub("", text))
    text = SPEAKER_LABEL.sub("", text.strip())
    return " ".join(text.split())


def parse_vtt(path):
    """Return one {start, end, text} segment per VTT cue, in whole seconds, skipping empty cues."""
    segments = []
    for block in re.split(r"\n\s*\n", path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")):
        lines = block.strip().splitlines()
        timing = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if timing is None:
            continue  # the WEBVTT header, a NOTE or a STYLE block
        start, end = lines[timing].split("-->")
        text = clean_text(" ".join(lines[timing + 1:]))
        if text:
            segments.append({
                "start": round(vtt_seconds(start.strip())),
                "end": round(vtt_seconds(end.split()[0])),  # drop cue settings like "align:start"
                "text": text,
            })
    return segments


def whisper_devices():
    """Return the (device, compute_type) pairs to try, best first (same order as check_whisper.py)."""
    import ctranslate2  # imported here so VTT-only runs don't need Whisper installed

    devices = []
    if ctranslate2.get_cuda_device_count() > 0:
        devices.append(("cuda", "float16"))
    if platform.system() == "Darwin" and platform.machine() == "arm64":
        devices.append(("mps", "float16"))
    devices.append(("cpu", "int8"))
    return devices


@functools.cache
def whisper_model(device, compute_type):
    """Load Whisper once per device for the whole run (the first load downloads 1.6 GB)."""
    from faster_whisper import WhisperModel

    print(f"  Loading Whisper {WHISPER_MODEL} on {device} ({compute_type}) ...")
    return WhisperModel(WHISPER_MODEL, device=device, compute_type=compute_type)


def run_whisper(model, path):
    """Transcribe path and return its segments in whole seconds, plus the audio's length."""
    segments, info = model.transcribe(
        str(path),
        language="en",                     # every show is English; a wrong guess ruins the episode
        beam_size=5,                       # the default, written so you can see it
        vad_filter=True,                   # skip silence and music: fewer made-up lines
        condition_on_previous_text=False,  # one mistake can't repeat for minutes
    )
    result = [{"start": round(s.start), "end": round(s.end), "text": s.text.strip()}
              for s in segments if s.text.strip()]  # the generator runs here: this is where the minutes go
    return result, info.duration


def transcribe_audio(path, devices):
    """Run Whisper on the first device that works. A GPU that fails is dropped from devices for the rest of the run."""
    while True:
        device, compute_type = devices[0]
        try:
            began = time.time()
            segments, duration = run_whisper(whisper_model(device, compute_type), path)
            minutes = (time.time() - began) / 60
            print(f"    {duration / 60:.0f} min of audio in {minutes:.1f} min "
                  f"({duration / 60 / max(minutes, 1e-9):.1f}x realtime) on {device}")
            return segments
        except Exception as error:
            gpu_problem = device != "cpu" and re.search(r"cuda|cublas|cudnn|dll|mps", str(error), re.I)
            if not gpu_problem:
                raise  # a problem with this file, not the device
            print(f"    Whisper didn't work on {device} ({error}); using {devices[1][0]} instead.")
            devices.pop(0)


def write_transcript(path, episode, source, segments):
    """Write the transcript via a .part file, one segment per line so git diffs stay readable."""
    path.parent.mkdir(parents=True, exist_ok=True)
    header = {"guid": episode["guid"], "title": episode["title"], "source": source}
    lines = [json.dumps(s, ensure_ascii=False) for s in segments]
    body = json.dumps(header, indent=2, ensure_ascii=False)[:-2]  # drop the closing "\n}"
    text = body + ',\n  "segments": [\n    ' + ",\n    ".join(lines) + "\n  ]\n}\n"
    part = path.with_name(path.name + ".part")
    part.write_text(text, encoding="utf-8")
    part.replace(path)  # only a complete transcript gets the real name


def transcribe_episode(folder, episode, devices, force=False):
    """Make one episode's transcript. Return what happened, as a short word."""
    name = episode["filename"]
    out = folder / "transcripts" / f"{name}.json"
    if out.exists() and not force:
        return "skipped"
    vtt, mp3 = folder / "raw_transcripts" / f"{name}.vtt", folder / "audio" / f"{name}.mp3"
    if vtt.exists():
        source, segments = "VTT", parse_vtt(vtt)
    elif mp3.exists():
        print(f"    Whisper: {episode['title'][:60]}")
        source, segments = "Whisper", transcribe_audio(mp3, devices)
    else:
        return "missing"  # run s2 first (or it's another teammate's podcast)
    write_transcript(out, episode, source, segments)
    return source.lower()


def transcribe_podcast(podcast, devices, limit=None, force=False):
    """Run stage 3 for one podcast entry from podcasts.json and print a summary."""
    folder = DATA_DIR / podcast["folder_name"]
    episodes = json.loads((folder / "episodes.json").read_text(encoding="utf-8"))
    if limit:
        episodes = episodes[:limit]  # episodes.json is newest first
    # VTT episodes first (seconds), then Whisper (minutes); sorted() keeps newest first within each group.
    episodes = sorted(episodes, key=lambda e: not (folder / "raw_transcripts" / f"{e['filename']}.vtt").exists())

    counts = {"skipped": 0, "vtt": 0, "whisper": 0, "missing": 0, "failed": 0}
    for episode in episodes:
        try:
            counts[transcribe_episode(folder, episode, devices, force)] += 1
        except KeyboardInterrupt:
            raise  # Ctrl-C stops the run; the half-done episode never got its real filename
        except Exception as error:  # one bad episode must not stop the run
            counts["failed"] += 1
            print(f"    FAILED {episode['title'][:60]}: {error}")
    print("  " + ", ".join(f"{n} {kind}" for kind, n in counts.items()))


def main():
    parser = argparse.ArgumentParser(description="Stage 3: turn each VTT or mp3 into a transcript.")
    parser.add_argument("--podcast", help="only this podcast (its folder_name)")
    parser.add_argument("--limit", type=int, help="only the newest N episodes of each podcast")
    parser.add_argument("--force", action="store_true", help="redo transcripts that already exist")
    args = parser.parse_args()

    podcasts = json.loads(PODCASTS_FILE.read_text(encoding="utf-8"))
    if args.podcast:
        podcasts = [p for p in podcasts if p["folder_name"] == args.podcast]
        if not podcasts:
            parser.error(f"no podcast with folder_name '{args.podcast}' in podcasts.json")

    devices = None  # found the first time an mp3 needs Whisper, then shared by every podcast
    for podcast in podcasts:
        print(f"{podcast['title']} -> data/{podcast['folder_name']}/transcripts/")
        if devices is None and any((DATA_DIR / podcast["folder_name"] / "audio").glob("*.mp3")):
            devices = whisper_devices()
        transcribe_podcast(podcast, devices or [("cpu", "int8")], limit=args.limit, force=args.force)


if __name__ == "__main__":
    main()
