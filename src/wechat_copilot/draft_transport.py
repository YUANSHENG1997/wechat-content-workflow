"""Shared standard-library draft transport. Configure through the guarded uploader."""
from __future__ import annotations

import argparse
import hashlib
import html
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from datetime import datetime, timezone, timedelta
import urllib.error
import urllib.parse
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / 'outputs'
SOURCE = None
PUBLISH = None
STATE = None
APPROVED_COVER_BYTES = None
APPROVED_PACKAGE_HASHES = None
API = 'https://api.weixin.qq.com'


class TextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def plain_html(value):
    parser = TextParser()
    parser.feed(value)
    return re.sub(r'\s+', '', ''.join(parser.parts))


def source_plain(value):
    lines = value.splitlines()[1:]
    return re.sub(r'\s+', '', ''.join(re.sub(r'^##\s+', '', line) for line in lines))


def load_env():
    result = {}
    for line in (ROOT / '.env').read_text(encoding='utf-8-sig').splitlines():
        if line.strip() and not line.lstrip().startswith('#') and '=' in line:
            key, value = line.split('=', 1)
            result[key.strip()] = value.strip().strip('\"\'')
    if not result.get('WECHAT_APP_ID') or not result.get('WECHAT_APP_SECRET'):
        raise RuntimeError('Missing WeChat credentials')
    return result


def preflight():
    raw = PUBLISH.read_text(encoding='utf-8')
    if not raw.startswith('---\n'):
        raise RuntimeError('Invalid publish front matter')
    _, front, content = raw.split('---', 2)
    meta = {}
    for line in front.splitlines():
        if ':' not in line:
            continue
        key, value = line.split(':', 1)
        value = value.strip()
        meta[key.strip()] = json.loads(value) if value.startswith('"') or value in ('true', 'false') else value
    content = content.lstrip()
    source = SOURCE.read_text(encoding='utf-8')
    title = source.splitlines()[0].removeprefix('# ').strip()
    if meta['title'] != title or not 0 < len(title) <= 32:
        raise RuntimeError('Title must match the approved source and official 32-character limit')
    if len(meta.get('digest', '')) > 120 or len(meta.get('author', '')) > 16:
        raise RuntimeError('Metadata exceeds official character limit')
    cover = Path(meta['cover_image'])
    if not cover.is_file() or cover.stat().st_size > 10 * 1024 * 1024:
        raise RuntimeError('Missing or oversized cover')
    if cover.read_bytes()[:2] != b'\xff\xd8':
        raise RuntimeError('Cover is not JPEG')
    if re.search(r'<\s*(h1|script|iframe)\b', content, re.I):
        raise RuntimeError('Unsupported or duplicate title element')
    if len(content) >= 20000 or len(content.encode('utf-8')) >= 1024 * 1024:
        raise RuntimeError('HTML exceeds official content limits')
    if plain_html(content) != source_plain(source):
        raise RuntimeError('Body differs from approved source')
    config = load_env()
    return meta, content, cover, source, config


def request_json(path, token=None, payload=None, binary=None, content_type=None, query=None):
    params = dict(query or {})
    if token:
        params['access_token'] = token
    url = API + path + ('?' + urllib.parse.urlencode(params) if params else '')
    data = binary if binary is not None else (json.dumps(payload, ensure_ascii=False).encode('utf-8') if payload is not None else None)
    headers = {'Content-Type': content_type or 'application/json; charset=utf-8'} if data is not None else {}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=30) as response:
            result = json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as error:
        raise RuntimeError(f'WeChat HTTP error {error.code}') from None
    except (urllib.error.URLError, TimeoutError):
        raise RuntimeError('WeChat network request failed; do not repeat draft creation blindly') from None
    if result.get('errcode') not in (None, 0, '0'):
        raise RuntimeError(f"WeChat API error {result.get('errcode')}: {result.get('errmsg')}")
    return result


