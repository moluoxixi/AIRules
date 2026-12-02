"""Additional compatibility acceptance for the shipped requirement-flow reader.

Run via unittest discover. No skips, mocks, retries or relaxed production/test
deadlines; every matrix cell runs a real Python server and bundled Node parser.
"""
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest
from urllib.parse import quote, urljoin

from reader_compat_support import (
    ReaderSession, TEST_DIR, read_events, tree_snapshot,
)


class ReaderCompatibilityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result = subprocess.run(['node', '--version'], capture_output=True, text=True,
                                encoding='utf-8', check=True, timeout=5)
        match = re.fullmatch(r'v(\d+)\.(\d+)\.(\d+)\s*', result.stdout)
        if not match or tuple(map(int, match.groups())) < (20, 19, 0):
            raise AssertionError('This acceptance suite requires the declared Node >=20.19.0: ' + result.stdout)
        print('RF_COMPAT_RUNTIME ' + json.dumps({'platform': sys.platform,
              'python': sys.version.split()[0], 'node': result.stdout.strip()}, sort_keys=True), flush=True)

    def session(self, *, entry='docs/business/index.md', tasks=None, fixture=True):
        session = ReaderSession(entry=entry, tasks=tasks)
        self.addCleanup(session.close)
        if fixture:
            session.fixture()
        return session

    def assert_runtime_clean(self, session, expected_project, expected_skill):
        session.assert_offline()
        self.assertEqual(tree_snapshot(session.project), expected_project,
                         'Reading must not initialize, migrate or modify the project')
        self.assertEqual(tree_snapshot(session.skill), expected_skill,
                         'Reading must not generate assets or modify the installed skill')
        self.assertFalse((session.project / 'node_modules').exists())
        self.assertFalse((session.skill / 'node_modules').exists())

    def test_network_guards_fail_closed_before_real_outbound_io(self):
        session = self.session()
        python_log = session.base / 'python-probe.jsonl'
        python_probe = """import os, socket, subprocess, sys
from reader_compat_support import install_python_network_guard
install_python_network_guard(sys.argv[1])
sock = socket.socket()
sock.settimeout(1)
try:
    sock.connect(('198.51.100.1', 9))
except OSError as error:
    assert 'RF_COMPAT_NETWORK_DENIED' in str(error), repr(error)
else:
    raise AssertionError('Network guard did not stop connect')
finally:
    sock.close()
for command, environment in [
    ([sys.executable, '-c', 'pass'], dict(os.environ)),
    (['node', '--version'], dict(os.environ, NODE_OPTIONS='')),
]:
    try:
        subprocess.run(command, env=environment, check=True, timeout=1)
    except OSError as error:
        assert 'RF_COMPAT_NETWORK_DENIED' in str(error), repr(error)
    else:
        raise AssertionError('Process guard did not reject the child')
"""
        completed = subprocess.run([sys.executable, '-B', '-c', python_probe, str(python_log)],
                                   cwd=session.project, env=session.environment, capture_output=True,
                                   text=True, encoding='utf-8', timeout=5)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual([row['api'] for row in read_events(python_log)
                          if row['event'] == 'network-denied'],
                         ['socket.connect', 'unexpected-child:' + sys.executable, 'unguarded-node-child'])
        node_log = session.base / 'node-probe.jsonl'
        environment = {**session.environment, 'RF_COMPAT_NETWORK_LOG': str(node_log)}
        node_probe = """const assert = require('node:assert/strict');
for (const action of [
  () => require('node:net').connect(9, '198.51.100.1'),
  () => require('node:dns').lookup('reader-test.invalid', () => {}),
  () => require('node:https').get('https://reader-test.invalid'),
  () => fetch('https://reader-test.invalid'),
  () => require('node:child_process').spawn('npm', ['install']),
]) { assert.throws(action, { code: 'RF_COMPAT_NETWORK_DENIED' }); }
"""
        completed = subprocess.run(['node', '-e', node_probe], cwd=session.project,
                                   env=environment, capture_output=True, text=True,
                                   encoding='utf-8', timeout=5)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        denied = [row['api'] for row in read_events(node_log) if row['event'] == 'network-denied']
        self.assertEqual(denied, ['net.connect', 'dns.lookup', 'node:https.get', 'fetch', 'child_process.spawn'])

    def test_unicode_spaces_hash_percent_and_type_module_use_real_parser(self):
        session = self.session()
        original_project, original_skill = tree_snapshot(session.project), tree_snapshot(session.skill)
        session.start()
        catalog = session.json()
        self.assertEqual(catalog['entry'], session.entry)
        documents = {document['path']: document for document in catalog['documents']}
        document = documents[session.document_path]
        self.assertEqual(document['title'], '[现状] 库存 回读')
        self.assertEqual(document['sha256'], hashlib.sha256((session.project / session.document_path).read_bytes()).hexdigest())
        self.assertEqual(document['links'][0]['target'], session.source_path)
        self.assertTrue(document['links'][0]['exists'])
        self.assertIn(session.entry, {row['path'] for row in document['backlinks']})
        status, body, _ = session.get(session.content_url(session.document_path, document['sha256']))
        self.assertEqual(status, 200, body)
        self.assertEqual(body, (session.project / session.document_path).read_bytes())
        source = next(row for row in catalog['sources'] if row['path'] == session.source_path)
        status, body, _ = session.get(session.content_url(session.source_path, source['sha256']))
        self.assertEqual(status, 200, body)
        self.assertEqual(body, b'\xef\xbb\xbf' + '回读证据：库存为七。\r\n'.encode('utf-8'))
        records = {row['path']: row for row in session.json('/api/document-texts')['records']}
        self.assertIn('七天内重新读取库存。', records[session.document_path]['text'])
        self.assertEqual(records[session.document_path]['sha256'], document['sha256'])
        self.assert_runtime_clean(session, original_project, original_skill)

    def test_offline_shipped_assets_are_complete_and_identical(self):
        session = self.session()
        original_project, original_skill = tree_snapshot(session.project), tree_snapshot(session.skill)
        session.start()
        session.json()  # Exercise the real bundled parser, beyond serving static HTML.
        status, index, headers = session.get('/')
        self.assertEqual(status, 200, index)
        self.assertEqual(index, (session.skill / 'reader/index.html').read_bytes())
        self.assertIn("connect-src 'self'", headers['Content-Security-Policy'])

        class Assets(HTMLParser):
            def __init__(self):
                super().__init__()
                self.paths = []

            def handle_starttag(self, tag, attrs):
                values = dict(attrs)
                if tag == 'script' and 'src' in values:
                    self.paths.append(values['src'])
                elif tag == 'link' and values.get('rel') == 'stylesheet':
                    self.paths.append(values['href'])

        assets = Assets()
        assets.feed(index.decode('utf-8'))
        self.assertEqual(len(assets.paths), 7)
        required = set(assets.paths)
        css = (session.skill / 'reader/assets/reader.css').read_text(encoding='utf-8')
        for path in re.findall(r'url\([\"\']?([^\)\"\']+)', css):
            if not path.startswith('data:'):
                self.assertFalse('://' in path or path.startswith('//'), path)
                required.add(urljoin('/assets/reader.css', path))
        for path in sorted(required):
            with self.subTest(asset=path):
                self.assertTrue(path.startswith('/assets/'), path)
                expected = (session.skill / 'reader' / path.lstrip('/')).read_bytes()
                status, actual, _ = session.get(path)
                self.assertEqual(status, 200, actual[:200])
                self.assertEqual(actual, expected)
                self.assertGreater(len(actual), 0)
        self.assert_runtime_clean(session, original_project, original_skill)

    def test_legacy_rules_and_retained_task_pair_need_no_project_migration(self):
        session = self.session(entry='.requirements/rules/index.md', fixture=False)
        html, model = session.task_pair()
        page_name = html.relative_to(session.project).as_posix()
        session.write(session.entry, '# 旧业务规则\n\n[历史任务](../active/' +
                      quote(html.parent.name, safe='') + '/handbook.html)\n\n'
                      '[变更记录](../../docs/changes/历史.md)\n')
        session.write('docs/changes/历史.md', '# [实测结果] 旧项目记录\n\n只有历史依据，未认证当前交付。\n')
        original_project, original_skill = tree_snapshot(session.project), tree_snapshot(session.skill)
        session.start()
        catalog = session.json()
        self.assertEqual(catalog['task_errors'], {})
        self.assertEqual(len(catalog['task_pages']), 1)
        page = catalog['task_pages'][0]
        self.assertEqual((page['path'], page['id'], page['title'], page['revision']),
                         (page_name, 'legacy-stock', '旧库存任务', 7))
        self.assertEqual(page['sync'], 'declared')
        self.assertFalse(page['synchronized'])
        self.assertEqual(page['sha256'], hashlib.sha256(html.read_bytes()).hexdigest())
        self.assertEqual(page['model_sha256'], hashlib.sha256(model.read_bytes()).hexdigest())
        self.assertIn(session.entry, {row['path'] for row in page['backlinks']})
        self.assertEqual(session.get(session.task_url(page))[:2], (200, html.read_bytes()))
        self.assertEqual(session.get(session.task_url(page, model=True))[:2], (200, model.read_bytes()))
        self.assertIn('sandbox allow-scripts', session.get(session.task_url(page))[2]['Content-Security-Policy'])
        self.assertEqual(next(row for row in catalog['documents'] if row['path'] == 'docs/changes/历史.md')['kind'], 'task')
        self.assert_runtime_clean(session, original_project, original_skill)

    def test_default_task_directory_is_discovered_after_startup(self):
        session = self.session(fixture=False)
        session.write(session.entry, '# 新业务\n\n开始时没有变更目录。\n')
        original_skill = tree_snapshot(session.skill)
        session.start()
        before = tree_snapshot(session.project)
        first = session.json()
        self.assertEqual([row['path'] for row in first['documents']], [session.entry])
        self.assertEqual(first['task_pages'], [])
        self.assert_runtime_clean(session, before, original_skill)
        session.write('docs/changes/新增 中文 #25%.md', '# [拟议变更] 新增计划\n\n尚未执行。\n')
        html, model = session.task_pair(directory='docs/changes/原任务 #50%')
        after_fixture_change = tree_snapshot(session.project)
        second = session.json()
        self.assertIn('docs/changes/新增 中文 #25%.md', {row['path'] for row in second['documents']})
        self.assertEqual(len(second['task_pages']), 1)
        page = second['task_pages'][0]
        self.assertEqual(session.get(session.task_url(page))[:2], (200, html.read_bytes()))
        self.assertEqual(session.get(session.task_url(page, model=True))[:2], (200, model.read_bytes()))
        self.assert_runtime_clean(session, after_fixture_change, original_skill)

    def test_stale_source_hash_cannot_silently_read_new_bytes(self):
        session = self.session()
        session.start()
        original_skill = tree_snapshot(session.skill)
        catalog = session.json()
        source = next(row for row in catalog['sources'] if row['path'] == session.source_path)
        old_url = session.content_url(source['path'], source['sha256'])
        self.assertEqual(session.get(old_url)[0], 200)
        changed = '回读证据：库存改为八。\r\n'.encode('utf-8')
        session.write(session.source_path, changed)
        changed_snapshot = tree_snapshot(session.project)
        status, body, _ = session.get(old_url)
        self.assertEqual(status, 409, body)
        self.assertIn('刷新', json.loads(body)['error'])
        current = next(row for row in session.json()['sources'] if row['path'] == session.source_path)
        self.assertNotEqual(current['sha256'], source['sha256'])
        self.assertEqual(session.get(session.content_url(current['path'], current['sha256']))[:2], (200, changed))
        self.assert_runtime_clean(session, changed_snapshot, original_skill)

    def test_task_pairs_reject_stale_missing_and_malformed_model_then_recover(self):
        session = self.session()
        html, model = session.task_pair(directory='docs/changes/旧任务 #25%')
        original_skill = tree_snapshot(session.skill)
        session.start()
        page = session.json()['task_pages'][0]
        old_page_url, old_model_url = session.task_url(page), session.task_url(page, model=True)
        self.assertEqual(session.get(old_page_url)[0], 200)
        html.write_bytes(html.read_bytes() + b'<!-- changed html bytes -->')
        after_change = tree_snapshot(session.project)
        for url in (old_page_url, old_model_url):
            status, body, _ = session.get(url)
            self.assertEqual(status, 409, body)
            self.assertIn('刷新', json.loads(body)['error'])
        self.assert_runtime_clean(session, after_change, original_skill)
        page = session.json()['task_pages'][0]
        self.assertEqual(session.get(session.task_url(page))[0], 200)
        model.write_bytes(b'{"work":')
        broken_snapshot = tree_snapshot(session.project)
        broken = session.json()
        self.assertEqual(broken['task_pages'], [])
        self.assertEqual(broken['task_error_statuses'][page['path']], 422)
        for url in (session.task_url(page), session.task_url(page, model=True)):
            status, body, _ = session.get(url)
            self.assertEqual(status, 422, body)
            self.assertIn('JSON', json.loads(body)['error'])
        self.assert_runtime_clean(session, broken_snapshot, original_skill)
        model.unlink()
        missing_snapshot = tree_snapshot(session.project)
        for url in (session.task_url(page), session.task_url(page, model=True)):
            self.assertEqual(session.get(url)[0], 404)
        self.assert_runtime_clean(session, missing_snapshot, original_skill)
        html, model = session.task_pair(directory='docs/changes/旧任务 #25%', revision=8)
        recovered_snapshot = tree_snapshot(session.project)
        recovered = session.json()
        self.assertEqual(recovered['task_errors'], {})
        current = recovered['task_pages'][0]
        self.assertEqual(current['revision'], 8)
        self.assertEqual(session.get(session.task_url(current))[:2], (200, html.read_bytes()))
        self.assertEqual(session.get(session.task_url(current, model=True))[:2], (200, model.read_bytes()))
        self.assertEqual(session.get(old_page_url)[0], 409)
        self.assert_runtime_clean(session, recovered_snapshot, original_skill)

    def test_native_absolute_entry_tasks_and_access_boundaries(self):
        session = self.session()
        session.entry = str(session.project / session.entry)
        session.tasks = [str(session.project / 'docs/changes/历史 交接.md')]
        original_project, original_skill = tree_snapshot(session.project), tree_snapshot(session.skill)
        session.start()
        catalog = session.json()
        self.assertEqual(catalog['entry'], 'docs/business/index.md')
        self.assertEqual(next(row for row in catalog['documents'] if row['path'] == 'docs/changes/历史 交接.md')['kind'], 'task')
        for name, expected in [('.env', 403), ('unlinked.txt', 404), ('../outside.md', 403),
                               ('..\\outside.md', 403), ('C:/outside.md', 403)]:
            with self.subTest(path=name):
                status, body, _ = session.get(session.content_url(name))
                self.assertEqual(status, expected, body)
                self.assertIn('error', json.loads(body))
                self.assertNotIn(b'TEST_SECRET_MUST_NOT_BE_EXPOSED', body)
                self.assertNotIn(b'UNLINKED_MUST_NOT_BE_EXPOSED', body)
        self.assert_runtime_clean(session, original_project, original_skill)


if __name__ == '__main__':
    unittest.main(verbosity=2)
