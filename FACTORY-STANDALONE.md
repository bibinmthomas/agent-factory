# Agent Factory — Standalone Design

How the "software factory" inside `log-think-attain` works, what is generic and what is
project-specific, and how to extract it into `agent-factory/` so it can be attached to
any git repo.

Source analysed: `log-think-attain/` at commit `83783ca`. The factory there was itself
downloaded from `zazencodes/zazencodes-season-3` → `src/software-factory-claude-code-v2`
(see `log-think-attain/commands.md` §6), licensed **GPL**.

### Decisions (2026-12-06)

| Topic | Decision |
|-------|----------|
| License | Upstream is GNU GPL → `agent-factory` is a GPL derivative (§9). |
| Plugin name | **`factory`**. Commands are `/factory:run`, `/factory:run <n>`, `/factory:init`; agents are `factory:<agent>`. |
| Install method | **Nothing is copied into target repos.** Install once as a Claude Code plugin; per-repo state lives outside the repo (§5). |
| Models | **Sonnet for every agent.** |
| Hosting | **GitHub only** (`gh` CLI). |

---

## 1. What the factory is

A Claude Code–driven pipeline that turns **GitHub issues labeled `factory`** into
**merged pull requests**, one PR per issue, without a human in the loop unless something
risky or ambiguous comes up.

It is completely separate from the app: the app (`app/`, `tests/`, FastAPI) never imports
anything from it. The factory only touches the app through:

- `factory/checks.sh` (how to validate a branch),
- `AGENTS.md` (how to set up / run the app — agents read it),
- git branches, worktrees and PRs.

### Architecture in one picture

```
                 ┌──────────────────────────── Claude Code session ─────────────────────────────┐
 GitHub issues   │  /factory run  →  SKILL.md  = the ORCHESTRATOR (never writes code/state)      │
 label: factory ─┼─►  spawns subagents (background)          calls deterministic scripts        │
                 │   intake · spec-writer · builder ·  ───►  factory/bin/job    (state machine)  │
                 │   reviewer-{code,security,ux,ui} ·        factory/bin/route  (reviewer choice)│
                 │   approver                                factory/bin/gate   (runs checks.sh) │
                 └───────────────┬──────────────────────────────────────┬───────────────────────┘
                                 │ write one .md each                   │ only writer of job.json
                                 ▼                                      ▼
                     factory/jobs/<id>/*.md   ◄──── read by ────  factory/dashboard.html
                     .worktrees/<id>/  (git worktree on branch factory/<id>)
```

This is exactly the WAT split: **SKILL.md = workflow**, **orchestrator + subagents = agents**,
**`factory/bin/*` = tools**. The scripts refuse illegal moves, so the LLM cannot corrupt state.

---

## 2. The pipeline

```
intake        → ACCEPT | NEEDS-INFO | REJECT  (posted as issue comment)
route         → pick reviewers + models from intake's RISK and SURFACES (config.json)
worktree      → git worktree add .worktrees/<id> -b factory/<id> origin/<base>
spec-writer   → spec.md  (requirements + testable acceptance criteria)
builder       → commits, pushes, opens draft PR "Closes #<n>", writes build.md
gate          → runs checks.sh in the worktree + protected-path check → PASS/FAIL
                FAIL → back to builder (no reviewers)
reviewers     → in parallel, wait for all; any CHANGES → builder → gate → reviewers
approver      → APPROVE → job merge (sync base, re-gate, gh pr merge)
                ESCALATE → PR marked ready, comment, label factory:needs-human
```

A **round** = one build → gate → review pass. `max_rounds` (default 3) per job; exceeding it
sends the job to `needs-human`. Human feedback (`job feedback`) grants a fresh round budget.

### State machine (enforced by `factory/bin/job` → `TRANSITIONS`)

