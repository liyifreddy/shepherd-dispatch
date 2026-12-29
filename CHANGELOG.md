# Changelog

## 0.1.9 (2026-12-28)

### Changed
- `close` exits 3 when the session's turn could not be stopped, or when that cannot be told.
- `ls` also lists a closed session whose turn still runs: `closed · STILL RUNNING`.

### Fixed
- `close` closed the window of an OpenCode, Hermes or Codex session and left its turn running in the tool's background
  process, where it went on working and writing files. It now interrupts the turn (OpenCode: through its service,
  subagents too; Hermes: Ctrl+C; Codex: Esc), waits until nothing runs any more, and says `stopped: <id>` or `NOT STOPPED,
  the session still runs: <id>`. With `--force` also commands an OpenCode session left in the background, which would give
  it a new turn when they end; without, they are named. Claude Code ends with its window.
- Hermes: a message was reported `not-delivered`, "nothing pressed", when Hermes opened a question right after the key
  that had submitted it; sent again as told, it arrived twice. `send` now first looks whether Hermes queued or recorded
  it (`queued` / `verified`; Hermes hides its queue list while a question is open, the line it printed is still there).
  Not seen in either: `sent-unverified` and not to send it again; still in the input box: `not-delivered`, and says so.
- Hermes: a question that opened in the moment before the key got an Enter, which answered it. No key is pressed then.
- Hermes: when its record of the session stays unreadable, `send` says `sent-unverified` after about 15 seconds
  instead of waiting for all of `send.turn_wait_seconds`.

## 0.1.8 (2026-12-28)

### Changed
- Hermes: while it runs a turn, `send` and `relay` press Tab instead of Enter, so the message waits in Hermes's queue
  and is read after the turn (`queued`). Before, it went into the running turn, and Hermes could drop it when that turn was
  just ending. `send --steer` or `send.hermes_busy: "steer"` puts it into the running turn as before.
- `examples/zh/config.json`: the name suffix `hm` for Hermes, in `naming.tool_suffix` and `naming.pattern`.

### Fixed
- Hermes: when its record of the session cannot be read after a message was queued with Tab, `send` says
  `sent-unverified` and not to send it again. Before, it said `not-delivered` and "send it again".
- Hermes: the half-drawn screen at the start of a turn was read as an open question, and the message stayed unsent
  in the box. What looks like a question is now looked at again before it counts.
- `send` refused because another send runs: the note names that one's pid also when `/proc/locks` is slow to answer.
- Hermes: a message was reported `not-delivered` when Hermes's screen stood still for some seconds with the text in the
  box and took the key afterwards; and only `sent-unverified` when it was past the third in the queue it lists.
- `send`, `relay`, `resume --send` and `resume --nudge` paste only into an input box they see, for every tool.
  Before, a window that was still blank after `resume` (Hermes can take a minute) got the message all the same.
  Now they wait for the box (`send.box_wait_seconds` 30, `send.box_wait_by_tool` hermes 120, a relay at most
  `relay.wait_seconds` 20) and then refuse: `no input box seen in 30s, nothing pasted`. A window where the tool has
  exited and a shell waits is refused at once, also when the shell's prompt looks like an input box ("❯").
  With `send.input_re: ""` the box is not read and nothing is waited for, as before.
- Two sends to one session at the same time: each took the other's text for typing, pressed Enter on it, or both
  landed in one message. They now go one after the other (`send.lock_wait_seconds` 180, then refused).
- Hermes: a message sent into a running turn was reported `not-delivered` when Hermes recorded it only at the end
  of that turn. `send` now looks until the turn has ended (`send.turn_wait_seconds` 60, then `sent-unverified`), and
  says `not-delivered` only when no turn runs any more and the message is not in the record.

## 0.1.7 (2026-12-27)

### Fixed
- `usage` knows the context window of new models without a table of model names: it takes the number the
  tool itself works with. Claude Code: its auto-compact window (set by you, or the size it tuned for the
  model), which is what its own percentage is of, or the model's full window where it compacts there; read
  from its settings and caches. Codex: `model_context_window` in the session file (Codex sessions now show
  their tokens too). OpenCode: its model list, now also the one 2.x keeps in its database. **Order changed:**
  `usage.context_window` / `usage.windows` count only when the tool's number cannot be read, or when the session
  already uses more than it says (so the hint `usage` prints then works); they also take a
  wildcard for a family (`claude-opus-*`). Still unknown: no percentage, and `doctor` says once what to set.
  A window or token count that is no number ("1M", an object) counts as not read; it never stops `usage` or `doctor`.
