"""Check repeat Superpowers initialization, user config and sources."""
import json
from pathlib import Path
import subprocess
import sys
script = Path(__file__).resolve().parents[1] / 'skills/superpowers/scripts/project.py'
project = Path(sys.argv[1]).resolve()
command = ['uv', 'run', str(script)]

def run(args):
    return subprocess.run(command + args, check=True, capture_output=True, text=True)

def main():
    config = project / '.codex/config.toml'
    config.parent.mkdir(exist_ok=True)
    with config.open('a') as stream:
        stream.write('\n# integration-preservation-sentinel\n')
    agents = project / 'AGENTS.md'
    with agents.open('a') as stream:
        stream.write('\nUser integration sentinel\n')
    run(['init', '--project', str(project), '--host', 'codex'])
    assert config.read_text() == '\n# integration-preservation-sentinel\n'
    assert 'User integration sentinel' in agents.read_text()
    assert agents.read_text().count('<!-- superpowers -->') == 1
    for _ in range(2):
        run(['source', '--project', str(project), '.airules/tasks/check', 'AGENTS.md', 'Applicable project instructions'])
    entries = [json.loads(line) for line in (project / '.airules/tasks/check/sources.jsonl').read_text().splitlines()]
    assert entries == [{'file': 'AGENTS.md', 'reason': 'Applicable project instructions'}]
    print('Repeat init, config preservation and source deduplication passed')

main()
