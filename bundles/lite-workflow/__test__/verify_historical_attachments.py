#!/usr/bin/env python3
"""Verify the historical evidence archive without mutating the archived bytes.

Default mode relocates the archive to an isolated temporary directory, verifies
all declared (including nested ZIP) bytes and checks human-facing Markdown links.
Use --extract-to NEW_DIR to retain the safe extraction and a path mapping report.
"""
import argparse
from collections import defaultdict
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import posixpath
import re
import shutil
import sys
import tempfile
import unicodedata
from urllib.parse import unquote, urlsplit
import zipfile

sys.dont_write_bytecode = True

# Generous upper bounds for the known 41 historic archives; not timeouts.
MAX_ARCHIVE_DEPTH = 8
MAX_ZIP_MEMBERS = 100000
MAX_MEMBER_BYTES = 512 * 1024 * 1024
MAX_TOTAL_BYTES = 8 * 1024 * 1024 * 1024
MAX_PORTABLE_PATH_CHARS = 240
MAX_PORTABLE_COMPONENT_CHARS = 100
WINDOWS_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
WINDOWS_DEVICE = re.compile(r'^(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)', re.I)
HOME_PATH = re.compile(rb'/Users/[^/\s]+')
SHA256 = re.compile(r'^[0-9a-f]{64}$')


class EvidenceError(ValueError):
    """A missing, unsafe or inconsistent evidence item (also with python -O)."""


def require(condition, message):
    if not condition:
        raise EvidenceError(str(message))


def safe(name):
    """Check archive path structure, not OS spelling (the latter is remapped)."""
    require(isinstance(name, str) and bool(name), 'empty archive path')
    require('\\' not in name and '\x00' not in name, 'ambiguous separator/NUL: ' + name)
    require(not name.startswith('/') and not PureWindowsPath(name).drive,
            'absolute or drive-qualified archive path: ' + name)
    stripped = name[:-1] if name.endswith('/') else name
    parts = stripped.split('/')
    require(bool(stripped) and all(p not in ('', '.', '..') for p in parts),
            'unsafe archive path: ' + name)
    return tuple(parts)


def windows_safe_component(name):
    return (name not in ('', '.', '..') and len(name) <= MAX_PORTABLE_COMPONENT_CHARS
            and not WINDOWS_BAD_CHARS.search(name) and not name.endswith((' ', '.'))
            and not WINDOWS_DEVICE.match(name))


def _windows_path_chars(path):
    """Windows MAX_PATH counts UTF-16 code units, not UTF-8 bytes."""
    return len(str(path).encode('utf-16-le')) // 2


def portable_map(infos, max_relative_chars=MAX_PORTABLE_PATH_CHARS):
    """Map Windows-illegal / case-clashing paths without changing ZIP names."""
    by_parent = defaultdict(lambda: defaultdict(set))
    names = []
    for info in infos:
        parts = safe(info.filename)
        names.append((info, parts))
        for i, segment in enumerate(parts):
            normalized = unicodedata.normalize('NFC', segment).casefold().rstrip(' .')
            by_parent[parts[:i]][normalized].add(segment)
    collide = set()
    for parent, groups in by_parent.items():
        for values in groups.values():
            if len(values) > 1:
                collide.update((parent, value) for value in values)

    def mapped_segment(parent, segment):
        if windows_safe_component(segment) and (parent, segment) not in collide:
            return segment
        digest = hashlib.sha256(('/'.join(parent) + '/' + segment).encode('utf-8')).hexdigest()[:24]
        return '__evidence_' + digest

    paths = {}
    originals = {}
    exception_names = set()
    for info, parts in names:
        mapped = PurePosixPath(*(mapped_segment(parts[:i], part) for i, part in enumerate(parts)))
        if _windows_path_chars(mapped.as_posix()) > max_relative_chars:
            digest = hashlib.sha256('/'.join(parts).encode('utf-8')).hexdigest()[:24]
            mapped = PurePosixPath('__p') / (digest + '.bin')
        require(_windows_path_chars(mapped.as_posix()) <= max_relative_chars,
                'Windows extraction destination is too deep; choose a shorter output directory')
        key = unicodedata.normalize('NFC', mapped.as_posix()).casefold().rstrip(' .')
        require(key not in exception_names or originals[key] == parts,
                'portable name collision: ' + info.filename)
        exception_names.add(key)
        originals[key] = parts
        paths[info.filename] = mapped
    require(len(paths) == len(infos), 'duplicate ZIP member names')
    return paths


def _check_infos(infos, state, description):
    require(len(infos) <= MAX_ZIP_MEMBERS, 'too many members: ' + description)
    seen = set()
    for info in infos:
        safe(info.filename)
        require(info.filename not in seen, 'duplicate ZIP member: ' + description + '!' + info.filename)
        seen.add(info.filename)
        require((info.external_attr >> 16) & 0o170000 != 0o120000,
                'ZIP symlink refused: ' + description + '!' + info.filename)
        require(info.file_size <= MAX_MEMBER_BYTES, 'member too large: ' + info.filename)
        state['members'] += 1
        require(state['members'] <= MAX_ZIP_MEMBERS, 'too many total ZIP entries')


