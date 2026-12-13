# Changelog

## 0.1.2 (2026-12-13)

Documentation only; no code changes.

### Changed
- READMEs (English, 中文, Deutsch): banner, before/after and six-panel feature figures; the introduction
  explains the two layers (the command line keeps the books, the operator agent reads, judges and suggests);
  new sections on why, what it does and which model to use.
- `tools/caption_image.py` and `docs/img/captions.json` write the feature captions into the figures and
  keep the README feature lists in step.

## 0.1.1 (2026-12-12)

### Added
- `naming.make.lines`: a line can have its own naming rule laid over `naming.make`; `round_wrap` lets
  the round digit wrap (`Z9`, `A0`, `A1` ...), the next letter then following the line's latest name.
- `name --release NAME` gives back a reserved name that was never started (state `released`; the row
  stays as a record, and the name is not handed out again); `doctor` lists names reserved more than
  24 hours ago.
- `start --print-name` / `name --print-name`: stdout is only the session name, one line, once it is
  real (nothing when nothing started); everything else goes to stderr. For scripts.

### Fixed
- `start --name auto` checks the prompt file before reserving a name: a missing or empty file stops it
  with the file named and exit 2, and a start that fails after reserving gives the name back.
- `resume --send` no longer gives up with "input box not seen" when a resumed tool draws its input box
  late or in a shape `send.input_re` does not match: it delivers the same way `send` does (refuses typed
  text, checks the transcript). Each send's result is printed, also for a single session.
- Operator skill: a log path written in the prompt is read only in the `prompt.log_re` form; otherwise
  pass `--log`.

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
