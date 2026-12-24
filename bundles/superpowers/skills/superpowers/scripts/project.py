# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""uv run project.py init|source --project ROOT [arguments]."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

UPSTREAMS = {
    'superpowers': ('https://github.com/obra/superpowers.git', '2ce8aa15d05bd57213e6f746f953aafb7ded7a8b'),
}

def run(args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)

def append_once(file, text):
    old = file.read_text() if file.exists() else ''
    if text.strip() not in old:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(old + '\n' + text + '\n')

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['init', 'source'])
    parser.add_argument('--project', required=True)
    parser.add_argument('--host', choices=['codex', 'claude'], default='codex')
    parser.add_argument('--config')
    opts, args = parser.parse_known_args()
    layout_file = Path(__file__).with_name('airules-hosts.json')
    if not layout_file.exists():
        layout_file = Path(__file__).resolve().parents[5] / 'hosts/project.json'
    layout = json.loads(layout_file.read_text())[opts.host]
    root = Path(opts.project).resolve(strict=True)
    for key in ('instructions', 'skills'):
        location = root / layout[key]
        if location.resolve() != location or not location.is_relative_to(root) or location == root:
            raise ValueError('Invalid project platform path')
    if root in (Path.home().resolve(), Path(root.anchor)) or not root.is_dir():
        raise ValueError('Select a project directory, not HOME')
    config = (root / opts.config).resolve() if opts.config else root / '.moluoxixi/config.yaml'
    if not config.exists() and not opts.config:
        config = root / '.airules/config.yaml'
    if not config.resolve().is_relative_to(root):
        raise ValueError('Project configuration must stay in the project')
    state = root / '.airules/superpowers'
    if any(p.resolve() != p for p in (state, root / '.gitignore', root / layout['instructions'])):
        raise ValueError('Project output path is redirected')
    if opts.action == 'source':
        if len(args) != 3:
            raise ValueError('source requires TASK_DIRECTORY FILE_OR_URL REASON')
        task = (root / args[0]).resolve()
        if not task.is_relative_to(root):
            raise ValueError('Task directory must be inside project')
        file, reason = args[1:]
        if '://' not in file and (Path(file).is_absolute() or not (root / file).resolve().is_relative_to(root)):
            raise ValueError('Source must be repository relative or URL')
        target = task / 'sources.jsonl'
        if target.resolve() != target:
            raise ValueError('Source index is redirected')
        entries = [json.loads(line) for line in target.read_text().splitlines() if line.strip()] if target.exists() else []
        if target.resolve() != target:
            raise ValueError('Source index is redirected')
        entries = [e for e in entries if e['file'] != file] + [{'file': file, 'reason': reason}]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(''.join(json.dumps(e, ensure_ascii=False) + '\n' for e in entries))
        return
    if args:
        parser.error('unexpected arguments')
    append_once(root / '.gitignore', '/.airules/superpowers/')
    state.mkdir(parents=True, exist_ok=True)
    for name, (url, commit) in UPSTREAMS.items():
        repo = state / ('upstream-' + name)
        if repo.resolve() != repo:
            raise ValueError('Upstream directory is redirected')
        legacy = root / '.airules/memory-superpowers' / repo.name
        if not repo.exists() and legacy.is_dir() and legacy.resolve() == legacy:
            repo = legacy
        if not repo.exists():
            with tempfile.TemporaryDirectory(dir=state) as temp:
                staged = Path(temp) / 'upstream'
                run(['git', 'init', '-q', str(staged)])
                run(['git', '-C', str(staged), 'remote', 'add', 'origin', url])
                run(['git', '-C', str(staged), 'fetch', '--depth=1', 'origin', commit])
                run(['git', '-C', str(staged), 'checkout', '--detach', commit])
                staged.rename(repo)

        def git(*params):
            return run(['git', '-C', str(repo), *params], capture_output=True, text=True).stdout.strip()

        if (not (repo / '.git').is_dir() or (repo / '.git').is_symlink()
                or git('remote', 'get-url', 'origin') != url or git('rev-parse', 'HEAD') != commit
                or git('status', '--porcelain')):
            raise ValueError(f'Existing upstream checkout differs, preserved: {repo}')
        names = sorted(p.name for p in (repo / 'skills').iterdir() if (p / 'SKILL.md').is_file())
        base = layout['skills']
        planned = []
        for skill in names:
            target = root / base / skill
            source = repo / 'skills' / skill
            if target.parent.resolve() != target.parent or not source.resolve().is_relative_to(repo):
                raise ValueError('Project skill path is redirected')
            if target.is_symlink() and target.resolve() == source.resolve():
                continue
            if target.exists() or target.is_symlink():
                raise ValueError(f'Existing project skill preserved: {target}')
            planned.append((target, source))
        for target, source in planned:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.symlink_to(source, target_is_directory=True)
            append_once(root / '.gitignore', '/' + str(target.relative_to(root)))
    policy = Path(__file__).resolve().parents[1] / 'references/policy.md'
    for source in [policy, policy.parent / 'scenarios.md']:
        target = state / source.name
        if target.is_symlink():
            raise ValueError('Workflow policy is redirected')
        expected = source.read_text()
        if source == policy:
            expected += '\nActive project configuration: ' + str(config) + '.\n'
        if target.exists() and target.read_text() != expected:
            raise ValueError(f'Existing workflow policy preserved: {target}')
        if not target.exists():
            target.write_text(expected)
    instruction = (policy.parent / 'instructions.md.tmpl').read_text(encoding='utf-8').strip()
    append_once(root / layout['instructions'], instruction)
    print(json.dumps({'config': str(config), 'host': opts.host}))

if __name__ == '__main__':
    main()
