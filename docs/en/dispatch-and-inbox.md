# Handing out work and collecting what comes back

> Cards, the one list of open work, delivering a message and checking it arrived, status lines, the
> inbox, and reviewing a delivery. Commands: `send`, `inbox`, `status`, `check`.

## No card, no work

A sentence in chat ("fix that thing") is forgotten in three days, and nobody can tell whether it is done.
A card is the basis for review, for hand-over, and for checking the work was not done before.

```markdown
# Card <id> · <title>
Done before? <which card or doc said what; what is new here>
> For: <role / tool> · Read first: <file · section (how)> · Write only: <paths> · Do not: <...>

## Why
Which question this answers; which decision each possible outcome changes.
## What
Steps; for each: draft first and wait, or do directly.
## Done when
Checkable conditions. Outcomes written in advance: worked · did not work · blocked by something else ·
fits none of these. Check that the condition can be met at all before writing it.
## Deliver
What, where, who reviews. Stop and report when: <...>.
```

Stop conditions every card shares: a change outside the list; touching someone else's files, sessions
or shared config; spending money or scarce resources beyond what is already granted; publishing;
conditions that contradict each other.

## One list of open work

The costliest mistake is not doing something wrong, it is a decided thing that never made it onto a
list. Keep one table:

```markdown
| id | item | who / card | state | next / waiting for |
|----|------|------------|-------|--------------------|
```

- Add a row **the moment** something appears: a decision, a to-do, work handed over from another line.
- Before answering the human, scan the `doing` and `waiting` rows.
- Start and end of day: go through all rows.
- A row never disappears. It ends as `done` or `dropped` (with the reason and who said so).

## Deliver a message and check it arrived

Pasting into a tmux window can fail quietly: the session was busy, the text sits in the input box,
a character got lost. Delivery and verification are one step:

```bash
shepherd send A-1118-ab001-parser-cc --file reply-3.md
shepherd send A-1118-ab001-parser-cc --text "Use the fixtures in tests/data, not the live API."
```

