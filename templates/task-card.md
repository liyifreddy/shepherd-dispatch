# Task card template

One card per piece of work, one file, kept where the lead and every worker can read it. A sentence in
chat is not a card. Fill every field; write "none" rather than leaving one out.

```markdown
# Card <id> · <title>

<one line: who asked, when, their words if short>
Done before? <which earlier card / doc covered this and what is new here, or "checked: no">

> For: <role> · <tool> · <model/effort if it matters>
> Read first: <file · section · how to read it ("whole", "only the summary", "skim the table, read row 7")>
> Write only: <exact paths / the worktree> · <the log path>
> Do not: <publish · push · delete · spend · touch X ...>

## Why
The question this answers and which decision each possible outcome changes.

## What
1. <step> — <draft first and wait for review | do directly>
2. ...

## Done when
Checkable conditions. Outcomes written in advance: worked · did not work · blocked by something else ·
fits none of these. (Check the condition can be met at all before writing it.)

## Deliver
What, where (file paths), in which form (one-page summary at the top of the log; tables; diffs).
Who reviews it: <lead | an independent session that did not write it>.
Status line on delivery: `[status HH:MM] done · <id>`.

## Stop and ask when
<card-specific> plus the shared ones: a change outside "Write only"; someone else's files, sessions or
shared config; money or scarce resources beyond what is granted; publishing; conditions that contradict.
```

Reading guide for "Read first": name the section, not just the file; say "whole" only when the whole
file is needed; hand large files to a read-only sub-agent and ask it for a summary with section names.
