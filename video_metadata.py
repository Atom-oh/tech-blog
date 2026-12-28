#!/usr/bin/env python3
"""Record measured metadata for videos embedded in posts into posts/videos.json.

Usage: python3 video_metadata.py [--ref origin/main]
- duration: read from the MP4 file with ffprobe, written as an ISO 8601 duration.
- uploadDate: committer date of the first commit on the published branch (first-parent history of
  --ref) that added the MP4. For a PR merged on GitHub this is the merge time; for a commit pushed
  straight to main it is the local commit time, which can be slightly earlier than the push.
YouTube entries (keys "https://youtu.be/<id>") are kept as long as a post embeds that video. They are not
measured here: record the ffprobe duration of the uploaded MP4 (the IFrame Player API's getDuration() on the
embedded video should agree within a second) and the date that same content was first published.
Existing uploadDate values are kept. A video not yet on the published branch is left out; rerun this
after it is merged, then rebuild with build.py.
"""
import argparse
import json
import subprocess
import sys

import build


def iso_duration(seconds: float) -> str:
    tenths = round(seconds * 10)
    minutes, tenths = divmod(tenths, 600)
    hours, minutes = divmod(minutes, 60)
    sec = f"{tenths // 10}" if tenths % 10 == 0 else f"{tenths / 10:.1f}"
    return "PT" + (f"{hours}H" if hours else "") + (f"{minutes}M" if minutes else "") + f"{sec}S"


def probe(path: str) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         check=True, capture_output=True, text=True).stdout.strip()
    return float(out)


def first_published(path: str, ref: str) -> str:
    out = subprocess.run(["git", "log", ref, "--first-parent", "--diff-filter=A", "--format=%cI", "--", path],
                         cwd=build.ROOT, check=True, capture_output=True, text=True).stdout.split()
    return out[-1] if out else ""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ref", default="origin/main", help="published branch (default: origin/main)")
    args = parser.parse_args()
    shallow = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=build.ROOT, check=True,
                             capture_output=True, text=True).stdout.strip()
    if shallow == "true":
        sys.exit("shallow clone: first-commit dates would be wrong; run git fetch --unshallow first")
    old = build.load_video_meta()
    entries = {}
    for md in sorted(build.POSTS.glob("*.md")):
        p = build.parse(md)
        # Measure every local MP4 that build.post_videos would consider.
        for block in build.re.findall(r"<figure\b[^>]*>.*?</figure>", p["body"], build.re.S):
            fig = build._VideoFigure(block)
            embed = fig.iframe and build.YOUTUBE_EMBED.match(fig.iframe.get("src") or "")
            if embed and "data-poster" in fig.iframe:
                key = f"https://youtu.be/{embed.group(1)}"
                if key in old:
                    entries[key] = old[key]
                else:
                    print(f"skip {key}: add its measured duration and uploadDate by hand", file=sys.stderr)
            if fig.video is None:
                continue
            for src, kind in fig.sources:
                path = build.site_path(src, p["slug"])
                if not path or not path.endswith(".mp4"):
                    continue
                upload = old.get(path, {}).get("uploadDate") or first_published(path.lstrip("/"), args.ref)
                if not upload:
                    print(f"skip {path}: not on {args.ref} yet", file=sys.stderr)
                    continue
                entries[path] = {"uploadDate": upload, "duration": iso_duration(probe(str(build.ROOT / path.lstrip("/"))))}
    build.VIDEO_META.write_text(json.dumps(dict(sorted(entries.items())), ensure_ascii=False, indent=2) + "\n",
                                encoding="utf-8")
    print(f"wrote {build.VIDEO_META.relative_to(build.ROOT)} ({len(entries)} videos)")


if __name__ == "__main__":
    main()
