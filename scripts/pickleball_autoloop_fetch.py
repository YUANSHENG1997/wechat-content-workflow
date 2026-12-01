"""Use the existing backend transcript implementation and preserve raw segments."""
from pathlib import Path
from dataclasses import asdict
from datetime import datetime, timezone, timedelta
import argparse
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
from local_settings import setting

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('video_id')
p.add_argument('--source-page', required=True)
a = p.parse_args()
backend=setting('backend_root')
if not backend:
    raise SystemExit('Configure backend_root in local_settings.json; see docs/setup.md')
sys.path.insert(0,str(Path(backend).expanduser().resolve()))
from app.transcripts import fetch_transcript_document
from app.workflow_artifacts import write_default_transcript_artifacts
folder = ROOT / 'outputs' / a.video_id
folder.mkdir(parents=True, exist_ok=True)
document = fetch_transcript_document(a.video_id)
if not document.snippets:
    raise RuntimeError('Empty transcript')
stamp = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds')
segments = [asdict(s) for s in document.snippets]
(folder / f'{a.video_id}_segments.json').write_text(json.dumps(segments, ensure_ascii=False, indent=2), encoding='utf-8')
write_default_transcript_artifacts(document, folder, chinese_title='article_source', extracted_at=stamp, source_url='https://www.youtube.com/watch?v='+a.video_id)
meta = {'video_id': a.video_id, 'url': 'https://www.youtube.com/watch?v='+a.video_id,
        'source_page': a.source_page, 'language': document.language, 'is_generated': document.is_generated,
        'source': document.source, 'extracted_at': stamp, 'purpose': 'article_source',
        'snippet_count': len(segments), 'last_caption_end': segments[-1]['start']+segments[-1]['duration'],
        'preservation': 'original caption segments', 'complete_video_duration_verified': False}
(folder / f'{a.video_id}_subtitle_meta.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(meta, ensure_ascii=True))
