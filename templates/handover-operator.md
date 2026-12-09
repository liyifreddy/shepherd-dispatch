# Hand-over checklist: operator (the code agent that runs shepherd)

The operator runs outside tmux, in the user's terminal (`shepherd op`). It hands over once a day
(the user says "end of day") or when its context is long (~80 %: write the page; ~90 %: stop taking
work). `shepherd eod --handover` walks this list, does the steps marked *(auto)* and stops at the first
gap; run it again until it says "handed over". `-n` only checks. Point `operator.handover_checklist`
at your own copy to add local paths (archive file, numbering tables).

## End of day, in this order

1. **Close what is delivered.** `shepherd status`; each executor session that delivered: `shepherd close
   <name>`, and its log gets a closing line with the command that resumes it. Sessions that go on
   overnight stay, each with a reason in the page.
2. **Register.** The project's session table, numbering tables (sent / received request numbers),
   today's lessons: write them where your project keeps them, or list them for the lead. The operator
   registers and points; it does not change rules.
3. **Archive.** Tables keep only rows that are still open and rows touched in the last two days; move
   the rest to the archive file, headers copied. `eod --handover` writes a draft of registry rows to move
   (`archive-draft-<date>.tsv` in the hand-over folder) *(auto, draft only: check it)*.
4. **Commit** the files you were asked to commit, by name.
5. **Write the hand-over page** in the hand-over folder (template below). tmux session name first.
6. **Launch prompt for the next operator** from `operator.prompt_template` (never yesterday's prompt
   edited by hand): `eod --handover` fills it, writes `operator.launch_file` and points
   `operator.prompt_file` at it (config backed up first) *(auto)*. It checks the file is there, the
   config points at it and which name `shepherd op` will start.
7. **Status line.** Your log ends with the hand-over status line (a word in `operator.handover_words`,
   e.g. `handed over`); `eod --handover` then marks your registry row done / handed-over *(auto)*.
   Stop taking requests.

If the user runs `shepherd op` next morning and you did not hand over: when you still run, it prints a
request for the user to paste to you; when you are gone, it resumes you headless with that request and
waits (`operator.handover_timeout`) for step 7, then starts the next operator.

## Page

```markdown
# Hand-over · operator · <date HH:MM> · from <name> to <next name>
tmux session: <name> (`shepherd attach`)

## Done today
Numbered requests and what happened to each (sent? #id · verified?); gaps in numbering asked about.
## Open, and who it waits for
Live sessions (`shepherd ls --md`), unhandled inbox lines, background loops (pid, when they stop).
## First things for the next operator
## Lessons (one line each, and where they were written)
```

## Start of shift (what the launch prompt tells the next operator)

1. read this page's hand-over section;
2. `shepherd up` (today's tmux session, live sessions resumed);
3. re-arm the inbox (`shepherd inbox` in the background) and any waits listed under "open";
4. read the reminders / inbox from yesterday and today from where the last operator stopped;
5. check the machine's own watchers (memory guard etc.);
6. first report to the user: tmux session name, then each "open" item with its state now.
