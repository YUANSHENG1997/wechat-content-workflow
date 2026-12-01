from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import tempfile

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    app_id: str
    app_secret: str
    token: str
    encoding_aes_key: str | None
    callback_path: str
    host: str
    port: int
    runtime_dir: Path


def load_settings() -> Settings:
    load_dotenv()

    runtime_dir = Path(os.getenv("WECHAT_RUNTIME_DIR", ".runtime"))
    try:
        runtime_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        runtime_dir = Path(tempfile.gettempdir()) / "wechat-copilot-runtime"
        runtime_dir.mkdir(parents=True, exist_ok=True)

    return Settings(
        app_id=os.getenv("WECHAT_APP_ID", "").strip(),
        app_secret=os.getenv("WECHAT_APP_SECRET", "").strip(),
        token=os.getenv("WECHAT_TOKEN", "").strip(),
        encoding_aes_key=os.getenv("WECHAT_ENCODING_AES_KEY", "").strip() or None,
        callback_path=os.getenv("WECHAT_CALLBACK_PATH", "/wechat/callback").strip(),
        host=os.getenv("WECHAT_HOST", "127.0.0.1").strip(),
        port=int(os.getenv("WECHAT_PORT", "8000")),
        runtime_dir=runtime_dir,
    )


def require_api_credentials(settings: Settings) -> None:
    missing = []
    if not settings.app_id:
        missing.append("WECHAT_APP_ID")
    if not settings.app_secret:
        missing.append("WECHAT_APP_SECRET")
    if missing:
        raise RuntimeError(f"Missing required config: {', '.join(missing)}")
