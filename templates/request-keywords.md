# Status words and request keywords

The vocabulary a worker uses in its log and shepherd reads. Defaults (English) are in
`shepherd/config.py`; [`../examples/zh/config.json`](../examples/zh/config.json) is a Chinese set.

## Status line

```text
[status 14:05] done · c042 · result in docs/parser.md
```

| word | meaning | lead / operator does |
|---|---|---|
| `running` | working | nothing; looks again only if the log stops moving |
| `waiting` | needs input; the line says from whom | answer, or forward to whoever decides |
| `done` | delivered | review (see playbook/lead.md "Review"), then close |
| `stuck` | cannot go on | read the reason; unblock, re-scope, or close |
| `closed` | told to stop | close the window (`shepherd close`) |

Other spellings map to these five through `status.aliases`.

## Request keywords (`inbox.keywords`)

| keyword | use |
|---|---|
| `please decide:` | a decision only the lead / human can make; include background and a recommendation |
| `please review:` | something ready to look at before going on |
| `please forward:` | `<to whom> · <what>`; the operator delivers it with `shepherd send` |
| `stuck:` / `blocked` | cannot go on; say since when |
| `need a decision` | same as please decide |

A line with any keyword, and every status line, lands in the inbox. Keep keywords few and distinct;
words that also appear in normal prose ("done", "review") make the inbox noisy.
