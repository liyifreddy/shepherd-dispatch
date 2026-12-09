# Shift change: the desk

The desk hands over once a day (the owner says "end of shift") and when its context passes ~60-80 %.
`shepherd eod --handover` walks this list, does the steps marked *(auto)* and stops at the first gap;
run it again until it says handed over. `-n` only checks.

## End of shift, in this order

1. **Close what is delivered.** `shepherd status`; each session whose log says delivered and whose
   work is committed: check the input box is empty, `shepherd close <name>`, then add a closing line to
   its log with the command that resumes it (`claude --resume <id>`). Sessions that run overnight stay;
   the page says why.
2. **Register.** `sessions.md` (no row left saying running for a closed session), the request numbers
   received per lead, today's lessons: each lesson goes into the procedure file it belongs to, or to
   that line's lead. The desk registers and points; it does not change rules.
3. **Archive.** `sessions.md` keeps open rows and rows touched in the last two days; the rest moves to
   `logs/ops/archive_<date>.md` with the header copied. Rows still saying running whose window is
   long gone move with a note "not closed at archive time" - never an invented "closed".
   `eod --handover` writes a draft of registry rows to move *(auto, check it)*.
4. **Commit** `sessions.md`, the archive and the files named in requests, through the commit queue.
5. **Hand-over page** `logs/ops/handover_<name>.md`, tmux session and `shepherd attach` first:
   - done today: each numbered request and what came of it;
   - open, and who it waits for: live sessions with their next step (copied from their logs, with the
     line), paid machines and their shutdown times, uncommitted files, background waits (pid);
   - first things for the next desk;
   - lessons, and which commit they went into.
6. **Next launch prompt** from `templates/launch-operator.md` *(auto: `eod --handover` fills it, writes
   `launch_after_<name>.md`, backs up the config and points `operator.prompt_file` at it)*.
7. **Status line** `[status HH:MM] handed over · <one line>` at the end of the log, then
   `shepherd eod --handover` once more: it checks the prompt is there, the config points at it and which
   name `shepherd op` will start, and only then marks the desk handed over *(auto)*.

## Start of shift

The owner types only `shepherd op` in their terminal.
- Last desk handed over → the next one starts from the filled prompt; the terminal says where the
  hand-over page is.
- Last desk did not hand over → still running: `op` prints a request to paste into it, then the owner
  runs `shepherd op` again; gone: `op` resumes it headless with the request, waits up to 20 minutes
  for its hand-over line, then starts the next one. Timeout or failure: it stops and says why.

The new desk, always in this order: read the page → `shepherd up` → inbox in the background
(`shepherd inbox --wake`) and the waits from the page → read the inbox from where the last desk
stopped → memory gate status → first report: tmux session, then each open item with its state now.

## After a reboot (the desk or the machine)

Background jobs are gone: first the inbox and the waits again, then read what came in meanwhile,
then `shepherd up` (`shepherd resume -n --all-live` first to see what it would resume).

## Fallback

If shepherd misbehaves (a start it cannot verify twice in a row, a message reported delivered that is
not in the receiver's transcript, an inbox line missed, a resume that opened the wrong session): note it
with date, command, what happened and what you did, and do that step by hand until it is fixed.
