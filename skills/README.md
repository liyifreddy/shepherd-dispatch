# Skills

`operator/` is the skill for the **operator**: the code agent that runs shepherd for you
(starts, messages, relays, watches, resumes, hands over). One text, two shells:

| tool | file | install |
|---|---|---|
| Claude Code | `operator/SKILL.md` | `mkdir -p ~/.claude/skills/shepherd-operator && cp skills/operator/SKILL.md ~/.claude/skills/shepherd-operator/` (or into `<project>/.claude/skills/`) |
| OpenCode | `operator/AGENTS.md` | append it to the `AGENTS.md` in the operator's working directory (`operator.cwd`) or `~/.config/opencode/AGENTS.md` |
| Codex | `operator/AGENTS.md` | append it to the `AGENTS.md` in the operator's working directory or `~/.codex/AGENTS.md` |

`shepherd doctor` reports whether the Claude Code skill is installed. `shepherd up` tells the operator
where the skill is in its launch prompt, so it also works uninstalled.

The operator to use is set in the config: `roles.operator` (tool, model, effort) and the `operator`
section (name, working directory, log, hand-over folder, launch prompt or `prompt_file`).

Your own words (a Chinese set: [`../examples/zh/operator-skill.md`](../examples/zh/operator-skill.md)):
keep the skill as is and add a short glossary next to it; the config carries the status words and
request keywords the inbox reacts to.
