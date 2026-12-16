# Starting sessions and naming them

> Who does what, which model each role gets, how a prompt has to look, and what `shepherd start` checks.
> Commands: `start`, `run`, `ls`. Everything named here is configurable; the words below are the defaults.

## Roles: split the thinking from the doing

One person running many agent sessions rarely fails because a model is not clever enough. It fails
because roles blur: the session that should decide starts editing files and runs out of context halfway;
the session that should only carry messages quietly changes a plan; a worker that sees one card invents
a convention nobody else follows. Keep the roles apart and let files carry the hand-offs.

| Role (config key) | Does | Does not | Hands in |
|---|---|---|---|
| `lead` | decides what to do, writes task cards, reviews deliveries | edit the work itself; decide what only the human may decide | cards, review verdicts |
| `clerk` | starts and closes sessions, delivers messages, checks they arrived, keeps the registry, commits named paths | decide anything (thresholds, versions, rules) | one log line per action |
| `worker` | does one card in one session, writes its log | write outside the card's allowed paths | the delivery + its log |
| `reviewer` | checks one delivery against its card and sources | review its own work | pass / fix-then-pass / reject |
| `bulk` | cheap volume work: find citations, grep logs, reformat, compare lists | judge | raw findings, to be spot-checked |

A lead is not permanent. Open one when a piece of work needs many sessions and cards; close it when that
work is done. Small jobs need no lead: a worker started from a written workflow is enough.

**Model split.** Expensive models judge and review; cheap models carry, patrol and do volume work. A
cheap model's findings are spot-checked against the source before anyone builds on them. A reviewer is
never weaker than the author of what it reviews; a weaker model may only do mechanical checks
(compare each number with the raw file).

Roles live in config, model names only there:

```json
{"roles": {
  "lead":     {"tool": "claude",   "model": "opus",   "effort": "medium"},
  "clerk":    {"tool": "claude",   "model": "sonnet", "effort": "low"},
  "worker":   {"tool": "claude",   "model": "opus",   "effort": "low"},
  "reviewer": {"tool": "claude",   "model": "opus",   "effort": "medium"},
  "bulk":     {"tool": "opencode", "model": "opencode-go/deepseek-v4.1-flash"}}}
```

## The human keeps two gates

1. **Direction**: what to aim for, which option, anything that spends money or scarce quota. The lead
   lists options with consequences and a recommendation; the human decides; the decision is written
   down as one line (who · when · what).
2. **Release**: things that are hard to take back, such as which experiment gets the expensive machine,
   what goes into a delivery, reporting a problem to outsiders. Routine steps that already have a
   written standing permission (e.g. "merge a delivered branch when there is no pending reply") follow
   that permission and do not wait for the human.

Everything else runs through files: logs instead of chat, status lines instead of asking around,
cards instead of verbal instructions.

## A prompt for a session that knows nothing

```text
You are <name>, new session. <one sentence: what you do>. Working directory <dir>; card: <path>.
Read first: <file · section> (how: whole / by section / via a sub-agent) ...
Write only: <paths>. Do not: <forbidden>.
Deliver: <what, where, done-when>; stop and report when <stop conditions>.
Log: <full path to log.md>. Write each step into the log before reporting; end the log with one
status line; read the time with `date`; ask nothing through pop-up choice dialogs - write the question
into the log and set the status to stuck.
```

Why each part is there:

- **First line `You are <name>`** (`prompt.first_line`). `start` searches the tool's session files for
  exactly this line to find the native session id. Extra words before the name break the match.
- **Log path in the prompt** (`prompt.log_re`). `start` reads it from the prompt; `status`, `inbox`
  and `resume` all use it later.
- **Read first, with how to read it.** "Read X" for a 2,000-line file means the session either skips it
  or spends its context on it. Name the sections.
- **Write only.** Sessions do not see each other. Deciding the paths up front is cheaper than sorting
  out two sessions that edited the same file.
- **Done-when and stop conditions.** Without them a session treats "I think I'm done" as done, and
  keeps going where it should have stopped.
- **No pop-up questions.** A question asked in a dialog never reaches the log, so nobody reading
  logs sees that the session is waiting.

## Names

A name is the one key that ties together the tmux window, the tool's session file, the log and the
registry. `naming.pattern` (a regex) is checked before anything starts; named groups can be used in the
window template. `naming.tool_suffix` can require a suffix per tool (`-cc` for Claude Code, ...).

