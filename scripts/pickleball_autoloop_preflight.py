"""Offline stage-specific setup checks. No network or credential output."""
import argparse
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from wechat_copilot.draft_transport import load_env


def check(stage):
    checks = {}
    if stage in {'transcript', 'all'}:
        checks['youtube_transcript_api'] = importlib.util.find_spec('youtube_transcript_api') is not None
        checks['yt_dlp'] = importlib.util.find_spec('yt_dlp') is not None
    if stage in {'cover', 'all'}:
        node = shutil.which('node')
        checks['node_available'] = bool(node)
        checks['playwright_available'] = False
        if node:
            try:
                probe = subprocess.run([node, '-e', "require(process.env.PLAYWRIGHT_MODULE || 'playwright')"],
                                       cwd=ROOT, capture_output=True, timeout=10)
                checks['playwright_available'] = probe.returncode == 0
            except (OSError, subprocess.SubprocessError):
                pass
    if stage in {'upload', 'all'}:
        base = ROOT / 'work/pickleball_autoloop'
        checks['account_matches'] = False
        try:
            values = load_env()
            masked = values['WECHAT_APP_ID'][:4] + '...' + values['WECHAT_APP_ID'][-4:]
            config = json.loads((base / 'config.json').read_text(encoding='utf-8'))
            checks['account_matches'] = masked == config['expected_account_masked']
        except (OSError, ValueError, RuntimeError, KeyError):
            pass
        checks['state_readable'] = False
        try:
            checks['state_readable'] = bool(json.loads((base / 'state.json').read_text(encoding='utf-8')).get('schema_version'))
        except (OSError, ValueError):
            pass
    return {'stage': stage, 'network_checked': False, 'draft_created': False,
            'checks': checks, 'ok': all(checks.values())}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', choices=['local', 'transcript', 'cover', 'upload', 'all'], default='all')
    args = parser.parse_args(argv)
    result = check(args.stage)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
