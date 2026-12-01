"""Regression checks use isolated files and a fake WeChat transport only."""
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import struct
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from wechat_copilot.publishing import REQUIRED_CHECKS, REVIEW_CHECKS, SCORE_WEIGHTS, digest


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) if isinstance(value, (dict,list)) else value,
                    encoding='utf-8')


class UploadGuards(unittest.TestCase):
    def setUp(self):
        parent = ROOT/'work/test_runs'
        parent.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=parent)
        self.root = Path(self.temp.name)
        self.root.resolve().relative_to(parent.resolve())
        self.addCleanup(self.temp.cleanup)
        self.video = 'TESTVIDEO01'
        self.folder = self.root/'outputs'/self.video
        self.folder.mkdir(parents=True)
        self.source = self.folder/f'{self.video}_wechat_article.md'
        self.publish = self.folder/f'{self.video}_wechat_publish.md'
        self.body = self.folder/f'{self.video}_wechat_body.html'
        self.cover = self.folder/'reviewed.jpg'
        self.cover.write_bytes(b'\xff\xd8fixture-approved')
        self.other = self.folder/'other.jpg'
        self.other.write_bytes(b'\xff\xd8fixture-other')
        put(self.source, '# 测试标题\n\n测试正文。\n')
        put(self.body, '<p>测试正文。</p>\n')
        put(self.publish, '---\n'+'\n'.join(f'{k}: {json.dumps(v,ensure_ascii=False)}' for k,v in
            {'title':'测试标题','author':'','digest':'测试摘要','cover_image':str(self.cover)}.items())+'\n---\n<p>测试正文。</p>\n')
        self.qa = self.folder/f'{self.video}_rewrite_qa.md'
        put(self.qa, 'Fixture QA evidence, not a real article approval.')
        self.hashes = {k:digest(p) for k,p in dict(source=self.source,publish=self.publish,html=self.body,cover=self.cover).items()}
        self.review_path = self.folder/'review.json'
        self.review = dict(reviewed_at='2026-12-01T12:00:00+08:00', reviewer='fixture',
            checks=dict.fromkeys(REVIEW_CHECKS, True), artifact_hashes=self.hashes.copy(),
            qa_record=str(self.qa), qa_sha256=digest(self.qa))
        put(self.review_path, self.review)
        self.manifest_path = self.folder/f'{self.video}_publishing_checks.json'
        self.manifest = dict(schema_version=2, checks=dict.fromkeys(REQUIRED_CHECKS,True),
            cover=str(self.cover), hashes=self.hashes.copy(), review_record=str(self.review_path),review_sha256=digest(self.review_path))
        put(self.manifest_path, self.manifest)
        self.score_path = self.folder/f'{self.video}_prepublication_score.json'
        self.score = dict(rubric_version='v1.0',scored_at='2026-12-01T13:00:00+08:00',
            technical_qa_gate='passed',artifact_hashes=self.hashes.copy(), total=80,
            dimensions=[dict(dimension=k,weight=w,raw=4,weighted=w*.8,rationale='fixture evidence',deduction='fixture limitation',uncertainty='fixture uncertainty') for k,w in SCORE_WEIGHTS.items()])
        put(self.score_path,self.score)
        put(self.root/'work/pickleball_autoloop/config.json',{'expected_account_masked':'test...0001'})
        self.wrapper = load('guarded_upload_test',ROOT/'scripts/pickleball_autoloop_upload.py')
        self.wrapper.ROOT = self.root
        self.calls = []
        self.material_bodies = []
        self.fail_creation = False

        def workflow(root):
            transport = load('transport_fixture',ROOT/'src/wechat_copilot/draft_transport.py')
            transport.ROOT = root
            transport.load_env = lambda: {'WECHAT_APP_ID':'test-account-0001','WECHAT_APP_SECRET':'fixture'}
            transport.request_json = self.request
            return transport
        self.wrapper.load_workflow = workflow
        self.network = patch('urllib.request.urlopen',side_effect=AssertionError('Real network is forbidden in tests'))
        self.network.start()
        self.addCleanup(self.network.stop)

    def request(self,path,token=None,payload=None,binary=None,content_type=None,query=None):
        self.calls.append(path)
        if path == '/cgi-bin/token': return {'access_token':'fixture-token'}
        if path == '/cgi-bin/material/add_material':
            self.material_bodies.append(binary)
            return {'media_id':'fixture-cover'}
        if path == '/cgi-bin/draft/add':
            if self.fail_creation:
                raise TimeoutError('Fixture interrupted creation')
            return {'media_id':'fixture-draft'}
        if path == '/cgi-bin/draft/get':
            return {'news_item':[dict(title='测试标题',digest='测试摘要',content='<p>测试正文。</p>',thumb_media_id='fixture-cover')]}
        raise AssertionError(path)

    def execute(self, mode='upload'):
        with contextlib.redirect_stdout(io.StringIO()):
            self.wrapper.execute(self.video,mode)

    def rejected(self, pattern):
        with self.assertRaisesRegex((RuntimeError,FileNotFoundError),pattern):
            self.execute()
        self.assertEqual(self.calls,[])

    def test_each_required_check_is_enforced_before_network(self):
        for key in REQUIRED_CHECKS:
            with self.subTest(key=key):
                manifest = {**self.manifest,'checks':dict(self.manifest['checks'])}
                del manifest['checks'][key]
                put(self.manifest_path,manifest)
                self.rejected('Missing required QA')

    def test_false_and_non_boolean_checks_rejected(self):
        for value in (False,1,'true',None):
            with self.subTest(value=value):
                self.manifest['checks']['source_qa_passed']=value
                put(self.manifest_path,self.manifest)
                self.rejected('incomplete or failed')

    def test_actual_cover_must_be_the_reviewed_cover(self):
        put(self.publish,self.publish.read_text(encoding='utf-8').replace(str(self.cover).replace('\\','\\\\'),str(self.other).replace('\\','\\\\')))
        self.manifest['hashes']['publish']=digest(self.publish)
        put(self.manifest_path,self.manifest)
        self.rejected('cover differs')

    def test_missing_score_blocks_creation(self):
        self.score_path.unlink()
        self.rejected('prepublication_score')

    def test_score_total_and_frozen_hash_enforced(self):
        self.score['total']=99
        put(self.score_path,self.score)
        self.rejected('Score total')
        self.score['total']=80
        self.score['artifact_hashes']['cover']='wrong'
        put(self.score_path,self.score)
        self.rejected('Score-frozen artifact changed')

    def test_rehashing_manifest_does_not_approve_changed_source(self):
        put(self.source,'# 测试标题\n\n改过正文。\n')
        put(self.publish,self.publish.read_text(encoding='utf-8').replace('测试正文。','改过正文。'))
        put(self.body,'<p>改过正文。</p>\n')
        self.manifest['hashes'].update(source=digest(self.source),publish=digest(self.publish),html=digest(self.body))
        put(self.manifest_path,self.manifest)
        self.rejected('Review-frozen artifact changed')

    def test_changed_qa_evidence_invalidates_review(self):
        put(self.qa,'changed evidence')
        self.rejected('QA record is missing or changed')

    def test_valid_package_uploads_approved_bytes_and_readbacks(self):
        self.execute()
        self.assertIn(self.cover.read_bytes(),self.material_bodies[0])
        self.assertNotIn(self.other.read_bytes(),self.material_bodies[0])
        saved=json.loads((self.folder/f'{self.video}_upload_state.json').read_text(encoding='utf-8'))
        self.assertEqual(saved['status'],'verified')
        self.assertEqual(self.calls.count('/cgi-bin/draft/add'),1)
        self.calls.clear()
        self.rejected('Known draft already exists')

    def test_unknown_creation_journal_blocks_new_draft(self):
        put(self.folder/f'{self.video}_upload_journal.jsonl',json.dumps({'status':'draft_request_sent'})+'\n')
        self.rejected('Prior creation result unknown')

    def test_creation_timeout_is_not_retried(self):
        self.fail_creation=True
        with self.assertRaises(TimeoutError): self.execute()
        self.assertEqual(self.calls.count('/cgi-bin/draft/add'),1)
        self.calls.clear()
        self.rejected('Prior creation result unknown')

    def test_existing_article_lock_is_preserved(self):
        lock=self.folder/f'{self.video}_upload.lock'
        lock.mkdir()
        with self.assertRaises(FileExistsError): self.execute()
        self.assertTrue(lock.is_dir())
        self.assertEqual(self.calls,[])

    def test_old_manifest_cannot_create_a_new_draft(self):
        self.manifest.pop('schema_version')
        put(self.manifest_path,self.manifest)
        self.rejected('version 2 manifest')

    def test_unbound_previous_cover_requires_reconciliation(self):
        put(self.folder/f'{self.video}_upload_state.json',dict(thumb_media_id='old-cover',source_sha256=self.hashes['source'],status='cover_uploaded'))
        self.rejected('no frozen package identity')

    def test_explicit_freeze_preserves_remote_draft_acceptance(self):
        checker=load('package_checker_test',ROOT/'scripts/pickleball_package_check.py')
        checker.ROOT=self.root
        checker.load_uploader=lambda:self.wrapper
        put(self.folder/f'{self.video}_upload_state.json',{'media_id':'existing-draft'})
        before=self.manifest_path.read_bytes()
        with self.assertRaisesRegex(RuntimeError,'remote draft exists'):
            checker.freeze(self.video,self.review_path)
        self.assertEqual(before,self.manifest_path.read_bytes())
        self.assertEqual(self.calls,[])

    def test_new_reviewed_package_can_be_explicitly_frozen(self):
        checker=load('new_package_checker_test',ROOT/'scripts/pickleball_package_check.py')
        checker.ROOT=self.root
        checker.load_uploader=lambda:self.wrapper
        put(self.folder/f'{self.video}_wechat_preview.html','<html><body><p>测试正文。</p>\n</body></html>')
        output=self.folder/'cover/output'
        output.mkdir(parents=True)
        for name,size in [('wechat-21x9',(2100,900)),('wechat-1x1',(1080,1080))]:
            (output/f'{name}-cover.png').write_bytes(b'\x89PNG\r\n\x1a\n'+b'\0'*8+struct.pack('>II',*size))
        put(output/'layout-check.json',[{'overflow':False,'titles':[{'overflow':False}]}]*2)
        put(output/'article-layout-check.json',[{'viewport':w,'scrollWidth':w} for w in [360,390,720]])
        with contextlib.redirect_stdout(io.StringIO()):
            checker.freeze(self.video,self.review_path)
        saved=json.loads(self.manifest_path.read_text(encoding='utf-8'))
        self.assertEqual(saved['schema_version'],2)
        self.assertEqual(saved['review_sha256'],digest(self.review_path))
        self.assertTrue((self.folder/'acceptance_versions').is_dir())
        self.execute()
        self.assertEqual(self.calls.count('/cgi-bin/draft/add'),1)


    def test_default_article_checker_does_not_rewrite_acceptance(self):
        paths=[self.manifest_path,self.folder/f'{self.video}_upload_state.json',self.folder/f'{self.video}_upload_journal.jsonl']
        before={p:p.read_bytes() if p.exists() else None for p in paths}
        checker=load('readonly_package_checker',ROOT/'scripts/pickleball_package_check.py')
        checker.ROOT=self.root
        checker.load_uploader=lambda:self.wrapper
        with patch.object(sys,'argv',['check.py',self.video]), contextlib.redirect_stdout(io.StringIO()):
            checker.main()
        self.assertEqual(before,{p:p.read_bytes() if p.exists() else None for p in paths})