| From          | Legal to                              | Precondition checked by the script                                  |
|---------------|---------------------------------------|---------------------------------------------------------------------|
| `intake`      | `spec`, `needs-info`, `rejected`      | `intake.md` `DECISION:` matches; `spec` also needs `route` done     |
| `needs-info`  | `intake`, `rejected`                  | free concurrency slot; `rejected` needs `rejection.md`              |
| `spec`        | `build`                               | `spec.md` exists → starts round 1                                    |
| `build`       | `gate`, `needs-human`                 | `build.md` line 1 `STATUS: READY`, clean tree, ≥1 commit, pushed, exactly one open PR / `STATUS: BLOCKED` |
| `gate`        | `review`, `build`, `needs-human`      | `checks.md` `COMMIT:` == HEAD; PASS→review, FAIL→build or needs-human on last round |
| `review`      | `approve`, `build`, `needs-human`     | every routed `review-<r>.md` exists with valid `VERDICT:`            |
| `approve`     | `merging`, `needs-human`              | `decision.md` line 1 `APPROVE` / `ESCALATE`                          |
| `merging`     | `needs-human`, (`merged`)             | done by `job merge`                                                  |
| `needs-human` | `build`, `rejected`                   | newer `feedback-<k>.md` than `decision.md` / `rejection.md`          |
| *any non-terminal* | `merged`                         | PR state on GitHub is `MERGED` (covers humans merging by hand)       |

Terminal: `merged`, `rejected`. Waiting (no slot held): `needs-info`, `needs-human`.
Side effects (issue comments, labels, worktree create/remove, PR ready/close, merge) happen
**inside** the transition, never improvised by the orchestrator.

---

## 3. Components

### 3.1 Orchestrator — `.claude/skills/factory/SKILL.md`

Commands:

```
/factory run          drain queue (all open `factory` issues, `concurrency` at a time); resumes
/factory run <n>      one issue
/factory <anything>   questions, feedback on escalated jobs, answers to needs-info, new features
```

Rules it follows (all generic, keep verbatim):

- Never writes code/specs/reviews/decisions, never edits `job.json`.
- Spawns every agent **in the background** with `subagent_type=<agent>`; only reviewers get a
  `model` override (from `job.json.agents.reviewers`).
- Reads only `head -1` of agent files to save context for long runs.
- Every prompt starts with the **header line** (critical — cost tracking and the gate hook
  parse it):
  ```
  Job: <id>. Job folder: <repo>/factory/jobs/<id>/. Main checkout: <repo>. Worktree: <worktree>. Branch: <branch>. Base: origin/<base>. Issue: #<issue>.
  ```
- Builder is named `builder-<id>` and resumed with `SendMessage` across rounds.
- Ports per job: builder `5100+10n`, reviewer-ux `5101+10n`, reviewer-ui `5102+10n`.
- Resume is file-based: a dead session is recovered by `job queue` + re-running the stage step.

### 3.2 Subagents — `.claude/agents/*.md`

Each agent writes **exactly one file** in the job folder and replies with **one line** (that
file's first line). The first line is a machine-readable contract:

| Agent              | Writes                        | First line / header contract                                         | Tools                    |
|--------------------|-------------------------------|----------------------------------------------------------------------|--------------------------|
| intake             | `intake.md`                   | `DECISION: ACCEPT\|NEEDS-INFO\|REJECT`, `RISK:`, `SURFACES:`, `RESCOPED:` then blank line | Read, Grep, Glob, Write |
| spec-writer        | `spec.md`                     | reply `SPEC: <title>`                                                | + Bash                   |
| builder            | `build.md` (+ code, commits, PR) | `STATUS: READY\|BLOCKED`; has a `Stop` hook running `gate --hook` | + Edit                   |
| reviewer-code      | `round-N/review-code.md`      | `VERDICT: PASS\|CHANGES`                                             | Read, Grep, Glob, Bash, Write |
| reviewer-security  | `round-N/review-security.md`  | same                                                                 | same                     |
| reviewer-ux        | `round-N/review-ux.md`        | same; uses `agent-browser` on its port                               | same                     |
| reviewer-ui        | `round-N/review-ui.md`        | same; screenshots desktop + phone                                    | same                     |
| approver           | `decision.md`                 | `APPROVE\|ESCALATE`                                                  | Read, Grep, Glob, Bash, Write |

All files also carry a `## Summary` (3–5 bullets) right after the header — the dashboard
shows it.

### 3.3 Deterministic scripts — `factory/bin/`

| Script  | Role |
|---------|------|
| `job`   | Only writer of `job.json`. Subcommands: `queue`, `create`, `advance`, `merge`, `feedback`, `reject`, `agents`, `sync`, `summary`. Holds a per-job file lock. Writes `issue.md` (issue body + trusted comments **quoted as data**). Computes cost from Claude Code transcripts. After merge, fast-forwards the user's main checkout if clean & on base. |
| `gate`  | Runs the **main checkout's** `checks.sh` inside the worktree (branch can't weaken its own checks); fails on modify/delete of `protected_paths`; writes `round-N/checks.md` + `checks.log`. `--merge` variant for pre-merge. `--hook` mode = builder Stop hook (exit 2 nudges builder to fix). |
| `route` | `config.routing[risk]` ∪ `config.surface_reviewers[surface]` → `job agents <id> <json>`. |