- The hints to start `inbox --wake` (banners, Stop hook, operator skill, docs) also say how in a Claude Code
  session in Code Mode, where `run_in_background` is refused: a short timeout moves it to the background.
- `send` no longer reports `not-delivered` for a message that arrived. After the second Enter it looked only
  at the messages, not at the queue of a busy session. And a session restarted under its name could be
  registered with the id of the one closed just before, so the wrong file was checked: `send` now also looks
  in the other sessions of that name and corrects the registry; `start` never takes an id already registered.
- `ls` no longer keeps `unverified` / `<synthetic>` for a session that works: a delivery seen in it sets it
  to running with the model that answers. `<synthetic>` (lines Claude Code writes itself) is never taken for
  a model, so it no longer makes a start `unverified`. A model that really differs stays `unverified`.

### Added
- Hermes Agent (`{"tool": "hermes"}`), also the one installed on Windows, from WSL: `start` (interactive; the
  session is in the Hermes client under its shepherd name, set with `hermes sessions rename`), `resume`,
  `send` with the delivery check, `usage`, reply times, and `run` (one-shot, `hermes -z`, which approves every
  command). Sessions are read through `hermes sessions`, never from its database. Its input box has its own
  rule (hints are italic, in one colour); while Hermes asks something, `send` refuses and presses no Enter.
  A message that waits in the queue Hermes shows (after `resume` of a session cut off in a turn) is `queued`.
  Symbols a paste into a Windows program loses are written in ASCII, or the message goes by file.
- `start.remote_control` (default false): worker sessions opened by `start`, `resume` and `up` have Claude
  Code's Remote Control on, each under its own name in the Claude app. A role's own `remote_control` wins.

## 0.1.6 (2026-12-24)

### Fixed
- `send` reads the input box by the cursor (tmux `cursor_x` / `cursor_y`, or a cursor block the
  program draws itself), one rule per tool instead of a list of grey colours. An empty box keeps the
  cursor right after the prompt sign, so text before the cursor is typed. Text after it is a hint
  only when drawn as that tool draws hints: Claude Code and Codex dim (SGR 2; `\e[2m\e[39m`, as in
  "Press up to edit queued messages", stays dim), OpenCode's placeholder in its theme's muted colour
  (the colour of the "·" in the footer under the box). A busy Claude Code's grey prompt sign no
  longer hides the box, and a grey line starting with `>` under the box is not read as the box.
- Every line of the box is read, not only the one with the prompt sign: with the first line empty and
  text on the second, or the prompt sign scrolled away by a long input, the box read as empty or was
  not seen, and `send` would have submitted what someone was typing (the first also in 0.1.5 and before).
- When unsure, `send` refuses: text after the cursor drawn like normal text (a hint, or someone moved
  the cursor back over what they typed?), or text in the box while the cursor is not on it. Pasting
  into a half-typed box would send someone's words with the message, and the transcript check
  afterwards cannot notice. Normal text in near-grey themes (one-dark #abb2bf, solarized dark
  #839496) and in 256-colour greys reads as typed.
- `send.ghost_sgr` is empty by default; colours listed there count as hints only after the cursor.
- A refusal says what was in the box: `input box not empty: "<text>" · line: <the captured line, ESC
  shown as \e> · <how it was read>`, in the output and in deliveries.tsv. New `dispatch.input_box_detail`.
- Sending the same message again presses Enter on an earlier paste only when the box holds that message
  and nothing else: its whole text, or the `[Pasted text #N …]` placeholder seen right after that paste.
  Before, its id, one of its lines or any placeholder was enough, so words typed after it, or someone's
  own paste, were submitted with it. The second Enter of a resend follows the same rule, and once a
  message has arrived its text in the box no longer counts as `send`'s own.

### Changed
- `stamp` writes a status word that is not in `status.aliases` as it is and prints a warning with the
  known words (before: refused, nothing written). New `stamp --strict` refuses it (exit 2).

## 0.1.5 (2026-12-16)

### Fixed
- `skill install --force` backs the old skill up to `skill-backups/` next to the skills folder (e.g.
  `~/.claude/skill-backups/shepherd-operator.bak-<time>`), not inside it, where Claude Code loaded the
  backup as a second skill of the same name; the newest 3 are kept, and it says where the backup went.
- The "replied after its log" check follows the log a session last stamped into (`stamp --log <path>`)
  when that is not the registered one: it compares with the newer of the two, and `ls` (a line after
  the table) / `status` (on the row) say "<name> last stamped log X, not the registered Y" with the
  command to fix the registry; new `shepherd relog <name> <log>` changes it. A session writing a
  second log no longer shows as late.

### Added
- `close` of an OpenCode session also takes its tab out of OpenCode's own tab bar (its `tabs.json`;
  `SHEPHERD_OPENCODE_TABS` points elsewhere), where it stayed after the terminal was closed. Only the
  tab: the session is kept, a running OpenCode need not stop, and the old file is kept in
  `tab-backups/` in the state dir (newest 5). No tabs file, no such tab or an unreadable file: the
  close goes on and the file is left as it is.

