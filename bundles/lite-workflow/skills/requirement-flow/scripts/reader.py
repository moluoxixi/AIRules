#!/usr/bin/env python3
"""Read project business guides and paired requirement panoramas without changing them."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from contextlib import ExitStack
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from html import escape as html_escape
from html.parser import HTMLParser
import json
import mimetypes
import os
from pathlib import Path, PurePosixPath
import re
from runpy import run_path
from socketserver import TCPServer
import stat
import subprocess
import sys
import threading
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit


sys.dont_write_bytecode = True
MAX_BYTES = 2 * 1024 * 1024
MAX_DOCUMENTS = 500
MARKDOWN = {'.md', '.markdown'}
TASK_FILES = {'handbook.html', 'model.json'}
PROJECT_PAGE = '.requirements/panorama/handbook.html'
PROJECT_FILES = {PROJECT_PAGE, '.requirements/panorama/model.json'}
PROJECT_FORMATS = ('project-panorama/1', 'project-panorama/2')
PROJECT_FILE_LIMIT = 16 * 1024 * 1024
SYNC_NOTES = {
    'rendered': '已确认完整页面与当前 AI 记录重新生成的页面一致。',
    'embedded': '已核对旧图页内嵌模型与当前 AI 记录一致。',
    'declared': '旧图页的声明摘要一致，未找到可核对的内嵌模型。',
    'unknown': '旧图页没有可核对的内嵌模型或版本声明。',
    'mismatch': '图页与当前 AI 记录不一致或内嵌内容无法核对，请查看原件并重新生成或复核。',
}
TASK_PAGE_CSP = ("sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; "
                 "style-src 'unsafe-inline'; img-src data:; connect-src 'none'; object-src 'none'; "
                 "base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
TASK_EMBED = b"""<style>.app-head>header{display:none!important}</style>
<script>
document.addEventListener('click', event => {
  const link = event.target.closest('a[href]');
  if (!link || link.origin !== location.origin) return;
  const url = new URL(link.href);
  if (!url.searchParams.has('rf_observation') && !url.pathname.toLowerCase().endsWith('.pdf')) return;
  event.preventDefault();
  parent.postMessage({type: 'requirement-flow:source', href: link.getAttribute('href'),
                      request: new URLSearchParams(location.search).get('embed_request')}, '*');
});
</script>"""
TEXT_TYPES = MARKDOWN | {'.txt', '.json', '.py', '.js', '.mjs', '.cjs', '.ts', '.tsx',
                         '.jsx', '.vue', '.css', '.html', '.yaml', '.yml', '.toml',
                         '.ini', '.sql', '.sh', '.go', '.java', '.rs', '.kt', '.dart',
                         '.rb', '.php', '.c', '.h', '.cpp', '.graphql', '.proto', '.csv', '.patch', '.diff'}
ATTACHMENTS = {'.png': ('image/png', b'\x89PNG\r\n\x1a\n'),
               '.jpg': ('image/jpeg', b'\xff\xd8\xff'), '.jpeg': ('image/jpeg', b'\xff\xd8\xff'),
               '.pdf': ('application/pdf', b'%PDF-')}
BLOCKED_PARTS = {'.git', '.ssh', '.aws', '.azure', '.gnupg', '.npmrc', '.netrc', '.pypirc',
                 '.credentials', '.secrets', 'node_modules'}
CREDENTIAL_STEMS = {'credential', 'credentials', 'secret', 'secrets'}
CREDENTIAL_SUFFIXES = {'.json', '.yaml', '.yml', '.toml', '.ini', '.env'}
CREDENTIAL_FILES = {'oauth_creds.json', 'application_default_credentials.json', 'mcp-oauth-tokens.json'}


class ReaderError(ValueError):
    def __init__(self, message, status=403, *, scope_limited=False):
        super().__init__(message)
        self.status = status
        self.scope_limited = scope_limited


class SourceRedirect(Exception):
    """A relative citation resolves to the destination's own versioned URL."""


class HistoricalSourceNotice(Exception):
    """An observation without a saved digest can only link to the current file."""


def path_parts(name):
    parts = PurePosixPath(name).parts
    if (not parts or PurePosixPath(name).is_absolute() or '\\' in name
            or any(part == '..' or ':' in part or '\0' in part for part in parts)):
        raise ReaderError('路径必须位于项目内：' + name)
    return parts