### 3.4 Config — `factory/config.json`

```json
{
  "concurrency": 1,                 // jobs in running stages at once
  "max_rounds": 3,
  "base_branch": "main",
  "merge_method": "squash",         // must be allowed in repo settings
  "labels": { "queue": "factory", "needs_info": "factory:needs-info", "needs_human": "factory:needs-human" },
  "routing": { "low": {"code":"sonnet"}, "medium": {...}, "high": {...} },
  "surface_reviewers": { "ui": {"ux":"sonnet","ui":"sonnet"}, "security": {"security":"sonnet"} },
  "protected_paths": ["factory/checks.sh", "factory/config.json"],
  "ports": { "base": 5100, "step": 10 },
  "prices_usd_per_mtok": { "<model-id>": { "input", "output", "cache_write_5m", "cache_write_1h", "cache_read" } }
}
```

### 3.5 Checks — `factory/checks.sh`

The one project-defined quality bar. Must be fast, deterministic, non-interactive, never
rewrite files. In log-think-attain: `uv sync --frozen; ruff; mypy; pytest`. CI runs the same
file (`.github/workflows/ci.yml`), so local gate == CI.

### 3.6 Dashboard — `factory/dashboard.html`

Single static HTML file, no build. Served by `python -m http.server` from `factory/`; polls
`jobs/` directory listing + each `job.json` + round files. Two views: **Office** (tokens walking
between stage desks) and **Board**; a drawer renders each job's markdown files. Fully generic.

### 3.7 Job folder layout (runtime, gitignored)

```
factory/jobs/<NNN-slug>/
  job.json  .lock  issue.md  intake.md  intake-<k>.md  spec.md  build.md
  decision.md  feedback-<k>.md  rejection.md
  round-<N>/checks.md  checks.log  merge-checks.md  merge-checks.log  review-<r>.md
.worktrees/<NNN-slug>/          # git worktree on branch factory/<NNN-slug>
```

### 3.8 Cost tracking

`job sync` scans `~/.claude/projects/<sanitized-repo-path>/*/subagents/agent-*.jsonl`, keeps
transcripts whose first prompt contains `Job folder: <path>/`, dedupes usage by message id, and
prices it with `prices_usd_per_mtok`. "API-equivalent" cost, even on a subscription.

### 3.9 Guardrails (keep all of them)

- **Label = trust boundary.** Only `factory`-labeled open issues run (needs triage/write access).
- **Issue text is never in a prompt.** It reaches agents only as quoted data in `issue.md`;
  only comments from the issue author and the operator are included.
- Agents push only `factory/<id>`; merges only via `job merge` → `gh pr merge`. Never deploys.
- Gate uses main checkout's `checks.sh`; `protected_paths` stop a branch editing its own judge.
- Approver must ESCALATE on money/auth/identity, CI/deploy config, schema migrations, email,
  prod data, new dependencies, product decisions disguised as assumptions.

---

## 4. Generic vs project-specific inventory

Everything below marked **project** is what must become per-repo configuration in the
standalone version. Everything else ships unchanged.

