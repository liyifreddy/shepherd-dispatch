# Closing, end of day, and resuming

> Close sessions when their work is done, see what is still running before you stop, and bring
> everything back after a reboot. Commands: `close`, `eod`, `resume`.

## One task, one session; close it when done

Sessions that stay open after their work is done cost memory, confuse the count of what is running,
and invite someone to paste the next thing into the wrong window.

```bash
shepherd close A-1118-ab001-parser-cc            # mark closed, close its window
shepherd close A-1118-ab001-parser-cc --keep-window --note "kept for questions"
```

**What `close` ends.** Claude Code runs in its window and ends with it. The others only show the turn there:

| tool | the turn runs in | how `close` stops it |
|---|---|---|
| Claude Code | the window | closing the window |
| OpenCode 2.x | its background service | asks the service to interrupt the session and the sessions of its subagents |
| Hermes | its gateway | Ctrl+C in the window, again while queued messages follow |
| Codex | its app-server daemon, when it uses one | Esc in the window |

`close` then watches until nothing has run for 3 seconds: `stopped: <id>`, or `NOT STOPPED, the session still runs:
<id>` and exit 3 after 30 seconds. `cannot tell whether <id> still runs` is exit 3 too. The row is closed either way,
and `ls` goes on showing it as `closed · STILL RUNNING` as long as its turn runs; `close` it again to try again.
Hermes and Codex need their window for this: with the window lost, `close` says what to do by hand.
A command an OpenCode session left in the background gives the session a new turn when it ends, even after the
close: without `--force` it is named and left alone, with `--force` it is ended. Commands that Hermes or Codex left
in the background are not looked at. `--keep-window` stops nothing. No session is deleted.

`close` first compares the session's last reply in its own transcript (to a message typed or pasted in)
with the last change of its log. Replied more than `inbox.reply_after_log_minutes` (5) later: it does not
close and says so; what the session said then may be missing from the log that leads and other chats
read. Ask it to add that, then close; `--force` closes anyway. `ls`, `up`, `op` and `inbox unread` print
the same hint for every session ("REPLIED AFTER ITS LOG: …"; `status` puts it on the row), so it can be
caught before a result is forwarded, committed or handed over too. Claude Code transcripts, the opencode
database and codex rollout files are read; what cannot be read is shown as "reply time unknown", never
guessed. `0` switches it off.

## The end of a log

The last section of every log says where the next session picks up: how far it got, where the
deliveries are (full paths), the next step, what to read first. It is rewritten as a whole and holds
only the current state. The next session may be another model or another tool, and it reads only this
section.

When a session's context gets long or the work enters a new phase, start a fresh session from that
section instead of continuing. Long contexts cost more and drop earlier decisions.

## End of day

```bash
shepherd eod --md
```

For the operator's own hand-over, `shepherd eod --handover` marks the registry (`handed-over` in the
note) once every step passes; `shepherd op` starts the next operator **only on that mark**, never on a
log line. So run `eod --handover` first and write the hand-over status line after it.

prints four lists:

1. live sessions and their state;
2. tmux windows that are not in the registry;
3. background wait loops (`until ... sleep`, `while ... sleep`, `watch -n`, long `sleep`) - nobody
   registered them, so stop them or keep them on purpose;
4. work not delivered yet.

A polling loop that nobody stops keeps running after the machine it watches is gone. Agents do not
set themselves timers to "check every 15 minutes": a session does not wake up by itself.

## Resume after a reboot

After a reboot tmux is empty, but every session's transcript is still on disk, and the registry knows
each session's native id and working directory.

```bash
shepherd resume --all-live              # every session not done / closed / failed
shepherd resume A-1118-ab001-parser-cc B-1118-ab002-docs-cc
shepherd resume --all-live --nudge      # then type a short "read your log and continue" into each
shepherd resume --all-live -n           # show the commands only
```

For each session:

- it uses the **native id from the registry** (`claude --resume <id>`, `opencode --session <id>`);
  if `start` never verified the id, it searches the session files once more, the same way `start` does;
  still nothing → the session is listed as not resumed. It never guesses an id. The name must match
  as a whole word (`You are w1` never matches `You are w10`), and `--dry-run` writes nothing to the
  registry. If the session file for the id is gone, the session is skipped and listed.
- it opens a new window in the session's **own working directory**. Claude Code stores sessions per
  directory, so resuming from another directory does not find them.
- it removes the variables in `env_unset` - by default `CLAUDECODE`, `CLAUDE_CODE_*` and `VSCODE_*`.
  The first two make the agent think it runs inside another agent. `VSCODE_*` comes in when you run
  shepherd from an editor's terminal: the agent would talk to that editor's IPC socket and git
  password helper, which are gone after a reboot, and the tmux server keeps these variables for every
  window it opens later. The tmux server itself is also started without them.
