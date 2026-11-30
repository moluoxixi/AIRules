#!/usr/bin/env python3
"""Verify distributed historical bytes and navigation after copying and extracting."""
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import tempfile
from urllib.parse import unquote, urlsplit
import zipfile

sys.dont_write_bytecode = True


def verify(root):
    manifest = json.loads((root / 'historical-attachments-manifest.json').read_text())
    expected = {e['path']: e for e in manifest['entries']}
    assert len(expected) == len(manifest['entries']), 'duplicate evidence path'
    seen = set()

    def check(path, data):
        e = expected[path]
        assert len(data) == e['bytes'] and hashlib.sha256(data).hexdigest() == e['sha256'], path
        assert e['kind'] == ('original' if e['sha256'] == e['original_sha256'] else 'derived'), path
        assert not re.search(rb'/Users/[^/\s]+', data) if not data.startswith(b'PK\x03\x04') else True, path
        seen.add(path)
        if data.startswith(b'PK\x03\x04'):
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                assert z.testzip() is None, path
                for info in z.infolist():
                    if not info.is_dir():
                        safe(info.filename)
                        check(path + '!' + info.filename, z.read(info))

    def safe(name):
        p = PurePosixPath(name)
        assert not p.is_absolute() and '..' not in p.parts and '\\' not in name, name

    with tempfile.TemporaryDirectory(prefix='airules-history-portability-') as tmp:
        copy = Path(tmp) / 'moved-verification'
        shutil.copytree(root, copy)
        for item in manifest['items']:
            assert item['historical_source_commit'] == 'unknown'
            if item['status'] == 'missing':
                continue
            for e in item['delivery_files']:
                data = (copy / e['path']).read_bytes()
                assert len(data) == e['bytes'] and hashlib.sha256(data).hexdigest() == e['sha256'], e['path']
            name = PurePosixPath(item['path']).parts[0]
            folder = copy / 'historical-attachments' / name
            archive = folder / 'attachments.zip'
            with zipfile.ZipFile(archive) as z:
                assert z.testzip() is None
                for info in z.infolist():
                    safe(info.filename)
                    assert (info.external_attr >> 16) & 0o170000 != 0o120000, info.filename
                    if info.is_dir():
                        continue
                    data = z.read(info)
                    check(name + '/' + info.filename, data)
                    target = folder / info.filename
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(data)
        assert seen == set(expected), 'missing or unexpected archived entries'
        links = 0
        # Fixture links intentionally include failure inputs. Validate human entry points only.
        pages = [copy / n for n in ('peer-review-final.md', 'peer-review-fixes.md', 'historical-attachments.md')]
        pages += [copy / 'historical-attachments' / i['path'] for i in manifest['items'] if i['status'] == 'collected']
        pages += [copy / 'historical-attachments' / e['path'] for e in manifest['entries']
                  if '!' not in e['path'] and e['path'].endswith(('/peer-review-final.md', '/peer-review-fixes.md', '/final-report.md'))]
        for p in pages:
            text = re.sub(r'`[^`\n]*`', '', p.read_text())
            for target in re.findall(r'\[[^\]\n]+\]\(([^)\n]+)\)', text):
                url = urlsplit(target)
                assert not url.scheme and not url.netloc and not url.path.startswith('/'), (p.name, target)
                if url.path:
                    dest = (p.parent / unquote(url.path)).resolve()
                    assert dest.is_relative_to(copy.resolve()) and dest.exists(), (p.name, target)
                    links += 1
        print(json.dumps({'items': len(manifest['items']), 'collected': sum(i['status'] == 'collected' for i in manifest['items']), 'verified_entries_including_nested_archives': len(seen), 'navigation_pages': len(pages), 'portable_entry_links': links, 'archive_crc': 'passed', 'relocation_and_extraction': 'passed', 'temporary_copy': 'automatically removed'}, ensure_ascii=False))


if __name__ == '__main__':
    verify(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / 'verification')
