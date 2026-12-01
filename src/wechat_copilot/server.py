from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import xml.etree.ElementTree as ET

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse

from .config import Settings


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="Wechat Official Account Monitor")

    @app.get(settings.callback_path, response_class=PlainTextResponse)
    async def verify(signature: str, timestamp: str, nonce: str, echostr: str) -> str:
        if not _valid_signature(settings.token, signature, timestamp, nonce):
            raise HTTPException(status_code=403, detail="invalid signature")
        return echostr

    @app.post(settings.callback_path, response_class=PlainTextResponse)
    async def receive(request: Request, signature: str, timestamp: str, nonce: str) -> str:
        if not _valid_signature(settings.token, signature, timestamp, nonce):
            raise HTTPException(status_code=403, detail="invalid signature")

        body = await request.body()
        event = _parse_xml(body)
        event["received_at"] = datetime.now(timezone.utc).isoformat()
        _append_event(settings, event)
        return "success"

    return app


def _valid_signature(token: str, signature: str, timestamp: str, nonce: str) -> bool:
    pieces = sorted([token, timestamp, nonce])
    expected = hashlib.sha1("".join(pieces).encode("utf-8")).hexdigest()
    return expected == signature


def _parse_xml(body: bytes) -> dict[str, str]:
    root = ET.fromstring(body)
    parsed: dict[str, str] = {}
    for child in root:
        parsed[child.tag] = child.text or ""
    return parsed


def _append_event(settings: Settings, event: dict[str, str]) -> None:
    log_path = settings.runtime_dir / "events.jsonl"
    with log_path.open("a", encoding="utf-8") as log_file:
        log_file.write(json.dumps(event, ensure_ascii=False) + "\n")
