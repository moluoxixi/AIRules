"""Synthetic, isolated tests for the archived evidence verifier (no secrets or network)."""
from contextlib import redirect_stdout
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

SCRIPT = Path(__file__).with_name('verify_historical_attachments.py')
spec = importlib.util.spec_from_file_location('verify_historical_attachments', SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def mkzip(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_STORED) as z:
        for name, content in files:
            z.writestr(name, content)
    return stream.getvalue()


def make_fixture(base, *, file_names=None, nested=False):
    """Create a complete four-page evidence archive matching the real schema."""
    root = base / 'verification'
    folder = root / 'historical-attachments' / 'sample'
    folder.mkdir(parents=True)
    (root / 'peer-review-final.md').write_text('[sample](historical-attachments/sample/README.md)\n')
    (root / 'peer-review-fixes.md').write_text('[final](peer-review-final.md)\n')
    (root / 'historical-attachments.md').write_text('[sample](historical-attachments/sample/README.md)\n')
    readme = b'[archive](attachments.zip)\n'
    (folder / 'README.md').write_bytes(readme)
    raw = file_names if file_names is not None else [('fixture/问?批/时限.txt', b'original text\n'),
                                                       ('fixture/CON.txt', b'CON DEVICE\n'),
                                                       ('case/A.md', b'case A'), ('case/a.md', b'case a'),
                                                       ('report/final-report.md', b'## historical report')]
    if nested:
        raw = raw + [('fixture/embedded.zip', mkzip([('nested/inside.txt', b'nested original')]))]
    zipdata = mkzip(raw)
    (folder / 'attachments.zip').write_bytes(zipdata)
    entries = []
    for name, content in raw:
        entries.append({'path': 'sample/' + name, 'bytes': len(content), 'sha256': sha(content),
                        'original_sha256': sha(content), 'kind': 'original'})
    if nested:
        payload = b'nested original'
        entries.append({'path': 'sample/fixture/embedded.zip!nested/inside.txt',
                        'bytes': len(payload), 'sha256': sha(payload),
                        'original_sha256': sha(payload), 'kind': 'original'})
    manifest = {'items': [{'path': 'sample/README.md', 'status': 'collected',
                           'historical_source_commit': 'unknown', 'delivery_files': [
                               {'path': 'historical-attachments/sample/README.md', 'bytes': len(readme), 'sha256': sha(readme)},
                               {'path': 'historical-attachments/sample/attachments.zip', 'bytes': len(zipdata), 'sha256': sha(zipdata)}]}],
                'entries': entries}
    (root / 'historical-attachments-manifest.json').write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')
    return root


class NameGuardTests(unittest.TestCase):
    def test_safe_posix(self):
        self.assertEqual(mod.safe('fixture/文件.txt'), ('fixture', '文件.txt'))

    def test_windows_drive_rejected(self):
        for item in ('C:/outside.txt', 'C:outside.txt', 'D:/Windows/foo', '//server/share/a.txt'):
            with self.subTest(item=item), self.assertRaises(mod.EvidenceError):
                mod.safe(item)

    def test_relative_escape_rejected(self):
        for item in ('../secret', 'dir/../secret', './file', 'a//b', 'a/./b', 'a/../../b', '/abs'):
            with self.subTest(item=item), self.assertRaises(mod.EvidenceError):
                mod.safe(item)

    def test_backslash_and_null_rejected(self):
        for item in ('foo\\..\\secret', 'a\\b', 'a\x00.txt'):
            with self.subTest(item=item), self.assertRaises(mod.EvidenceError):
                mod.safe(item)

    def test_reserved_windows_components_remapped(self):
        for name in ('CON', 'con.txt', 'NUL', 'COM1.txt', 'LPT9', 'bad?.txt', 'trailing.', 'trailing ', 'abc:stream'):
            with self.subTest(name=name):
                self.assertFalse(mod.windows_safe_component(name))
                output = mod.portable_map([zipfile.ZipInfo('test/' + name)])['test/' + name]
                self.assertTrue(all(mod.windows_safe_component(s) for s in output.parts))
                self.assertTrue(output.parts[-1].startswith('__evidence_'))

    def test_case_collision_both_remapped(self):
        infos = [zipfile.ZipInfo('case/A.md'), zipfile.ZipInfo('case/a.md')]
        paths = mod.portable_map(infos)
        self.assertNotEqual(paths['case/A.md'], paths['case/a.md'])
        self.assertTrue(all(p.name.startswith('__evidence_') for p in paths.values()))

    def test_mapping_is_deterministic(self):
        infos = [zipfile.ZipInfo('dir/问?批/file.txt'), zipfile.ZipInfo('dir/CON.txt')]
        first = mod.portable_map(infos)
        second = mod.portable_map(list(reversed(infos)))
        self.assertEqual(first, second)

    def test_long_path_remapped_without_destroying_original_name(self):
        original = 'dir/' + ('a' * 90) + '/data.txt'
        m = mod.portable_map([zipfile.ZipInfo(original)], max_relative_chars=60)
        self.assertEqual(m[original].parts[0], '__p')
        self.assertLessEqual(mod._windows_path_chars(m[original]), 60)

    def test_infeasibly_deep_windows_destination_rejected(self):
        with self.assertRaisesRegex(mod.EvidenceError, 'too deep'):
            mod.portable_map([zipfile.ZipInfo('safe.txt')], max_relative_chars=5)

    def test_duplicate_zip_member_detected_before_write(self):
        state = {'members': 0, 'bytes': 0}
        with self.assertRaisesRegex(mod.EvidenceError, 'duplicate ZIP member'):
            mod._check_infos([zipfile.ZipInfo('a'), zipfile.ZipInfo('a')], state, 'test')

    def test_zip_symlink_rejected(self):
        i = zipfile.ZipInfo('not-a-file')
        i.create_system = 3
        i.external_attr = (0o120777 << 16)
        with self.assertRaisesRegex(mod.EvidenceError, 'symlink'):
            mod._check_infos([i], {'members': 0, 'bytes': 0}, 'test')


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='archive-fixture-')
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)

    def verify(self, root, output=None):
        with redirect_stdout(io.StringIO()):
            return mod.verify(root, output)

    def test_valid_fixture_unmodified_zip_and_mapped_extraction(self):
        root = make_fixture(self.base)
        original = (root / 'historical-attachments/sample/attachments.zip').read_bytes()
        dest = self.base / '中文 空格 target'
        stats = self.verify(root, dest)
        self.assertEqual(stats['collected'], 1)
        self.assertEqual(stats['verified_entries_including_nested_archives'], 5)
        self.assertEqual(stats['navigation_pages'], 5)
        self.assertEqual(stats['portable_entry_links'], 4)
        self.assertEqual(stats['mapped_windows_paths'], 4)  # ? dir, CON, A and a
        self.assertEqual(original, (dest / 'historical-attachments/sample/attachments.zip').read_bytes())
        mapping = json.loads((dest / 'historical-attachments-path-map.json').read_text(encoding='utf-8'))
        by_name = {e['zip_entry']: e for e in mapping['mapped_files']}
        for original_name, entry in by_name.items():
            source = (root / 'historical-attachments/sample/attachments.zip')
            with zipfile.ZipFile(source) as z:
                expected = z.read(original_name)
            target = dest / 'historical-attachments/sample' / entry['extracted_as']
            self.assertEqual(target.read_bytes(), expected)
            self.assertEqual(entry['sha256'], sha(expected))
        self.assertFalse((dest / 'historical-attachments/sample/fixture/问?批').exists())
        self.assertFalse((dest / 'historical-attachments/sample/fixture/CON.txt').exists())

    def test_historical_readme_collision_keeps_delivered_navigation(self):
        """The real 41 archives contain original README.md files too."""
        source_readme = b'[original link](report/final-report.md)\n'
        root = make_fixture(self.base, file_names=[
            ('README.md', source_readme),
            ('report/final-report.md', b'## historical report'),
        ])
        dest = self.base / 'moved with readme collision'
        stats = self.verify(root, dest)
        folder = dest / 'historical-attachments/sample'
        self.assertEqual((folder / 'README.md').read_bytes(), b'[archive](attachments.zip)\n')
        self.assertEqual((folder / 'README.archived.md').read_bytes(), source_readme)
        self.assertEqual(stats['verified_entries_including_nested_archives'], 2)
        mappings = json.loads((dest / 'historical-attachments-path-map.json').read_text(encoding='utf-8'))
        self.assertIn({'item': 'sample', 'zip_entry': 'README.md',
                       'extracted_as': 'README.archived.md',
                       'sha256': sha(source_readme)}, mappings['mapped_files'])

    def test_collision_alias_does_not_overwrite_other_zip_member(self):
        root = make_fixture(self.base, file_names=[
            ('README.archived.md', b'not original readme'),
            ('README.md', b'original readme'),
        ])
        with self.assertRaisesRegex(mod.EvidenceError, 'target already exists'):
            self.verify(root)

    def test_long_report_and_relative_links_survive_relocation(self):
        # More than 240 characters, even with a short output root. Both
        # report and sibling must be flattened by the real extraction code.
        directory = 'report/' + '/'.join(c * 80 for c in 'abc')
        report = directory + '/final-report.md'
        sibling = directory + '/sibling.txt'
        evidence_dir = 'logs-' + 'd' * 80
        evidence = directory.rsplit('/', 1)[0] + '/' + evidence_dir + '/result.output.txt'
        body = ('[sibling](sibling.txt#proof)\n'
                f'[command output](../{evidence_dir}/result.output.txt)\n'
                '[summary](../../../../summary.txt)\n').encode('ascii')
        root = make_fixture(self.base, file_names=[
            (report, body), (sibling, b'sibling proof'),
            (evidence, b'captured command output'),
            ('summary.txt', b'short proof'),
        ])
        # Also exercise an unmapped delivery page linking to the mapped report.
        index = root / 'peer-review-final.md'
        index.write_text(index.read_text(encoding='utf-8') +
                         f'[report](historical-attachments/sample/{report})\n',
                         encoding='utf-8')
        source = root / 'historical-attachments/sample/attachments.zip'
        original = source.read_bytes()
        dest = self.base / 'deep output' / 'moved'
        stats = self.verify(root, dest)
        self.assertEqual(stats['navigation_pages'], 5)
        self.assertEqual(stats['portable_entry_links'], 8)
        self.assertEqual(stats['links_resolved_via_path_map'], 3)
        self.assertEqual(stats['mapped_windows_paths'], 3)
        self.assertEqual(stats['verified_entries_including_nested_archives'], 4)
        folder = dest / 'historical-attachments/sample'
        mappings = json.loads((dest / 'historical-attachments-path-map.json').read_text(encoding='utf-8'))
        by_name = {e['zip_entry']: e for e in mappings['mapped_files']}
        for name, expected in ((report, body), (sibling, b'sibling proof'), (evidence, b'captured command output')):
            entry = by_name[name]
            self.assertTrue(entry['extracted_as'].startswith('__p/'))
            self.assertEqual((folder / entry['extracted_as']).read_bytes(), expected)
            self.assertEqual(entry['sha256'], sha(expected))
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual((folder / 'attachments.zip').read_bytes(), original)
        self.assertEqual(self.verify(root)['portable_entry_links'], 8)

    def test_unmapped_report_links_to_windows_remapped_targets(self):
        body = (b'[device](../CON.txt)\n'
                b'[upper](../case/A.md)\n[lower](../case/a.md)\n'
                b'[encoded](../bad%3Fname.txt?download=1#proof)\n')
        root = make_fixture(self.base, file_names=[
            ('report/final-report.md', body), ('CON.txt', b'device'),
            ('case/A.md', b'upper'), ('case/a.md', b'lower'),
            ('bad?name.txt', b'encoded'),
        ])
        stats = self.verify(root)
        self.assertEqual(stats['portable_entry_links'], 8)
        self.assertEqual(stats['mapped_windows_paths'], 4)

    def test_mapped_report_cannot_use_physical_parent_for_missing_link(self):
        report = 'report/' + '/'.join(c * 80 for c in 'abc') + '/final-report.md'
        root = make_fixture(self.base, file_names=[
            (report, b'[missing](missing.txt)\n'),
            ('__p/missing.txt', b'wrong logical location'),
        ])
        dest = self.base / 'moved'
        with self.assertRaisesRegex(mod.EvidenceError, 'missing/escaping human navigation'):
            self.verify(root, dest)
        self.assertFalse(dest.exists())

    def test_mapped_report_rejects_unsafe_navigation(self):
        report = 'report/' + '/'.join(c * 80 for c in 'abc') + '/final-report.md'
        for i, target in enumerate(('%2e%2e/' * 7 + 'secret.txt',
                                    '%2Fsecret.txt', 'C%3A/secret.txt',
                                    'bad%5Csecret.txt', 'bad%00name.txt', 'https://example.com')):
            with self.subTest(target=target):
                root = make_fixture(self.base / str(i), file_names=[
                    (report, f'[unsafe]({target})\n'.encode('utf-8')),
                ])
                dest = self.base / f'moved-{i}'
                with self.assertRaisesRegex(mod.EvidenceError, 'navigation'):
                    self.verify(root, dest)
                self.assertFalse(dest.exists())

    def test_nested_zip_integrity(self):
        root = make_fixture(self.base, nested=True)
        stats = self.verify(root)
        self.assertEqual(stats['verified_entries_including_nested_archives'], 7)

    def test_default_temporary_copy_removed(self):
        root = make_fixture(self.base)
        stats = self.verify(root)
        self.assertEqual(stats['temporary_copy'], 'automatically removed')

    def test_refuses_existing_destination_without_changes(self):
        root = make_fixture(self.base)
        dest = self.base / 'existing'
        dest.mkdir()
        (dest / 'user.txt').write_text('preserve')
        with self.assertRaisesRegex(mod.EvidenceError, 'overwrite'):
            self.verify(root, dest)
        self.assertEqual((dest / 'user.txt').read_text(encoding='utf-8'), 'preserve')

    def test_losing_the_destination_creation_race_keeps_the_winners_files(self):
        root = make_fixture(self.base)
        dest = self.base / 'shared'
        marker = dest / 'other-export.txt'
        resolve = Path.resolve

        def claim_before_copy(path, *args, **kwargs):
            if path == dest and not dest.exists():
                dest.mkdir()
                marker.write_bytes(b'other export')
            return resolve(path, *args, **kwargs)

        with patch.object(Path, 'resolve', claim_before_copy), patch.object(mod.shutil, 'rmtree') as cleanup:
            with self.assertRaises((mod.EvidenceError, FileExistsError)):
                self.verify(root, dest)
        cleanup.assert_not_called()
        self.assertEqual(marker.read_bytes(), b'other export')

    def test_failed_export_preserves_a_replacement_directory(self):
        root = make_fixture(self.base)
        dest = self.base / 'export'
        marker = dest / 'other-export.txt'

        def replace_during_check(*args):
            dest.rename(self.base / 'moved export')
            dest.mkdir()
            marker.write_bytes(b'other export')
            raise mod.EvidenceError('failed verification')

        with patch.object(mod, '_check_sha', side_effect=replace_during_check), patch.object(mod.shutil, 'rmtree') as cleanup:
            with self.assertRaisesRegex(mod.EvidenceError, 'failed verification'):
                self.verify(root, dest)
        cleanup.assert_not_called()
        self.assertEqual(marker.read_bytes(), b'other export')

    def test_refuses_destination_nested_in_source(self):
        root = make_fixture(self.base)
        with self.assertRaisesRegex(mod.EvidenceError, 'outside'):
            self.verify(root, root / 'nested')

    def test_missing_archive_detected(self):
        root = make_fixture(self.base)
        (root / 'historical-attachments/sample/attachments.zip').unlink()
        with self.assertRaises(FileNotFoundError):
            self.verify(root)

    def test_changed_member_sha_detected(self):
        root = make_fixture(self.base)
        manifest_path = root / 'historical-attachments-manifest.json'
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        manifest['entries'][0]['sha256'] = '0' * 64
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')
        with self.assertRaisesRegex(mod.EvidenceError, 'SHA-256 mismatch'):
            self.verify(root)

    def test_duplicate_manifest_entries_detected(self):
        root = make_fixture(self.base)
        manifest_path = root / 'historical-attachments-manifest.json'
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        manifest['entries'].append(dict(manifest['entries'][0]))
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')
        with self.assertRaisesRegex(mod.EvidenceError, 'duplicate evidence path'):
            self.verify(root)

    def test_cannot_link_outside_tree(self):
        root = make_fixture(self.base)
        (root / 'peer-review-final.md').write_text('[evil](../../secrets.txt)')
        with self.assertRaisesRegex(mod.EvidenceError, 'navigation'):
            self.verify(root)

    def test_reject_percent_encoded_parent_link(self):
        root = make_fixture(self.base)
        (root / 'peer-review-final.md').write_text('[escape](%2e%2e/%2e%2e/secrets.txt)')
        with self.assertRaisesRegex(mod.EvidenceError, 'navigation'):
            self.verify(root)

    def test_symlink_source_root_rejected(self):
        if not hasattr(os, 'symlink'):
            self.skipTest('symlinks unavailable')
        root = make_fixture(self.base)
        link = self.base / 'linked-verification'
        try:
            link.symlink_to(root, target_is_directory=True)
        except OSError:
            self.skipTest('symlink not permitted on this host')
        with self.assertRaisesRegex(mod.EvidenceError, 'source root'):
            self.verify(link)

    def test_optimized_mode_rejects_forged_sha(self):
        root = make_fixture(self.base)
        manifest_path = root / 'historical-attachments-manifest.json'
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        manifest['entries'][0]['sha256'] = '0' * 64
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')
        process = subprocess.run([sys.executable, '-O', str(SCRIPT), str(root)],
                                 capture_output=True, text=True)
        self.assertNotEqual(process.returncode, 0)
        self.assertIn('SHA-256 mismatch', process.stderr)

    def test_optimized_mode_rejects_absolute_link(self):
        root = make_fixture(self.base)
        (root / 'peer-review-final.md').write_text('[evil](file:///tmp/secrets.txt)')
        process = subprocess.run([sys.executable, '-O', str(SCRIPT), str(root)],
                                 capture_output=True, text=True)
        self.assertNotEqual(process.returncode, 0)
        self.assertIn('absolute human navigation', process.stderr)

    def test_source_symlink_rejected(self):
        if not hasattr(os, 'symlink'):
            self.skipTest('symlinks unavailable')
        root = make_fixture(self.base)
        target = self.base / 'secret.txt'
        target.write_text('NOT FOR DISTRIBUTION')
        try:
            (root / 'unsafe-link').symlink_to(target)
        except OSError:
            self.skipTest('symlink not permitted on this host')
        with self.assertRaisesRegex(mod.EvidenceError, 'symlink'):
            self.verify(root)

    def test_bad_zip_crc_rejected(self):
        root = make_fixture(self.base)
        archive = root / 'historical-attachments/sample/attachments.zip'
        raw = archive.read_bytes()
        self.assertIn(b'original text', raw)
        archive.write_bytes(raw.replace(b'original text', b'altered  text', 1))
        # Reseal delivery checksum to ensure CRC is tested independently.
        manifest_path = root / 'historical-attachments-manifest.json'
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        data = archive.read_bytes()
        item = manifest['items'][0]['delivery_files'][1]
        item['bytes'], item['sha256'] = len(data), sha(data)
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')
        with self.assertRaises(zipfile.BadZipFile):
            self.verify(root)

    def test_overlarge_member_rejected(self):
        root = make_fixture(self.base)
        with patch.object(mod, 'MAX_MEMBER_BYTES', 5):
            with self.assertRaisesRegex(mod.EvidenceError, 'member too large'):
                self.verify(root)

    def test_total_size_budget_rejected(self):
        root = make_fixture(self.base)
        with patch.object(mod, 'MAX_TOTAL_BYTES', 5):
            with self.assertRaisesRegex(mod.EvidenceError, 'safety budget'):
                self.verify(root)

    def test_optimized_mode_does_not_skip_safety_checks(self):
        root = make_fixture(self.base, file_names=[('../escape.txt', b'test')])
        process = subprocess.run([sys.executable, '-O', str(SCRIPT), str(root)],
                                 capture_output=True, text=True)
        self.assertNotEqual(process.returncode, 0)
        self.assertIn('unsafe archive path', process.stderr)
        self.assertFalse((root / 'historical-attachments/escape.txt').exists())

    def test_normal_subprocess_can_verify(self):
        root = make_fixture(self.base)
        process = subprocess.run([sys.executable, '-B', str(SCRIPT), str(root)],
                                 env={**os.environ, 'LW_VERIFICATION_DIR': str(self.base / 'missing')},
                                 capture_output=True, text=True)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(json.loads(process.stdout)['collected'], 1)

    def test_external_archive_can_be_selected_by_environment(self):
        root = make_fixture(self.base / 'external archive')
        process = subprocess.run([sys.executable, '-B', str(SCRIPT)],
                                 env={**os.environ, 'LW_VERIFICATION_DIR': str(root)},
                                 capture_output=True, text=True)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(json.loads(process.stdout)['collected'], 1)

    def test_missing_archive_reports_how_to_select_it(self):
        process = subprocess.run([sys.executable, '-B', str(SCRIPT)],
                                 env={**os.environ, 'LW_VERIFICATION_DIR': ''},
                                 capture_output=True, text=True)
        self.assertEqual(process.returncode, 2)
        self.assertIn('LW_VERIFICATION_DIR', process.stderr)

    def test_duplicate_zip_member_does_not_overwrite(self):
        import warnings
        root = make_fixture(self.base)
        archive = root / 'historical-attachments/sample/attachments.zip'
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            data = mkzip([('same.txt', b'one'), ('same.txt', b'two')])
        archive.write_bytes(data)
        manifest_path = root / 'historical-attachments-manifest.json'
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        item = manifest['items'][0]['delivery_files'][1]
        item['bytes'], item['sha256'] = len(data), sha(data)
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')
        with self.assertRaisesRegex(mod.EvidenceError, 'duplicate ZIP member'):
            self.verify(root)

    def test_zip_symlink_does_not_extract(self):
        root = make_fixture(self.base)
        dest = self.base / 'extracted'
        archive = root / 'historical-attachments/sample/attachments.zip'
        f = io.BytesIO()
        with zipfile.ZipFile(f, 'w', compression=zipfile.ZIP_STORED) as z:
            i = zipfile.ZipInfo('symlink')
            i.create_system = 3
            i.external_attr = 0o120777 << 16
            z.writestr(i, '../victim')
        archive.write_bytes(f.getvalue())
        manifest_path = root / 'historical-attachments-manifest.json'
        m = json.loads(manifest_path.read_text(encoding='utf-8'))
        m['items'][0]['delivery_files'][1]['bytes'] = len(f.getvalue())
        m['items'][0]['delivery_files'][1]['sha256'] = sha(f.getvalue())
        manifest_path.write_text(json.dumps(m, ensure_ascii=False), encoding='utf-8')
        with self.assertRaisesRegex(mod.EvidenceError, 'symlink'):
            self.verify(root, dest)
        self.assertFalse(dest.exists())


if __name__ == '__main__':
    unittest.main()
