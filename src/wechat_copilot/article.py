from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
import html

import yaml

try:
    import markdown
except ModuleNotFoundError:  # pragma: no cover - only used before dependencies are installed
    markdown = None


@dataclass(frozen=True)
class Article:
    title: str
    html: str
    author: str | None
    digest: str | None
    cover_image: Path
    need_open_comment: bool
    only_fans_can_comment: bool


MAX_DRAFT_TITLE_CHARACTERS = 32
MAX_DRAFT_DIGEST_CHARACTERS = 120


def load_article(path: Path) -> Article:
    raw = path.read_text(encoding="utf-8")
    meta, body = _split_front_matter(raw)
    title = str(meta.get("title") or "").strip()
    if not title:
        raise ValueError("Article front matter must include title")
    _validate_characters("title", title, MAX_DRAFT_TITLE_CHARACTERS)

    digest = _optional_str(meta.get("digest"))
    if digest is not None:
        _validate_characters("digest", digest, MAX_DRAFT_DIGEST_CHARACTERS)
    author = _optional_str(meta.get("author"))
    if author is not None:
        _validate_characters("author", author, 16)

    cover_raw = str(meta.get("cover_image") or "").strip()
    if not cover_raw:
        raise ValueError("Article front matter must include cover_image")

    cover_image = Path(cover_raw)
    if not cover_image.is_absolute():
        cover_image = (path.parent / cover_image).resolve()
    if not cover_image.exists():
        raise FileNotFoundError(f"Cover image not found: {cover_image}")

    content_format = str(meta.get("content_format") or "").strip().lower()
    html_body = body if content_format == "html" or body.lstrip().startswith("<") else _markdown_to_html(body)
    return Article(
        title=title,
        html=html_body,
        author=author,
        digest=digest,
        cover_image=cover_image,
        need_open_comment=bool(meta.get("need_open_comment", False)),
        only_fans_can_comment=bool(meta.get("only_fans_can_comment", False)),
    )


def _split_front_matter(raw: str) -> tuple[dict[str, Any], str]:
    if not raw.startswith("---"):
        return {}, raw
    parts = raw.split("---", 2)
    if len(parts) < 3:
        raise ValueError("Invalid front matter")
    meta = yaml.safe_load(parts[1]) or {}
    if not isinstance(meta, dict):
        raise ValueError("Front matter must be a mapping")
    return meta, parts[2].lstrip()


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _validate_characters(field: str, value: str, max_characters: int) -> None:
    count = len(value)
    if count > max_characters:
        raise ValueError(
            f"Article front matter {field} is too long for draft upload: "
            f"{count} characters, max {max_characters}. Shorten it before submitting."
        )


def _markdown_to_html(body: str) -> str:
    if markdown is not None:
        return markdown.markdown(body, extensions=["extra", "sane_lists"])

    blocks = []
    for chunk in body.split("\n\n"):
        text = chunk.strip()
        if not text:
            continue
        if text.startswith("# "):
            blocks.append(f"<h1>{html.escape(text[2:].strip())}</h1>")
        elif text.startswith("## "):
            blocks.append(f"<h2>{html.escape(text[3:].strip())}</h2>")
        else:
            blocks.append(f"<p>{html.escape(text)}</p>")
    return "\n".join(blocks)