## 0.1.4 (2026-12-16)

### Fixed
- `resume` / `up` recognise Claude Code's "Resume from summary" choice box, shown when a large session
  is resumed. Its marked line (`❯ 1. Resume from summary …`) read as a filled input box, so the session
  was reported ready and the next `send` (also `resume --send`) was refused "input box not empty". The
  box is now answered with `resume.summary_box.choose` (default `full`: the full session as-is;
  `summary`; `ask` leaves it for a human) before the session counts as resumed; a box left open or not
  taking keys is reported "not resumed: stopped at the 'resume from summary' choice box" with what to do,
  and `--send` sends nothing to it. `send` into a window showing the box says so instead of "input box
  not empty".
- `op`, while it waits for a predecessor that did not hand over, prints a line every
  `operator.handover_progress_seconds` (60): whom it waits for, for how long, and the last step in that
  operator's transcript (e.g. a command that stays in the foreground). When `operator.handover_timeout`
  runs out it says where it stopped and what to do next (the command to open it by hand).

### Added
- "Replied after its log": for each live session, the time of its last reply (to a message typed or
  pasted in) in its own transcript (Claude Code `.jsonl`, opencode database, codex rollout file) is
  compared with its log's last change. More than `inbox.reply_after_log_minutes` (5; 0 = off) later:
  `ls` / `up` / `op` / `inbox unread` / the waking `inbox --wake` print "REPLIED AFTER ITS LOG: …",
  `status` puts it on the row, and `close` does not close without `--force`. Unreadable transcripts are
  shown as "reply time unknown". Adapters have a new `last_turn()`.
- A default `prompt.footer_text`: sessions write what they report (key information, stage results,
  decisions, changes of plan, to the user or to a pasted message) into their log as they go, and stamp
  a new status line on a new decision. Language packs zh / de carry their own.
- The operator skill: check the "replied after its log" hint before forwarding, committing, handing
  over and closing; a hand-over run headless by `op` never starts a command that stays in the foreground.

### Docs
- The German README follows the English one again; the four related tools use the same German terms;
  the German feature figure is re-rendered.

## 0.1.3 (2026-12-14)

### Fixed
- `resume` recognises opencode 2.x's input box (a `┃` bar with no prompt sign, over a
  `Build · model` footer; `send.bar_chars`, `send.bar_footer_re`), so a resumed opencode session is
  reported ready instead of "input box not seen within 60s". When a box is still not recognised in
  time and `--send` was given, the message goes out the way `send` does and the line says
  `delivered (...)` with the send result; without `--send` it says the window is open.
- The resident inbox reads the registry in a helper thread (`inbox.registry_timeout`, 20 s): a read
  that does not answer (a stalled disk; seen twice on 12-13 in `registry._read`) skips the pass with
  one line in `inbox.out` and the next pass tries again, instead of the pass watchdog killing the
  inbox. The registry is read once per pass, not twice.
- When the pass watchdog does fire, it also writes one line a human can read to the inbox (how long,
  where it was stuck, where the stacks are, that the next command starts a new inbox) before exiting.
- `usage` takes each session's context window from `usage.context_window` {model regex: tokens} (new,
  checked first), `usage.windows`, then opencode's own model list (`limit.context` in
  `~/.cache/opencode/models.json`). There is no 200k default any more (`usage.default_window`, 0): an
  unknown window is shown as `unknown window` with no percentage, and a session using more tokens
  than its window is shown the same way with a note, never as over 100 %. The 80 % / 90 % hand-over
  advice is against the real window.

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