`send` pastes under a header `[sender -> to · #id]`, then looks for `#id` in the session's own
transcript; if it is still in the input box it presses Enter once more; if it still has not arrived it
exits 3 ("use another channel"). It does not keep pressing Enter or Escape. Every attempt is one line in
`<state_dir>/deliveries.tsv`. `send -n` is a rehearsal: it prints the full text with its header, the
target window, the input box as it is now and the id it would look for, and pastes nothing.
A session that is busy does not take the message in yet: Claude Code shows it as "Queued" and writes
it to its queue (opencode: its pending table). `send` counts that as sent, result `queued` (exit 0):
the session reads it when its turn ends; do not send it again.
The input box is read with colours (`capture-pane -e`) and the cursor: text before the cursor is typed;
text after it is a hint only when drawn as the tool draws hints (Claude Code, Codex: dim; opencode: its
placeholder in the footer's muted colour; Hermes: italic, in one colour; `send.ghost_sgr` adds colours). Anything unclear is refused.
Without an input box on screen `send` waits for one (30 s, Hermes 120 s), then refuses; into a shell it never pastes.
Details: [`../dispatch.md`](../dispatch.md).

A reply starts with a header naming the receiver, and ends with "If you are not <name>, answer only
'wrong window' and do nothing else." Pasting into the wrong window happens; this lets the session say so.

Sessions do not message each other directly. If A needs B to know something, A writes it into its log
and it is delivered from there: by a person with one `send`, or - if you switch on `relay` - by
`inbox`, from a `RELAY -> <name>` block (off by default; only to live registered sessions, each block once).

## Status lines

Each session keeps **one** status line at the end of its log and rewrites it when the state changes:

```text
[status 14:05] done · parser handles empty files; tests green; branch ready
```

Fixed states: `running · waiting · done · stuck · closed`. Any wording you like maps onto them in
`status.aliases` (a Chinese set is in `examples/zh/config.json`). A line must say what is happening,
when it should finish, and who needs to decide what. `stuck` and `waiting` always say on what.

Also recognised: a leading `- `, `Status: done · …`, `[status] done · …` without a time. The inbox
compares each log's last status line with the one it saw before, so a status line rewritten in place
near the top of the log is still reported. A line already taken in (session + line text, which
carries its status time) is never taken in again, also when a deleted or edited line makes the log
shorter and it is read from the top again. `done` / `stuck` lines and keyword lines are marked `!!`;
`shepherd inbox --wake` exits on the first of them (run it as an operator agent's background job).

```bash
shepherd status -v     # read every live session's last line into the registry
shepherd check --log notes/ab001.md
```

## The inbox

```bash
shepherd inbox            # keeps running; --once for one pass
```

It scans the logs of the sessions **in the registry** that are not closed - no hard-coded file
patterns, so a session with a new kind of name is not missed. New status lines, "stuck", requests for
the clerk and your own keywords are appended to `<state_dir>/inbox.md`. A live session without a log
is listed too.

When a session is due and there is no evidence it finished, treat it as a problem and look now -
not "a bit later".

A looping inbox writes `<state_dir>/inbox_heartbeat.json` on every pass. If it is missing, older than
three intervals, its process is gone, or it exited on `--wake`, then `ls`, `status`, `eod`, `up` and `op`
print `inbox.dead_banner` as their first line, so a background inbox that died is seen the next time
anyone runs shepherd. Off with `inbox.warn_dead: false`.

### Unread and acked

Every marked (`!!`) line carries a short id, e.g. `- [ ] 14:05 !! w1: [status 14:05] done · card 7 #k3x9a`.
`shepherd inbox unread` lists every marked line not ticked yet (all of them, never cut), then
`unread N`. `shepherd inbox ack <id ...>` ticks lines (`- [x]`); `--all-before HH:MM` ticks every unread
line written before that time. When `inbox --wake` exits it prints all unread lines, not only the new
one. While any are unread, `ls`, `status`, `up` and `op` print `inbox.unread_banner` as their first line,
and `eod --handover` stops before step 1 and lists them. Wording: `inbox.unread_banner`,
`inbox.unread_footer`. `unread` and `ack` read the file once (linear time).

The inbox file gets a `## YYYY-MM-DD` heading per day. Once a day the looping inbox moves lines older
than `inbox.archive_days` days (default 2; lines from before the first heading count as old) to
`inbox.archive_dir` (`<state_dir>/inbox-archive/<date>.md`), except marked lines not acked yet, so the
file stays small. `shepherd inbox rotate` does it now; `archive_days: 0` never moves anything.

## What shepherd keeps for you

Things people forgot or got wrong by hand in daily use, now done by the tool:

- **The inbox runs by itself.** When no looping inbox is running (never started, killed, machine
  rebooted), the next shepherd command - `op`, `up`, `ls`, `status`, anything but `inbox`, `init`,
  `stamp`, `notify`, `check` - starts one in the background, alone (`inbox.lock`; output in
  `<state_dir>/inbox.out`), and says so on stderr. Commands run inside a session shepherd started do
  not, so the inbox never lives inside a worker. Off: `inbox.autostart: false` or
  `SHEPHERD_INBOX_AUTOSTART=0`.
- **`inbox --wake` only watches.** With the resident inbox running, `shepherd inbox --wake` scans
  nothing and writes no heartbeat; it waits for a new marked line in the inbox file and exits. A line
  marked while nobody watched wakes the next `--wake` at once (`<state_dir>/wake_offset.json`).
  Run it only as a background job the agent is woken by, never with a trailing `&` in a shell: the exit then
  wakes nobody. In Claude Code: a Bash call with `run_in_background`; in a Code Mode session, which
  refuses that, ``await $`shepherd inbox --wake`.timeout(3000)`` (moves to the background after 3 s).
- **The waker is registered.** While `inbox --wake` waits it keeps `<state_dir>/waker.json` (pid, time)
  and removes it when it exits; its last line is the re-arm command (`inbox.rearm_line`). While an operator
  is registered and no waker waits, every shepherd command run outside a worker session prints
  `inbox.no_waker_banner` first (`inbox.warn_no_waker: false` turns it off). For a Claude Code operator,
  `shepherd hook stop` is a Stop hook: in the operator (`$SHEPHERD_ROLE` is `operator.role` AND
  `$SHEPHERD_NAME` is an open operator in the registry; `shepherd op` sets both; the role with no name
  at all also counts, for operators started by an older `op`) while no waker waits, it blocks the end of the turn with `inbox.stop_hook_msg`; anywhere else, on any error, or
  after `inbox.stop_hook_max_blocks` blocks in a row it lets go. `inbox.stop_hook: false` turns it off.
  `shepherd hook snippet` prints the settings.json entry; `shepherd doctor` says whether it is installed.
  Only the operator keeps a waker: `inbox --wake` in a worker session prints `inbox.not_operator_waker`
  and exits 0 without touching the waiting one.
- **A session never inherits who it is.** `start` and `resume` put `SHEPHERD_ROLE=<its role>` (unset
  when it has none) and `SHEPHERD_NAME=<its name>` on the session's own command line, over whatever the
  shell or the tmux server had; the tmux server is started without either, and `up` drops both from the
  server's global environment (`tmux set-environment -g -u`), so a server started from the operator's
  shell does not hand the operator's role to every window it opens later.
- **A hung inbox does not block anybody.** Reading the registry takes no lock (every write goes to a temporary file that replaces it in one rename). A write (`start`, `close`, `send`, ...) waits for the lock at most `registry.lock_timeout` seconds (15), then says "lock held by pid X (what it is) for N s" and exits 5; the inbox file lock waits the same. In each inbox pass every log is read in a helper thread with `inbox.log_timeout` seconds (5; no answer: skipped this pass, one line noted, tried again next pass), logs left after `inbox.pass_budget` seconds (60) wait for the next pass, and a pass not done after `inbox.pass_timeout` seconds (150) writes every thread's Python stack to `inbox.out` and exits (evidence kept, locks let go). A resident inbox whose heartbeat is past the grace, whose process is there and which still holds `inbox.lock` is hung: the next shepherd command (or one that finds it holding a lock it waits for) stops it, TERM then KILL, and starts a new one; one that still does not die (stuck in the kernel, state D) gets the lock files it holds renamed to `*.stuck-<pid>-<time>`, and `ls` / `status` / `up` / `op` print `inbox.bypass_banner` first while it lives. By hand: `shepherd inbox restart`.
- **Everything that needs a person wakes.** Marked `!!`: status lines whose state is in
  `inbox.attention_states` (default `done`, `waiting`, `stuck` - so any word mapped to `waiting` in
  `status.aliases`), lines with one of `inbox.keywords`, and `notify` lines. The operator's own log
  never wakes it.
- **Shared logs.** When several live sessions write one log, a line counts for a session only if it
  carries the session's full name or its short id (the `naming.short_group` group of
  `naming.pattern`, e.g. `B` → only ids of 2+ characters; `B2` is not `B`). `start` warns when the log
  is already someone else's; one log per session is still better.
- **Long messages become a file.** A `send` longer than `send.max_bytes` is stored in
  `send.spill_dir` (default `<state_dir>/msgs/<name>_<time>.md`) and only `send.spill_text` is pasted
  ("Please read <file> (N bytes, from <sender>)."), verified as usual. With `--file` the file itself
  is pointed at. `send.spill: false` refuses instead.
- **Real times.** `shepherd stamp done · tests green` prints a status line in the `status.stamp` format
  with the clock's time (`--log L` also appends it; `status.timezone` for another zone). A word that is
  not in `status.aliases` is written as it is, with a warning that lists the known words; `--strict`
  refuses it (exit 2, nothing written). In a shared log
  it uses `status.stamp_shared`, which carries the name. `shepherd notify "done, please review"` puts a
  marked line straight into the inbox under the session's name (`$SHEPHERD_NAME`, set by `start` and
  `resume`; else `--from`).

