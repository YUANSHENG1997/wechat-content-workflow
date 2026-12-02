"""Synthetic caption fixtures; no credentials, private text or network requests."""
import contextlib
from dataclasses import asdict
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from wechat_copilot import transcripts as t
from wechat_copilot.transcript_artifacts import write_transcript_artifacts, validate_transcript_bundle

ID = 'TESTVIDEO01'
SRT = '1\n00:00:00,000 --> 00:00:01,250\n字幕测试 &amp; one\n\n2\n00:00:02,000 --> 00:00:03,500\n第二段\n'


def document():
    return t.import_subtitles(ID, SRT, '.srt', language='zh', is_generated=False)


class InputAndParsing(unittest.TestCase):
    def test_supported_urls(self):
        for value in [ID, 'https://youtu.be/' + ID + '?t=2', 'https://www.youtube.com/watch?v=' + ID,
                      'https://m.youtube.com/shorts/' + ID, 'https://www.youtube.com/live/' + ID,
                      'https://www.youtube-nocookie.com/embed/' + ID, 'youtube.com/watch?v=' + ID]:
            with self.subTest(value=value):
                self.assertEqual(t.extract_video_id(value), ID)

    def test_rejects_spoofed_hosts_and_unsafe_paths(self):
        for value in ['https://notyoutube.com/watch?v=' + ID, 'https://youtube.com.evil.test/watch?v=' + ID,
                      '../escape', 'file:///watch?v=' + ID, 'https://evil@youtube.com/watch?v=' + ID,
                      'https://youtube.com/playlist?list=' + ID, 'https://youtube.com/watch?v=' + ID + '&v=' + ID]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                t.extract_video_id(value)

    def test_srt_vtt_roundtrip_and_raw_text_preservation(self):
        doc = document()
        self.assertEqual(doc.snippets[0].text, '字幕测试 &amp; one')
        vtt = t.render_subtitles(doc.snippets, vtt=True)
        reparsed = t.parse_timed_text(vtt, vtt=True)
        self.assertEqual(t.render_plain_text(reparsed), '字幕测试 & one 第二段')
        self.assertEqual(reparsed[-1].duration, 1.5)

    def test_vtt_identifiers_settings_and_markup(self):
        rows = t.parse_timed_text('WEBVTT\n\ncue-name\n00:01.000 --> 00:03.000 align:start\n<v Teacher>Hi <00:01.200>there</v>\n', vtt=True)
        self.assertEqual(t.render_plain_text(rows), 'Hi there')
        self.assertEqual(rows[0].start, 1)

    def test_invalid_or_empty_captions_fail(self):
        for text in ['', 'not captions', '1\n00:00:03,000 --> 00:00:02,000\nx',
                     '1\n00:99:00,000 --> 00:99:01,000\nx', SRT + '\ncorrupt block']:
            with self.subTest(text=text), self.assertRaises(t.TranscriptError):
                t.parse_timed_text(text)
        with self.assertRaises(t.TranscriptError):
            t.parse_timed_text('WEBVTT\n00:00.000 --> 00:01.000\nmissing separator', vtt=True)

    def test_json3_does_not_invent_missing_timestamps(self):
        good = {'events': [{'tStartMs': 1250, 'dDurationMs': 1500, 'segs': [{'utf8': 'Hello'}]}]}
        self.assertEqual(t.parse_json3(json.dumps(good))[0].start, 1.25)
        del good['events'][0]['dDurationMs']
        with self.assertRaises(t.TranscriptError):
            t.parse_json3(json.dumps(good))

    def test_invalid_segment_numbers_and_order_fail(self):
        for value in [float('nan'), float('inf'), -1, True, '1']:
            with self.subTest(value=value), self.assertRaises(t.TranscriptError):
                t.validate_snippets([{'text': 'x', 'start': value, 'duration': 1}])
        with self.assertRaises(t.TranscriptError):
            t.validate_snippets([{'text': 'x', 'start': 2, 'duration': 1}, {'text': 'y', 'start': 1, 'duration': 1}])

    def test_capture_import_checks_id_and_unknown_kind(self):
        captured = document().capture()
        with self.assertRaises(t.TranscriptError):
            t.import_subtitles('OTHERVIDEO1', json.dumps(captured), '.json')
        imported = t.import_subtitles(ID, SRT, '.srt')
        self.assertIsNone(imported.is_generated)
        self.assertEqual(imported.language_code, 'und')

    def test_local_import_does_not_invent_original_extraction_time(self):
        self.assertIsNone(t.import_subtitles(ID, SRT, '.srt').extracted_at)
        captured = document().capture()
        captured['extracted_at'] = '2026-01-01T00:00:00+00:00'
        self.assertEqual(t.import_subtitles(ID, json.dumps(captured), '.json').extracted_at,
                         captured['extracted_at'])
        captured['extracted_at'] = '2026-01-01T00:00:00'
        with self.assertRaises(t.TranscriptError):
            t.import_subtitles(ID, json.dumps(captured), '.json')

    def test_timestamp_rounding_carries_minutes(self):
        self.assertEqual(t.format_timestamp(59.9996), '00:01:00,000')