```json
{"naming": {"pattern": "^(?P<code>[A-Z]{1,2}\\d?)-(?P<mmdd>\\d{4})-(?P<card>[a-z]+\\d+)-[\\w-]+$",
            "tool_suffix": {"claude": "cc", "opencode": "oc"}},
 "tmux": {"session": "agents-{mmdd}", "window": "{code}-{card}"}}
```

Card numbers count up forever per line of work (001, 002, ...); they are never reset or reused.

## What `start` checks

```bash
shepherd start --role worker --name A-1118-ab001-parser-cc --prompt card-ab001.md --cwd ~/src/app
```

1. Before anything runs: name matches the pattern, prompt is UTF-8 and not empty, its first line is
   right, it names a log, the name is not registered yet, the tmux window does not exist. Any problem →
   exit 2, nothing started.
2. The tool starts in a tmux window with `launcher_prefix` in front (e.g. a memory guard) and the
   `env_unset` variables removed.
3. shepherd reads the tool's session store until it finds the session whose first user message starts
   with the first line, then records the native id and the model that actually answered. Not found
   in `start.wait_seconds`, or another model answered → `unverified`, exit 3.
   While it waits it also looks at the window: a first-run question such as Claude Code's "trust this
   folder" (`start.ask_re`) stops it at once with exit 4 and `start.ask_msg` (usually the cwd is wrong;
   close and start again with `--cwd <project dir>`). shepherd never answers it.

Without `--cwd`, `start` / `run` use the project directory from the config — a role's `cwd`, else
`start.cwd`, else `operator.cwd` when the config sets it — not the directory you happen to be in. With
none configured they fall back to the current directory and say so. `resume` reopens each session in
the cwd it was registered with.

`shepherd run` does the same headless (no tmux): one run, and if the log does not end in a status
line, one resume asking for it. `shepherd ls --md` prints the registry as a Markdown table.

## Names, prompt placeholder, fixed footer

- `shepherd name --line B --card 042 --desc parser [--reserve]` prints the next name from
  `naming.make.template` (fields `{line} {letter} {mmdd} {date} {card} {num} {desc} {suffix}`). The letter
  is the one after the highest already registered for that line (`scope: "day"` restarts daily); after
  the last of `letters` comes round 2 in `round_format` (`A2` … `Z2`, `A3` …; or `{lead}{letter}`: `AA` … `AZ`, `BA` …). `--reserve` holds the name
  in the registry (state `reserved`), so two operators starting at once never take the same one; `-n`
  only prints. The made name must match `naming.pattern`. `shepherd name --release <name>` gives back a
  reserved name that was never started: the row stays as `released` (a record; the name is not handed
  out again); only a `reserved` row can be released. `shepherd doctor` lists names reserved more than
  24 hours ago.
- `--print-name` (on `name` and `start`): stdout is the name alone, one line, once it is real (for
  `start`: the session was started; the exit code still says whether it was verified); nothing on stdout
  when nothing started, and every other message on stderr. For scripts that need the name.
- `start --name auto --line … --card … --desc …` does the same, and `{name}` in the prompt file is filled
  in (also with a given name); the prompt really sent is kept in `<state_dir>/prompts/`. After a verified
  start it prints `start.started_msg` ("started <name> (card <card>)"), a line to pass on.
- `prompt.footer` (a file) and `prompt.footer_text` are appended to every prompt (`{name}`, `{log}`
  filled in) unless the prompt already holds them or one of `prompt.footer_skip_if`. Put the status-line
  rule and how to call the operator there once, not in every prompt. The default `footer_text` asks the
  session to keep its log current: what it reports to anyone (the user in its window, or a message the
  operator pasted in) goes into the log at the same time, and a new decision or change of plan gets a
  fresh status line. Your own `footer_text` replaces it; keep that rule in it.
- `start` and `resume` give the session `SHEPHERD_NAME`, which `stamp` and `notify` use.

## How many at once

The limit is not a count. It is how much the human can read: every delivery needs a review. On one
machine, memory and disk I/O decide; stagger the heavy starters. Start everything that can run in
parallel at the beginning of the day, but do not let them fight over the same resource.

## Common slips

| Slip | Result | How you notice |
|---|---|---|
| Lead edits the work itself | its bias goes straight into the product, unreviewed | the diff has the lead's changes |
| Clerk "just fixes" a file | change nobody reviewed | commit has paths that were not named |
| Extra words before the name in line one | `start` cannot find the session | `unverified`, exit 3 |
| Expensive model doing volume work | quota gone by noon | `ls` shows `bulk` work on `lead` models |
| Cheap model's finding used unchecked | wrong fact in a delivery | no spot-check in the review |
