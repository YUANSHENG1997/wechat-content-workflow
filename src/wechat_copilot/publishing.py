"""Offline, shared validation for an approved WeChat publishing package."""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
import math
from pathlib import Path

REQUIRED_CHECKS = frozenset({
    'source_qa_passed', 'independent_reading_passed',
    'final_second_source_audit_passed', 'source_qa_record_exists',
    'body_text_preserved', 'publish_body_matches', 'preview_body_matches',
    'no_repeated_body_h1', 'no_public_reference_appendix',
    'no_video_narration_or_invented_experience',
    'cover_dimensions_match', 'cover_layout_no_overflow',
    'cover_visual_review_passed', 'article_visual_review_passed',
    'mobile_no_horizontal_overflow', 'cover_jpeg_exists',
})
REVIEW_CHECKS = frozenset({
    'source_qa_passed', 'independent_reading_passed',
    'final_second_source_audit_passed',
    'no_video_narration_or_invented_experience',
    'cover_visual_review_passed', 'article_visual_review_passed',
})
SCORE_WEIGHTS = {'目标读者需求': 30, '标题与封面': 25, '实用价值': 25, '阅读体验': 20}


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def aware_time(value, label):
    try:
        result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except (ValueError, TypeError, AttributeError):
        raise RuntimeError(f'Invalid {label} timestamp') from None
    if result.tzinfo is None:
        raise RuntimeError(f'{label} timestamp needs a timezone')
    return result


def require_checks(checks, required):
    if not isinstance(checks, dict):
        raise RuntimeError('QA checks must be an object')
    missing = sorted(required - checks.keys())
    if missing:
        raise RuntimeError('Missing required QA checks: ' + ', '.join(missing))
    if any(value is not True for value in checks.values()):
        raise RuntimeError('QA checks are incomplete or failed')


def require_hashes(record, actual, label):
    if not isinstance(record, dict):
        raise RuntimeError(f'Missing {label} hashes')
    for key, value in actual.items():
        if record.get(key) != value:
            raise RuntimeError(f'{label} artifact changed: {key}')


def validate_review(review_path, hashes):
    review_path = Path(review_path)
    review = read_json(review_path)
    require_checks(review.get('checks'), REVIEW_CHECKS)
    require_hashes(review.get('artifact_hashes'), hashes, 'Review-frozen')
    aware_time(review.get('reviewed_at'), 'review')
    if not str(review.get('reviewer', '')).strip():
        raise RuntimeError('Review needs an actual reviewer')
    qa_path = Path(review.get('qa_record', ''))
    if not qa_path.is_absolute():
        qa_path = review_path.parent / qa_path
    if not qa_path.is_file() or digest(qa_path) != review.get('qa_sha256'):
        raise RuntimeError('Review QA record is missing or changed')
    return review


def validate_score(path, hashes, not_before=None):
    score = read_json(path)
    if score.get('rubric_version') != 'v1.0':
        raise RuntimeError('Unsupported scoring rubric')
    scored_at = aware_time(score.get('scored_at'), 'score')
    if not_before and scored_at < not_before:
        raise RuntimeError('Score predates the frozen review')
    require_hashes(score.get('artifact_hashes'), hashes, 'Score-frozen')
    rows = score.get('dimensions', [])
    if len(rows) != 4 or {r.get('dimension') for r in rows} != set(SCORE_WEIGHTS):
        raise RuntimeError('Score needs the four rubric dimensions')
    total = 0
    for row in rows:
        raw = row.get('raw')
        weight = SCORE_WEIGHTS[row['dimension']]
        if type(raw) not in (int, float) or not math.isfinite(raw) or not 0 <= raw <= 5 or raw * 2 != int(raw * 2):
            raise RuntimeError('Invalid score increment')
        if row.get('weight') != weight or row.get('weighted') != raw / 5 * weight:
            raise RuntimeError('Score weights or calculation mismatch')
        if any(not str(row.get(k, '')).strip() for k in ('rationale', 'deduction', 'uncertainty')):
            raise RuntimeError('Score needs evidence, deductions and uncertainty')
        total += raw / 5 * weight
    if score.get('total') != total or score.get('technical_qa_gate') != 'passed':
        raise RuntimeError('Score total or technical QA mismatch')
    return score


def validate_package(folder, video_id, manifest, actual_cover, *, require_review=True, require_score=True,
                     approved_source=None, approved_html=None):
    folder = Path(folder)
    require_checks(manifest.get('checks'), REQUIRED_CHECKS)
    approved_cover = Path(manifest['cover']).resolve(strict=True)
    actual_cover = Path(actual_cover).resolve(strict=True)
    if approved_cover != actual_cover:
        raise RuntimeError('Publish cover differs from the reviewed cover')
    paths = {
        'source': folder/f'{video_id}_wechat_article.md',
        'publish': folder/f'{video_id}_wechat_publish.md',
        'cover': actual_cover,
        'html': folder/f'{video_id}_wechat_body.html',
    }
    snapshots = {name:path.read_bytes() for name,path in paths.items()}
    cover_bytes = snapshots['cover']
    hashes = {name:hashlib.sha256(value).hexdigest() for name,value in snapshots.items()}
    if approved_source is not None and snapshots['source'].decode('utf-8').replace('\r\n','\n') != approved_source:
        raise RuntimeError('Source changed during acceptance')
    if approved_html is not None and snapshots['publish'].decode('utf-8').replace('\r\n','\n').split('---',2)[2].strip() != approved_html.strip():
        raise RuntimeError('Publish package changed during acceptance')
    require_hashes(manifest.get('hashes'), hashes, 'QA-frozen')
    qa = folder/f'{video_id}_rewrite_qa.md'
    if not qa.is_file() or not qa.read_text(encoding='utf-8').strip():
        raise RuntimeError('Missing source QA record')
    review = None
    if require_review or manifest.get('schema_version') == 2:
        if manifest.get('schema_version') != 2:
            raise RuntimeError('New uploads require a version 2 manifest with a bound review record')
        review_path = Path(manifest['review_record'])
        if not review_path.is_absolute():
            review_path = folder/review_path
        if digest(review_path) != manifest.get('review_sha256'):
            raise RuntimeError('Bound review record changed')
        review = validate_review(review_path, hashes)
    if require_score:
        validate_score(folder/f'{video_id}_prepublication_score.json', hashes,
                       aware_time(review['reviewed_at'], 'review') if review else None)
    return hashes, cover_bytes
