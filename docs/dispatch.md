# send · inbox · relay

## `shepherd send N (--file F | --text T) [--from A] [--verify s]`

1. Looks `N` up in the registry. Refused (exit 2, nothing pasted) when `N` is not registered,
   `closed` / `failed`, `done` with its tmux window gone (the note says `shepherd resume N`), has no tmux window (headless run), or the message is
   outside `send.min_bytes`–`send.max_bytes`. Also refused, with nothing pasted and no key
   pressed, when the input box is not empty (`refused · input box not empty`): the last pane
   line matching `send.input_re` is read as the input box, and text there (someone typing)
   would otherwise be submitted together with the message.
   No input box on screen: waits for it `send.box_wait_seconds` (30; `send.box_wait_by_tool`: hermes 120), then
   refused (`no input box seen in …`). A window where the tool has exited and a shell waits is refused at once
   (read from the processes of its terminal, not from the prompt). Sends to one session take a lock in
   `<state_dir>/send_locks/` and go one after the other; the second waits `send.lock_wait_seconds` (180), then it is
   refused. For a relay each of these waits is at most `relay.wait_seconds` (20): the inbox stands still meanwhile.
   `done` with the window still open (tmux window there, a pane not dead) is sent to: `done` only
   means one step was handed in. After a delivery the row goes back to `running`, note
   `done -> running (<sender> reopened)`. `shepherd reopen N` does the same in the registry
   without pasting. `status` writes `done` with the note `done by the log's last line`; `ls` and
   `status` show such a row as `done · window open`.
2. Puts the header `send.header` (`[{sender} -> {to} · #{id}]`) on top. `{id}` is 8 hex
   characters, new for every message.
3. `tmux load-buffer` + `paste-buffer -p` (bracketed paste, so newlines do not submit early),
   waits `send.enter_delay`, presses Enter. If the input box still holds text after another
   `send.enter_delay` (the Enter was lost), presses Enter once more; the note says
   `needed a second Enter`.
4. Waits up to `send.verify_seconds` for `#id` to show up as a user message in the session's
   own transcript: Claude Code `~/.claude/projects/<cwd>/<native_id>.jsonl`, OpenCode
   `opencode.db` (2.x: `session_message`; older: `part`), Hermes `hermes sessions export`. Other tools return "cannot read" →
   result `sent-unverified` (exit 0).
5. Not there, but queued (the session is busy and reads it when its turn ends): Claude Code's
   `queue-operation` enqueue line or `queued_command` attachment, opencode's `session_pending` /
   `session_inbox`, or the id on screen next to a line matching `send.queued_re` ("Queued") →
   result `queued`, exit 0, no further key pressed.
   Hermes: while a turn runs, step 3 presses Tab, not Enter, and the message waits in Hermes's queue (`queued`);
   `--steer` / `send.hermes_busy: "steer"` press Enter and put it into the turn. A message sent into a running turn may be recorded only when that turn ends. `send` looks until no
   turn runs any more (then `not-delivered`: Hermes can drop a message that comes in just as a turn ends), at most
   `send.turn_wait_seconds` (60; then `sent-unverified`, exit 0). A record that cannot be read for 15 seconds, or a
   question that Hermes opened after the key while the message is seen nowhere: `sent-unverified` at once.
6. Otherwise looks at the last `send.pane_lines` non-empty lines of the pane. If the id is
   still in the input box, presses Enter **once** more and waits again. Otherwise, or if it
   still does not arrive: `not-delivered`, exit 3, "use another channel". It never keeps pressing.

Every call, refused or not, appends one line to `<state_dir>/deliveries.tsv`:
`time sender to bytes id result via note` (`result`: verified · queued · sent-unverified ·
not-delivered · refused · failed; `via`: direct · relay).

## `shepherd inbox [--once] [--interval s] [--from-start]`

Each pass reads only the sessions the registry lists as live (`starting unverified running
waiting stuck`) and only the bytes appended since the last pass (offsets in
`<state_dir>/inbox_state.json`; a log seen for the first time, also one that appears later, is
read from the top, so nothing a session wrote before the first pass is lost; `--from-start` rereads
every log once; a half-written last line waits for the next pass). A line goes to the inbox when it matches
`status.line_re` or contains one of `inbox.keywords` (case-insensitive). The inbox is
`inbox.file` (default `<state_dir>/inbox.md`), one `- [ ] HH:MM name: line` per item under a
`## YYYY-MM-DD` heading per day, so a human ticks them off. Once a day the loop moves lines older
than `inbox.archive_days` (default 2) to `inbox.archive_dir/<day>.md`, except marked lines not acked
yet (`shepherd inbox rotate`: now). A tmux call that hangs (`tmux.timeout`) is reported and the
loop goes on.

Reconciliation: a live session whose log file does not exist is reported once
(`check: N is registered as live but its log was not found`) — the registry and what the
scan sees must agree, which is why there are no file-name globs to keep up to date.

Run it in the foreground, in a tmux window, or from cron with `--once`.

## Relay

Format (configurable: `relay.start_re`, `relay.end_marker`):

```
RELAY -> other-session
the text to deliver,
any number of lines
END RELAY            (or a blank line)
```

`inbox` finds such blocks in the new part of a log. The header is matched after stripping the
line, so an indented ` RELAY -> b` is a block too. A block that is not closed yet is left
for the next pass. A status line (`status.line_re`) inside a block ends the block: the lines
before it are the body, the status line itself goes to the inbox as usual. A block with more
than `relay.max_lines` lines and still no end is not delivered; the inbox gets
`relay -> B not closed after N lines`, and the lines after the header are read as plain log
lines. With `relay.enabled: false` (default) the block only becomes an inbox line
("relay off, forward by hand"). With it on, the block is delivered by `send` with
`send.relay_header` (`[A -> B (via shepherd) · #id]`), to any tool with an adapter — for
example Claude Code → OpenCode. Guards, in order:

| guard | config | when it trips |
|---|---|---|
| once per block | — | same sender, recipient and text hash already seen: skipped silently. The hash is recorded even while relay is off, so a block written while relay was off is not delivered after it is switched on |
| not to itself | — | sender and recipient are the same session: inbox: `refused: a session cannot relay to itself` |
| size | `relay.max_bytes` | inbox: `held: N bytes` |
| pair rate | `relay.max_per_window`, `relay.window_seconds` | counted over successful relays between the two sessions, either direction; inbox: `held: …` |
| recipient | registry | not registered / not live / no window: inbox: `not delivered (refused · …)` |
| delivery | `send` | not verified: inbox line with the reason |

Held or undelivered blocks are not retried automatically; the inbox line is for a human.
Relay body lines are not repeated as inbox items.

## Chinese setup

`examples/zh/config.json` sets Chinese headers (`【A → B · #id】`), keywords (`请转`, `卡住`…),
and accepts `转话 → <名>` … `转话完` as well as `RELAY`.
