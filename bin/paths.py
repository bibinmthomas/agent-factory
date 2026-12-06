"""Where the engine, the target repo and the repo's factory state live.

Shared by job, gate and route. The engine is this plugin; the repo is the git
checkout the session runs in (found from inside its worktrees too); the state
is ~/.agent-factory/<owner>__<repo>/ (or $AGENT_FACTORY_HOME/...), which holds
config.json, checks.sh, project.md, jobs/ and worktrees/. Nothing is written into the repo.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

ENGINE = Path(__file__).resolve().parents[1]
BIN = ENGINE / "bin"
HOME = Path(os.environ.get("AGENT_FACTORY_HOME", Path.home() / ".agent-factory"))
# Claude Code namespaces plugin agents as <plugin>:<agent>; the plugin is named `factory`.
AGENT_PREFIX = "factory:"


def _git(*args):
    res = subprocess.run(["git", *args], capture_output=True, text=True)
    return res.stdout.strip() if res.returncode == 0 else None


def _merge(base, over):
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def github_slug(remote_url):
    """owner, name from an https or ssh GitHub remote URL, or None."""
    m = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$", remote_url or "")
    return (m.group(1), m.group(2)) if m else None


def resolve(prog):
    """The repo, its state folder and its merged config, or exit with why not."""
    def die(msg):
        print(f"{prog}: {msg}", file=sys.stderr)
        sys.exit(2)

    common = _git("rev-parse", "--path-format=absolute", "--git-common-dir")
    if not common:
        die("not inside a git repository; run the factory from the repo's main checkout")
    repo = Path(common).parent  # the main checkout, even when run from a job's worktree
    url = _git("-C", str(repo), "remote", "get-url", "origin")
    slug = github_slug(url)
    if not slug:
        die(f"origin isn't a GitHub repository ({url or 'no origin remote'})")
    state = HOME / f"{slug[0]}__{slug[1]}"
    config = json.loads((ENGINE / "defaults" / "config.json").read_text(encoding="utf-8"))
    if (state / "config.json").exists():
        config = _merge(config, json.loads((state / "config.json").read_text(encoding="utf-8")))
    return SimpleNamespace(repo=repo, slug=f"{slug[0]}/{slug[1]}", state=state,
                           jobs=state / "jobs", worktrees=state / "worktrees",
                           checks=state / "checks.sh", profile=state / "project.md", config=config)


def bash():
    """A real bash. On Windows, a bare `bash` from Python can resolve to WSL's
    System32\\bash.exe or the WindowsApps stub instead of Git Bash."""
    path = shutil.which("bash")
    if os.name == "nt" and (not path or re.search(r"system32|windowsapps", path, re.I)):
        git_bash = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin" / "bash.exe"
        path = str(git_bash) if git_bash.exists() else None
    if not path:
        print("factory: no bash found; on Windows install Git for Windows (Git Bash)", file=sys.stderr)
        sys.exit(2)
    return path


if __name__ == "__main__":
    # Self-check for the pure helpers.
    assert github_slug("https://github.com/o/r.git") == ("o", "r")
    assert github_slug("https://github.com/o/r") == ("o", "r")
    assert github_slug("git@github.com:o/my.repo.git") == ("o", "my.repo")
    assert github_slug("https://gitlab.com/o/r.git") is None
    assert _merge({"a": {"x": 1, "y": 2}, "b": 1}, {"a": {"y": 3}, "c": 4}) == {"a": {"x": 1, "y": 3}, "b": 1, "c": 4}
    print("paths.py ok")
