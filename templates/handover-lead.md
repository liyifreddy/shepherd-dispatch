# Hand-over page: lead (chat)

A lead is a chat conversation. When it gets long (see "When" below) or the task changes shape, the lead
writes this page into a file, and the human opens a new chat and pastes the "opening message" at the
bottom. The new lead reads the page, not the old chat.

## When
- the chat tool warns about length, or answers start missing things said earlier;
- you scroll back to find a decision more than once an hour;
- end of the day for a task that continues tomorrow (optional: a short page is cheap).

## Page

```markdown
# Hand-over · lead of <task> · <date HH:MM>

## Where the task stands (5 lines max)
## Decisions so far
| when | decision | who said it (quote if short) | where written |
## Open work (copy the open rows of the work list)
| id | item | card | session | state | next / waiting for |
## Sessions
`shepherd ls --md` output, or: name · card · state · log path
## Waiting on the human
Questions with background and a recommendation.
## Watch out
Mistakes made and how they were caught; things that look done but are not.
## Files
Cards folder · work list · decision log · this page.
```

## Opening message for the next lead

```text
You are the lead for <task>, taking over from the previous chat.
Read: <path of this page>, then playbook/lead.md (how we work), then the open rows of <work list>.
Do not re-read old logs unless a row points to one. First reply: what you understood, in 5 lines,
and the next three actions.
```
