"""YouTube captions and local subtitle parsing, independent of other projects."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import html
import json
import math
import re
from urllib.parse import parse_qs, urlparse

VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}\Z")
HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
         "youtube-nocookie.com", "www.youtube-nocookie.com", "youtu.be", "www.youtu.be"}


class TranscriptError(RuntimeError):
    """Expected acquisition/parsing failure; no fabricated replacement."""


def extract_video_id(value: str) -> str:
    value = value.strip()
    if VIDEO_ID.fullmatch(value):
        return value
    if value.startswith(tuple(host + "/" for host in HOSTS)):
        value = "https://" + value
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or parsed.netloc.lower() not in HOSTS:
        raise ValueError("Expected a YouTube video URL or an 11-character video ID")
    parts = [part for part in parsed.path.split("/") if part]
    candidate = None
    if parsed.netloc.lower() in {"youtu.be", "www.youtu.be"} and len(parts) == 1:
        candidate = parts[0]
    elif parsed.path == "/watch":
        ids = parse_qs(parsed.query).get("v", [])
        if len(ids) == 1:
            candidate = ids[0]
    elif len(parts) == 2 and parts[0] in {"shorts", "embed", "live"}:
        candidate = parts[1]
    if not candidate or not VIDEO_ID.fullmatch(candidate):
        raise ValueError("The YouTube URL has no valid video ID")
    return candidate


@dataclass(frozen=True)
class TranscriptSnippet:
    text: str
    start: float
    duration: float


@dataclass(frozen=True)
class TranscriptDocument:
    video_id: str
    language: str
    is_generated: bool | None
    snippets: list[TranscriptSnippet]
    source: str
    language_code: str = "und"
    extracted_at: str | None = None

    def capture(self) -> dict:
        return {"schema_version": 1, **asdict(self)}


def normalize_caption_text(text: str) -> str:
    # Strip VTT markup before unescaping, preserving literal encoded angle brackets.
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", "", text))).strip()


def validate_snippets(rows: list[dict]) -> list[TranscriptSnippet]:
    if not isinstance(rows, list) or not rows:
        raise TranscriptError("No subtitle segments found")
    result = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("text"), str):
            raise TranscriptError("A segment needs text, start and duration")
        start, duration = row.get("start"), row.get("duration")
        if any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in (start, duration)):
            raise TranscriptError("Subtitle timestamps must be finite non-negative numbers")
        if not normalize_caption_text(row["text"]):
            raise TranscriptError("Empty subtitle text")
        if result and start < result[-1].start:
            raise TranscriptError("Subtitle segments are out of chronological order")
        result.append(TranscriptSnippet(row["text"], float(start), float(duration)))
    return result


def render_plain_text(snippets: list[TranscriptSnippet]) -> str:
    return " ".join(normalize_caption_text(row.text) for row in snippets)


def format_timestamp(seconds: float, *, vtt=False) -> str:
    total = round(seconds * 1000)
    hours, rest = divmod(total, 3600000)
    minutes, rest = divmod(rest, 60000)
    whole, millis = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{whole:02d}{'.' if vtt else ','}{millis:03d}"


def render_subtitles(snippets: list[TranscriptSnippet], *, vtt=False) -> str:
    blocks = ["WEBVTT"] if vtt else []
    for index, row in enumerate(snippets, 1):
        timing = f"{format_timestamp(row.start, vtt=vtt)} --> {format_timestamp(row.start + row.duration, vtt=vtt)}"
        text = normalize_caption_text(row.text)
        if vtt:
            text = html.escape(text, quote=False)
        blocks.append(("" if vtt else f"{index}\n") + timing + "\n" + text)
    return "\n\n".join(blocks) + "\n"


def parse_timestamp(value: str) -> float:
    match = re.fullmatch(r"(?:(\d{2,}):)?(\d{2}):(\d{2})[.,](\d{3})", value)
    if not match:
        raise TranscriptError("Invalid subtitle timestamp")
    hours, minutes, seconds, millis = match.groups()
    if int(minutes) >= 60 or int(seconds) >= 60:
        raise TranscriptError("Invalid subtitle timestamp range")
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds) + int(millis) / 1000


def parse_timed_text(payload: str, *, vtt=False) -> list[TranscriptSnippet]:
    payload = payload.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if vtt and not re.match(r"^WEBVTT(?:\s|$)", payload):
        raise TranscriptError("Missing WEBVTT header")
    rows = []
    for block in re.split(r"\n[ \t]*\n", payload.strip()):
        lines = block.strip().splitlines()
        if not lines:
            continue
        if vtt and (lines[0].startswith(("WEBVTT", "NOTE")) or lines[0] in {"STYLE", "REGION"}):
            if lines[0].startswith("WEBVTT") and any("-->" in line for line in lines):
                raise TranscriptError("Missing blank line after WEBVTT header")
            continue
        timing_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if timing_index is None:
            raise TranscriptError("Malformed subtitle block without timing")
        timing = re.fullmatch(r"\s*(\S+)\s+-->\s+(\S+)(?:[ \t]+.*)?", lines[timing_index])
        if not timing:
            raise TranscriptError("Malformed subtitle timing line")
        start, end = [parse_timestamp(value) for value in timing.groups()]
        if end < start:
            raise TranscriptError("Subtitle end precedes start")
        rows.append({"text": "\n".join(lines[timing_index + 1:]), "start": start, "duration": end - start})
    return validate_snippets(rows)


def parse_json3(payload: str) -> list[TranscriptSnippet]:
    data = json.loads(payload)
    if not isinstance(data, dict) or not isinstance(data.get("events"), list):
        raise TranscriptError("Expected a YouTube JSON3 events object")
    rows = []
    for event in data["events"]:
        if not isinstance(event, dict) or not isinstance(event.get("segs", []), list):
            raise TranscriptError("Invalid JSON3 event")
        segments = event.get("segs", [])
        if any(not isinstance(s, dict) or not isinstance(s.get("utf8", ""), str) for s in segments):
            raise TranscriptError("Invalid JSON3 text segment")
        text = "".join(segment.get("utf8", "") for segment in segments)
        if not text.strip():
            continue
        if any(type(event.get(k)) not in (int, float) for k in ("tStartMs", "dDurationMs")):
            raise TranscriptError("JSON3 text event is missing timing")
        rows.append({"text": text, "start": event["tStartMs"] / 1000, "duration": event["dDurationMs"] / 1000})
    return validate_snippets(rows)


def import_subtitles(video_id: str, payload: str, extension: str, *, language="und", is_generated=None) -> TranscriptDocument:
    video_id = extract_video_id(video_id)
    extracted_at = None
    if extension.lower() in {".srt", ".vtt"}:
        snippets = parse_timed_text(payload, vtt=extension.lower() == ".vtt")
    elif extension.lower() == ".json":
        data = json.loads(payload.lstrip("\ufeff"))
        if isinstance(data, dict) and "events" in data:
            snippets = parse_json3(payload.lstrip("\ufeff"))
        else:
            if isinstance(data, dict):
                if data.get("video_id") != video_id:
                    raise TranscriptError("Captured subtitle video ID differs from the requested video")
                language = data.get("language_code", language)
                is_generated = data.get("is_generated", is_generated)
                extracted_at = data.get("extracted_at")
                data = data.get("snippets")
            snippets = validate_snippets(data)
    else:
        raise TranscriptError("Use an SRT, VTT or JSON subtitle file")
    if not isinstance(language, str) or not language.strip() or (is_generated is not None and type(is_generated) is not bool):
        raise TranscriptError("Invalid subtitle language/type metadata")
    if extracted_at is not None:
        try:
            if datetime.fromisoformat(extracted_at.replace('Z', '+00:00')).tzinfo is None:
                raise ValueError('timezone required')
        except (ValueError, AttributeError, TypeError):
            raise TranscriptError('Invalid captured extraction timestamp') from None
    return TranscriptDocument(video_id, language, is_generated, snippets, "local" + extension.lower(), language, extracted_at)


def language_rank(code: str, languages: list[str]) -> int:
    return next((i for i, lang in enumerate(languages) if code == lang or code.startswith(lang + "-")), len(languages))


def _fetch_api(video_id: str, languages: list[str]) -> TranscriptDocument:
    from youtube_transcript_api import YouTubeTranscriptApi
    from requests import Session

    class TimedSession(Session):
        def request(self, *args, **kwargs):
            kwargs.setdefault("timeout", 20)
            return super().request(*args, **kwargs)

    with TimedSession() as session:
        tracks = list(YouTubeTranscriptApi(http_client=session).list(video_id))
        tracks = [t for t in tracks if language_rank(t.language_code, languages) < len(languages)]
        if not tracks:
            raise TranscriptError("No subtitle track in the requested languages")
        track = min(tracks, key=lambda t: (language_rank(t.language_code, languages), t.is_generated))
        fetched = track.fetch()
        snippets = validate_snippets([{"text": s.text, "start": s.start, "duration": s.duration} for s in fetched])
        return TranscriptDocument(video_id, track.language, track.is_generated, snippets,
                                  "youtube-transcript-api", track.language_code,
                                  datetime.now(timezone.utc).isoformat(timespec='seconds'))


def _select_ytdlp_track(info: dict, languages: list[str]) -> tuple[dict, str, bool]:
    candidates = []
    for group, generated in (("subtitles", False), ("automatic_captions", True)):
        for code, tracks in (info.get(group) or {}).items():
            rank = language_rank(code, languages)
            if rank == len(languages):
                continue
            for track in tracks:
                url = track.get("url", "")
                if not url or "tlang" in parse_qs(urlparse(url).query):
                    continue
                ext = track.get("ext")
                if ext in {"json3", "vtt"}:
                    candidates.append((rank, generated, ext != "json3", code, track))
    if not candidates:
        raise TranscriptError("No original subtitle track in the requested languages")
    _, generated, _, code, track = min(candidates, key=lambda row: row[:3])
    return track, code, generated


class _QuietLogger:
    def debug(self, message): pass
    def warning(self, message): pass
    def error(self, message): pass


def _fetch_ytdlp(video_id: str, languages: list[str]) -> TranscriptDocument:
    import yt_dlp
    options = {"skip_download": True, "quiet": True, "no_warnings": True, "noplaylist": True,
               "socket_timeout": 20, "retries": 0, "extractor_retries": 0, "cachedir": False,
               "logger": _QuietLogger()}
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info("https://www.youtube.com/watch?v=" + video_id, download=False)
        track, code, generated = _select_ytdlp_track(info, languages)
        with ydl.urlopen(track["url"]) as response:
            payload = response.read(20 * 1024 * 1024 + 1)
        if len(payload) > 20 * 1024 * 1024:
            raise TranscriptError("Subtitle response exceeds 20 MiB")
        text = payload.decode("utf-8-sig")
        snippets = parse_json3(text) if track["ext"] == "json3" else parse_timed_text(text, vtt=True)
    return TranscriptDocument(video_id, code, generated, snippets, "yt-dlp", code,
                              datetime.now(timezone.utc).isoformat(timespec='seconds'))


def fetch_transcript_document(url_or_id: str, languages: list[str] | None = None, *, provider="auto") -> TranscriptDocument:
    video_id = extract_video_id(url_or_id)
    languages = languages or ["en", "zh-Hans", "zh-Hant", "zh"]
    if not all(isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9-]+", code) for code in languages):
        raise ValueError("Invalid subtitle language codes")
    providers = {"api": _fetch_api, "yt-dlp": _fetch_ytdlp}
    if provider not in {"auto", *providers}:
        raise ValueError("Unknown subtitle provider")
    errors = []
    for name in (providers if provider == "auto" else [provider]):
        try:
            return providers[name](video_id, languages)
        except Exception as exc:
            errors.append(name + ":" + type(exc).__name__)
    raise TranscriptError("Subtitle retrieval failed (" + ", ".join(errors) +
                          "). Check network access, available languages/captions and dependencies; "
                          "or import an existing SRT/VTT/JSON file. No audio/video was downloaded.") from None