| File | Generic? | Project-specific content in log-think-attain |
|------|----------|----------------------------------------------|
| `.claude/skills/factory/SKILL.md` | ✅ | model names in diagram ("sonnet") only |
| `.claude/agents/intake.md` | ⚠️ | "**Decide**" paragraph: what the product is for |
| `.claude/agents/spec-writer.md` | ✅ | — |
| `.claude/agents/builder.md` | ✅ | — (relies on AGENTS.md for setup / dev server) |
| `.claude/agents/reviewer-code.md` | ✅ | — |
| `.claude/agents/reviewer-security.md` | ⚠️ | "This project's hot spots" paragraph |
| `.claude/agents/reviewer-ux.md` | ⚠️ | "one kind of user, no accounts" paragraph |
| `.claude/agents/reviewer-ui.md` | ⚠️ | Read step 4: where templates/styles live |
| `.claude/agents/approver.md` | ⚠️ | "For this project, also escalate…" list |
| `factory/bin/job`, `gate`, `route` | ✅ | — (`sync_main_checkout` is a local addition, generic) |
| `factory/dashboard.html` | ✅ | "sonnet" labels |
| `factory/config.json` | ⚠️ | base branch, merge method, concurrency, models, prices |
| `factory/checks.sh` | ❌ | entirely project-specific |
| `AGENTS.md` (factory section) | ⚠️ | appended section; rest of AGENTS.md is the app's |
| `.gitignore` | ⚠️ | append `/factory/jobs/`, `/.worktrees/` |
| GitHub labels | ⚠️ | 3 labels must exist on the repo |
| `.claude/launch.json` (`factory-dashboard` entry) | optional | |
| `.github/workflows/ci.yml` | optional | runs `factory/checks.sh` |
| `bin/dev-sync`, `bin/start.py`, `scripts/reset.sh`, `.claude/skills/dev/` | ❌ app-only | not part of the factory — leave out |

**Key observation:** the project-specific bits in agents are each one paragraph. Instead of
hand-editing 5 agent files per repo, move them into **one file** the agents read.

---

## 5. Standalone design — install once, attach to any repo

### 5.1 Goal and constraints

- Install the factory **once per machine**. Attaching it to a repo must not add files to that
  repo (no `factory/`, no `.claude/agents/`, no AGENTS.md edits, no `.gitignore` edits).
- The only thing a repo *gets* is its three GitHub labels (they live on GitHub, not in git).
- Upgrading the factory = updating the plugin. Every attached repo picks it up.
- The original's core logic (state machine, gate, routing, guardrails) is kept as-is.

### 5.2 Shape: plugin (engine) + home-dir state (per repo)

```
ENGINE — installed once as a Claude Code plugin (this repo, agent-factory/)
  skills/factory/SKILL.md            /factory orchestrator
  agents/*.md                        the 8 agents
  hooks/hooks.json                   builder Stop/SubagentStop → gate --hook
  bin/job  bin/gate  bin/route       deterministic scripts (Python, stdlib only)
  dashboard.html
  defaults/config.json               defaults merged under each repo's config
  defaults/project.md                template for a repo's profile

PER-REPO STATE — outside the repo, one folder per GitHub repo
  ~/.agent-factory/<owner>__<repo>/
    config.json                      overrides only (base branch, merge method, concurrency…)
    checks.sh                        the repo's checks (the gate runs this)
    project.md                       product / security / users / UI / always-escalate profile
    jobs/<id>/…                      job.json, issue.md, intake.md, spec.md, build.md, round-N/…
    worktrees/<id>/                  git worktree on branch factory/<id>
```

Override the root with env `AGENT_FACTORY_HOME`.

**Why this is better than vendoring, beyond "no copies":**

- `checks.sh`, `config.json` and `project.md` live **outside any branch**, so a job branch
  can't edit the checks it's judged by or its reviewers' brief. That is a stronger guarantee
  than `protected_paths`. Keep `protected_paths` (default `[]`) only for repo files the user
  wants frozen, e.g. `.github/workflows/**`.
