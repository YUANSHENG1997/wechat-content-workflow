"""Offline setup check. No credentials or WeChat requests are printed or sent."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
from local_settings import setting

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from wechat_copilot.draft_transport import load_env

def main():
    base=ROOT/'work/pickleball_autoloop'
    result={'network_checked':False,'draft_created':False}
    try:
        values=load_env()
        masked=values['WECHAT_APP_ID'][:4]+'...'+values['WECHAT_APP_ID'][-4:]
        config=json.loads((base/'config.json').read_text(encoding='utf-8'))
        result['account_matches']=masked==config['expected_account_masked']
    except (OSError,ValueError,RuntimeError,KeyError):result['account_matches']=False
    result['state_readable']=False
    if (base/'state.json').is_file():
        try:result['state_readable']=bool(json.loads((base/'state.json').read_text(encoding='utf-8')).get('schema_version'))
        except (ValueError,OSError):pass
    backend=setting('backend_root')
    interpreter=setting('backend_python')
    result['backend_entry_exists']=bool(backend and (Path(backend)/'scripts/prepare_youtube_transcript.py').is_file())
    result['backend_runtime_ready']=False
    if backend and interpreter:
        try:
            probe=subprocess.run([interpreter,'-B','-c',"import dotenv, requests, youtube_transcript_api"],cwd=backend,capture_output=True,timeout=15)
            result['backend_runtime_ready']=probe.returncode==0
        except (OSError,subprocess.SubprocessError):pass
    result['node_available']=bool(shutil.which('node'))
    result['ok']=all(result.get(k) for k in ('account_matches','state_readable','backend_entry_exists','backend_runtime_ready','node_available'))
    print(json.dumps(result,ensure_ascii=False))
    return 0 if result['ok'] else 1

if __name__=='__main__':raise SystemExit(main())
