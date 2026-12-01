"""Persist one production run, with an exclusive lock and three state snapshots."""
from pathlib import Path
from datetime import datetime, timezone, timedelta
import argparse
import json
import os
import uuid

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/pickleball_autoloop'
STATE = BASE / 'state.json'
LOCK = BASE / 'run.lock'


def now():
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds')


def completed_today(state):
    today = datetime.fromisoformat(now()).date()
    values = [state.get('last_success_at')]
    for result in state.get('completed', []):
        if result.get('success'):
            values.extend(result.get(key) for key in ('created_at', 'verified_at', 'ended_at'))
    for value in values:
        if not value:
            continue
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            raise RuntimeError('Success timestamps require an explicit timezone')
        if parsed.astimezone(timezone(timedelta(hours=8))).date() == today:
            return True
    return False


def save(state):
    previous = json.loads(STATE.read_text(encoding='utf-8'))
    backups = BASE / 'state_backups'
    backups.mkdir(exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    (backups / f'{stamp}.json').write_text(json.dumps(previous, ensure_ascii=False, indent=2), encoding='utf-8')
    temp = STATE.with_suffix('.writing.json')
    with temp.open('w', encoding='utf-8') as stream:
        json.dump(state, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(STATE)
    for old in sorted(backups.glob('*.json'))[:-3]:
        old.unlink()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=['start', 'phase', 'finish'])
    p.add_argument('--stage')
    p.add_argument('--video-id')
    p.add_argument('--result-file', type=Path)
    p.add_argument('--mode', default='scheduled_heartbeat')
    a = p.parse_args()
    if a.action == 'start':
        LOCK.mkdir()  # A concurrent run must fail rather than overwrite ownership.
        try:
            # Read under the lock: another run may have finished before we acquired it.
            state = json.loads(STATE.read_text(encoding='utf-8'))
            if not state.get('current') and completed_today(state):
                print(json.dumps({'status': 'skipped_already_completed_today', 'current': None}, ensure_ascii=True))
                LOCK.rmdir()
                return
        except Exception:
            if not (LOCK / 'owner.json').exists():
                LOCK.rmdir()
            raise
        run_id = datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m-%d_%H%M%S') + '_' + uuid.uuid4().hex[:6]
        run_dir = BASE / 'runs' / run_id
        run_dir.mkdir(parents=True)
        (LOCK / 'owner.json').write_text(json.dumps({'run_id': run_id, 'started_at': now()}), encoding='utf-8')
        state.update(status='running', last_run={'run_id': run_id, 'started_at': now(), 'run_dir': str(run_dir), 'mode': a.mode})
        if not state.get('current'):
            state['current'] = {'stage': 'selection'}
    else:
        state = json.loads(STATE.read_text(encoding='utf-8'))
        owner = json.loads((LOCK / 'owner.json').read_text(encoding='utf-8'))
        if owner['run_id'] != state['last_run']['run_id']:
            raise RuntimeError('Lock owner differs from persisted run')
        if a.stage:
            state['current']['stage'] = a.stage
        if a.video_id:
            state['current']['video_id'] = a.video_id
        if a.action == 'finish':
            result = json.loads(a.result_file.read_text(encoding='utf-8'))
            state['last_run'].update(result, ended_at=now())
            if result.get('success'):
                if not result.get('media_id') or not result.get('readback_verified'):
                    raise RuntimeError('A verified remote draft is required for success')
                state['completed'].append(result)
                state.update(status='ready', last_success_at=now(), current=None, blocking_issue=None)
            else:
                state.update(status='needs_attention', blocking_issue=result.get('error'))
    save(state)
    if a.action == 'finish':
        (LOCK / 'owner.json').unlink()
        LOCK.rmdir()
    print(json.dumps({'status': state['status'], 'run': state['last_run'], 'current': state['current']}, ensure_ascii=True))


if __name__ == '__main__':
    main()