## Reviewing a delivery

A session saying "done" is its opinion, not evidence. An exit code 0 does not mean the result file has
content.

1. Look only at what was handed in, as the receiver would: can you find, read and use it?
2. Every number that goes into a conclusion has a second source.
3. Every automatic check was fed a broken input once and went red; a green check says how many items
   it looked at.
4. Nothing was written outside the card's paths; each "done when" has a result.
5. Conclusions do not go further than the evidence.

Spot-check a few claims against the original (right / drifted / wrong / could not find - and where you
looked); spend the effort where errors are likely and costly. Before an independent check, write down
what reviewer and author share (same prompt, same data, same definition) and pick a check that cuts
the shared thing. If it cannot be cut, say so. The verdict is one of: usable · usable after fixes ·
rejected. A failed review gets a fix instruction to the author; the lead does not fix it.


**Other tools' alert files (`inbox.watch_files`).** Each item `{"path": ..., "source": "watchdog", "mark": true}`. Every pass the inbox reads the new whole lines and writes them as `<source>: <line>`, marked by default (wakes `--wake`). A missing file is skipped; a file that got shorter (truncated, rotated) is read from the top, lines already taken in are skipped by fingerprint. Reads run in a helper thread; after `inbox.watch_timeout` seconds the file is skipped for that pass, and nothing under /proc is read, so a disk in trouble never stalls the inbox. While such a line is unread, `ls` / `status` / `up` / `op` print `inbox.alert_banner` (the newest one) before the unread count. Empty by default.

## Its own message left in the input box

`send` refuses when the target's input box holds text (`input box not empty`): someone may be typing.
One exception: the box holds this very message and nothing else, pasted by an earlier `send` whose Enter
was lost (`<state_dir>/last_paste.json` keeps the last pasted body, its id and lines per target, and the
`[Pasted text #N …]` placeholder the tool drew for it). Then nothing is pasted again: `send` presses
Enter and verifies by the earlier id (note "already in the input box"). Words before or after it, another
placeholder number, or only a part of the message in sight: refused as usual, with the box line quoted.

## One waker at a time

`shepherd inbox --wake` takes `<state_dir>/waker.lock` first. A waker already waiting on the same
config (the lock holder, `waker.json`'s pid, or one found under /proc, e.g. started earlier with `&`)
gets SIGUSR1, prints `inbox.waker_gone_line` ("replaced by a newer inbox --wake; nothing to do, do not
re-arm") and exits 0; KILL after 5 s. While more than one waits, `ls` and `status` print
`inbox.many_wakers_banner` ("N inbox --wake are waiting …") first. Run it only as a background job
(see above), never with `&`.
