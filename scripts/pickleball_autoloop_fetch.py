"""Fetch YouTube captions or import SRT/VTT/JSON without another project."""
from pathlib import Path
import argparse
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from wechat_copilot.transcripts import TranscriptError, extract_video_id, fetch_transcript_document, import_subtitles
from wechat_copilot.transcript_artifacts import write_transcript_artifacts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="YouTube URL or 11-character video ID")
    parser.add_argument("--languages", nargs="+", default=["en", "zh-Hans", "zh-Hant", "zh"], help="Preferred language codes in order")
    parser.add_argument("--provider", choices=["auto", "api", "yt-dlp"], default="auto")
    parser.add_argument("--source-page", help="Optional internal discovery-page provenance")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--subtitle-file", type=Path, help="Import a real SRT, VTT or JSON instead of fetching")
    parser.add_argument("--language", default="und", help="Language code for a local file; und means unknown")
    parser.add_argument("--caption-kind", choices=["manual", "automatic", "unknown"], default="unknown")
    parser.add_argument("--fetch-only", action="store_true", help="Print captured JSON only; no files written")
    parser.add_argument("--overwrite", action="store_true", help="Replace subtitle files, never reviewed article sources")
    args = parser.parse_args(argv)
    try:
        video_id = extract_video_id(args.source)
        if args.fetch_only and (args.output_dir or args.overwrite):
            parser.error("--fetch-only cannot be combined with --output-dir or --overwrite")
        raw = None
        if args.subtitle_file:
            if args.subtitle_file.stat().st_size > 20 * 1024 * 1024:
                raise TranscriptError("Local subtitle file exceeds 20 MiB")
            raw = args.subtitle_file.read_bytes()
            document = import_subtitles(video_id, raw.decode("utf-8-sig"), args.subtitle_file.suffix,
                language=args.language, is_generated={"manual": False, "automatic": True, "unknown": None}[args.caption_kind])
        else:
            document = fetch_transcript_document(video_id, args.languages, provider=args.provider)
        if args.fetch_only:
            print(json.dumps(document.capture(), ensure_ascii=False, indent=2))
            return 0
        folder = args.output_dir or ROOT / "outputs" / video_id
        metadata = write_transcript_artifacts(document, folder, overwrite=args.overwrite, raw_input=raw,
            raw_suffix=args.subtitle_file.suffix.lower() if args.subtitle_file else ".json", source_page=args.source_page)
        print(json.dumps({"ok": True, "video_id": video_id, "source": document.source,
            "language_code": document.language_code, "snippet_count": metadata["snippet_count"],
            "output_dir": str(folder.resolve())}, ensure_ascii=False))
        return 0
    except (OSError, ValueError, RuntimeError) as error:
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
