# Launch prompt

The first message a worker session gets. `shepherd start --prompt <file>` checks the first line and the
log path before starting anything.

```text
You are <name>, new session.
Card: <path to the card>  — read it first, then the files it lists under "Read first".
Log: <absolute path to this session's log>.md
<one or two lines only if the card does not say it: urgency, who reviews, what to do first>

<fixed tail: paste templates/worker-rules.md, the text block, unchanged>
```

- `<name>`: follows your `naming.pattern`. A readable default is
  `<initials>-<mmdd>-<card id>-<short-what>-<tool suffix>`, e.g. `A-1119-c042-parser-fix-cc`.
- The prompt says *where* the instructions are (the card), not the instructions again. Two copies drift.
- Same file for a resumed or a successor session; a successor's first line is `You are <new name>,
  taking over from <old name>` and its card line points at the hand-over section.
