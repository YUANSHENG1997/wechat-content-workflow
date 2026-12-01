"""Create empty local runtime state; existing files are never overwritten."""
from datetime import datetime,timezone
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
base=ROOT/'work/pickleball_autoloop'
base.mkdir(parents=True,exist_ok=True)
for name in ('config','state'):
    target=base/(name+'.json')
    if target.exists():
        print(name+': existing file preserved')
        continue
    value=json.loads((ROOT/'examples'/(name+'.example.json')).read_text(encoding='utf-8'))
    if name=='state':value['initialized_at']=datetime.now(timezone.utc).isoformat()
    with target.open('x',encoding='utf-8') as stream:json.dump(value,stream,ensure_ascii=False,indent=2)
    print(name+': initialized empty local configuration')
(ROOT/'outputs').mkdir(exist_ok=True)
