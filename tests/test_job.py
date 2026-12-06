"""`job advance` refuses illegal moves and accepts legal ones. Run: python tests/test_job.py

Builds a throwaway repo and factory home in a temp folder, loads bin/job with
`gh` replaced by a recorder, and drives one job through a few transitions.
"""

import importlib.machinery
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
tmp = Path(tempfile.mkdtemp())
repo = tmp / "repo"
subprocess.run(["git", "init", "-q", str(repo)], check=True)
subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", "https://github.com/test/demo.git"], check=True)
os.chdir(repo)
os.environ.update(AGENT_FACTORY_HOME=str(tmp / "home"), CLAUDE_CONFIG_DIR=str(tmp / "claude"))
sys.path.insert(0, str(ENGINE / "bin"))
job = importlib.machinery.SourceFileLoader("job", str(ENGINE / "bin" / "job")).load_module()

gh_calls = []
job.gh = lambda *args: gh_calls.append(args) or ""


def make_job(job_id, stage, files):
    d = job.job_dir(job_id)
    d.mkdir(parents=True)
    (d / "job.json").write_text(json.dumps({
        "id": job_id, "issue": 7, "title": "t", "branch": f"factory/{job_id}",
        "worktree": str(tmp / "wt" / job_id), "pr": None, "stage": stage, "round": 1 if stage == "build" else 0,
        "round_limit": 3, "intake": None, "agents": None, "gate": None, "reviews": {}, "cost_usd": 0.0}))
    for name, text in files.items():
        (d / name).write_text(text)


def refused(job_id, stage):
    try:
        job.advance(job.sync(job.load(job_id)), stage)
    except job.Refused as e:
        return str(e)
    return None


# spec → gate skips build: not a legal transition.
make_job("001-a", "spec", {"spec.md": "# spec\n"})
assert "not a legal transition" in refused("001-a", "gate")

# build → gate needs STATUS: READY; a blocked builder can't reach the gate.
make_job("002-b", "build", {"build.md": "STATUS: BLOCKED\n\n## Blocked\nneeds a decision\n"})
assert "not STATUS: READY" in refused("002-b", "gate")

# intake → spec needs DECISION: ACCEPT; intake → needs-info is legal with NEEDS-INFO.
intake = "DECISION: NEEDS-INFO\nRISK: low\nSURFACES: none\nRESCOPED: no\n\n## Questions\n1. Which page?\n"
make_job("003-c", "intake", {"intake.md": intake})
assert "not ACCEPT" in refused("003-c", "spec")
assert refused("003-c", "needs-info") is None
moved = job.advance(job.sync(job.load("003-c")), "needs-info")
assert moved["stage"] == "needs-info"
assert any(c[:2] == ("issue", "comment") and "Which page?" in c[-1] for c in gh_calls), gh_calls
assert any("--add-label" in c and job.LABELS["needs_info"] in c for c in gh_calls), gh_calls

print("test_job ok")
