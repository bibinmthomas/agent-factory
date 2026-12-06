# Notice

`factory` is a modified version of the "software factory" from
[zazencodes/zazencodes-season-3](https://github.com/zazencodes/zazencodes-season-3),
directory `src/software-factory-claude-code-v2`, at commit `f5907928e6421be6957d6b82676102f0756d3ce2`.

Upstream is licensed under the GNU General Public License v3. This project is distributed
under the same license; see `LICENSE`.

## Where the upstream files went

| Upstream path | Here |
|---|---|
| `.claude/skills/factory/SKILL.md` | `skills/factory/SKILL.md` |
| `.claude/agents/*.md` | `agents/*.md` |
| `factory/bin/{job,gate,route}` | `bin/` |
| `factory/dashboard.html` | `dashboard.html` |
| `factory/config.json`, `factory/checks.sh` | `defaults/` |

The first commit in this repository ("Upstream baseline") contains those files unmodified.
Every later change is visible in `git log` / `git diff` against that commit.
