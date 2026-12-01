"""Machine-specific paths live in ignored local_settings.json or environment variables."""
import json
import os
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def setting(name, default=None):
    path=ROOT/'local_settings.json'
    values=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    return os.environ.get(name.upper()) or values.get(name) or default
