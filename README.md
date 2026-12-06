# agent-factory

A Claude Code plugin that turns GitHub issues into merged pull requests. Label an
issue `factory`, run `/factory:run`, and a team of agents takes it from there:

```
intake      → accept, ask the author, or reject (posted on the issue)
spec-writer → spec.md with testable acceptance criteria
builder     → commits on factory/<job>, opens a draft PR
gate        → your checks.sh; a failing build never reaches review
reviewers   → code, plus security / UX / UI when the change touches them
approver    → merge, or hand the PR to you with the exact question
```

Every step writes a file, and scripts (not the model) move each job between
stages, refusing any move the files don't justify. Install the plugin once; it
works in any GitHub repo without adding files to it.

## Requirements

- [Claude Code](https://claude.com/claude-code)
- Python 3.10+
- Bash. On Windows, [Git for Windows](https://git-scm.com/download/win) (Git Bash).
- [GitHub CLI](https://cli.github.com/), signed in (`gh auth login`), with write
  access to the repo
- Optional: `agent-browser`, so the builder and the UX/UI reviewers can look at
  pages. Without it they skip that step.

## Install

In Claude Code:

```
/plugin marketplace add bibinmthomas/agent-factory
/plugin install factory@agent-factory
```

## Attach a repo

Open Claude Code in the repo's main checkout and run `/factory:init`. It:

1. checks `gh`, your access and bash;
2. writes the repo's factory files to `~/.agent-factory/<owner>__<repo>/`;
3. asks you to confirm `checks.sh` (the tests, lint and build the gate runs) and
   a short product description;
4. creates the `factory`, `factory:needs-info` and `factory:needs-human` labels;
5. runs the checks on the base branch. They must pass before any job runs.

## Run it

```
/factory:run              work through every open issue labeled factory
/factory:run 12           run issue #12 now
/factory:run <anything>   ask about jobs, give feedback, file a feature, open the dashboard
```

A job ends **merged**, **rejected**, waiting for the issue's author
(`factory:needs-info`), or waiting for you (`factory:needs-human`, with the
question on the PR). To approve an escalated PR, merge it. To send it back, give
feedback with `/factory:run`.

Only issues labeled `factory` run, and labeling needs triage or write access,
so the label is the trust boundary. Issue text reaches agents only as quoted
data. Agents push only their own `factory/<job>` branch, and the factory never
deploys.

## Per-repo files

Nothing is written into your repo. Each attached repo has a folder in
`~/.agent-factory/` (or `$AGENT_FACTORY_HOME`):

```
config.json   overrides of defaults/config.json: base_branch, merge_method,
              concurrency, max_rounds, reviewer routing, protected_paths
checks.sh     the gate. Fast, non-interactive, never rewrites files; exit 0 = pass
project.md    notes every agent reads: product, security hot spots, users, UI
              system, always-escalate rules, setup and dev server (see examples/)
jobs/<job>/   each job's issue, intake, spec, build, reviews and decision
worktrees/    one git worktree per running job
```

Because the checks live outside the repo, a job branch can't change the checks
it's judged by. `~/.agent-factory/` is a local git repo that versions these
files (job folders and worktrees are ignored); push it somewhere private if you
want a backup.

After editing `checks.sh` or `project.md`, run `/factory:init` again: it keeps
your files and re-runs the checks on the base branch.

## Dashboard

Ask `/factory:run` for the dashboard. It serves a live board of the repo's jobs at <http://127.0.0.1:8001/>.

## Cost

Agents run on Sonnet in your Claude Code session, so on a Claude plan they use
your plan's limits. The `$` figures are API-equivalent estimates, useful for
comparing jobs. If `ANTHROPIC_API_KEY` is set, Claude Code bills that key per
token instead; `/factory:init` warns about it.

## Detach

Ask `/factory:run` to detach the repo. It deletes the repo's folder in
`~/.agent-factory/`, its job worktrees and, if you want, the labels. It refuses
while jobs are running.

## Develop

```
claude --plugin-dir /path/to/agent-factory   # load your working copy instead of the installed one
python tests/test_job.py                      # state machine test
python bin/paths.py                           # path helper self-check
claude plugin validate .
```

## License

GPL-3.0. Derived from the software factory in
[zazencodes/zazencodes-season-3](https://github.com/zazencodes/zazencodes-season-3);
see [NOTICE.md](NOTICE.md).
