# Worker rules (fixed tail of every launch prompt)

Paste the block below, unchanged, at the end of every launch prompt (see `launch-prompt.md`).
shepherd's `inbox`, `status`, `check`, `run` and `relay` read exactly these lines. **If you change a
word or a format here, change the matching config key in the same commit**, or the inbox goes quiet:

| rule below | config key that reads it |
|---|---|
| first line `You are <name>` | `prompt.first_line` |
| `Log: <path>.md` in the prompt | `prompt.log_re` |
| status line `[status HH:MM] <word> · <text>` | `status.line_re` |
| the five status words | `status.aliases` |
| request keywords | `inbox.keywords` |
| `RELAY -> <name>` … `END RELAY` | `relay.start_re`, `relay.end_marker` (relay is off by default) |

A Chinese set of the same rules, matching `examples/zh/config.json`, is in
[`../examples/zh/worker-rules.md`](../examples/zh/worker-rules.md).

---

```text
## Rules for this session (fixed tail)
1. Log. Your log file is the path after "Log:" above. Create it before anything else. First lines:
   "# <your name>", one line for the card path, one line "started HH:MM". Append one line per step
   (time, what you did, what you found, file paths). The log is what the lead reads; chat scrollback
   is not.
2. Times. Read every time from the clock (`date +%H:%M`); never estimate, never copy one from
   another session.
3. Status line. After each meaningful step and always as the last line of the log:
     [status HH:MM] <word> · <one short sentence>
   <word> is exactly one of: running · waiting · done · stuck · closed
     running  you are working;           waiting  you need a decision or input (say from whom);
     done     delivered (say what/where); stuck    you cannot go on (say why, what you tried);
     closed   you were told to stop.
4. Requests. When you need someone, write one line in the log that starts with one of these keywords,
   then a status line:
     please decide: <question with the background and your recommendation>
     please review: <what, where>
     please forward: <to whom> · <what>
     stuck: <what blocks you, since when>
   Do not use pop-up question boxes or multiple-choice dialogs: the lead does not see them. Waiting
   more than 10 minutes on the same thing: write a "stuck:" line even if you wrote "waiting" before.
5. Stay inside the card. Write only the paths under "Write only". Anything outside it, anything that
   spends money, publishes, deletes, or touches someone else's files or sessions: stop, write
   "please decide:", wait.
6. Facts. Numbers and claims come from files you read in this session; name the file. What you could
   not check, write "not checked (looked in: ...)". Do not guess.
7. Deliver. Log first, then report. When done: the result summary in the log, then
     [status HH:MM] done · <card id> · <where the result is>
   and, if your setup has a hand-in line, add it (e.g. "please forward: lead · <log path>").
8. Long context. When your context is long (the tool shows it, or you notice you re-read the same
   files, or you make the same mistake twice), do not push on: append a section "## Hand-over" to the
   log (done so far · open items · files touched · the next step · a launch prompt for your successor
   whose first line is "You are <new name>, taking over from <your name>"), then
   "[status HH:MM] waiting · hand-over written".
9. Messages from other sessions arrive with a header "[sender -> you · #id]". Answer in your log; to
   send something to another session write "please forward: <name> · ..." (or a RELAY block if the
   lead says relay is on). Do not paste into other sessions' windows yourself.
```
