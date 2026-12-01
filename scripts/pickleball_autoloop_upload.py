"""Guarded draft-only upload; acceptance checks precede network access."""
from pathlib import Path
from datetime import datetime, timezone, timedelta
import importlib.util
import json
import os
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from wechat_copilot.publishing import read_json, validate_package


def load_workflow(root):
    spec = importlib.util.spec_from_file_location('draft_transport', root/'src/wechat_copilot/draft_transport.py')
    workflow = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(workflow)
    workflow.ROOT = root
    return workflow


def execute(video_id, mode):
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}', video_id) or mode not in ('preflight', 'upload', 'verify'):
        raise RuntimeError('Invalid video ID or mode')
    folder = ROOT/'outputs'/video_id
    lock = folder/f'{video_id}_upload.lock'
    locked = mode != 'preflight'
    if locked:
        lock.mkdir()
    try:
        workflow = load_workflow(ROOT)
        workflow.FOLDER = folder
        workflow.SOURCE = folder/f'{video_id}_wechat_article.md'
        workflow.PUBLISH = folder/f'{video_id}_wechat_publish.md'
        workflow.STATE = folder/f'{video_id}_upload_state.json'
        journal = folder/f'{video_id}_upload_journal.jsonl'
        prior = read_json(workflow.STATE) if workflow.STATE.exists() else {}
        history = [json.loads(x) for x in journal.read_text(encoding='utf-8').splitlines() if x.strip()] if journal.exists() else []
        known_id = prior.get('media_id') or next((x.get('media_id') for x in reversed(history) if x.get('media_id')), None)
        sent = any(x.get('status') in ('draft_request_sent', 'draft_result_unknown', 'draft_created', 'verified', 'verification_mismatch') for x in history)
        if mode == 'upload':
            if known_id:
                raise RuntimeError('Known draft already exists; use verify, do not create again')
            if sent or prior.get('status') in ('draft_request_sent', 'draft_result_unknown'):
                raise RuntimeError('Prior creation result unknown; reconcile remotely before any new creation')
        if mode == 'verify' and not prior.get('media_id'):
            raise RuntimeError('No persisted draft ID to verify; recover the known ID first')
        approved = workflow.preflight()
        manifest = read_json(folder/f'{video_id}_publishing_checks.json')
        legacy = mode != 'upload' and bool(prior.get('media_id'))
        score_required = not legacy or prior.get('created_at', '9999') >= '2026-11-28'
        hashes, cover_bytes = validate_package(folder, video_id, manifest, approved[2],
            require_review=not legacy, require_score=score_required,
            approved_source=approved[3], approved_html=approved[1])
        if prior.get('package_hashes') and prior['package_hashes'] != hashes:
            raise RuntimeError('Package changed since the previous upload attempt')
        if mode == 'upload' and prior.get('thumb_media_id') and not prior.get('package_hashes'):
            raise RuntimeError('Existing cover has no frozen package identity; reconcile before resuming')
        if approved[1].strip() != (folder/f'{video_id}_wechat_body.html').read_text(encoding='utf-8').strip():
            raise RuntimeError('Publish HTML differs from the frozen HTML')
        values = approved[4]
        config = read_json(ROOT/'work/pickleball_autoloop/config.json')
        masked = values['WECHAT_APP_ID'][:4]+'...'+values['WECHAT_APP_ID'][-4:]
        if masked != config['expected_account_masked']:
            raise RuntimeError('Account mismatch')
        workflow.preflight = lambda: approved
        workflow.APPROVED_COVER_BYTES = cover_bytes
        workflow.APPROVED_PACKAGE_HASHES = hashes
        old_save = workflow.save_state

        def save_with_journal(state):
            state['package_hashes'] = hashes
            entry = {k: state[k] for k in ('status', 'source_sha256', 'html_sha256', 'thumb_media_id', 'media_id', 'verification') if k in state}
            entry.update(at=datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds'), video_id=video_id,
                         package_hashes=hashes)
            with journal.open('a', encoding='utf-8') as stream:
                stream.write(json.dumps(entry, ensure_ascii=False)+'\n')
                stream.flush()
                os.fsync(stream.fileno())
            old_save(state)
        workflow.save_state = save_with_journal
        previous_argv = sys.argv
        try:
            sys.argv = [sys.argv[0], mode]
            workflow.main()
        finally:
            sys.argv = previous_argv
    finally:
        if locked:
            lock.rmdir()


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    if len(sys.argv) != 3:
        raise SystemExit('Usage: pickleball_autoloop_upload.py VIDEO_ID preflight|upload|verify')
    try:
        execute(sys.argv[1], sys.argv[2])
    except Exception as error:
        message = str(error)
        try:
            for line in (ROOT/'.env').read_text(encoding='utf-8-sig').splitlines():
                if '=' in line and not line.lstrip().startswith('#'):
                    key, value = line.split('=', 1)
                    if key.strip() == 'WECHAT_APP_ID' or 'SECRET' in key or 'TOKEN' in key:
                        value = value.strip().strip('\"\'')
                        if value:
                            message = message.replace(value, '[redacted]')
        except OSError:
            pass
        print(json.dumps({'ok': False, 'error': message, 'draft_creation_retried': False, 'mass_send': False}, ensure_ascii=True))
        raise SystemExit(2)