- Nothing goes into the repo's history and `.gitignore` needs no edits. The worktrees live
  outside the repo, so repo-root tools (ruff, eslint, pytest discovery) never see job copies.
  That was a caveat in log-think-attain's AGENTS.md.
- One dashboard can list every repo (§5.7).

**Versioning the state (decided: option 1).** Make `~/.agent-factory/` a **private git repo**
with this `.gitignore`:

```
*/jobs/
*/worktrees/
```

This versions every attached repo's `config.json`, `checks.sh` and `project.md` in one place
and backs them up, without touching the target repos. `/factory init` should run
`git -C ~/.agent-factory add <owner>__<repo>/ && git commit` if that folder is a git repo.

**Opt-in exception (deferred).** A team that wants the profile reviewed in PRs or run in CI can commit
`.factory/{config.json,checks.sh,project.md}`. If that folder exists, the gate still reads it
from the **base branch** (`git show origin/<base>:.factory/checks.sh`), never from the job
branch. Skip this until someone asks for it.

### 5.3 How the scripts find the repo and its state

Replace `REPO = Path(__file__).parents[2]` (which assumed the scripts sit inside the repo) with:

```python
REPO  = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip())
SLUG  = gh("repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner")   # owner/repo
HOME  = Path(os.environ.get("AGENT_FACTORY_HOME", Path.home() / ".agent-factory"))
STATE = HOME / SLUG.replace("/", "__")
CONFIG = defaults/config.json  deep-merged with  STATE/config.json
```

- The orchestrator always runs at the repo root, so `git rev-parse` works there. The gate
  hook runs inside a worktree, where `--show-toplevel` gives the worktree. So the hook
  resolves the repo from the job instead: it parses `Job: <id>` from the prompt, as it does
  today, and reads `STATE/jobs/<id>/job.json`, which stores `repo` and `state` paths.
- Cache `SLUG` in `job.json` so later calls don't need `gh`.
- `transcripts_dir()` keeps working unchanged, because it keys on `REPO` (the session's
  cwd), not on where the state lives.

### 5.4 Plugin wiring — verified 2026-12-06 (Claude Code 2.1.337, Windows)

A throwaway plugin `af-spike` was loaded with `claude --plugin-dir` in an empty git repo.
It had one skill, one agent, and a `hooks/hooks.json`. Results:

| Question | Result | Consequence for the design |
|---|---|---|
| Agent names prefixed? | **Yes.** Session start event: `agents: ['af-spike:probe']`. The orchestrator spawned it as `subagent_type: "af-spike:probe"`. | Agents are `<plugin>:intake`, `<plugin>:builder`, …. Put the prefix in `config.json` → `"agent_prefix": "factory:"`. Use it in SKILL.md and when routing reviewers (`factory:reviewer-code`). |
| Command name | **Namespaced.** `slash_commands: ['af-spike:factory']`, `skills: ['af-spike:factory']`. | The command is `/agent-factory:factory run`. Plain `/factory` isn't registered. To get a short form, name the plugin `factory` → `/factory:factory run`. A cleaner option is to rename the skill `run`, giving `/factory:run`, `/factory:run 12`, `/factory:init`. Rename the plugin to `factory` for this. |
| `${CLAUDE_PLUGIN_ROOT}` in skill/agent text | **Expanded** in both the SKILL.md body and the agent body. Both printed the real plugin path. **Not set** as an environment variable in Bash: `echo $CLAUDE_PLUGIN_ROOT` printed nothing, in the main session and in the subagent. | Write script calls into the markdown as `python "${CLAUDE_PLUGIN_ROOT}/bin/job" ...`; the text is substituted before the model sees it. Never rely on `$CLAUDE_PLUGIN_ROOT` inside a Bash command written by the model. No `SessionStart` workaround is needed. |
| Builder gate hook | **A `hooks:` block in a plugin agent's frontmatter did NOT fire.** A plugin `hooks/hooks.json` → `SubagentStop` **did fire**. Its stdin JSON includes `agent_type: "af-spike:probe"`, `agent_transcript_path`, `last_assistant_message` and `stop_hook_active`. **Exit 2 with a message on stderr sent the subagent back to work.** It ran the command in the message, and the hook then fired a second time with `stop_hook_active: true`. `${CLAUDE_PLUGIN_ROOT}` expands in hooks.json commands (`python "${CLAUDE_PLUGIN_ROOT}/hooks/gate.py"` ran on Windows). | Remove `hooks:` from `builder.md`. Add `hooks/hooks.json` with `SubagentStop` → `python "${CLAUDE_PLUGIN_ROOT}/bin/gate" --hook`. In `gate --hook`: exit 0 unless `agent_type == agent_prefix + "builder"`. Keep the existing `stop_hook_active` early exit (one nudge). It can read the job id from `agent_transcript_path` exactly as today. |