def _read_member(z, info, state):
    require(info.file_size <= MAX_MEMBER_BYTES, 'member too large: ' + info.filename)
    require(state['bytes'] + info.file_size <= MAX_TOTAL_BYTES,
            'total expanded evidence exceeds safety budget')
    data = z.read(info)  # ZIP CRC is checked by zipfile here.
    require(len(data) == info.file_size, 'unexpected expanded size: ' + info.filename)
    state['bytes'] += len(data)
    return data


def _check_sha(data, size, expected_hash, description):
    require(type(size) is int and size >= 0 and len(data) == size,
            'size mismatch: ' + description)
    require(isinstance(expected_hash, str) and SHA256.fullmatch(expected_hash),
            'invalid SHA-256: ' + description)
    require(hashlib.sha256(data).hexdigest() == expected_hash,
            'SHA-256 mismatch: ' + description)


def _reject_symlinks(root):
    require(root.is_dir() and not root.is_symlink(), 'source root is not a regular directory')
    for base, directories, files in os.walk(root, followlinks=False):
        for name in directories + files:
            require(not (Path(base) / name).is_symlink(),
                    'source tree contains a symlink: ' + str(Path(base) / name))


def verify(root, extract_to=None):
    raw_root = Path(root)
    require(not raw_root.is_symlink(), 'source root must not be a symlink')
    root = raw_root.resolve(strict=True)
    _reject_symlinks(root)
    manifest = json.loads((root / 'historical-attachments-manifest.json').read_text(encoding='utf-8'))
    require(isinstance(manifest, dict), 'manifest must be an object')
    items, entries = manifest['items'], manifest['entries']
    require(isinstance(items, list) and isinstance(entries, list), 'manifest lists required')
    expected = {}
    for entry in entries:
        p = entry['path']
        require(isinstance(p, str) and p not in expected, 'duplicate evidence path: ' + str(p))
        require('!' not in p.split('/')[0], 'invalid evidence item path: ' + p)
        expected[p] = entry
    seen = set()
    state = {'bytes': 0, 'members': 0, 'mapped': []}

    def check(path, data, depth=0):
        require(path in expected, 'undeclared evidence: ' + path)
        require(path not in seen, 'duplicate evidence member: ' + path)
        entry = expected[path]
        _check_sha(data, entry['bytes'], entry['sha256'], path)
        require(entry['kind'] == ('original' if entry['sha256'] == entry['original_sha256'] else 'derived'),
                'incorrect origin classification: ' + path)
        require(data.startswith(b'PK\x03\x04') or not HOME_PATH.search(data),
                'private home path in delivered evidence: ' + path)
        seen.add(path)
        if data.startswith(b'PK\x03\x04'):
            require(depth < MAX_ARCHIVE_DEPTH, 'nested ZIP depth exceeded: ' + path)
            with zipfile.ZipFile(io.BytesIO(data)) as nested:
                infos = nested.infolist()
                _check_infos(infos, state, path)
                for info in infos:
                    if not info.is_dir():
                        check(path + '!' + info.filename, _read_member(nested, info, state), depth + 1)

    def do_work(copy):
        shutil.copytree(root, copy, dirs_exist_ok=True)
        extracted_paths = {}
        delivery_paths = set()
        for item in items:
            require(item['historical_source_commit'] == 'unknown',
                    'history version incorrectly attributed: ' + item['path'])
            require(item['status'] in ('collected', 'missing'), 'unknown item status: ' + item['path'])
            if item['status'] == 'missing':
                continue
            for delivery in item['delivery_files']:
                path = delivery['path']
                require(path.startswith('historical-attachments/') and '..' not in Path(path).parts,
                        'delivery file must be archive-relative: ' + path)
                file_path = copy / path
                _check_sha(file_path.read_bytes(), delivery['bytes'], delivery['sha256'], path)
                delivery_paths.add(path)
            name = safe(item['path'])[0]
            folder = copy / 'historical-attachments' / name
            archive = folder / 'attachments.zip'
            with zipfile.ZipFile(archive) as z:
                infos = z.infolist()
                _check_infos(infos, state, str(archive))
                # Leave headroom for the Windows path limit even with the temp root.
                available = MAX_PORTABLE_PATH_CHARS - _windows_path_chars(folder.resolve()) - 1
                mapping = portable_map(infos, max_relative_chars=available)
                for info in infos:
                    if info.is_dir():
                        continue
                    data = _read_member(z, info, state)
                    check(name + '/' + info.filename, data)
                    relative = mapping[info.filename]
                    target = folder.joinpath(*relative.parts)
                    require(target.resolve().is_relative_to(folder.resolve()),
                            'path escapes extraction root: ' + info.filename)
                    if target.exists():
                        # The delivered README and archive ZIP already exist in
                        # the relocated tree. Keep both unchanged, and extract
                        # historical files alongside them under explicit names.
                        reserved = {'README.md': 'README.archived.md',
                                    'attachments.zip': 'attachments.archived.zip'}
                        alias = reserved.get(relative.as_posix())
                        require(alias is not None, 'target already exists: ' + str(target))
                        relative = PurePosixPath(alias)
                        target = folder / alias
                    require(not target.exists(), 'target already exists: ' + str(target))
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(data)
                    extracted_paths['historical-attachments/' + name + '/' + info.filename] = target
                    if relative.as_posix() != info.filename:
                        state['mapped'].append({'item': name, 'zip_entry': info.filename,
                                                'extracted_as': relative.as_posix(),
                                                'sha256': hashlib.sha256(data).hexdigest()})
        require(seen == set(expected),
                f'missing or unexpected archived entries: {len(set(expected)-seen)} missing')
        links = 0
        mapped_links = 0
        # Deliberately exclude synthetic fixture links, which test failure cases.
        # Keep the original logical path alongside the actual extracted file.
        pages = [(n, False) for n in ('peer-review-final.md', 'peer-review-fixes.md', 'historical-attachments.md')]
        pages += [('historical-attachments/' + i['path'], False) for i in items if i['status'] == 'collected']
        pages += [('historical-attachments/' + e['path'], True) for e in entries
                  if '!' not in e['path'] and e['path'].endswith(('/peer-review-final.md', '/peer-review-fixes.md', '/final-report.md'))]
        for logical_page, archived in pages:
            page = extracted_paths[logical_page] if archived else copy / logical_page
            content = re.sub(r'`[^`\n]*`', '', page.read_text(encoding='utf-8'))
            for target in re.findall(r'\[[^\]\n]+\]\(([^)\n]+)\)', content):
                url = urlsplit(target)
                require(not url.scheme and not url.netloc and not url.path.startswith('/'),
                        'absolute human navigation: ' + str(page) + ' → ' + target)
                if url.path:
                    decoded = unquote(url.path)
                    require(not PureWindowsPath(decoded).drive and '\\' not in decoded
                            and '\x00' not in decoded and not decoded.startswith('/'),
                            'absolute or Windows path in navigation: ' + target)
                    # Resolve in the original ZIP namespace first, never in __p/.
                    logical = posixpath.normpath(posixpath.join(posixpath.dirname(logical_page), decoded))
                    error = 'missing/escaping human navigation: ' + str(page) + ' → ' + target
                    require(logical != '..' and not logical.startswith(('../', '/'))
                            and not PureWindowsPath(logical).drive, error)
                    # Delivery links keep their navigation README/ZIP; archived
                    # reports prefer the corresponding original archive member.
                    destination = (copy / logical if not archived and logical in delivery_paths
                                   else extracted_paths.get(logical, copy / logical))
                    mapped_links += destination != copy / logical
                    try:
                        destination = destination.resolve()
                        exists = destination.is_relative_to(copy.resolve()) and destination.exists()
                    except OSError as exc:
                        raise EvidenceError(error) from exc
                    require(exists, error)
                    links += 1
        # Mapping is a derived convenience index, not a change to any ZIP entry.
        (copy / 'historical-attachments-path-map.json').write_text(
            json.dumps({'format': 1, 'mapped_files': state['mapped']}, ensure_ascii=False, indent=2) + '\n',
            encoding='utf-8')
        return {'items': len(items), 'collected': sum(i['status'] == 'collected' for i in items),
                'verified_entries_including_nested_archives': len(seen), 'navigation_pages': len(pages),
                'portable_entry_links': links, 'links_resolved_via_path_map': mapped_links,
                'mapped_windows_paths': len(state['mapped']),
                'archive_crc': 'passed', 'relocation_and_extraction': 'passed',
                'temporary_copy': 'automatically removed' if extract_to is None else 'retained'}

    if extract_to is None:
        with tempfile.TemporaryDirectory(prefix='airules-history-portability-') as tmp:
            result = do_work(Path(tmp) / 'moved-verification')
    else:
        destination = Path(extract_to).absolute()
        require(not destination.resolve().is_relative_to(root),
                'destination must be outside the source root')
        try:
            destination.mkdir(parents=True, exist_ok=False)
        except FileExistsError as exc:
            raise EvidenceError('refusing to overwrite destination: ' + str(destination)) from exc
        owner = destination.lstat()
        try:
            result = do_work(destination)
        except BaseException:
            try:
                current = destination.lstat()
            except FileNotFoundError:
                pass
            else:
                if os.path.samestat(owner, current):
                    shutil.rmtree(destination)
            raise
    print(json.dumps(result, ensure_ascii=False))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', nargs='?', type=Path, default=os.getenv('LW_VERIFICATION_DIR') or None,
                        help='external archive directory (defaults to LW_VERIFICATION_DIR)')
    parser.add_argument('--extract-to', type=Path, metavar='NEW_DIRECTORY',
                        help='keep the extracted proof and Windows-safe path map in a new directory')
    arguments = parser.parse_args()
    if arguments.root is None:
        parser.error('Provide the archive directory or set LW_VERIFICATION_DIR.')
    try:
        verify(arguments.root, arguments.extract_to)
    except (EvidenceError, OSError, KeyError, json.JSONDecodeError, zipfile.BadZipFile, UnicodeError) as exc:
        print(f'historical evidence verification failed: {exc}', file=sys.stderr)
        sys.exit(1)
