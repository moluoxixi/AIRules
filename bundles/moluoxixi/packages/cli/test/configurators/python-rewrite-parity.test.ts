import { afterEach, beforeEach, describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";
import os from "node:os";

const {
  collectPlatformTemplates,
  configurePlatform,
} = await import("../../src/configurators/index.js");
const { setWriteMode } = await import("../../src/utils/file-writer.js");
const { resetResolvedPythonCommand, setResolvedPythonCommand } = await import(
  "../../src/configurators/shared.js"
);

/** The previously-raw write sites, one file each. */
const RAW_WRITE_SITES = [
  ["claude-code", ".claude/skills/moluoxixi-check/SKILL.md"],
  ["codex", ".agents/skills/moluoxixi-check/SKILL.md"],
] as const;

async function configureInto(
  id: (typeof RAW_WRITE_SITES)[number][0],
  relPath: string,
): Promise<string> {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), `moluoxixi-pyrewrite-${id}-`));
  try {
    await configurePlatform(id, dir);
    return fs.readFileSync(path.join(dir, ...relPath.split("/")), "utf-8");
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

describe("python3 rewrite reaches the previously-raw write sites", () => {
  beforeEach(() => {
    setWriteMode("force");
  });

  afterEach(() => {
    resetResolvedPythonCommand();
    setWriteMode("ask");
  });

  it("leaves the literal alone under the default (POSIX) rendering", async () => {
    // Guards the test itself: proves the injected literal really reaches disk,
    // so the Windows case below is measuring the rewrite and not a dead mock.
    for (const [id, relPath] of RAW_WRITE_SITES) {
      const written = await configureInto(id, relPath);
      expect(written, `${id}: ${relPath}`).toContain(
        "python3 ",
      );
    }
  });

  it("rewrites the literal under Windows rendering, matching collectTemplates", async () => {
    setResolvedPythonCommand("python");
    for (const [id, relPath] of RAW_WRITE_SITES) {
      const written = await configureInto(id, relPath);
      expect(written, `${id}: ${relPath}`).toContain(
        "python ",
      );
      expect(written, `${id}: ${relPath}`).not.toContain("python3");
      expect(written, `${id}: ${relPath} must match the collected bytes`).toBe(
        collectPlatformTemplates(id)?.get(relPath),
      );
    }
  });
});