class ProviderBehavior(unittest.TestCase):
    def test_api_prefers_requested_language_then_manual(self):
        def track(code, auto):
            return SimpleNamespace(language_code=code, language=code, is_generated=auto,
                                   fetch=lambda: [SimpleNamespace(text=code, start=0.0, duration=1.0)])
        tracks = [track('fr', False), track('en', True), track('en', False)]
        fake = SimpleNamespace(YouTubeTranscriptApi=lambda **kwargs: SimpleNamespace(list=lambda video: tracks))
        class FakeSession:
            def __enter__(self): return self
            def __exit__(self, *args): pass
        with patch.dict(sys.modules, {'youtube_transcript_api': fake, 'requests': SimpleNamespace(Session=FakeSession)}):
            self.assertIs(t._fetch_api(ID, ['en', 'fr']).is_generated, False)
            with self.assertRaises(t.TranscriptError):
                t._fetch_api(ID, ['de'])

    def test_ytdlp_ignores_translations_and_language_beats_manual(self):
        info = {'subtitles': {'fr': [{'ext': 'json3', 'url': 'https://captions.test/fr'}]},
                'automatic_captions': {'en': [{'ext': 'json3', 'url': 'https://captions.test/en?tlang=en'},
                                               {'ext': 'vtt', 'url': 'https://captions.test/original'}]}}
        track, code, auto = t._select_ytdlp_track(info, ['en', 'fr'])
        self.assertEqual((code, auto), ('en', True))
        self.assertNotIn('tlang', track['url'])

    def test_ytdlp_does_not_download_audio_or_video(self):
        seen = {}
        class FakeYDL:
            def __init__(self, options): seen.update(options)
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def extract_info(self, url, download):
                self_download = download
                if self_download: raise AssertionError('must not download media')
                return {'subtitles': {'en': [{'ext': 'vtt', 'url': 'https://captions.test/vtt'}]}}
            def urlopen(self, url): return io.BytesIO(b'WEBVTT\n\n00:00.000 --> 00:01.000\nHello\n')
        with patch.dict(sys.modules, {'yt_dlp': SimpleNamespace(YoutubeDL=FakeYDL)}):
            self.assertEqual(t._fetch_ytdlp(ID, ['en']).snippets[0].text, 'Hello')
        self.assertTrue(seen['skip_download'])
        self.assertEqual(seen['retries'], 0)

    def test_fallback_and_failure_diagnostics_do_not_leak_signed_urls(self):
        with (patch.object(t, '_fetch_api', side_effect=RuntimeError('https://secret.test/?token=PRIVATE')),
              patch.object(t, '_fetch_ytdlp', return_value=document()) as fallback):
            self.assertEqual(t.fetch_transcript_document(ID), document())
            fallback.assert_called_once()
        with (patch.object(t, '_fetch_api', side_effect=RuntimeError('token=PRIVATE')),
              patch.object(t, '_fetch_ytdlp', side_effect=RuntimeError('cookie=PRIVATE'))):
            with self.assertRaises(t.TranscriptError) as error:
                t.fetch_transcript_document(ID)
            self.assertNotIn('PRIVATE', str(error.exception))
            self.assertIn('api:RuntimeError', str(error.exception))


