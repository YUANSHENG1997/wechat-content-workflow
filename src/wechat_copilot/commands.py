from __future__ import annotations

from pathlib import Path
import json
import re
from typing import Any

from .article import load_article
from .config import load_settings, require_api_credentials


def run_draft(path: Path) -> dict[str, Any]:
    from .client import WechatClient

    settings = load_settings()
    require_api_credentials(settings)
    client = WechatClient(settings)
    article = load_article(path)
    return client.add_draft(article)


def run_draft_markdown_videos(path: Path, cover_image: Path) -> dict[str, Any]:
    from .client import WechatClient

    settings = load_settings()
    require_api_credentials(settings)
    client = WechatClient(settings)

    source = path.read_text(encoding="utf-8")
    title = _extract_title(source)
    digest = _make_digest(source)
    video_paths = _extract_video_paths(source)
    uploaded_videos = []
    for index, video_path in enumerate(video_paths, start=1):
        uploaded = client.upload_video(
            video_path,
            title=f"{title} 短片{index}",
            introduction=f"来自 {path.name} 的第 {index} 个对应短片",
        )
        uploaded_videos.append(
            {
                "index": index,
                "path": str(video_path),
                "media_id": uploaded.get("media_id"),
                "url": uploaded.get("url"),
            }
        )

    draft_path = settings.runtime_dir / f"{path.stem}_wechat_draft.md"
    draft_path.write_text(
        _build_video_article_markdown(source, cover_image, uploaded_videos, title, digest),
        encoding="utf-8",
    )
    article = load_article(draft_path)
    draft_result = client.add_draft(article)
    return {
        "ok": True,
        "draft": draft_result,
        "draft_source": str(draft_path),
        "uploaded_videos": uploaded_videos,
    }


def run_doctor() -> dict[str, Any]:
    from .client import WechatClient

    settings = load_settings()
    require_api_credentials(settings)
    client = WechatClient(settings)
    token = client.get_access_token()
    return {
        "ok": True,
        "message": "access_token fetched successfully",
        "access_token_obtained": bool(token),
    }


def run_publish(media_id: str) -> dict[str, Any]:
    from .client import WechatClient

    settings = load_settings()
    require_api_credentials(settings)
    client = WechatClient(settings)
    return client.submit_publish(media_id)


def run_status(publish_id: str) -> dict[str, Any]:
    from .client import WechatClient

    settings = load_settings()
    require_api_credentials(settings)
    client = WechatClient(settings)
    return client.get_publish_status(publish_id)


def run_serve() -> None:
    import uvicorn

    from .server import create_app

    settings = load_settings()
    app = create_app(settings)
    uvicorn.run(app, host=settings.host, port=settings.port)


def _extract_title(source: str) -> str:
    for line in source.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return "公众号视频草稿"


def _make_digest(source: str) -> str:
    plain = re.sub(r"\[[^\]]+\]\([^)]+\)", "", source)
    plain = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", plain)
    plain = re.sub(r"^#+\s*", "", plain, flags=re.MULTILINE)
    plain = re.sub(r"\s+", " ", plain).strip()
    return plain[:120].rstrip(" ，。；：、") or "视频草稿"


def _extract_video_paths(source: str) -> list[Path]:
    raw_paths = re.findall(r"\(([^)]+\.mp4)\)", source, flags=re.IGNORECASE)
    unique_paths: list[Path] = []
    seen = set()
    for raw_path in raw_paths:
        path = Path(raw_path)
        key = str(path).lower()
        if key in seen:
            continue
        seen.add(key)
        if not path.exists():
            raise FileNotFoundError(f"Video file not found: {path}")
        unique_paths.append(path)
    return unique_paths


def _build_video_article_markdown(
    source: str,
    cover_image: Path,
    uploaded_videos: list[dict[str, Any]],
    title: str,
    digest: str,
) -> str:
    video_index_by_path = {item["path"]: item for item in uploaded_videos}
    content = source
    content = re.sub(r"!\[[^\]]*\]\([^)]+\.mp4\)\n?", "", content, flags=re.IGNORECASE)

    def replace_link(match: re.Match[str]) -> str:
        label = match.group(1)
        path = str(Path(match.group(2)))
        item = video_index_by_path.get(path)
        if not item:
            return label
        media_id = item.get("media_id") or ""
        url = item.get("url") or ""
        extra = f"；素材链接：{url}" if url else ""
        return f"{label}（已上传公众号视频素材，media_id：{media_id}{extra}）"

    content = re.sub(r"\[([^\]]+)\]\(([^)]+\.mp4)\)", replace_link, content, flags=re.IGNORECASE)
    content = re.sub(r"\n---\n\n## 短片索引[\s\S]*$", "", content)
    front_matter = (
        "---\n"
        f"title: {json.dumps(title, ensure_ascii=False)}\n"
        "author: ''\n"
        f"digest: {json.dumps(digest, ensure_ascii=False)}\n"
        f"cover_image: {json.dumps(str(cover_image), ensure_ascii=False)}\n"
        "need_open_comment: false\n"
        "only_fans_can_comment: false\n"
        "---\n\n"
    )
    return front_matter + content.strip() + "\n"


def _limit_utf8(text: str, max_bytes: int) -> str:
    result = ""
    for char in text:
        if len((result + char).encode("utf-8")) > max_bytes:
            break
        result += char
    return result.rstrip(" ，。；：、")
