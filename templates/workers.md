# Worker types: how each tool joins

shepherd starts tools through adapters (`shepherd/adapters.py`); model names live only in config.
Roles map to tool + model + effort:

```json
{"roles": {
  "lead-code": {"tool": "claude",   "model": "<strong model>", "effort": "medium"},
  "worker":    {"tool": "claude",   "model": "<mid model>",    "effort": "medium"},
  "bulk":      {"tool": "opencode", "model": "<provider/cheap model>"},
  "review":    {"tool": "codex",    "model": "<model>"}
}}
```

| tool | how it starts | good for | limits |
|---|---|---|---|
| Claude Code | `shepherd start --role worker …` in a tmux window; native id found in its jsonl transcript; `send` verifies there | judgment, writing the real files, hard code, deep reading | most expensive quota; keep bulk image reading small and sequential |
| OpenCode (any provider/model) | same, `tool: opencode`; transcript read from its database | bulk read-only work: counting, scanning, summarising long documents, first drafts | slower; give it no deploy or launch work; its judgments on stronger models' work need a second check; background sessions may keep running after the window closes, check before closing |
| Codex | headless today (`shepherd run`), interactive via the adapter interface | code review, reading repos, second opinion, final wording in English | its background server keeps memory; close it when no Codex session is live; resume is `codex resume <id>` |
| Browser research agents (e.g. Hermes) and other tools with no tmux form | **not started by shepherd**: the human or operator pastes the card into the tool; register the name by hand (`<name>-<tool>`) so the inbox still lists its log | unattended web research, reading many papers, collecting | **no context at all**: the card carries background, ids, the questions, full output paths and working dir; describe the problem rather than hard-coding search keywords; check earlier research first |
| sub-agents inside a session | the session spawns them | short parallel read-only jobs | count memory; never parallel image-heavy reading |

Rule of thumb: strong models judge and review; cheap models carry messages, patrol and do bulk work;
results from cheap models get spot-checked against the source. Put the tool in the session name's
suffix so quota can be counted afterwards.

A new tool: subclass `shepherd.adapters.Adapter` (command line, how to find the native id, how to
read the transcript) and point `"adapters": {"mytool": {"class": "module:Class"}}` at it.
