"""Exercise the local project launcher and real Basic Memory MCP in isolation."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

script = Path(__file__).resolve().parents[1] / "capabilities/basic-memory/skills/basic-memory/scripts/project.py"


async def check(root):
    args = ["run", "--no-project", str(script)]
    project = ["--project", str(root)]
    note = root / "docs/memory/keep.md"
    note.parent.mkdir(parents=True)
    note.write_text("# Local note\n\nFixture for project testing.\n", encoding="utf-8")
    before = note.read_bytes()
    config = root / ".airules/config.yaml"
    config.parent.mkdir()
    config.write_text("basic_memory:\n  memory_path: docs/memory\n", encoding="utf-8")
    refused = subprocess.run(["uv", *args, "mcp", *project], capture_output=True, timeout=60)
    assert refused.returncode and b"Existing notes preserved" in refused.stderr
    assert note.read_bytes() == before
    config.write_text("airules:\n  schema: 3\n", encoding="utf-8")
    for _ in range(2):
        subprocess.run(["uv", *args, "init", *project], check=True)
    registration = root / ".airules/local/basic-memory/registration.json"
    saved = json.loads(registration.read_text(encoding="utf-8"))
    assert Path(saved["memory"]) == registration.parent / "notes"
    params = StdioServerParameters(command="uv", args=[*args, "mcp", *project],
                                   env={k: v for k, v in os.environ.items() if k.startswith("UV_")})
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            assert {"bm_read", "bm_write", "bm_search"} <= {t.name for t in tools.tools}
            print("MCP handshake and tool discovery passed", [t.name for t in tools.tools])
    assert note.read_bytes() == before


with tempfile.TemporaryDirectory(prefix="airules bm ") as directory:
    asyncio.run(check(Path(directory).resolve()))