def checked_path(root, name):
    parts = path_parts(name)
    path = root
    for part in parts:
        lowered = part.casefold()
        if lowered in BLOCKED_PARTS or lowered == '.env' or lowered.startswith('.env.'):
            raise ReaderError('不读取隐藏或凭据路径：' + name)
        path /= part
        try:
            metadata = path.lstat()
        except (FileNotFoundError, NotADirectoryError):
            metadata = None
            continue
        if stat.S_ISLNK(metadata.st_mode):
            raise ReaderError('不读取符号链接：' + name)
        if getattr(metadata, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ReaderError('不读取链接路径：' + name)
    stored_credentials = (path.stem.lstrip('.').casefold() in CREDENTIAL_STEMS
                          and path.suffix.lower() in CREDENTIAL_SUFFIXES)
    codex_auth = path.name.casefold() == 'auth.json' and path.parent.name.casefold() == '.codex'
    if (stored_credentials or codex_auth or path.name.casefold() in CREDENTIAL_FILES
            or path.suffix.lower() in {'.pem', '.key', '.p12', '.pfx'}):
        raise ReaderError('不读取凭据文件：' + name)
    return path, metadata


def local_path(root, name):
    return checked_path(root, name)[0]


READ_FLAGS = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_NOFOLLOW', 0)


def open_source(root, path):
    if os.name == 'nt':
        return os.open(path, READ_FLAGS)
    dir_flags = READ_FLAGS | os.O_DIRECTORY
    directory = os.open(root, dir_flags)
    try:
        for component in path.relative_to(root).parts[:-1]:
            child = os.open(component, dir_flags, dir_fd=directory)
            os.close(directory)
            directory = child
        return os.open(path.name, READ_FLAGS, dir_fd=directory)
    finally:
        os.close(directory)


@lru_cache(maxsize=1)
def windows_final_name_api():
    import ctypes
    from ctypes import wintypes
    api = ctypes.WinDLL('kernel32', use_last_error=True).GetFinalPathNameByHandleW
    api.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    api.restype = wintypes.DWORD
    return api


def check_windows_location(fd, root, path):
    import ctypes
    import msvcrt
    api = windows_final_name_api()
    handle = msvcrt.get_osfhandle(fd)
    capacity = len(str(path)) + 16
    while True:
        buffer = ctypes.create_unicode_buffer(capacity)
        length = api(handle, buffer, capacity, 0)
        if length == 0:
            raise ReaderError('无法确认文件句柄的项目路径：' + str(path), 409)
        if length < capacity:
            break
        capacity = length + 1
    # The handle reports a normalized DOS or UNC path, typically with the extended prefix.
    def dos_path(value):
        if value.startswith('\\\\?\\UNC\\'):
            return '\\\\' + value[8:]
        return value[4:] if value.startswith('\\\\?\\') else value

    target = dos_path(buffer.value)
    def matches(base):
        base = dos_path(str(base)).rstrip('\\') + '\\'
        expected = os.path.join(base, str(path.relative_to(root)))
        return target.startswith(base) and os.path.normcase(target) == os.path.normcase(expected)

    if not matches(root):
        canonical = root.resolve(strict=True)
        # Only a spelling difference may be reconciled after opening the file.
        if os.path.normcase(dos_path(str(canonical))) != os.path.normcase(dos_path(str(root))) or not matches(canonical):
            raise ReaderError('文件句柄与检查的项目路径不一致：' + str(path), 409)


def read_source_bytes(root, name, *, attachment=False):
    # Direct Windows callers can pass an 8.3 project root. Resolve this alias before the path check.
    if os.name == 'nt' and '~' in str(root):
        root = root.resolve(strict=True)
    path, metadata = checked_path(root, name)
    if metadata is None or not stat.S_ISREG(metadata.st_mode):
        raise ReaderError('来源不存在或不是文件：' + name, 404)
    if not attachment and path.suffix.lower() not in TEXT_TYPES:
        raise ReaderError('不支持的文本来源：' + name, 415)
    if attachment:
        limit = 16 * 1024 * 1024
        too_large = '附件超过 16 MiB：'
    elif name in PROJECT_FILES:
        limit = PROJECT_FILE_LIMIT
        too_large = '项目全景原件超过阅读器的 16 MiB 单文件上限，可在本地直接打开 handbook.html 或读取 model.json：'
    else:
        limit = MAX_BYTES
        too_large = '来源超过 2 MiB，请缩小内容或使用外部链接：'
    with os.fdopen(open_source(root, path), 'rb') as stream:
        fd = stream.fileno()
        opened = os.fstat(fd)
        if not stat.S_ISREG(opened.st_mode) or not opened.st_ino or not os.path.samestat(metadata, opened):
            raise ReaderError('来源在检查与打开之间变化：' + name, 409)
        if os.name == 'nt':
            check_windows_location(fd, root, path)
        size = opened.st_size
        if size > limit:
            raise ReaderError(too_large + name, 413)
        data = stream.read(size + 1)
        if len(data) > size and len(data) <= limit:
            # A writer grew this file after fstat. Consume the tail under the same cap.
            data += stream.read(limit + 1 - len(data))
        if len(data) > limit:
            raise ReaderError(too_large + name, 413)
        final = os.fstat(fd)
        if (not os.path.samestat(opened, final) or len(data) != final.st_size
                or (final.st_size == size and opened.st_mtime_ns != final.st_mtime_ns)):
            raise ReaderError('来源在读取期间变化：' + name, 409)
    return data


def text_file(root, name):
    data = read_source_bytes(root, name)
    try:
        content = data.decode('utf-8')
    except UnicodeDecodeError:
        raise ReaderError('来源不是 UTF-8 文本：' + name, 415) from None
    if '\0' in content:
        raise ReaderError('来源包含二进制内容：' + name, 415)
    return data, content


def source_bytes(root, name):
    attachment = ATTACHMENTS.get(PurePosixPath(name).suffix.lower())
    if not attachment:
        return text_file(root, name)[0]
    data = read_source_bytes(root, name, attachment=True)
    if not data.startswith(attachment[1]):
        raise ReaderError('附件格式与扩展名不符：' + name, 415)
    return data


def source_mime(name):
    suffix = PurePosixPath(name).suffix.lower()
    if suffix in ATTACHMENTS:
        return ATTACHMENTS[suffix][0]
    return ('text/markdown' if suffix in MARKDOWN else 'text/plain') + '; charset=utf-8'


def source_info(root, name, checksum=None):
    metadata = {'path': name, 'title': PurePosixPath(name).name,
                'sha256': checksum or hashlib.sha256(source_bytes(root, name)).hexdigest()}
    if PurePosixPath(name).suffix.lower() in ATTACHMENTS:
        metadata['attachment'] = source_mime(name)
    return metadata


def requirement_bucket(root, path):
    for directory in (root / path).parents:
        if directory.match('.requirements/archive'):
            return 'archive'
        if directory.match('.requirements/active'):
            return 'active'
    return None


def card_citations(work):
    tools = panorama_tools()
    values = {(work['source'], None): None}
    for record in work.get('records', []):
        observation = record if record['kind'] == 'verification' else None
        for value in record.get('sources', []):
            values[value, observation['id'] if observation else None] = observation
    for (value, observation_id), observation in values.items():
        if observation:
            yield value, tools['observation_href'](observation, value), observation_id, tools['source_binding'](observation, value)
        else:
            yield value, tools['reference_href'](value), None, None


def panorama_references(root, page, citations, sources, discover_pair):
    references = []
    for value, href, observation, binding in citations:
        item = {'label': value}
        if observation:
            item.update(observation=observation, binding=binding)
        if href is None:
            item['kind'] = 'text'
            references.append(item)
            continue
        try:
            name, parsed, kind = link_target(root, page['path'], href)
            item.update(target=name, kind=kind)
            if kind != 'external' and (observation or name.lower().endswith('.pdf')):
                item['canvas_href'] = href
            if kind != 'external' and PurePosixPath(name).name in TASK_FILES:
                if discover_pair(name) and PurePosixPath(name).name == 'handbook.html':
                    item.update(kind='task-page', query=parsed.query, fragment=parsed.fragment)
            if kind != 'external' and name not in sources:
                sources[name] = source_info(root, name)
            if observation and kind != 'external':
                if binding['status'] == 'bound':
                    if sources[name]['sha256'] != binding['sha256']:
                        raise ReaderError('观察原件已变更：当前文件与记录中的 SHA-256 不一致。', 409)
                    item['url'] = '/task-page/{}/{}/{}?{}'.format(
                        page['sha256'], page['model_sha256'], quote(name), parsed.query)
                    if parsed.fragment:
                        item['url'] += '#' + parsed.fragment
                elif binding['status'] == 'historical':
                    item['note'] = '历史观察未保存原件摘要，仅可查看当前文件。'
                else:
                    raise ReaderError('该观察发布时未取得原件摘要，当前文件不能作为当时的原件。', 409)
        except (ReaderError, OSError) as error:
            item.update(error=str(error), status=getattr(error, 'status', 404))
        references.append(item)
    return references


def reference_location(catalog, name, page_hash, model_hash, query=None):
    query = query or {}
    observation = query.get('rf_observation')
    checksum = query.get('rf_sha256')
    for owner in catalog['task_pages']:
        if owner['sha256'] != page_hash or owner['model_sha256'] != model_hash:
            continue
        references = [ref for ref in owner.get('references', []) if ref.get('target') == name]
        if not references:
            continue
        citation = next((ref for ref in references if observation ==
                         ([ref['observation']] if ref.get('observation') else None)), None)
        if observation is None:
            # Older pages used the same href for business sources and observations.
            citation = next((ref for ref in references if ref.get('binding', {}).get('status') == 'historical'), citation)
        if citation is None:
            raise ReaderError('此观察的来源版本未能确认，请从卡片的来源与证据核对原件。', 409)
        binding = citation.get('binding', {})
        historical = binding.get('status') == 'historical'
        if binding and not historical and (binding.get('status') != 'bound' or checksum != [binding['sha256']]):
            raise ReaderError('此链接缺少匹配的观察原件摘要，当前文件不能证明当时的观察。', 409)
        if (not binding or historical) and checksum is not None:
            raise ReaderError('来源链接与所记录的观察不一致。', 409)
        if 'error' in citation:
            raise ReaderError(citation['error'], citation['status'])
        target = next((page for page in catalog['task_pages'] if name in (page['path'], page['model_path'])), None)
        if target:
            location = '/task-page/{}/{}/{}'.format(target['sha256'], target['model_sha256'], quote(name))
        else:
            source = next((source for source in catalog['sources'] if source['path'] == name), None)
            if source is None:
                continue
            location = '/content/{}?sha256={}'.format(quote(name), binding.get('sha256', source['sha256']))
        if historical:
            raise HistoricalSourceNotice(location)
        return location
    return None


class MarkdownMetadata:
    """Reuse the reader's Marked parser for one catalog traversal."""
    def __enter__(self):
        worker = Path(__file__).resolve().parents[1] / 'reader/metadata.mjs'
        self.io = ThreadPoolExecutor(max_workers=1)
        try:
            self.process = subprocess.Popen(['node', str(worker)], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding='utf-8', bufsize=1)
        except OSError:
            self.io.shutdown(wait=True)
            raise ReaderError('业务阅读器需要 Node.js 20.19+；请确认 Node 可用后重新打开。', 503) from None
        return self

    def read(self, source):
        def request():
            self.process.stdin.write(json.dumps({'source': source[1:] if source.startswith('\ufeff') else source}, ensure_ascii=False) + '\n')
            self.process.stdin.flush()
            return self.process.stdout.readline(MAX_BYTES * 8)
        try:
            response = self.io.submit(request).result(timeout=15)
            result = json.loads(response)
            if (not response.endswith('\n') or not isinstance(result, dict) or set(result) != {'title', 'links'}
                    or not isinstance(result.get('title'), str) or not isinstance(result.get('links'), list)
                    or any(not isinstance(link, list) or len(link) != 2
                           or not all(isinstance(value, str) for value in link) for link in result['links'])):
                raise ValueError('Invalid metadata response')
            return result
        except (OSError, UnicodeError, ValueError, FutureTimeout):
            raise ReaderError('Markdown 元数据读取失败；请确认 Node.js 20.19+ 和阅读器离线资产可用后重读。', 503) from None

    def __exit__(self, *_args):
        try:
            if self.process.poll() is None:
                self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=2)
        finally:
            self.io.shutdown(wait=True)
            self.process.stdin.close()
            self.process.stdout.close()


