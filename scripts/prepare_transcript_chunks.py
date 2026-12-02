from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


import sys
from dataclasses import asdict
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from wechat_copilot.transcripts import extract_video_id, parse_timed_text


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

    args.video_id = extract_video_id(args.video_id)
    if args.chunk_minutes <= 0:
        parser.error('--chunk-minutes must be positive')
    raw = args.srt.read_text(encoding='utf-8-sig')
    segments = [asdict(row) for row in parse_timed_text(raw)]
    args.output_dir.mkdir(parents=True, exist_ok=True)
    segment_path = args.output_dir / f'{args.video_id}_segments.json'
    if segment_path.exists():
        existing = json.loads(segment_path.read_text(encoding='utf-8'))
        # Exported SRT is normalized/rounded; preserve the higher fidelity raw JSON.
        from wechat_copilot.transcripts import render_subtitles, validate_snippets
        if render_subtitles(validate_snippets(existing)) != render_subtitles(parse_timed_text(raw)):
            raise RuntimeError('Existing segments differ from this SRT; use a separate output directory')
    else:
        segment_path.write_text(json.dumps(segments, ensure_ascii=False, indent=2), encoding='utf-8')
    chunk_dir = args.output_dir / '_chunks'
    if chunk_dir.exists() and any(chunk_dir.iterdir()):
        raise FileExistsError('Chunks already exist; inspect/reuse them or choose a new output directory')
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