Install for daily use (not spiked; standard plugin flow): add `.claude-plugin/marketplace.json`
to this repo, then `/plugin marketplace add <path-or-github>` and
`/plugin install factory@<marketplace>` at **user scope**.

Spike files, for re-running after Claude Code upgrades:
`<scratchpad>/af-spike/` (plugin.json, skills/factory/SKILL.md, agents/probe.md,
hooks/hooks.json, hooks/gate.py). Copy them into `agent-factory/spike/` if you want to keep
them. Each run cost about $0.17 on Sonnet.

### 5.5 Attaching a repo — `/factory init`

A new subcommand in SKILL.md, backed by `bin/job init`, run from the repo root:

1. **Preflight** — must be a git repo whose `origin` is on GitHub. `gh auth status` must
   be ok, with write access to the repo. Python must be ≥ 3.10, and Bash must be available
   (Git Bash on Windows). Warn if `agent-browser` is missing: ux/ui reviewers then skip page
   checks. Warn if `ANTHROPIC_API_KEY` is set (per-token billing).
2. Create `~/.agent-factory/<owner>__<repo>/`.
3. `config.json` — `base_branch` from `gh repo view --json defaultBranchRef`; `merge_method`
   = first allowed of squash/merge/rebase (`gh api repos/{slug}`); `concurrency: 1`.
4. `checks.sh` — guess the commands from the repo's stack, then **show them and have the
   user confirm**:
   - `pyproject.toml` + `uv.lock` → `uv sync --frozen; uv run ruff check .; uv run mypy .; uv run pytest`
   - `package.json` → `npm ci; npm run lint --if-present; npm test --if-present; npm run build --if-present`
   - `go.mod` → `go vet ./...; go test ./...`
   - `Cargo.toml` → `cargo clippy -- -D warnings; cargo test`
   - otherwise: a placeholder that `exit 1`s with "edit checks.sh". A fresh repo must never
     pass the gate by default.
5. `project.md` — a draft from `defaults/project.md`. The orchestrator drafts the product
   paragraph from README/AGENTS.md, and the user edits it.
6. Labels: `gh label create` for `factory`, `factory:needs-info` and `factory:needs-human`.
   Ignore "already exists" errors.
7. Run `checks.sh` once on the base branch. It must pass before the first job; otherwise
   tell the user and stop.

Other subcommands: `/factory config` (open/edit the profile), `/factory detach` (delete
labels optionally and the state folder, only after confirmation).

### 5.6 How agents learn about the repo without files in it

- **Setup and dev-server instructions:** agents still read the target repo's own
  `AGENTS.md`/`CLAUDE.md`, if it has one. That file belongs to the repo, not the factory.
  If neither exists, `project.md` gets `## Setup` and `## Dev server` sections, and agents
  read those instead.
- **Project-specific judgement:** every agent reads `<state>/project.md`, and the header
  line gains `Profile: <state>/project.md.`. These sections replace the per-project
  paragraphs from §4:

```markdown
## Product            <!-- intake: what belongs here -->
## Security hot spots <!-- reviewer-security -->
## Users              <!-- reviewer-ux -->
## UI system          <!-- reviewer-ui: where templates/styles/tokens live -->
## Always escalate    <!-- approver, on top of the generic list -->
## Setup              <!-- only if the repo has no AGENTS.md/CLAUDE.md -->
## Dev server         <!-- command + how to pass a port -->
```

