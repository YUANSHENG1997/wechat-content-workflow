"""Write traceable caption bundles, not pretend finished Chinese drafts."""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile

from .transcripts import TranscriptDocument, extract_video_id, render_plain_text, render_subtitles, validate_snippets


def write_transcript_artifacts(document: TranscriptDocument, folder: Path, *, overwrite=False,
                               raw_input: bytes | None = None, raw_suffix=".json", source_page=None) -> dict:
    video_id = extract_video_id(document.video_id)
    validate_snippets([asdict(row) for row in document.snippets])
    folder = Path(folder).resolve()
    protected = [f"{video_id}{suffix}" for suffix in ("_wechat_article.md", "_publishing_checks.json",
                                                     "_upload_state.json", "_upload_journal.jsonl")]
    if folder.exists() and any((folder / name).exists() for name in protected):
        raise RuntimeError("Article/review/upload artifacts exist; use a new source directory")
    if raw_suffix not in {".json", ".srt", ".vtt"}:
        raise ValueError("Invalid raw subtitle suffix")
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    payload = json.dumps(document.capture(), ensure_ascii=False, indent=2).encode("utf-8")
    content = {
        f"{video_id}_capture.json": payload,
        f"{video_id}_segments.json": json.dumps([asdict(s) for s in document.snippets], ensure_ascii=False, indent=2).encode("utf-8"),
        f"{video_id}_clean_transcript.txt": (render_plain_text(document.snippets) + "\n").encode("utf-8"),
        f"{video_id}.srt": render_subtitles(document.snippets).encode("utf-8"),
        f"{video_id}.vtt": render_subtitles(document.snippets, vtt=True).encode("utf-8"),
    }
    if raw_input is not None:
        content[f"{video_id}_original{raw_suffix}"] = raw_input
    meta_name = f"{video_id}_subtitle_meta.json"
    folder.parent.mkdir(parents=True, exist_ok=True)
    lock = folder.parent / ("." + folder.name + ".subtitles.lock")
    lock.mkdir()
    try:
        if folder.exists() and any((folder / name).exists() for name in protected):
            raise RuntimeError("Article/review/upload artifacts exist; use a new source directory")
        if folder.exists() and (any(folder.glob(video_id + "_original.*")) or
                                any((folder / name).exists() for name in [*content, meta_name])):
            if not overwrite:
                raise FileExistsError("Subtitle artifacts exist; use --overwrite or a new --output-dir")
            if {p.name for p in folder.glob(video_id + "_original.*")} - content.keys():
                raise RuntimeError("Original subtitle input differs; use a new --output-dir")
        metadata = {
            "schema_version": 1, "video_id": video_id,
            "url": "https://www.youtube.com/watch?v=" + video_id,
            "source_page": source_page or "https://www.youtube.com/watch?v=" + video_id,
            "language": document.language, "language_code": document.language_code,
            "is_generated": document.is_generated, "source": document.source,
            "extracted_at": document.extracted_at, "artifacts_written_at": stamp,
            "purpose": "article_source", "snippet_count": len(document.snippets),
            "last_caption_end": max(s.start + s.duration for s in document.snippets),
            "complete_video_duration_verified": False,
            "preservation": "provider/imported text and timing retained in segments.json; SRT/VTT normalized",
            "files": {name: hashlib.sha256(data).hexdigest() for name, data in content.items()},
        }
        if (folder / meta_name).exists():
            (folder / meta_name).unlink()
        with tempfile.TemporaryDirectory(prefix=".caption-stage-", dir=folder.parent) as stage:
            stage = Path(stage)
            for name, data in content.items():
                (stage / name).write_bytes(data)
            folder.mkdir(exist_ok=True)
            for name in content:
                (stage / name).replace(folder / name)
            marker = stage / meta_name
            marker.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            marker.replace(folder / meta_name)
        return metadata
    finally:
        lock.rmdir()


def validate_transcript_bundle(folder: Path, video_id: str) -> dict:
    video_id = extract_video_id(video_id)
    folder = Path(folder).resolve()
    meta = json.loads((folder / f"{video_id}_subtitle_meta.json").read_text(encoding="utf-8"))
    if meta.get("video_id") != video_id or not isinstance(meta.get("files"), dict):
        raise RuntimeError("Invalid transcript metadata")
    required = {f"{video_id}{suffix}" for suffix in ("_capture.json", "_segments.json", "_clean_transcript.txt", ".srt", ".vtt")}
    if not required.issubset(meta["files"]):
        raise RuntimeError("Incomplete transcript bundle")
    for name, expected in meta["files"].items():
        if Path(name).name != name or "/" in name or "\\" in name:
            raise RuntimeError("Invalid transcript artifact name")
        if hashlib.sha256((folder / name).read_bytes()).hexdigest() != expected:
            raise RuntimeError("Transcript artifact changed: " + name)
    return meta