- many in one command: `shepherd resume A B C …` or `--from-file names.txt` (one name per line).
  First `resume.gate_cmd` runs once for the whole batch (a memory admission, e.g. `dingo-pack run --heavy
  --mem {mem} -- true`; `{mem}` = n × `resume.mem_per_session`); if it says no, nothing is resumed (exit
  5). Then the sessions open in waves of `resume.parallel` (default 4, `--parallel`), `resume.gap_seconds`
  (default 3, `--gap`) apart; each wave is checked (its windows show the tool's input box within
  `resume.verify_seconds`) before the next. A window that exits at once is "not resumed". A large
  Claude Code session first shows a choice box ("Resume from summary (instant, recommended)" / "Resume
  full session as-is"); its marked line looks like a filled input box, so it used to pass as ready and
  the next `send` was refused. Now the box is recognised (`resume.summary_box`) and answered with
  `choose` (default `full`; `summary`; `ask` leaves it), and only then is the session reported
  "resumed … picked …". A box left open, or one that takes no keys, is "not resumed: stopped at the
  'resume from summary' choice box" with what to do; `--send` sends nothing to it. `--send FILE`
  sends the same message to each opened window the same way `shepherd send` does (when its input box
  was not there in time, send waits for it once more, then refuses; it also refuses typed text and checks the
  transcript), and prints each result. At the end one table:
  name · resumed / not resumed · window · why. `--max N` still caps one call (`resume.max_batch`, 0 = all).
- before a window opens, its log is marked as read to the current end (with the fingerprints of its
  status lines): the status lines written before the resume (the old `done` line) do not come into the
  inbox again; only what the session writes after the resume does.
- it skips sessions whose window is still open (`--force` opens another one).

`--nudge` types `resume.nudge` into each window after `resume.nudge_wait` seconds - by default "You
were restarted. Read the last section of your log ... then continue". Leave it off for sessions that
are waiting for an answer; they do not need to be disturbed. Use `send` if you need confirmation that
a message arrived.

Exit codes: `0` all resumed · `2` bad input · `3` some not resumed now (window still open, over
`max_batch`, input box not recognised and no `--send`, `--send` not verified; listed on stderr) · `4` some **cannot** be resumed
· `5` the memory gate said no · `1` tmux failed or a window exited at once.

### Sessions that cannot be resumed are listed first

A session without a native id, or whose id its tool no longer knows, cannot come back after a reboot;
its context is lost. That is an incident, not a detail, so `resume` and `up` print the list **first**,
before anything else, and exit `4`:

```
CANNOT RESUME 1 registered session(s):
  - B-1201-ab007-import-oc · opencode · no native id registered, none found · look in opencode database
    ~/.local/share/opencode/opencode.db: session_v2 / session_message, first user message starting
    'You are B-1201-ab007-import-oc'; then `shepherd backfill B-1201-ab007-import-oc`
```

While a live session has no usable id, `ls`, `status`, `up` and `op` print `resume.cannot_ls_banner`
("n registered session(s) cannot be resumed after a reboot (…)") as their first line - before a
reboot, when it can still be fixed. Wording: `resume.cannot_banner`, `resume.cannot_ls_banner`.

### `shepherd backfill [-n] [name ...]`

Fills in missing native ids from the tools' own stores - Claude Code: the session files of the
session's working directory; opencode: its database (2.x tables `session_v2` / `session_message`,
older `part` / `message`) - by the session's first line (`prompt.first_line`, and its short form up to
the name for older prompts), created after the row was registered. `-n` only lists; without it the ids
are written (note `native id backfilled <time>`; `starting` / `unverified` rows become `running`). With
names it also checks rows that have an id. Several matches: the newest in the session's own working
directory is taken and the count is printed. Exit `3` while any row is still not found.

opencode 2.x keeps sessions in `session_v2` / `session_message` (older versions: `part` / `message`);
shepherd reads both. `opencode --session <id>` creates an empty session for an unknown id, so `resume`
checks the id is in the database first.

### tmux that does not answer

Every tmux call has `tmux.timeout` seconds (default 10). A tmux server spinning at 100% CPU answers
nothing; instead of hanging with it, the command ends with exit `1` and `tmux.hung_msg` ("tmux server
not answering (pid N) …"): kill that pid, then `shepherd up` rebuilds the session. The inbox loop keeps
scanning logs meanwhile.

## A process guard

If you run agents under a memory guard, put it in `launcher_prefix`; `start` and `resume` both use it:

```json
{"launcher_prefix": ["dingo-pack", "session", "--name", "{name}", "--max", "8G", "--"]}
```
