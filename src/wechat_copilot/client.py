from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import json
import time
from typing import Any

import requests
from requests import RequestException

from .article import Article
from .config import Settings


API_BASE = "https://api.weixin.qq.com"


class WechatApiError(RuntimeError):
    pass


@dataclass
class AccessTokenCache:
    access_token: str
    expires_at: float


class WechatClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.session = requests.Session()
        self.token_cache_path = settings.runtime_dir / "access_token.json"

    def get_access_token(self) -> str:
        cached = self._read_token_cache()
        if cached and cached.expires_at > time.time() + 120:
            return cached.access_token

        try:
            response = self.session.get(
                f"{API_BASE}/cgi-bin/token",
                params={
                    "grant_type": "client_credential",
                    "appid": self.settings.app_id,
                    "secret": self.settings.app_secret,
                },
                timeout=20,
            )
        except RequestException:
            raise WechatApiError("Failed to connect to WeChat token API") from None
        data = self._json(response)
        token = data["access_token"]
        expires_in = int(data.get("expires_in", 7200))
        self._write_token_cache(AccessTokenCache(token, time.time() + expires_in))
        return token

    def upload_thumb(self, image_path: Path) -> str:
        token = self.get_access_token()
        with image_path.open("rb") as image_file:
            response = self.session.post(
                f"{API_BASE}/cgi-bin/material/add_material",
                params={"access_token": token, "type": "thumb"},
                files={"media": (image_path.name, image_file)},
                timeout=60,
            )
        data = self._json(response)
        return data["media_id"]

    def upload_video(self, video_path: Path, title: str, introduction: str = "") -> dict[str, Any]:
        token = self.get_access_token()
        description = {
            "title": title,
            "introduction": introduction or title,
        }
        with video_path.open("rb") as video_file:
            response = self.session.post(
                f"{API_BASE}/cgi-bin/material/add_material",
                params={"access_token": token, "type": "video"},
                data={"description": json.dumps(description, ensure_ascii=False)},
                files={"media": (video_path.name, video_file, "video/mp4")},
                timeout=120,
            )
        return self._json(response)

    def add_draft(self, article: Article) -> dict[str, Any]:
        token = self.get_access_token()
        thumb_media_id = self.upload_thumb(article.cover_image)
        payload = {
            "articles": [
                {
                    "title": article.title,
                    "author": article.author or "",
                    "digest": article.digest or "",
                    "content": article.html,
                    "content_source_url": "",
                    "thumb_media_id": thumb_media_id,
                    "need_open_comment": 1 if article.need_open_comment else 0,
                    "only_fans_can_comment": 1 if article.only_fans_can_comment else 0,
                }
            ]
        }
        response = self.session.post(
            f"{API_BASE}/cgi-bin/draft/add",
            params={"access_token": token},
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8"},
            timeout=60,
        )
        return self._json(response)

    def submit_publish(self, media_id: str) -> dict[str, Any]:
        token = self.get_access_token()
        response = self.session.post(
            f"{API_BASE}/cgi-bin/freepublish/submit",
            params={"access_token": token},
            json={"media_id": media_id},
            timeout=60,
        )
        return self._json(response)

    def get_publish_status(self, publish_id: str) -> dict[str, Any]:
        token = self.get_access_token()
        response = self.session.post(
            f"{API_BASE}/cgi-bin/freepublish/get",
            params={"access_token": token},
            json={"publish_id": publish_id},
            timeout=30,
        )
        return self._json(response)

    def _read_token_cache(self) -> AccessTokenCache | None:
        if not self.token_cache_path.exists():
            return None
        try:
            data = json.loads(self.token_cache_path.read_text(encoding="utf-8"))
            return AccessTokenCache(data["access_token"], float(data["expires_at"]))
        except (OSError, KeyError, ValueError, json.JSONDecodeError):
            return None

    def _write_token_cache(self, cache: AccessTokenCache) -> None:
        self.token_cache_path.write_text(
            json.dumps(cache.__dict__, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _json(self, response: requests.Response) -> dict[str, Any]:
        try:
            data = json.loads(response.content.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            preview = response.content[:200].decode("utf-8", errors="replace")
            raise WechatApiError(f"WeChat returned non-JSON response: {preview}") from exc
        if "errcode" in data and data.get("errcode") not in (0, "0"):
            raise WechatApiError(f"WeChat API error {data.get('errcode')}: {data.get('errmsg')}")
        return data