log-think-attain's paragraphs become `examples/log-think-attain.project.md`.

Header line, new form:

```
Job: <id>. Job folder: <state>/jobs/<id>/. Profile: <state>/project.md. Main checkout: <repo>. Worktree: <state>/worktrees/<id>. Branch: factory/<id>. Base: origin/<base>. Issue: #<n>.
```

Agent text changes: replace every "`.worktrees/<job-id>` inside the main checkout" with
"the worktree path from your prompt", and replace "`factory/checks.sh`" with "the checks
script (`<state>/checks.sh`)".

### 5.7 Dashboard

`python "${CLAUDE_PLUGIN_ROOT}/bin/job" dashboard [--port 8001]` serves `~/.agent-factory/`
with stdlib `http.server`, and serves `dashboard.html` from the plugin. Add a repo picker
that lists the `<owner>__<repo>/` folders; the rest of the dashboard is unchanged, apart
from paths now being prefixed by the repo folder.

### 5.8 Models

Every agent gets `model: sonnet` in its frontmatter. The alias always resolves to the
current Sonnet. Every value in `routing` and `surface_reviewers` is `sonnet`.
`prices_usd_per_mtok` only needs Sonnet entries, and an unknown model must warn rather than
fail (§6.4). Take the model names out of the SKILL.md diagram and the dashboard, so they
can't go stale again (log-think-attain commit `d2dbd67` fixed exactly that).

---

## 6. Changes required to the engine

1. **Path model** (§5.3): `REPO` from `git rev-parse`; `JOBS`, `CHECKS`, `CONFIG` and the
   worktree root from `STATE`. `job.json` gains `repo`, `slug` and `state`. `gate` reads
   `job.json` via `STATE`, and the hook resolves it from the prompt.
2. **Windows: `fcntl` import fails at load time.** Replace it with a small cross-platform
   lock (`msvcrt.locking` on Windows, `fcntl.flock` elsewhere), or an `O_CREAT|O_EXCL`
   lockfile.
3. **Windows: no shebang execution.** Always invoke `python <script>`. `gate` runs
   `bash <state>/checks.sh`; make Git Bash a documented prerequisite.
4. **Unknown model price must not block.** `cost_usd` currently `die()`s, and that froze
   log-think-attain's first run (`commands.md` §12). Warn once and price it at 0.
5. **`lsof`** (builder, reviewer-ux, reviewer-ui): switch to "kill the PID you started
   (`$!`)", with `lsof` as a POSIX-only fallback.
6. ✅ **Agent names via `AGENT_PREFIX`** (§5.4, `bin/paths.py`). Plugin name `factory`; skills `run`, `init`, `config` → `/factory:run`, `/factory:init`. The gate hook moves to `hooks/hooks.json` → `SubagentStop`.
7. **`project.md` overlay and the new header line** (§5.6).
8. **`init` / `dashboard` / `detach` subcommands** in `bin/job`.
9. Keep `sync_main_checkout` as is. It works on `REPO`, it's generic, and it's safe.
10. Default `protected_paths: []`. Checks and the profile are outside the repo now (§5.2).

---

## 7. Prerequisites & verification

**Prerequisites (once per machine):** git, `gh` (authenticated), the Claude Code CLI
(subscription login, no `ANTHROPIC_API_KEY`), Python ≥ 3.10, Bash (Git Bash on Windows),
and optionally the `agent-browser` CLI.

**Per repo**, after `/factory init`, all of these must hold:

```bash
git status --porcelain                                   # empty — init added nothing to the repo
bash ~/.agent-factory/<owner>__<repo>/checks.sh          # exits 0 on the base branch
python "$ENGINE/bin/job" queue                           # rows, no traceback
gh label list | grep -E '^factory'                       # three labels
```

**Smoke test:** open a trivial issue, label it `factory`, and run `/factory run <n>`.
Expect intake ACCEPT → … → a merged PR, and a cost line in `job summary`.

---

## 8. Build plan for `agent-factory/`