class BundleAndCLI(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name) / 'bundle'

    def test_bundle_preserves_original_and_binds_hashes_without_fake_article(self):
        write_transcript_artifacts(document(), self.folder, raw_input=SRT.encode(), raw_suffix='.srt')
        self.assertEqual((self.folder / (ID + '_original.srt')).read_bytes(), SRT.encode())
        self.assertEqual(validate_transcript_bundle(self.folder, ID)['snippet_count'], 2)
        self.assertFalse(list(self.folder.glob('*_readable_zh.md')))
        (self.folder / (ID + '.srt')).write_text('changed', encoding='utf-8')
        with self.assertRaises(RuntimeError):
            validate_transcript_bundle(self.folder, ID)

    def test_no_accidental_overwrite_or_review_invalidation(self):
        write_transcript_artifacts(document(), self.folder)
        before = {p.name: p.read_bytes() for p in self.folder.iterdir()}
        with self.assertRaises(FileExistsError):
            write_transcript_artifacts(document(), self.folder)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.folder.iterdir()})
        (self.folder / (ID + '_wechat_article.md')).write_text('# approved', encoding='utf-8')
        with self.assertRaises(RuntimeError):
            write_transcript_artifacts(document(), self.folder, overwrite=True)

    def test_concurrent_source_writer_does_not_remove_existing_lock(self):
        lock = self.folder.parent / ('.' + self.folder.name + '.subtitles.lock')
        lock.mkdir()
        with self.assertRaises(FileExistsError):
            write_transcript_artifacts(document(), self.folder)
        self.assertTrue(lock.is_dir())

    def test_incomplete_write_has_no_completion_marker(self):
        original = Path.replace
        def fail_first(source, destination):
            if str(destination).endswith('_segments.json'):
                raise OSError('simulated interrupted write')
            return original(source, destination)
        with patch.object(Path, 'replace', fail_first), self.assertRaises(OSError):
            write_transcript_artifacts(document(), self.folder)
        self.assertFalse((self.folder / (ID + '_subtitle_meta.json')).exists())

    def test_cli_local_import_and_chunker_preserve_bundle(self):
        source = Path(self.temp.name) / 'fixture.srt'
        source.write_text(SRT, encoding='utf-8')
        result = subprocess.run([sys.executable, '-B', str(ROOT / 'scripts/pickleball_autoloop_fetch.py'),
                                 'https://youtu.be/' + ID, '--subtitle-file', str(source),
                                 '--output-dir', str(self.folder)], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(result.returncode, 0, result.stderr)
        chunked = subprocess.run([sys.executable, '-B', str(ROOT / 'scripts/prepare_transcript_chunks.py'),
                                  str(self.folder / (ID + '.srt')), '--video-id', ID,
                                  '--output-dir', str(self.folder)], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(chunked.returncode, 0, chunked.stderr)
        validate_transcript_bundle(self.folder, ID)
        self.assertTrue((self.folder / '_chunks/index.md').is_file())

    def test_cli_empty_input_fails_without_output(self):
        source = Path(self.temp.name) / 'empty.srt'
        source.write_text('', encoding='utf-8')
        result = subprocess.run([sys.executable, '-B', str(ROOT / 'scripts/pickleball_autoloop_fetch.py'),
                                 ID, '--subtitle-file', str(source), '--output-dir', str(self.folder)], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.folder.exists())

    def test_fetch_only_emits_reimportable_json_without_writing_files(self):
        spec = importlib.util.spec_from_file_location('caption_cli', ROOT / 'scripts/pickleball_autoloop_fetch.py')
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        buffer = io.StringIO()
        with (patch.object(cli, 'ROOT', Path(self.temp.name)),
              patch.object(cli, 'fetch_transcript_document', return_value=document()),
              contextlib.redirect_stdout(buffer)):
            self.assertEqual(cli.main([ID, '--fetch-only']), 0)
        parsed = t.import_subtitles(ID, buffer.getvalue(), '.json')
        self.assertEqual(parsed.snippets, document().snippets)
        self.assertFalse((Path(self.temp.name) / 'outputs').exists())

    def test_metadata_cannot_reference_files_outside_bundle(self):
        write_transcript_artifacts(document(), self.folder)
        path = self.folder / (ID + '_subtitle_meta.json')
        meta = json.loads(path.read_text(encoding='utf-8'))
        meta['files']['../outside.txt'] = '0' * 64
        path.write_text(json.dumps(meta), encoding='utf-8')
        with self.assertRaises(RuntimeError):
            validate_transcript_bundle(self.folder, ID)


if __name__ == '__main__':
    unittest.main()
