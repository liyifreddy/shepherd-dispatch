# Changelog

## 0.1.0 (2026-12-09)

First public release.

### Added
- **Registry and launcher.** `start` / `run` by role (tool, model, effort from the config) in a tmux window,
  finds the tool's native session id and the model that answered; `ls`, `status`, `close`, `eod`;
  `--name auto` / `shepherd name` make the next name from `naming.make`.
- **Messages.** `send` pastes into a session's window and verifies the message in its own transcript
  (Claude Code jsonl, OpenCode database); long messages go as a file; `reopen` for a done session whose
  window is still open; `relay` between sessions (off by default).
- **Inbox.** One inbox file from every live session's log: status lines, request keywords, `notify` lines,
  other tools' alert files (`inbox.watch_files`); `!!` marks, `unread` / `ack`; started in the background
  by the next command; `inbox --wake` waits for a marked line; a hung inbox is replaced.
- **Resume.** `resume` reopens sessions by native id in their own directory, in checked waves with an
  optional memory gate; `up` builds today's tmux session and resumes what is still open.
- **Operator.** `op` starts the operator agent in your terminal; `eod --handover` walks a hand-over
  checklist and `op` starts the next operator from it; operator skill for Claude Code (SKILL.md) and
  OpenCode / Codex (AGENTS.md), installed with `shepherd skill install`; a Claude Code Stop hook.
- **Setup.** `op` with no config walks first-time setup with the operator; `init --defaults` writes a
  minimal config; `doctor`; config words in English, Chinese and German (`"language"`).
- Self-tests with fake claude / opencode / codex / tmux, plus one real-tmux smoke test; no model calls.

### Known limits
- Interactive sessions: Claude Code and OpenCode. Codex: headless only. Tested on Linux and WSL2; macOS untested.
- German texts are drafts.