def link_target(root, source, value):
    try:
        parsed = urlsplit(value)
    except ValueError:
        raise ReaderError('链接无效：' + value) from None
    if parsed.scheme or parsed.netloc:
        if parsed.scheme.lower() not in {'http', 'https', 'mailto'}:
            raise ReaderError('不支持的链接协议：' + value)
        return value, parsed, 'external'
    target = unquote(parsed.path)
    if not target:
        return source, parsed, 'document'
    if target.startswith('/') or '\\' in target:
        raise ReaderError('不读取项目外的绝对链接：' + value)
    parts = list(PurePosixPath(source).parent.parts)
    for part in target.split('/'):
        if part in ('', '.'):
            continue
        if part == '..':
            if not parts:
                raise ReaderError('链接越出项目：' + value)
            parts.pop()
        else:
            parts.append(part)
    name = '/'.join(parts)
    path_parts(name)
    kind = 'document' if PurePosixPath(name).suffix.lower() in MARKDOWN else 'source'
    return name, parsed, kind


def resolve_link(root, normalized, handbooks, known_tasks):
    name, parsed, kind = normalized
    if kind == 'external':
        return name, '', kind, ''
    if PurePosixPath(name).name == 'handbook.html':
        kind = handbook_probe(root, name, handbooks, known_tasks)['kind']
    query = parse_qs(parsed.query, keep_blank_values=True)
    # Only the original page's existing view controls belong in task links.
    query = {key: values[-1] for key, values in query.items()
             if key in {'view', 'q', 'features'}} if kind == 'task-page' else {}
    if query.get('view') not in {None, 'overview', 'detail'}:
        query.pop('view')
    fragment = parsed.fragment if kind == 'task-page' else unquote(parsed.fragment)
    return name, fragment, kind, urlencode(sorted(query.items()))