class StateGuards(unittest.TestCase):
    def setUp(self):
        parent=ROOT/'work/test_runs'
        parent.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=parent)
        self.addCleanup(self.temp.cleanup)
        base=Path(self.temp.name)
        base.resolve().relative_to(parent.resolve())
        self.state=load('state_fixture',ROOT/'scripts/pickleball_autoloop_state.py')
        self.state.BASE,self.state.STATE,self.state.LOCK=base,base/'state.json',base/'run.lock'
        self.state.now=lambda:'2026-12-01T09:00:00+08:00'
        self.value=dict(status='ready',current=None,last_success_at='2026-12-01T00:10:00+08:00',completed=[],last_run={})

    def start(self):
        put(self.state.STATE,self.value)
        with patch.object(sys,'argv',['state.py','start']), contextlib.redirect_stdout(io.StringIO()) as output:
            self.state.main()
        return json.loads(output.getvalue())

    def test_same_day_success_skips_without_state_change(self):
        result=self.start()
        self.assertEqual(result['status'],'skipped_already_completed_today')
        self.assertEqual(json.loads(self.state.STATE.read_text(encoding='utf-8')),self.value)
        self.assertFalse(self.state.LOCK.exists())

    def test_success_record_uses_beijing_date(self):
        self.value['last_success_at']='2026-11-30T16:10:00Z'
        self.assertEqual(self.start()['status'],'skipped_already_completed_today')

    def test_unfinished_task_resumes_even_after_same_day_success(self):
        self.value['current']={'video_id':'RESUMETASK1','stage':'verification'}
        result=self.start()
        self.assertEqual(result['current'],self.value['current'])
        self.assertEqual(result['status'],'running')

    def test_previous_day_success_allows_start_and_lock_blocks_overlap(self):
        self.value['last_success_at']='2026-11-30T12:00:00+08:00'
        self.assertEqual(self.start()['status'],'running')
        with patch.object(sys,'argv',['state.py','start']), self.assertRaises(FileExistsError):
            self.state.main()
        self.assertTrue((self.state.LOCK/'owner.json').exists())


if __name__ == '__main__':
    unittest.main()
