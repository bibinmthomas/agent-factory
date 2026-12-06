---
name: init
description: Attach the software factory to the current GitHub repo. Use when the user types /factory:init, or when /factory:run says the repo isn't attached. Writes the repo's factory config, checks and profile outside the repo and creates the factory labels.
---

# Attach this repo to the factory

`<f>` means `bash "${CLAUDE_PLUGIN_ROOT}/bin/factory"`. Type it out in full in
every Bash command; `$CLAUDE_PLUGIN_ROOT` is not set in your shell. Run it from
the repo's main checkout.

Nothing is written into the repo. The factory keeps this repo's files in its
state folder, `~/.agent-factory/<owner>__<repo>/` (or under
`$AGENT_FACTORY_HOME`):

```
config.json   overrides of the plugin's defaults (base branch, merge method, concurrency…)
checks.sh     the repo's checks; the gate runs it on every build round
project.md    notes on the repo that every agent reads
```

`~/.agent-factory/` is a local git repo that versions these files (job
folders and worktrees are ignored). Pushing it anywhere is up to the user.

## Steps

1. Run `<f> job init`. It checks `gh` sign-in, write access and bash, warns
   about anything missing, then writes whichever of the three files don't exist
   yet and creates the labels. It never overwrites a file, so it's safe to
   run again. If it stops with an error, tell the user what it says and stop.
2. **checks.sh.** `job init` prints it. Show it to the user and say where it
   came from: a guess from the repo's stack, or a placeholder that fails on
   purpose. Look at the repo (README, `AGENTS.md`/`CLAUDE.md`, CI workflows,
   `package.json` scripts, `pyproject.toml`) and suggest the commands its CI
   or docs actually use. It must be fast, never prompt, and never rewrite
   files: no `--fix`, no formatters in write mode. **Ask the user to confirm or
   edit it**; write their version to the state folder's `checks.sh`.
3. **project.md.** Draft the `## Product` section from the README and
   `AGENTS.md`/`CLAUDE.md` in two or three sentences: what the project is for.
   List something as out of scope only when the repo says so in words; never
   infer an exclusion from what the project doesn't do yet, because intake
   rejects every issue that crosses it. Fill in other sections only where the repo
   states the answer plainly. Show the user the draft and ask them to correct
   it; save their version. Empty sections are fine.
4. Run `<f> job verify`. It runs `checks.sh` on a fresh checkout of the base
   branch. It must print `VERIFY: PASS`. If it fails, show the user the
   output, and fix `checks.sh` with them (step 2) or stop: the base branch
   has to pass before any job runs.
5. Tell the user it's attached: label an issue `factory` and run
   `/factory:run`. Mention `<f> job dashboard` for the live board.

When the user later wants to change the checks or the profile, edit those
files in the state folder and run `<f> job verify` again.