class ModelFingerprint(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = []
        self.embedded = []
        self.in_model = False

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == 'meta' and (values.get('name') or '').casefold() == 'model-sha256':
            self.values.append(values.get('content'))
        if tag == 'script' and values.get('id') == 'data' and (values.get('type') or '').lower() == 'application/json':
            self.in_model = True
            self.embedded.append(None)

    def handle_data(self, data):
        if self.in_model:
            try:
                self.embedded[-1] = model_digest(panorama_tools()['parse_json'](data)['model'])
            except (KeyError, TypeError, ValueError, RecursionError):
                pass

    def handle_endtag(self, tag):
        if tag == 'script':
            self.in_model = False


def model_digest(model):
    canonical = json.dumps(model, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


@lru_cache(maxsize=1)
def panorama_tools():
    # Resolve alongside the installed script, including when a host loads it with runpy.
    return run_path(str(Path(__file__).with_name('panorama.py')))


@lru_cache(maxsize=2)
def project_tools(script):
    return run_path(str(Path(__file__).with_name(script)))


def business_search_text(work):
    def words(value):
        if isinstance(value, str):
            yield value
        elif isinstance(value, (dict, list)):
            for item in value.values() if isinstance(value, dict) else value:
                yield from words(item)

    return '\n'.join(words(work))


def page_digest(text):
    return hashlib.sha256(panorama_tools()['page_text'](text).encode()).hexdigest()


def handbook_probe(root, name, handbooks, known_tasks):
    if name not in handbooks:
        probe = {'kind': 'task-page' if name in known_tasks else 'source'}
        handbooks[name] = probe
        read_handbook(root, name, probe)
        if probe.get('declaration'):
            probe['kind'] = 'task-page'
        model_path = PurePosixPath(name).with_name('model.json').as_posix()
        if name == PROJECT_PAGE and 'error' in probe:
            probe['kind'] = 'task-page'
            return probe
        try:
            model_data, _ = text_file(root, model_path)
            probe['model_sha256'] = hashlib.sha256(model_data).hexdigest()
            try:
                model = panorama_tools()['parse_json'](model_data)
            except (ValueError, RecursionError) as error:
                probe['model_error'] = ('任务 AI 记录不是有效 JSON：' + model_path + ' · ' + str(error), 422)
                return probe
            if isinstance(model, dict) and model.get('schema') in PROJECT_FORMATS:
                probe['kind'] = 'task-page'
                try:
                    project_tools('project.py')['validate'](model)
                    pages = project_tools('project_view.py')['published_pages'](model)
                    matched = False
                    for index, page in enumerate(pages):
                        if probe.get('page_lf_sha256') == page_digest(page):
                            matched = True
                            probe['current_projection'] = index == 0
                            probe['old_limit'] = index > 0 and '任务修复已用 ' in page
                            break
                except (ValueError, RecursionError) as error:
                    probe['model_error'] = ('项目全景记录无效：' + model_path + ' · ' + str(error), 422)
                    return probe
                probe.update(work={'title': '项目全景图', 'revision': model['revision']}, model=model,
                             format=model['schema'], model_digest=model_digest(model),
                             rendered_match=matched)
                return probe
            protocol = model.get('protocol') if isinstance(model, dict) else None
            publication = protocol.get('publication') if isinstance(protocol, dict) else None
            if (isinstance(publication, dict) and publication.get('human') == 'handbook.html'
                    and publication.get('agent') == 'model.json'):
                probe['kind'] = 'task-page'
            work = model.get('work') if isinstance(model, dict) else None
            metadata = isinstance(work, dict) and (
                any(isinstance(work.get(key), str) and work[key].strip() for key in ('id', 'title'))
                or type(work.get('revision')) in {int, float})
            if not isinstance(work, dict):
                probe['model_error'] = ('任务 AI 记录缺少 work 对象：' + model_path, 422)
            if probe['kind'] != 'task-page' and not (metadata and probe.get('page_exists')):
                return probe
            probe['kind'] = 'task-page'
            if not isinstance(work, dict):
                return probe
            try:
                digest = model_digest(model)
                if isinstance(protocol, dict) and protocol.get('version') == 'panorama/1':
                    rendered = panorama_tools()['render'](model)
                    probe['rendered_match'] = probe.get('page_lf_sha256') == page_digest(rendered)
                    probe['model'] = model
            except (ValueError, RecursionError) as error:
                probe['model_error'] = ('任务 AI 记录无效：' + model_path + ' · ' + str(error), 422)
                return probe
            probe.update(work={key: work.get(key) for key in ('id', 'title', 'revision')},
                         model_digest=digest)
        except (OSError, ReaderError) as error:
            probe['model_error'] = (str(error), getattr(error, 'status', 404))
    return handbooks[name]


def read_handbook(root, name, probe):
    if 'sha256' not in probe and 'error' not in probe:
        try:
            data, content = text_file(root, name)
            probe['page_exists'] = True
            declaration = ModelFingerprint()
            declaration.feed(content)
            declaration.close()
            probe.update(sha256=hashlib.sha256(data).hexdigest(), declaration=declaration.values)
            if declaration.embedded:
                probe['embedded'] = declaration.embedded
            if declaration.values or declaration.embedded:
                probe['page_lf_sha256'] = page_digest(content) if '\r' in content else probe['sha256']
        except (OSError, ReaderError) as error:
            probe['error'] = (str(error), getattr(error, 'status', 404))
            try:
                probe['page_exists'] = local_path(root, name).is_file()
            except (OSError, ReaderError):
                pass


class ReaderProject:
    def __init__(self, project, entry=None, tasks=None):
        self.alias = Path(project).expanduser().absolute()
        self.root = self.alias.resolve(strict=True)
        if not self.root.is_dir():
            raise ReaderError('项目根必须是目录')
        if entry is None:
            entries = ['docs/business/index.md', '.requirements/rules/index.md']
            entry = next((name for name in entries if local_path(self.root, name).is_file()), None)
            if (not entry and not tasks and not local_path(self.root, '.requirements/active').is_dir()
                    and not local_path(self.root, '.requirements/panorama').is_dir()):
                raise ReaderError('未找到业务入口或 .requirements 下的全景图；可用 --entry 指定业务 Markdown 或全景图。', 404)
        self.entry = self.relative(entry) if entry else None
        self.start_page = None
        if self.entry:
            path = PurePosixPath(self.entry)
            if path.name in TASK_FILES:
                if self.entry not in PROJECT_FILES:
                    text_file(self.root, self.entry)
                self.start_page = path.with_name('handbook.html').as_posix()
                self.entry = None
            elif path.suffix.lower() in MARKDOWN:
                text_file(self.root, self.entry)
            else:
                raise ReaderError('业务入口必须是 Markdown、handbook.html 或 model.json')
        self.tasks = None if tasks is None else [self.relative(value) for value in tasks]
        for name in self.tasks or []:
            path = local_path(self.root, name)
            if not path.exists():
                raise ReaderError('任务入口不存在：' + name, 404)
            if path.is_file() and path.suffix.lower() not in MARKDOWN and path.name not in TASK_FILES:
                raise ReaderError('任务文件必须是 Markdown、handbook.html 或 model.json：' + name)
        self.metadata_cache = OrderedDict()
        self.metadata_lock = threading.RLock()
        self.confirmed_tasks = set()

    def relative(self, value):
        path = Path(value)
        if path.is_absolute():
            for prefix in (self.root, self.alias):
                try:
                    path = path.relative_to(prefix)
                    break
                except ValueError:
                    continue
            else:
                raise ReaderError('入口必须位于项目内') from None
        name = path.as_posix()
        local_path(self.root, name)
        return name

    def task_page(self, name, probe):
        page_path = PurePosixPath(name).with_name('handbook.html').as_posix()
        model_path = PurePosixPath(name).with_name('model.json').as_posix()
        read_handbook(self.root, page_path, probe)
        if 'error' in probe:
            raise ReaderError(*probe['error'])
        if 'model_error' in probe:
            raise ReaderError(*probe['model_error'])
        work = probe['work']
        digest = probe['model_digest']
        declaration = probe['declaration']
        embedded = probe.get('embedded', [])
        if 'rendered_match' in probe:
            sync = 'rendered' if probe['rendered_match'] else 'mismatch'
        elif declaration and declaration != [digest]:
            sync = 'mismatch'
        elif embedded:
            sync = 'embedded' if embedded == [digest] else 'mismatch'
        else:
            sync = 'declared' if declaration else 'unknown'
        title = work.get('title')
        if not isinstance(title, str) or not title.strip():
            title = PurePosixPath(page_path).parent.name or PurePosixPath(page_path).name
        return {'path': page_path, 'id': work.get('id'), 'title': title,
                'sha256': probe['sha256'], 'model_path': model_path,
                'model_sha256': probe['model_sha256'], 'revision': work.get('revision'),
                'format': probe.get('format', 'panorama/1' if 'model' in probe else None),
                **({'old_limit': True} if probe.get('old_limit') else {}),
                'sync': sync, 'sync_note': SYNC_NOTES[sync],
                'synchronized': sync in ('rendered', 'embedded'), 'backlinks': []}

    def catalog(self):
        try:
            return self._catalog()
        except (OSError, ValueError) as error:
            error.error_stage = 'catalog'
            raise

    def _catalog(self):
        documents, sources, task_pages, warnings, task_paths, page_paths = {}, {}, {}, [], set(), set()
        task_errors, task_error_statuses = {}, {}
        task_scope_limited = set()
        failed_pairs, handbooks = {}, {}
        pending_references = []
        explicit_pages = set()
        with self.metadata_lock:
            confirmed_tasks = set(self.confirmed_tasks)
        known_tasks = confirmed_tasks.copy()

        def task_error(name, error):
            page_path = PurePosixPath(name).with_name('handbook.html').as_posix()
            model_path = PurePosixPath(name).with_name('model.json').as_posix()
            task_errors[page_path] = task_errors[model_path] = str(error)
            task_error_statuses[page_path] = task_error_statuses[model_path] = getattr(error, 'status', 404)
            for path in (page_path, model_path):
                if getattr(error, 'scope_limited', False):
                    task_scope_limited.add(path)
                else:
                    task_scope_limited.discard(path)
            failed_pairs[page_path] = error

        def task_capacity_error(page_path):
            try:
                for part in (page_path, PurePosixPath(page_path).with_name('model.json').as_posix()):
                    if not local_path(self.root, part).is_file():
                        raise ReaderError('来源不存在或不是文件：' + part, 404)
            except (OSError, ReaderError) as error:
                task_error(page_path, error)
                return error
            error = ReaderError(f'任务原页超过 {MAX_DOCUMENTS} 份，请选择更具体的业务入口或任务目录。',
                                413, scope_limited=True)
            task_error(page_path, error)
            return error

        def add_task_page(name):
            page_path = PurePosixPath(name).with_name('handbook.html').as_posix()
            if page_path in failed_pairs:
                raise failed_pairs[page_path]
            if page_path not in task_pages:
                if len(task_pages) >= MAX_DOCUMENTS:
                    raise task_capacity_error(page_path)
                try:
                    probe = handbook_probe(self.root, page_path, handbooks, known_tasks)
                    page = self.task_page(page_path, probe)
                except (OSError, ReaderError) as error:
                    task_error(page_path, error)
                    raise
                task_pages[page_path] = page
                model = handbooks[page_path].get('model')
                if model and page.get('synchronized'):
                    citations = (project_tools('project_view.py')['citations'](
                        model, progress=probe.get('current_projection', False)) if page['format'] in PROJECT_FORMATS
                                 else card_citations(model['work']))
                    pending_references.append((page, citations))
                with self.metadata_lock:
                    self.confirmed_tasks.add(page_path)
                for path, checksum in [(page['path'], page['sha256']),
                                       (page['model_path'], page['model_sha256'])]:
                    sources[path] = {'path': path, 'title': PurePosixPath(path).name, 'sha256': checksum}
            return task_pages[page_path]
        tasks = list(self.tasks or [])
        if self.tasks is None:
            for name in ('docs/changes', '.requirements/active', '.requirements/panorama'):
                try:
                    if local_path(self.root, name).is_dir():
                        tasks.append(name)
                except (OSError, ReaderError) as error:
                    warnings.append(str(error))
        if self.start_page:
            tasks.append(self.start_page)
        for name in tasks:
            try:
                path = local_path(self.root, name)
                if not path.exists():
                    raise ReaderError('任务入口不存在：' + name, 404)
                if path.is_file() and path.suffix.lower() not in MARKDOWN and path.name not in TASK_FILES:
                    raise ReaderError('任务文件必须是 Markdown、handbook.html 或 model.json：' + name)
                if self.tasks is None and name == '.requirements/panorama':
                    explicit_pages.add(PROJECT_PAGE)
                    known_tasks.add(PROJECT_PAGE)
                    continue
                if self.tasks is None and name == '.requirements/active':
                    for child in path.iterdir():
                        try:
                            card = local_path(self.root, child.relative_to(self.root).as_posix())
                            if card.is_dir() and any((card / filename).is_file() for filename in TASK_FILES):
                                page_name = (card / 'handbook.html').relative_to(self.root).as_posix()
                                page_paths.add(page_name)
                                known_tasks.add(page_name)
                        except (OSError, ReaderError) as error:
                            warnings.append(str(error))
                    continue
                else:
                    candidates = path.rglob('*') if path.is_dir() else [path]
                for file in candidates:
                    relative = file.relative_to(self.root).as_posix()
                    if file.suffix.lower() in MARKDOWN:
                        task_paths.add(relative)
                    elif file.name in TASK_FILES:
                        page_path = PurePosixPath(relative).with_name('handbook.html').as_posix()
                        page_paths.add(page_path)
                        if file == path:
                            explicit_pages.add(page_path)
                            known_tasks.add(page_path)
            except (OSError, ReaderError) as error:
                warnings.append(str(error))
                if PurePosixPath(name).name in TASK_FILES:
                    task_error(name, error)
        queue = ([self.entry] if self.entry else []) + sorted(task_paths)
        visited = set()
        scheduled = set(queue)
        normalized_links, document_errors, prepared_links = {}, {}, []
        referenced_markdown = set()
        model_links, task_views = set(), set()
        with self.metadata_lock, ExitStack() as workers:
            metadata = None
            while queue:
                name = queue.pop(0)
                if name in visited:
                    continue
                visited.add(name)
                try:
                    data, content = text_file(self.root, name)
                except (OSError, ReaderError) as error:
                    if name == self.entry:
                        error.error_source = name
                        raise
                    document_errors[name] = {'error': str(error), 'status': getattr(error, 'status', 404)}
                    continue
                if len(documents) >= MAX_DOCUMENTS:
                    document_errors[name] = {
                        'error': f'文档读取超过 {MAX_DOCUMENTS} 份，请缩小业务入口或任务目录后重新读取：' + name,
                        'status': 413, 'scope_limited': True}
                    for pending in queue:
                        if pending not in visited:
                            document_errors[pending] = {
                                'error': f'本次未检查：已达文档读取上限 {MAX_DOCUMENTS} 份，请缩小业务入口或任务目录后重新读取：' + pending,
                                'status': 413, 'scope_limited': True}
                    break
                digest = hashlib.sha256(data).hexdigest()
                cached = self.metadata_cache.get(name)
                if cached is None or cached[0] != digest:
                    if metadata is None:
                        metadata = workers.enter_context(MarkdownMetadata())
                    try:
                        parsed = metadata.read(content)
                    except (OSError, ValueError) as error:
                        error.error_source = name
                        raise
                    cached = (digest, parsed['title'], tuple(tuple(link) for link in parsed['links']))
                    self.metadata_cache[name] = cached
                self.metadata_cache.move_to_end(name)
                if len(self.metadata_cache) > MAX_DOCUMENTS:
                    self.metadata_cache.popitem(last=False)
                document = {'path': name, 'title': cached[1] or PurePosixPath(name).stem,
                            'kind': 'task' if name in task_paths and name != self.entry else 'document',
                            'sha256': digest, 'links': [], 'backlinks': []}
                documents[name] = document
                for label, value in cached[2]:
                    link = {'target': value, 'fragment': '', 'query': '', 'label': label,
                            'kind': 'external', 'exists': False}
                    document['links'].append(link)
                    key = (name, value)
                    if key not in normalized_links:
                        try:
                            normalized_links[key] = link_target(self.root, name, value)
                        except (OSError, ReaderError) as error:
                            normalized_links[key] = (str(error), getattr(error, 'status', 404))
                    normalized = normalized_links[key]
                    prepared_links.append((document, link, normalized))
                    if len(normalized) == 2:
                        continue
                    target, parsed, kind = normalized
                    if kind == 'document':
                        referenced_markdown.add(target)
                        if target not in scheduled:
                            scheduled.add(target)
                            queue.append(target)
                    elif kind == 'source':
                        filename = PurePosixPath(target).name
                        if filename == 'model.json':
                            model_links.add(PurePosixPath(target).with_name('handbook.html').as_posix())
                        elif filename == 'handbook.html':
                            view = parse_qs(parsed.query, keep_blank_values=True).get('view', [None])[-1]
                            if (view in {'overview', 'detail'} or view is None
                                    and any(parse_qs(parsed.fragment).get('node', []))):
                                task_views.add(target)

        # Classify once all reachable Markdown has supplied its task evidence.
        known_tasks.update(model_links & task_views)
        for name in sorted(page_paths):
            try:
                if len(task_pages) >= MAX_DOCUMENTS:
                    break
                # A common filename alone does not make an ordinary source a task.
                if handbook_probe(self.root, name, handbooks, known_tasks)['kind'] == 'task-page':
                    add_task_page(name)
            except (OSError, ReaderError) as error:
                if name not in task_scope_limited:
                    warnings.append(str(error))
        for name in sorted(explicit_pages - task_pages.keys()):
            try:
                add_task_page(name)
            except (OSError, ReaderError) as error:
                if name not in task_scope_limited:
                    warnings.append(str(error))
        if len(task_pages) >= MAX_DOCUMENTS:
            pending = (confirmed_tasks & page_paths) - handbooks.keys() - failed_pairs.keys()
            for name in sorted(pending):
                handbooks[name] = {'kind': 'task-page'}
                task_capacity_error(name)
                if name not in task_scope_limited:
                    warnings.append(task_errors[name])
        for document, link, normalized in prepared_links:
            try:
                if len(normalized) == 2:
                    raise ReaderError(*normalized)
                name, _parsed, base_kind = normalized
                if (len(task_pages) >= MAX_DOCUMENTS and base_kind == 'source'
                        and PurePosixPath(name).name in TASK_FILES):
                    page_path = PurePosixPath(name).with_name('handbook.html').as_posix()
                    if page_path in known_tasks and page_path not in task_pages:
                        handbooks[page_path] = {'kind': 'task-page'}
                        if page_path not in failed_pairs:
                            task_capacity_error(page_path)
                target, fragment, kind, query = resolve_link(self.root, normalized, handbooks, known_tasks)
                link.update(target=target, fragment=fragment, kind=kind, query=query)
                if kind == 'source' and PurePosixPath(target).name == 'model.json':
                    page_path = PurePosixPath(target).with_name('handbook.html').as_posix()
                    if handbook_probe(self.root, page_path, handbooks, known_tasks)['kind'] == 'task-page':
                        add_task_page(page_path)
                if kind == 'task-page':
                    add_task_page(target)
                elif kind == 'document' and target in document_errors:
                    link.update(document_errors[target])
                    raise ReaderError(link['error'], link['status'], scope_limited=link.get('scope_limited', False))
                elif kind == 'source' and target not in sources:
                    probe = handbooks.get(target, {})
                    if 'error' in probe:
                        raise ReaderError(*probe['error'])
                    checksum = probe.get('sha256')
                    if PurePosixPath(target).name == 'model.json':
                        page_path = PurePosixPath(target).with_name('handbook.html').as_posix()
                        checksum = handbooks.get(page_path, {}).get('model_sha256')
                    sources[target] = source_info(self.root, target, checksum)
                link['exists'] = True
            except (OSError, ReaderError) as error:
                link.update(error=str(error), status=getattr(error, 'status', 404))
                if getattr(error, 'scope_limited', False):
                    link['scope_limited'] = True
                if not link.get('scope_limited'):
                    warnings.append(document['path'] + ' → ' + str(error))
        def discover_pair(name):
            page_path = PurePosixPath(name).with_name('handbook.html').as_posix()
            if page_path in task_pages:
                return True
            if len(task_pages) >= MAX_DOCUMENTS:
                raise task_capacity_error(page_path)
            if handbook_probe(self.root, page_path, handbooks, known_tasks)['kind'] == 'task-page':
                add_task_page(page_path)
                return True
            return False

        while pending_references:
            page, citations = pending_references.pop()
            page['references'] = panorama_references(self.root, page, citations, sources, discover_pair)
        by_id = {}
        for page in task_pages.values():
            bucket = requirement_bucket(self.root, page['path'])
            if bucket == 'archive':
                page['archived'] = True
            elif isinstance(page.get('id'), str) and page['id'].strip() and (bucket == 'active' or page.get('format')):
                by_id.setdefault(page['id'], []).append(page)
        for work_id, candidates in by_id.items():
            if len(candidates) > 1:
                paths = '、'.join(sorted(page['path'] for page in candidates))
                conflict = f'需求标识 {work_id} 对应多个入口，请核对原始工作项并确认当前范围：{paths}'
                warnings.append(conflict)
                for page in candidates:
                    page['identity_conflict'] = conflict
        warnings.extend(error['error'] for name, error in document_errors.items()
                        if name not in referenced_markdown and not error.get('scope_limited'))
        limited_count = sum(bool(error.get('scope_limited')) for error in document_errors.values())
        if limited_count:
            warnings.append(f'文档收录上限为 {MAX_DOCUMENTS} 份，本次 {limited_count} 个 Markdown 来源目标未收录；'
                            '请收窄当前入口或任务目录后点击刷新；如需改变启动参数，再重新启动阅读器')
        limited_tasks = {name for name in task_scope_limited if PurePosixPath(name).name == 'handbook.html'}
        unexamined_tasks = page_paths - handbooks.keys() - failed_pairs.keys()
        if limited_tasks or unexamined_tasks:
            detail = f'本次 {len(limited_tasks)} 个明确任务未收录；' if limited_tasks else ''
            if unexamined_tasks:
                detail += '未检查其余候选；'
            warnings.append(f'原任务收录上限为 {MAX_DOCUMENTS} 份；' + detail
                            + '请收窄当前入口或任务目录后点击刷新；如需改变启动参数，再重新启动阅读器')
        task_sources = {path: page for page in task_pages.values() for path in (page['path'], page['model_path'])}
        for document in documents.values():
            for link in document['links']:
                if link['kind'] != 'external' and link['target'] in task_errors:
                    link['exists'] = False
                    error = failed_pairs[PurePosixPath(link['target']).with_name('handbook.html').as_posix()]
                    link.update(error=task_errors[link['target']], status=getattr(error, 'status', 404))
                    if link['target'] in task_scope_limited:
                        link['scope_limited'] = True
                if link['kind'] == 'document' and link['target'] in documents:
                    target = documents[link['target']]
                    backlink = {key: document[key] for key in ('path', 'title', 'kind')}
                    if target is not document and backlink not in target['backlinks']:
                        target['backlinks'].append(backlink)
                elif link['exists'] and link['target'] in task_sources:
                    target = task_sources[link['target']]
                    backlink = {key: document[key] for key in ('path', 'title', 'kind')}
                    if backlink not in target['backlinks']:
                        target['backlinks'].append(backlink)
                elif link['kind'] == 'document' and link['exists']:
                    link['exists'] = False
        for path in task_errors:
            sources.pop(path, None)
        referenced_pairs = {PurePosixPath(link['target']).with_name('handbook.html').as_posix()
                            for document in documents.values() for link in document['links']
                            if link['kind'] != 'external' and PurePosixPath(link['target']).name in TASK_FILES}

        def still_present(page_path):
            if page_path in explicit_pages or page_path in task_errors or page_path in referenced_pairs:
                return True
            try:
                return any(local_path(self.root, path).is_file() for path in
                    (page_path, PurePosixPath(page_path).with_name('model.json').as_posix()))
            except (OSError, ReaderError):
                return True

        # Keep live identities across capacity changes; discard completely retired paths.
        with self.metadata_lock:
            self.confirmed_tasks = {path for path in self.confirmed_tasks if still_present(path)}
        entry = documents.get(self.entry)
        navigation = [{'path': self.entry, 'label': entry['title'], 'fragment': '', 'query': ''}] if entry else []
        destinations = {(self.entry, '', '')}
        for link in entry['links'] if entry else []:
            destination = (link['target'], link['fragment'], link['query'])
            if (link['kind'] not in {'document', 'task-page'} or link['target'] == self.entry
                    or destination in destinations):
                continue
            destinations.add(destination)
            navigation.append({'path': link['target'], 'label': link['label'],
                               'fragment': link['fragment'], 'query': link['query']})
        start = self.entry or self.start_page
        if start == PROJECT_PAGE or (start is None and self.tasks is None):
            start = PROJECT_PAGE if PROJECT_PAGE in task_pages else None
        return {'project': self.root.name, 'entry': start,
                'read_at': datetime.now(timezone.utc).isoformat(),
                'navigation': navigation,
                'documents': list(documents.values()), 'document_errors': document_errors,
                'task_pages': list(task_pages.values()),
                'task_errors': task_errors, 'task_error_statuses': task_error_statuses,
                'task_scope_limited': sorted(task_scope_limited),
                'sources': list(sources.values()),
                'warnings': list(dict.fromkeys(warnings))}

    def content(self, name, expected_sha256=None):
        local_path(self.root, name)
        catalog = self.catalog()
        if name in catalog['task_errors']:
            raise ReaderError(catalog['task_errors'][name], catalog['task_error_statuses'][name],
                              scope_limited=name in catalog['task_scope_limited'])
        if name in catalog['document_errors']:
            error = catalog['document_errors'][name]
            raise ReaderError(error['error'], error['status'], scope_limited=error.get('scope_limited', False))
        allowed = {item['path'] for item in catalog['documents'] + catalog['sources']}
        if name not in allowed:
            # Keep a missing/unsupported linked source's actual reason visible.
            links = [link for item in catalog['documents'] for link in item['links']]
            linked = next((link for link in links if link['target'] == name and link['kind'] != 'external'), None)
            if linked:
                if linked.get('error'):
                    raise ReaderError(linked['error'], linked['status'], scope_limited=linked.get('scope_limited', False))
                source_bytes(self.root, name)
            raise ReaderError('来源未由业务或任务 Markdown 链接：' + name, 404)
        data = source_bytes(self.root, name)
        if expected_sha256 is not None and hashlib.sha256(data).hexdigest() != expected_sha256:
            raise ReaderError('来源已更新，请点击“刷新内容”重新读取目录与关联：' + name, 409)
        return data

    def task_page_content(self, name, expected_sha256=None, expected_model_sha256=None):
        path = local_path(self.root, name)
        if path.name in TASK_FILES and (not expected_sha256 or not expected_model_sha256):
            raise ReaderError('打开任务原页或 AI 记录需要两个版本摘要，请刷新目录。', 400)
        catalog = self.catalog()
        pages = catalog['task_pages']
        page = next((item for item in pages if name in {item['path'], item['model_path']}), None)
        if page is None or (page['sha256'], page['model_sha256']) != (expected_sha256, expected_model_sha256):
            location = reference_location(catalog, name, expected_sha256, expected_model_sha256)
            if location:
                raise SourceRedirect(location)
        if page is None:
            raise ReaderError(catalog['task_errors'].get(name)
                              or '任务原页或 AI 记录未收录、已移除或不可读取：' + name,
                              catalog['task_error_statuses'].get(name, 404),
                              scope_limited=name in catalog['task_scope_limited'])
        page_data = text_file(self.root, page['path'])[0]
        model_data = text_file(self.root, page['model_path'])[0]
        page_hash = hashlib.sha256(page_data).hexdigest()
        model_hash = hashlib.sha256(model_data).hexdigest()
        if (page_hash != page['sha256'] or model_hash != page['model_sha256']
                or expected_sha256 is not None and page_hash != expected_sha256
                or expected_model_sha256 is not None and model_hash != expected_model_sha256):
            raise ReaderError('任务原页或 AI 记录已更新，请刷新目录后重读。', 409)
        return page_data if name == page['path'] else model_data

    def document_texts(self, scope):
        if scope not in {'all', 'tasks'}:
            raise ReaderError('未知的文档范围', 400)
        # Resolve the current allowlist once, before sending a successful response.
        catalog = self.catalog()
        documents = catalog['documents']
        navigation = list(catalog['navigation'])
        task_members = set(catalog['task_errors'])
        task_members.update(path for page in catalog['task_pages'] for path in (page['path'], page['model_path']))
        source_checks = {}
        for document in documents:
            for link in document['links']:
                name = link['target']
                if link['kind'] == 'source' and name not in task_members and link.get('error'):
                    source_checks[name] = {'path': name, 'error': link['error'], 'status': link['status']}
        for source in catalog['sources']:
            if source['path'] not in task_members:
                source_checks[source['path']] = {'path': source['path'], 'sha256': source['sha256']}

        def records():
            for document in documents:
                if scope == 'tasks' and document['kind'] != 'task':
                    yield {'path': document['path'], 'sha256': document['sha256']}
                    continue
                name = document['path']
                try:
                    data, content = text_file(self.root, name)
                    if hashlib.sha256(data).hexdigest() != document['sha256']:
                        raise ReaderError('来源已更新，请刷新内容：' + name, 409)
                    yield {'path': name, 'sha256': document['sha256'], 'text': content}
                except (OSError, ReaderError) as error:
                    if name == catalog['entry']:
                        navigation.clear()
                    yield {'path': name, 'error': str(error), 'status': getattr(error, 'status', 404)}
            for name, error in catalog['document_errors'].items():
                yield {'path': name, **error}
            for page in catalog['task_pages']:
                try:
                    for path, expected in [(page['path'], page['sha256']),
                                           (page['model_path'], page['model_sha256'])]:
                        data = text_file(self.root, path)[0]
                        if hashlib.sha256(data).hexdigest() != expected:
                            raise ReaderError('原任务已更新，请刷新内容：' + page['path'], 409)
                    row = {'kind': 'task-page', 'path': page['path'], 'sha256': page['sha256'],
                           'model_sha256': page['model_sha256']}
                    if scope == 'all' and page.get('sync') == 'rendered':
                        model = json.loads(data)
                        row['text'] = business_search_text(model.get('work', model))
                    yield row
                except (OSError, ReaderError) as error:
                    yield {'kind': 'task-page', 'path': page['path'], 'error': str(error),
                           'status': getattr(error, 'status', 404)}
            for name, error in catalog['task_errors'].items():
                if PurePosixPath(name).name == 'handbook.html':
                    status = catalog['task_error_statuses'][name]
                    record = {'kind': 'task-page', 'path': name, 'error': error, 'status': status}
                    if name in catalog['task_scope_limited']:
                        record['scope_limited'] = True
                    yield record

        return {'records': records(), 'source_checks': list(source_checks.values()),
                'navigation': navigation, 'warnings': catalog['warnings']}


def json_batch(batch):
    """Encode one document at a time so the server does not buffer the whole corpus."""
    yield b'{"records":['
    for index, record in enumerate(batch['records']):
        if index:
            yield b','
        yield json.dumps(record, ensure_ascii=False).encode()
    yield b'],"source_checks":' + json.dumps(batch['source_checks'], ensure_ascii=False).encode()
    yield b',"navigation":' + json.dumps(batch['navigation'], ensure_ascii=False).encode()
    yield b',"warnings":' + json.dumps(batch['warnings'], ensure_ascii=False).encode() + b'}'


def create_server(reader, port=0):
    assets = Path(__file__).resolve().parents[1] / 'reader'

    class LoopbackHTTPServer(ThreadingHTTPServer):
        def server_bind(self):
            # Numeric loopback needs no reverse DNS to populate HTTP metadata.
            TCPServer.server_bind(self)
            self.server_name, self.server_port = self.server_address[:2]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def pdf_notice(self, name, location, historical):
            heading = '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>下载 PDF 原件</title><main><h1>下载 PDF 原件</h1>'
            body = heading + '<p><code>' + html_escape(name) + '</code></p>'
            if historical:
                body += '<p>历史观察未保存原件摘要，仅可查看当前文件。</p>'
            body += '<p><a download href="' + html_escape(location, quote=True) + '">下载此版本的 PDF</a></p>'
            policy = "sandbox allow-downloads; default-src 'none'"
            self.answer(200, (body + '</main></html>').encode(), 'text/html; charset=utf-8', policy)

        def answer(self, status, body, mime='application/json; charset=utf-8', csp=None, download=None):
            self.send_response(status)
            self.send_header('Content-Type', mime)
            if download:
                self.send_header('Content-Disposition', "attachment; filename*=UTF-8''" + quote(download, safe=''))
            if isinstance(body, bytes):
                self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('X-Frame-Options', 'SAMEORIGIN')
            self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
            self.send_header('Content-Security-Policy', csp or "default-src 'self'; script-src 'self'; "
                             "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; "
                             "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'self'")
            self.end_headers()
            if self.command != 'HEAD':
                if isinstance(body, bytes):
                    self.wfile.write(body)
                else:
                    self.wfile.writelines(body)

        def do_GET(self):
            embedded = None
            try:
                host = urlsplit('//' + self.headers.get('Host', '')).hostname
                if host not in {'127.0.0.1', 'localhost'}:
                    raise ReaderError('阅读器仅接受本机访问')
                parsed = urlsplit(self.path)
                route = unquote(parsed.path)
                if getattr(reader, 'index_page', None) and route not in ('/', '/index.html', '/favicon.ico') and not route.startswith('/assets/'):
                    if self.headers.get('Sec-Fetch-Site', 'same-origin') not in ('none', 'same-origin'):
                        raise ReaderError('请从本机地图打开资料。')
                    return reader.answer(self, route, parsed.query)
                if route == '/api/catalog':
                    self.answer(200, json.dumps(reader.catalog(), ensure_ascii=False).encode())
                elif route == '/api/document-texts':
                    scope = parse_qs(parsed.query, keep_blank_values=True).get('scope', ['all'])[0]
                    self.answer(200, json_batch(reader.document_texts(scope)))
                elif route.startswith('/task-page/'):
                    versioned = re.fullmatch(r'/task-page/([a-f0-9]{64})/([a-f0-9]{64})/(.+)', route)
                    if not versioned:
                        raise ReaderError('任务原页链接缺少双版本路径，请刷新目录后重新打开。', 400)
                    page_hash, model_hash, name = versioned.groups()
                    query = parse_qs(parsed.query, keep_blank_values=True)
                    is_observation = 'rf_observation' in query or 'rf_sha256' in query
                    if is_observation or PurePosixPath(name).name not in TASK_FILES:
                        local_path(reader.root, name)
                        location = reference_location(reader.catalog(), name, page_hash, model_hash, query)
                        if location:
                            raise SourceRedirect(location)
                        if is_observation:
                            raise ReaderError('本版全景图未登记此观察来源。', 409)
                        raise ReaderError('该版本的全景图未引用此来源，请刷新后重读。', 404)
                    if PurePosixPath(name).name == 'handbook.html' and query.get('embed', [None])[0] == '1':
                        embedded = {'type': 'requirement-flow:task-page-error',
                                    'request': query.get('embed_request', [''])[0], 'path': name,
                                    'sha256': page_hash, 'model_sha256': model_hash}
                    data = reader.task_page_content(name, page_hash, model_hash)
                    mime = 'application/json' if PurePosixPath(name).name == 'model.json' else 'text/html'
                    if mime == 'text/html' and query.get('embed', [None])[0] == '1':
                        data += TASK_EMBED
                    self.answer(200, data, mime + '; charset=utf-8', TASK_PAGE_CSP)
                elif route.startswith('/content/'):
                    name = route[len('/content/'):]
                    expected = parse_qs(parsed.query, keep_blank_values=True).get('sha256', [None])[0]
                    mime = source_mime(name)
                    download = PurePosixPath(name).name if mime == 'application/pdf' else None
                    if download and not re.fullmatch(r'[a-f0-9]{64}', expected or ''):
                        raise ReaderError('下载 PDF 需要已登记版本的摘要，请从来源链接打开。', 400)
                    self.answer(200, reader.content(name, expected), mime, "sandbox; default-src 'none'", download)
                elif route in {'/', '/index.html'} or route.startswith('/assets/'):
                    name = getattr(reader, 'index_page', 'index.html') if route in {'/', '/index.html'} else route.lstrip('/')
                    path = local_path(assets, name)
                    if not path.is_file():
                        raise ReaderError('阅读器资源不存在', 404)
                    mime = {'.js': 'text/javascript', '.mjs': 'text/javascript',
                            '.css': 'text/css', '.html': 'text/html'}.get(path.suffix.lower())
                    mime = mime or mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
                    self.answer(200, path.read_bytes(), mime)
                elif route == '/favicon.ico':
                    self.answer(204, b'')
                else:
                    raise ReaderError('页面不存在', 404)
            except (HistoricalSourceNotice, SourceRedirect) as citation:
                location = str(citation)
                historical = isinstance(citation, HistoricalSourceNotice)
                destination = self.headers.get('Sec-Fetch-Dest')
                if name.lower().endswith('.pdf') and destination in ('iframe', 'document'):
                    self.pdf_notice(name, location, historical)
                    return
                if historical:
                    page = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>当前引用文件</title>'
                            '<main><h1>当前引用文件</h1><p><code>' + html_escape(name) + '</code></p>'
                            '<p>历史观察未保存原件摘要，无法确认当前文件与观察时的内容是否一致。</p>'
                            '<p><a href="' + html_escape(location, quote=True) + '">查看当前文件</a></p></main></html>')
                    self.answer(200, page.encode(), 'text/html; charset=utf-8', "sandbox; default-src 'none'")
                    return
                if location.startswith('/task-page/'):
                    query = {key: values[-1] for key, values in parse_qs(parsed.query).items()
                             if key in ('view', 'q', 'features')}
                    if query:
                        location += '?' + urlencode(query)
                self.send_response(302)
                self.send_header('Location', location)
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Content-Length', '0')
                self.end_headers()
            except (ReaderError, OSError, ValueError) as error:
                body = {'error': str(error)}
                if getattr(error, 'scope_limited', False):
                    body['scope_limited'] = True
                if getattr(error, 'error_stage', None) == 'catalog':
                    body['error_stage'] = 'catalog'
                    if getattr(error, 'error_source', None):
                        body['error_source'] = error.error_source
                status = getattr(error, 'status', 400)
                if embedded is not None:
                    page = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
                            '<title>任务画布未加载</title><body style="margin:16px;font:14px/1.6 system-ui">'
                            '<h1 style="font-size:16px;margin:0 0 8px">任务画布未加载</h1><p style="margin:0;overflow-wrap:anywhere">'
                            + html_escape(str(error)) + '</p>')
                    if re.fullmatch(r'[a-f0-9]{32}', embedded['request']):
                        notification = json.dumps(embedded, ensure_ascii=True).replace('<', r'\u003c').replace('>', r'\u003e')
                        page += "<script>parent.postMessage(" + notification + ", '*');</script>"
                    self.answer(status, (page + '</body></html>').encode(), 'text/html; charset=utf-8', TASK_PAGE_CSP)
                else:
                    self.answer(status, json.dumps(body, ensure_ascii=False).encode())

        do_HEAD = do_GET

        def do_POST(self):
            self.answer(405, b'{"error":"Read-only reader"}')

    return LoopbackHTTPServer(('127.0.0.1', port), Handler)


def main():
    console = run_path(str(Path(__file__).with_name('cli_output.py')))
    parser = console['ConsoleParser'](description=__doc__)
    parser.add_argument('--project', required=True)
    parser.add_argument('--entry', help='Business Markdown or a requirement model.json / handbook.html')
    parser.add_argument('--tasks', action='append', help='Task directory, Markdown, handbook.html or model.json; repeatable')
    parser.add_argument('--port', type=int, default=8765)
    use_map = any(arg.split('=', 1)[0] in {'--map', '--source', '--bindings', '--brief', '--json',
                                         '--preview-save', '--save-map'} for arg in sys.argv[1:])
    if use_map or ('--help' in sys.argv and Path(__file__).with_name('atlas.py').is_file()):
        import atlas
        atlas.arguments(parser)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error('--port 必须介于 0 与 65535')
    try:
        reader = atlas.start(args) if use_map else ReaderProject(args.project, args.entry, args.tasks)
        if reader is None:
            return
        server = create_server(reader, args.port)
    except (OSError, ValueError) as error:
        parser.exit(2, str(error) + '\n')
    print(f'Local: http://127.0.0.1:{server.server_port}/', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
