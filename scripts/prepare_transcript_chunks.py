from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


ENTRY_RE = re.compile(
    r"(?ms)^\s*(\d+)\s*\n"
    r"(\d{2}:\d{2}:\d{2},\d{3})\s+-->\s+(\d{2}:\d{2}:\d{2},\d{3})\s*\n"
    r"(.*?)(?=\n\s*\n\s*\d+\s*\n|\Z)"
)


def seconds(value: str) -> float:
    hours, minutes, rest = value.split(":")
    secs, millis = rest.split(",")
    return int(hours) * 3600 + int(minutes) * 60 + int(secs) + int(millis) / 1000


def stamp(value: float) -> str:
    total = int(value)
    return f"{total // 3600:02d}:{(total % 3600) // 60:02d}:{total % 60:02d}"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("srt", type=Path)
    parser.add_argument("--video-id", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--chunk-minutes", type=int, default=10)
    args = parser.parse_args()

    raw = args.srt.read_text(encoding="utf-8-sig")
    segments = []
    for match in ENTRY_RE.finditer(raw):
        index, start, end, body = match.groups()
        text = " ".join(line.strip() for line in body.splitlines() if line.strip())
        segments.append(
            {
                "index": int(index),
                "start": seconds(start),
                "duration": max(0.0, seconds(end) - seconds(start)),
                "text": text,
            }
        )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / f"{args.video_id}_segments.json").write_text(
        json.dumps(segments, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    chunk_dir = args.output_dir / "_chunks"
    chunk_dir.mkdir(exist_ok=True)
    size = args.chunk_minutes * 60
    buckets: dict[int, list[dict]] = {}
    for segment in segments:
        buckets.setdefault(int(segment["start"] // size), []).append(segment)

    index_lines = ["# Transcript chunks", ""]
    for bucket, entries in sorted(buckets.items()):
        start = bucket * size
        end = max(item["start"] + item["duration"] for item in entries)
        filename = f"chunk_{bucket + 1:02d}_{stamp(start).replace(':', '-')}_{stamp(end).replace(':', '-')}.txt"
        lines = [f"[{stamp(item['start'])}] {item['text']}" for item in entries]
        (chunk_dir / filename).write_text("\n".join(lines) + "\n", encoding="utf-8")
        index_lines.append(f"- {filename}: {stamp(start)}-{stamp(end)}, {len(entries)} snippets")

    (chunk_dir / "index.md").write_text("\n".join(index_lines) + "\n", encoding="utf-8")
    print(f"segments={len(segments)}")
    print(f"chunks={len(buckets)}")


if __name__ == "__main__":
    main()