def save_state(state):
    temp_path = STATE.with_suffix('.writing.json')
    temp_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
    temp_path.replace(STATE)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['preflight', 'upload', 'verify'])
    args = parser.parse_args()
    meta, content, cover, source, config = preflight()
    info = {
        'title': meta['title'],
        'title_characters': len(meta['title']),
        'title_utf8_bytes': len(meta['title'].encode('utf-8')),
        'source_sha256': APPROVED_PACKAGE_HASHES['source'] if APPROVED_PACKAGE_HASHES else hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        'html_sha256': hashlib.sha256(content.encode('utf-8')).hexdigest(),
        'body_preserved': True,
        'section_count': len(re.findall(r'<h2\b', content)),
        'account_masked': config['WECHAT_APP_ID'][:4] + '...' + config['WECHAT_APP_ID'][-4:],
        'cover': str(cover),
        'cover_bytes': cover.stat().st_size,
        'publish_file': str(PUBLISH),
        'mass_send': False,
    }
    if args.mode == 'preflight':
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return
    state = json.loads(STATE.read_text(encoding='utf-8')) if STATE.exists() else {}
    if state and state.get('source_sha256') != info['source_sha256']:
        raise RuntimeError('Source changed since upload attempt; stop for review')
    if args.mode == 'verify' and not state.get('media_id'):
        raise RuntimeError('No known draft ID to verify')
    if state.get('status') in ('draft_request_sent', 'draft_result_unknown') and not state.get('media_id'):
        raise RuntimeError('Prior draft result is uncertain; inspect draft list before any new creation')
    if not state:
        state = {**info, 'status': 'prepared'}
        save_state(state)
    token = request_json('/cgi-bin/token', query={
        'grant_type': 'client_credential',
        'appid': config['WECHAT_APP_ID'],
        'secret': config['WECHAT_APP_SECRET'],
    })['access_token']
    if not state.get('media_id'):
        if not state.get('thumb_media_id'):
            boundary = 'wechat' + uuid.uuid4().hex
            head = (f'--{boundary}\r\nContent-Disposition: form-data; name="media"; filename="ppa_cover.jpg"\r\nContent-Type: image/jpeg\r\n\r\n').encode('ascii')
            body = head + (APPROVED_COVER_BYTES if APPROVED_COVER_BYTES is not None else cover.read_bytes()) + f'\r\n--{boundary}--\r\n'.encode('ascii')
            material = request_json('/cgi-bin/material/add_material', token, binary=body,
                                    content_type=f'multipart/form-data; boundary={boundary}', query={'type': 'image'})
            state.update(thumb_media_id=material['media_id'], material_url=material.get('url'), status='cover_uploaded')
            save_state(state)
            print(json.dumps({'stage': 'cover_uploaded', 'thumb_media_id': state['thumb_media_id']}, ensure_ascii=False), flush=True)
        payload = {'articles': [{
            'title': meta['title'], 'author': meta.get('author', ''),
            'digest': meta.get('digest', ''), 'content': content,
            'content_source_url': '', 'thumb_media_id': state['thumb_media_id'],
            'need_open_comment': 0, 'only_fans_can_comment': 0,
        }]}
        state['status'] = 'draft_request_sent'
        save_state(state)
        result = request_json('/cgi-bin/draft/add', token, payload)
        state.update(media_id=result['media_id'], status='draft_created',
                     created_at=datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds'))
        save_state(state)
        print(json.dumps({'stage': 'draft_created', 'media_id': state['media_id']}, ensure_ascii=False), flush=True)
    result = request_json('/cgi-bin/draft/get', token, {'media_id': state['media_id']})
    items = result.get('news_item', [])
    item = items[0] if items else {}
    checks = {
        'article_count': len(items),
        'title_matches': item.get('title') == meta['title'],
        'digest_matches': item.get('digest') == meta.get('digest', ''),
        'body_text_matches': plain_html(item.get('content', '')) == source_plain(source),
        'cover_matches': item.get('thumb_media_id') == state['thumb_media_id'],
        'no_duplicate_h1': not bool(re.search(r'<h1\b', item.get('content', ''), re.I)),
    }
    ok = checks['article_count'] == 1 and all(v for k, v in checks.items() if k != 'article_count')
    state.update(status='verified' if ok else 'verification_mismatch', verification=checks,
                 verified_title=item.get('title'), thumb_url=item.get('thumb_url'), draft_url=item.get('url'))
    save_state(state)
    print(json.dumps(state, ensure_ascii=False, indent=2), flush=True)
    if not ok:
        raise RuntimeError('Draft exists but verification requires attention; do not create another draft')


if __name__ == '__main__':
    raise SystemExit('Use scripts/pickleball_autoloop_upload.py; this transport is not a standalone upload entry.')