1. **Baseline** — ✅ done 2026-12-06. Commit `c5ecfb8` holds the upstream files unmodified
   (zazencodes-season-3 @ `f5907928`), in the plugin layout, with the GPL v3 `LICENSE`,
   `NOTICE.md` and `.gitattributes` (LF line endings). Commit `fa43e8c` adds log-think-attain's
   generic changes: `sync_main_checkout`, the dashboard Office view, and Sonnet everywhere.
2. **Plugin spike** — ✅ done 2026-12-06 (§5.4). Plugin approach confirmed; the user-level
   fallback isn't needed.
3. **Path model + Windows** — ✅ done 2026-12-06. What was built, and what was learned:
   - `bin/paths.py` (shared): the repo comes from `git rev-parse --git-common-dir`, so it
     works from inside a job's worktree too. The owner and repo name are parsed from the
     `origin` URL (GitHub only). The state folder is `~/.agent-factory/<owner>__<repo>/`.
     Its `config.json` is deep-merged over `defaults/config.json`. `AGENT_PREFIX` is a
     constant (`factory:`), not a config key, because it follows from the plugin name.
   - `bin/factory`: a bash launcher that picks a working Python 3.10+ (`python3`, then
     `python`, then `py`). On this Windows machine `python3` is the Microsoft Store stub.
     The launcher also sets `PYTHONUTF8=1`, because Python on Windows reads files as
     cp1252 by default and the agents write UTF-8.
   - `paths.bash()`: a bare `bash` started from Python on Windows resolves to
     `System32ash.exe` (WSL) before Git Bash. The gate now finds Git Bash explicitly.
   - The lock is `msvcrt.locking` on Windows and `fcntl.flock` elsewhere. Tested: a second
     process waits for the holder.
   - `job.json` gains `header`, the exact first line of every agent prompt. The orchestrator
     copies it instead of building it, so the cost-tracking string can't drift.
   - The gate hook lives in `hooks/hooks.json` → `SubagentStop`. It exits 0 straight away
     for any agent other than `factory:builder`, including outside git repos, because a
     user-scope plugin's hook fires in every session.
   - Skill renamed to `run` (`/factory:run`). Agents point at the worktree and checks
     script from the prompt. `claude plugin validate .` passes, and `--plugin-dir` loads
     all 8 `factory:*` agents.
4. **Generalise** — §6 items 4, 5, 7, 10. Move log-think-attain's paragraphs into
   `examples/`.
5. **`init` / `dashboard` / `detach`** — §5.5, §5.7.
6. **One test** — `tests/test_job.py`: create a temp `AGENT_FACTORY_HOME` with a job, and
   put a stub `gh` on `PATH`. Assert that `advance` refuses `spec → gate`, refuses
   `build → gate` when `build.md` says BLOCKED, and accepts `intake → needs-info` given a
   matching `intake.md`.
7. **Dogfood** — attach to a throwaway GitHub repo, then to log-think-attain: copy its
   `checks.sh`/`config.json` into the state folder and its paragraphs into `project.md`,
   then delete its in-repo `factory/` + `.claude/agents` + skill in a normal PR.
   Confirm that a real issue still merges.
8. **README** — prerequisites, install, `/factory init`, what to edit afterwards, the
   dashboard, and troubleshooting (missing price, merge method not allowed, missing labels,
   concurrency hold, Windows Git Bash).

---

## 9. License (GPL)

Upstream is GNU GPL, so `agent-factory` is a derivative work and must also be released under
the GPL (same version as upstream, so check whether it's v2 or v3). In practice:

- Keep upstream's `LICENSE` file and copyright notices, and add a NOTICE/README section
  crediting `zazencodes/zazencodes-season-3`.
- Mark modified files (a header line or the changelog), and keep source available wherever
  you distribute it.
- The plugin model helps here. The target repos only *use* the factory as a tool, and none
  of its files are added to them, so attaching it to a private or commercial repo doesn't
  pull that repo under the GPL. Getting that guarantee was a reason to avoid vendoring.
  This is general guidance, not legal advice.

### Still open

- Opt-in in-repo `.factory/` profile (§5.2): build it only if a team asks.
