# Example: one person, several lines of work, one desk

**Want this kind of setup? Copy this folder and change it.** It is the setup shepherd grew up in,
with the names made generic: one person runs research, writing and ops at the same time, with
10-30 agent sessions a day across Claude Code, OpenCode and Codex.

`shepherd init --defaults` gives you the smallest working config; this is the other end.

## Who is who

| who | here | what it does |
|---|---|---|
| you | the owner | two gates only: direction (what, money, quota) and release (anything public, paid machines, merging) |
| operator ("the desk") | one Claude Code session in your own terminal, `shepherd op` | starts, messages, closes and resumes sessions; watches the inbox; commits named files; hands over daily |
| leads | one chat per line (`research`, `writing`, `ops`), opened only when a task needs many cards, closed when it is done | writes cards and numbered requests to the desk; reviews deliveries |
| workers | one session per card, in tmux windows | do the card, write the log, end with a status line |

Simple jobs need no lead: the line's written procedure plus a launch prompt is enough; the desk
starts the session directly.

## Files

| file | what |
|---|---|
| [`config.json`](config.json) | the shepherd config: roles, names, words, the desk's own settings. Model names with `<...>` are placeholders |
| [`launch-operator.md`](launch-operator.md) | the desk's launch prompt template (`operator.prompt_template`); `eod --handover` fills it for the next desk |
| [`launch-worker.md`](launch-worker.md) | what every worker's first message looks like, with the fixed tail of rules |
| [`shift-change.md`](shift-change.md) | the desk's checklist (`operator.handover_checklist`): end of shift, hand-over page, start of shift |

## Folders it expects

```text
~/desk/
  templates/        launch-operator.md, shift-change.md (from this folder)
  lines/<line>/     cards/ (one file per card: c-<line><nnn>.md), board.md (open work of that line)
  logs/<line>/      one log per session: <date>_<session name>.md
  logs/ops/         the desk's logs, hand-over pages handover_<name>.md, launch prompts
  sessions.md       the session table people read (shepherd's registry is the machine copy)
```

## Names

`<code>-<mmdd>-<card>-<what>-<tool>`, e.g. `B-1125-r042-parser-fix-cc`:
`code` = one or two capital letters handed out per day, in order (the tmux window is `B-r042`);
`card` = line letter + number (`r` research, `w` writing, `o` ops); `tool` = `cc` / `oc` / `codex`, so
quota can be counted later. The desk itself is `OP-<mmdd>-op<nnn>-shift-cc`, numbered across days.

## Words

Status lines: `- [status 14:05] <word> · <one line>`, five words for workers: `running`,
`waiting for lead`, `waiting for owner`, `done`, `stuck` (`closed` is written by the desk when it
closes a window). Request keywords the inbox reacts to: `please desk: ...` (a job for the desk),
`please forward: <to> · ...`, `lead decides: ...`, `please review`, `ready to deliver`.

## Rules that made the difference

- A card says *Read first / Write only / Done when / Stop when*; a worker writes only there.
- One request, one action: the lead numbers what it sends the desk; the desk logs each number.
- Anything for a person goes in the log and the status line says `waiting for ...`; no pop-up
  question boxes (the desk cannot see them).
- Times are read from the clock (`date +%H:%M`), never estimated.
- Heavy jobs go through a memory gate (e.g. dingo-pack: `"launcher_prefix": ["dingo-pack", "session",
  "--name", "{name}", "--max", "8G", "--"]`); start sessions by free memory, not by count.
- Commits through one queue (e.g. wombat-gate), only the files a session wrote, named.
- The desk hands over every day; the next desk starts from a filled template, never from
  yesterday's prompt edited by hand.

## Make it yours

1. Copy the folder to `~/desk/templates/` and `config.json` to `~/.config/shepherd/config.json`.
2. Rename the lines, change `naming.pattern` if your names differ, put real model names in.
3. `shepherd doctor`, then `shepherd op`. Or run `shepherd op` with no config at all and tell the
   desk "set it up like examples/multi-line-desk": it asks only what differs.
