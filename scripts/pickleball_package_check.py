"""Read-only package inspection by default; explicit review-bound freezing for new drafts."""
from datetime import datetime, timezone, timedelta
import importlib.util
import json
from pathlib import Path
import re
import struct
import sys
import argparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from wechat_copilot.publishing import REVIEW_CHECKS, digest, read_json, validate_review, validate_package


def load_uploader():
    spec = importlib.util.spec_from_file_location('guarded_upload', ROOT/'scripts/pickleball_autoloop_upload.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ROOT = ROOT
    return module


def timestamp():
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds')


def package(video_id):
    folder = ROOT/'outputs'/video_id
    workflow = load_uploader().load_workflow(ROOT)
    workflow.SOURCE = folder/f'{video_id}_wechat_article.md'
    workflow.PUBLISH = folder/f'{video_id}_wechat_publish.md'
    approved = workflow.preflight()
    paths = dict(source=workflow.SOURCE, publish=workflow.PUBLISH,
                 cover=approved[2], html=folder/f'{video_id}_wechat_body.html')
    return folder, workflow, approved, paths, {key:digest(path) for key,path in paths.items()}


def freeze(video_id, review_file):
    lock = ROOT/'outputs'/video_id/f'{video_id}_upload.lock'
    lock.mkdir()
    try:
        _freeze_locked(video_id, review_file)
    finally:
        lock.rmdir()


def _freeze_locked(video_id, review_file):
    folder, workflow, approved, paths, hashes = package(video_id)
    state_path = folder/f'{video_id}_upload_state.json'
    journal = folder/f'{video_id}_upload_journal.jsonl'
    if state_path.exists() and read_json(state_path).get('media_id'):
        raise RuntimeError('A remote draft exists; do not overwrite its acceptance record')
    if journal.exists() and any(json.loads(line).get('status') in ('draft_request_sent','draft_result_unknown','draft_created','verified','verification_mismatch')
                                for line in journal.read_text(encoding='utf-8').splitlines() if line.strip()):
        raise RuntimeError('Creation journal exists; reconcile before any new freeze')
    review_file = Path(review_file).resolve(strict=True)
    review = validate_review(review_file, hashes)
    qa_path = folder/f'{video_id}_rewrite_qa.md'
    bound_qa = Path(review['qa_record'])
    if not bound_qa.is_absolute():
        bound_qa = review_file.parent/bound_qa
    if bound_qa.resolve() != qa_path.resolve():
        raise RuntimeError('Review must bind this article QA record')
    source, body = approved[3], paths['html'].read_text(encoding='utf-8')
    preview = (folder/f'{video_id}_wechat_preview.html').read_text(encoding='utf-8')
    layouts = read_json(folder/'cover/output/layout-check.json')
    mobile = read_json(folder/'cover/output/article-layout-check.json')
    def png_size(path):
        data = path.read_bytes()
        if data[:8] != b'\x89PNG\r\n\x1a\n':
            raise RuntimeError('Invalid rendered PNG')
        return struct.unpack('>II', data[16:24])
    checks = dict(review['checks'])
    checks.update(
        source_qa_record_exists=qa_path.is_file(),
        body_text_preserved=workflow.plain_html(body) == workflow.source_plain(source),
        publish_body_matches=approved[1].strip() == body.strip(),
        preview_body_matches=body in preview,
        no_repeated_body_h1=not bool(re.search(r'<h1\b', body, re.I)),
        no_public_reference_appendix=not bool(re.search(r'^#{1,6}\s*(参考[^\n]*|来源[^\n]*|原视频[^\n]*|延伸阅读[^\n]*|制作记录[^\n]*)$', source, re.M)),
        cover_dimensions_match=(png_size(folder/'cover/output/wechat-21x9-cover.png') == (2100,900)
                                and png_size(folder/'cover/output/wechat-1x1-cover.png') == (1080,1080)),
        cover_layout_no_overflow=len(layouts)==2 and all(not row['overflow'] and all(not title['overflow'] for title in row['titles']) for row in layouts),
        mobile_no_horizontal_overflow={360,390,720}.issubset({row['viewport'] for row in mobile}) and all(row['scrollWidth'] <= row['viewport'] for row in mobile),
        cover_jpeg_exists=paths['cover'].read_bytes()[:2] == b'\xff\xd8',
    )
    manifest = dict(schema_version=2, frozen_at=timestamp(), checks=checks, source=str(paths['source']),
                    cover=str(paths['cover'].resolve()), hashes=hashes, review_record=str(review_file),
                    review_sha256=digest(review_file), uploaded=False)
    validate_package(folder,video_id,manifest,approved[2])
    destination = folder/f'{video_id}_publishing_checks.json'
    if destination.exists():
        archive = folder/'acceptance_versions'
        archive.mkdir(exist_ok=True)
        archived = archive/(datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.json')
        archived.write_bytes(destination.read_bytes())
    writing = destination.with_suffix('.writing.json')
    writing.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    writing.replace(destination)
    print(json.dumps({'ok':True,'frozen':str(destination),'hashes':hashes},ensure_ascii=False))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('video_id')
    parser.add_argument('--freeze',action='store_true')
    parser.add_argument('--review-file',type=Path)
    parser.add_argument('--review-template',type=Path)
    args=parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}',args.video_id):
        raise RuntimeError('Invalid video ID')
    if args.review_template:
        if args.freeze or args.review_file:
            raise RuntimeError('Review template is a separate action')
        folder, _, _, _, hashes=package(args.video_id)
        qa=folder/f'{args.video_id}_rewrite_qa.md'
        record=dict(reviewed_at=timestamp(),reviewer='',checks=dict.fromkeys(REVIEW_CHECKS,False),
                    artifact_hashes=hashes,qa_record=str(qa.resolve()),qa_sha256=digest(qa))
        with args.review_template.open('x',encoding='utf-8') as stream:
            json.dump(record,stream,ensure_ascii=False,indent=2)
        print('Pending review template created; no checks approved.')
    elif args.freeze:
        if not args.review_file:
            raise RuntimeError('--freeze requires an actual --review-file')
        freeze(args.video_id,args.review_file)
    else:
        if args.review_file:
            raise RuntimeError('--review-file is only used with --freeze')
        load_uploader().execute(args.video_id,'preflight')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
