"""Verified Ponytail text resources. Keep them out of every Skill discovery root."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
from urllib.request import build_opener, HTTPRedirectHandler

SKILLS = ("ponytail", "ponytail-review", "ponytail-audit", "ponytail-debt")
NATIVE_FILES = (".agents/plugins/marketplace.json", ".codex-plugin/plugin.json", "package.json",
                "hooks/claude-codex-hooks.json", "hooks/ponytail-activate.js", "hooks/ponytail-subagent.js",
                "hooks/ponytail-mode-tracker.js", "hooks/ponytail-runtime.js", "hooks/ponytail-instructions.js",
                "hooks/ponytail-config.js", "hooks/ponytail-map.js", "hooks/ponytail-band-import.js")
CURRENT = "4b36f09c2754e7663f93afe1ee8b79b684e59356"
NATIVE_UPDATE = "5cc61361772831d090f2f4c37129580d3be692ff"
# Both verified 5.4.0 builds ship the same Skill texts. Leave either installation in place.
CURRENT_NATIVE = (CURRENT, NATIVE_UPDATE)
# Version, native manifests + hook modules, four Skill texts. The marketplace tracks
# main, so even two official caches labelled 5.3.3 can contain different files.
RELEASES = {
    NATIVE_UPDATE: ("5.4.0", "fb7e84564132c7299ccd821ca7872748adbbb51048fc5b0bec72f6dc1acf49ab",
                    "bf6746620d5ca9f65c6c955550ee38560bff9d378590f330a9352a7d8b6a9e11"),
    CURRENT: ("5.4.0", "647388b06fab9fa240898e922098f84bdaa45ebc8c4c348f87e0cfccd5fe2cd3",
              "bf6746620d5ca9f65c6c955550ee38560bff9d378590f330a9352a7d8b6a9e11"),
    "ebd1742556064e4e87d94a8060ab19626d48bef8": (
        "5.3.3", "77d51378eae35c3ef8220b3e9be655bd4fc89663e6b0f12e78fe2809f87bb38f",
        "bf6746620d5ca9f65c6c955550ee38560bff9d378590f330a9352a7d8b6a9e11"),
    "7801d061243d7b753bad0e0b3c057cd250b11755": (
        "5.3.3", "31393014ed6b65b2b80af76ee70b883206166d5182041f84a3cc2c561ee84c57",
        "d252dc8d502007c7da0c42ad73d545039a09f98888e765a6b8c0b39c7a24f89c"),
}
LIMIT = 256 * 1024


def digest(texts):
    encoded = json.dumps(texts, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def read_text(path):
    if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > LIMIT:
        raise ValueError(f"Unexpected Ponytail cache path: {path}")
    return path.read_bytes().decode("utf-8")


def verified_native(home, version):
    if version not in {release[0] for release in RELEASES.values()}:
        raise ValueError("Unverified Ponytail version. Update LW's official release list before use.")
    root = home / "plugins/cache/ponytail/ponytail" / version
    files = {name: read_text(root / name) for name in NATIVE_FILES}
    skills = {name: read_text(root / "skills" / name / "SKILL.md") for name in SKILLS}
    actual = (version, digest(files), digest(skills))
    for commit, pinned in RELEASES.items():
        if actual == pinned:
            return root, commit, skills, files["hooks/ponytail-config.js"]
    raise ValueError("Ponytail manifest, hooks or Skills differ from the verified official release. Preserved without changes.")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("Unexpected redirect from the official Ponytail source")


def download(timeout):
    opener = build_opener(NoRedirect())
    skills = {}
    for name in SKILLS:
        url = f"https://raw.githubusercontent.com/DietrichGebert/ponytail/{CURRENT}/skills/{name}/SKILL.md"
        with opener.open(url, timeout=timeout) as response:
            data = response.read(LIMIT + 1)
            if response.status != 200 or len(data) > LIMIT:
                raise ValueError(f"Incomplete or oversized Ponytail Skill: {name}")
            skills[name] = data.decode("utf-8")
    return skills


def validate(bundle):
    commit = bundle.get("commit") if isinstance(bundle, dict) else None
    if (not isinstance(commit, str) or commit not in RELEASES or set(bundle) != {"commit", "skills"}
            or digest(bundle["skills"]) != RELEASES[commit][2]):
        raise ValueError("Unverified private Ponytail resource. Check the cache and reinstall LW.")
    return bundle


def cached_bundle(target):
    if target.parent.is_symlink() or target.is_symlink():
        raise ValueError("Private Ponytail cache must not use symbolic links")
    return validate(json.loads(read_text(target))) if target.exists() else None


def store_bundle(target, commit, skills):
    bundle = validate({"commit": commit, "skills": skills})
    target.parent.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as staging:
        staged = Path(staging) / target.name
        staged.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
        validate(json.loads(read_text(staged)))
        os.replace(staged, target)
    return validate(json.loads(read_text(target)))


def private_resource(home, install, timeout):
    target = home / "lite-workflow" / "ponytail.json"
    current = cached_bundle(target)
    if install and (not current or current["commit"] != CURRENT):
        current = store_bundle(target, CURRENT, download(timeout))
    if not current:
        raise ValueError("LW private Ponytail resources are missing. Reinstall LW.")
    return target, current["commit"], current["skills"]
