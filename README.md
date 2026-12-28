# 🐕‍🦺 shepherd-dispatch

<p align="center"><img src="https://raw.githubusercontent.com/liyifreddy/shepherd-dispatch/master/docs/img/shepherd-dispatch-banner.jpg" width="100%" alt="A German Shepherd with a headset sits at a dispatch desk in a wooden hut at the edge of a meadow; five small robots work across the hills, each with a walkie-talkie"></p>

English · [中文](README.zh-CN.md) · [Deutsch](README.de.md)

[![test](https://github.com/liyifreddy/shepherd-dispatch/actions/workflows/test.yml/badge.svg)](https://github.com/liyifreddy/shepherd-dispatch/actions/workflows/test.yml) [![PyPI](https://img.shields.io/pypi/v/shepherd-dispatch)](https://pypi.org/project/shepherd-dispatch/)

**One operator agent runs your crowd of AI coding sessions in terminals; you only talk to the operator.**

It works in two layers:

- **The command line** (`shepherd`) keeps the books and carries things: it starts sessions by role in tmux
  and records each one, delivers messages and checks they arrived, collects every session's status lines
  and requests into one inbox, and brings sessions back after a reboot. It decides nothing.
- **The operator** is a code agent – Claude Code, OpenCode or Codex – running with shepherd's skill
  ([`skills/operator/`](skills/)). It reads the logs and the inbox, sums up, judges and suggests what to
  do next. You talk only to the operator; you decide.

Python ≥ 3.9, standard library only. Claude Code, OpenCode and [Hermes Agent](#hermes-agent-also-from-wsl) are
supported for interactive sessions; Codex for headless runs; other tools plug in.

## Why

![Left, without a dispatcher: a person runs between the robots with notes blowing away, one robot asleep, two pulling at the same card. Right, with one: the person sits on a bench and says one sentence into a walkie-talkie, the German Shepherd relays it, every robot works at its own spot](https://raw.githubusercontent.com/liyifreddy/shepherd-dispatch/master/docs/img/shepherd-dispatch-before-after.jpg)

With more than a few sessions you end up running between windows: pasting prompts, checking who has
finished, who is stuck, who asked you something an hour ago, and after a reboot finding every session
again. With shepherd you say one sentence to the operator; it passes it on, keeps the books and tells
you what came back.

## What it does

![Six panels: one operator runs the crew; start by role, logged automatically; messages across tools, delivery checked; always listening, wakes the operator; who works, who is stuck, who hands over; one command after a reboot](https://raw.githubusercontent.com/liyifreddy/shepherd-dispatch/master/docs/img/shepherd-dispatch-features.en.jpg)

<!-- features:start (generated from docs/img/captions.json) -->

- **One operator runs the crew** – the operator is a code agent (Claude Code, OpenCode or Codex) running with shepherd's skill; it reads the logs, sums up, judges and suggests. You only talk to it.
- **Start by role, logged automatically** – `shepherd start --role` picks tool, model and effort from the config; it checks the name, the launch prompt and the log path first, then records the tool's own session id and the model that actually answered.
- **Messages across tools, delivery checked** – `send` pastes a message into the session's tmux window and checks it arrived in that session's own transcript; `relay` carries messages from one session to another, also between Claude Code and OpenCode sessions.
- **Always listening, wakes the operator** – `inbox` scans the logs of all live sessions in the background and collects status lines and requests in one inbox; a done, stuck or marked line (`shepherd notify`) wakes the operator (`inbox --wake`).
- **Who works, who is stuck, who hands over** – `ls`, `status`, `inbox unread`, `usage`: who is running, who is stuck, who waits for your OK, whose context is nearly full (hand-over advice at about 80 % / 90 %).
- **One command after a reboot** – after a reboot `shepherd up` reopens the live sessions by their session ids, a few at a time; `eod --handover` walks the hand-over checklist and fills the next operator's launch prompt.

<!-- features:end -->

Also there, though not in the picture:

- **First run with you**: the first `shepherd op` asks your language, lists the agent tools it finds and
  sets up roles, folders and a trial session together with you.
- **On your phone**: with `operator.remote_control` the operator starts (and resumes) with Claude Code's
  Remote Control on, so you can follow and answer it from the Claude app. `"start": {"remote_control": true}`
  does the same for the worker sessions that `start`, `resume` and `up` open (off by default; a role's own
  `remote_control` wins), so a prompt that waits for a click can be answered from the phone. Each of these
  sessions then shows up in the app's list under its own name. A session already open gets it at its next
  resume, or by typing `/remote-control` in its window. Claude Code asks once whether to enable Remote
  Control: answer that in one session first.
- **Three layers**: your lead chat per task → the operator → worker sessions. Templates for task cards,
  launch prompts, worker rules and hand-overs are in [`templates/`](templates/); the lead playbook is
  [`playbook/lead.md`](playbook/lead.md).
- **Checked before it starts**: name, launch prompt and log path are checked before a session is started.
- **Real times**: `shepherd stamp` writes status lines with the real clock time, not a guess.

## Which model

The operator mostly reads, sums up and passes messages on, so a cheap model is enough. Our own operator
has run on OpenCode with Opus, OpenCode with DeepSeek and Codex; since mid-November 2026 it runs on
Sonnet at medium effort, and that is enough. Keep the expensive models for the sessions that do the hard
work; `roles` in the config says which tool, model and effort each role uses.

## Where it stops

| | shepherd-dispatch | [wombat-gate](https://github.com/liyifreddy/wombat-gate) | [dingo-pack](https://github.com/liyifreddy/dingo-pack) | [boobook-watch](https://github.com/liyifreddy/boobook-watch) |
|---|---|---|---|---|
| looks after | sessions: start, messages, status, close, resume | commits: named paths only, one queue, worktrees per task | the local machine: memory and CPU slots for heavy jobs, session memory guards | remote GPU machines: watchdogs, run chains, shutdown markers |
| does not | commit, hand out memory, watch GPUs | start agents | decide what runs | manage sessions |

They meet in config: put `dingo-pack session ... --` into shepherd's `launcher_prefix`, and let sessions
commit through wombat-gate.

## Quick start

1. **Install**: `pip install shepherd-dispatch` (Python ≥ 3.9, no dependencies), then the operator skill for
   Claude Code: `shepherd skill install` (copies it to `~/.claude/skills/shepherd-operator`; `--force` replaces a changed one and keeps the old one in `~/.claude/skill-backups/`; OpenCode / Codex:
   [`skills/README.md`](skills/README.md), `shepherd skill path` shows where it is). From a checkout of this
   repo: `pip install .` instead.
2. **`shepherd op`**. The first time (no config yet) it asks your language (English, 中文, Deutsch), lists
   the agent tools it finds on this machine (installed, runs, logged in, what shepherd can do with
   each), and starts the **operator** - a code agent - to set things up with you: what it is for, where
   projects and logs live, how many leads and what each owns, which roles use which tool and model, how
   many sessions at once. It writes the config, a launch prompt template and a hand-over checklist in
   your language, runs `shepherd doctor`, and walks one trial session with you: start → message →
   delivered → closed. No questions wanted: `shepherd init --defaults [--lang en|zh|de]` writes a minimal
   config (one operator, one worker role, on the first agent tool found). A config with `"language": "zh"` (en|zh|de) takes that language's status words, banners and
   prompt lines as a preset; write only the keys you want different.
3. **Use it**: tell the operator what to start; `shepherd attach` shows the sessions; say "end of day"
   and it hands over; tomorrow `shepherd op` again.

A whole setup for one person running several lines of work (research / writing / ops):
[`examples/multi-line-desk/`](examples/multi-line-desk/). Want that kind of use? Change it from there.

## By hand (without the operator)

```bash
pip install shepherd-dispatch      # or, from a checkout of this repo: pip install .
mkdir -p ~/.config/shepherd && cat > ~/.config/shepherd/config.json <<'JSON'
{"roles": {"lead":   {"tool": "claude",   "model": "opus",   "effort": "medium"},
           "worker": {"tool": "claude",   "model": "sonnet", "effort": "medium"},
           "bulk":   {"tool": "opencode", "model": "opencode-go/deepseek-v4.1-flash"}}}
JSON

cat > fix-parser.md <<'EOF2'
You are fix-parser. Make src/parser.py accept empty files; add a test.
Log: ~/notes/fix-parser.md - write each step there and end it with one line like
[status 14:05] done · what you did
EOF2

shepherd start --role worker --name fix-parser --prompt fix-parser.md --cwd ~/src/app
shepherd ls                       # the registry: role, tool, model seen, window, native id, state
shepherd send fix-parser --text "Keep the public API unchanged."
shepherd status -v                # read every session's last status line
shepherd inbox --once             # new status lines and requests from all live logs
shepherd close fix-parser
# after a reboot:
shepherd resume --all-live --nudge
shepherd eod                      # end of day: live sessions, stray windows, loose wait loops, open work
shepherd eod --handover [-n]      # operator hand-over: walk the checklist, fill the next launch prompt, mark handed over
```

Exit codes: `0` ok · `1` tool error / timeout · `2` bad input, nothing started · `3` started but not
verified, or stuck, or not all resumed.

## Hermes Agent, also from WSL

A role with `{"tool": "hermes"}` runs [Hermes Agent](https://github.com/NousResearch/hermes-agent). If Hermes is
installed on Windows and shepherd runs in WSL, nothing more is needed: with no `hermes` in WSL shepherd starts
`hermes.exe` (WSL finds it through the Windows `PATH`; else set `"adapters": {"hermes": {"bin": "/mnt/c/.../hermes.exe"}}`).
Log in and pick a model once in Hermes itself; without `"model"` in the role its own default is used.

Two ways to start it:

| | `shepherd start` (interactive, the usual one) | `shepherd run` (one-shot, `hermes -z`) |
|---|---|---|
| In the Hermes client | listed under the session's shepherd name; you can read along and go on there | not listed (`hermes sessions list --all` shows it) |
| `send`, `resume` | yes | no window; it answers and ends |
| Approvals | Hermes's own setting, by default `approvals.mode: smart`: commands it judges low-risk run without asking, for others it asks in the window and the client | every command is approved without asking |

Either way much or all runs without anyone being asked, and there is no sandbox: use it for looking things
up, not for work that changes or deletes files. shepherd never adds `--yolo`.

What differs from the other tools:

- **Name.** Hermes titles a session by itself, whatever its first line says. shepherd sets the title with
  `hermes sessions rename` as soon as it has found the session; Hermes does not replace a title set that way.
  Titles are unique: if an older session holds the name, the new one is called `name (start of its id)`.
- **A busy session.** While Hermes runs a turn, `send` and `relay` press Tab instead of Enter: the message waits in
  Hermes's queue and is read after the turn. `send` says `queued`; do not send it again. To change what the running
  turn does, use `send --steer` (or `"send": {"hermes_busy": "steer"}` for all): Enter puts the message into the turn, but
  one that comes in just as the turn ends Hermes can drop. While Hermes asks something (an
  approval, a choice), `send` refuses: an Enter would answer it.
- **`send` can take up to a minute.** Hermes sometimes records a message only when the running turn has ended, and
  `send` waits for that. If it then says `not-delivered`, send it again.
- **Session names.** With a suffix per tool (`naming.tool_suffix`), `hm` is the one for Hermes, next to `cc`, `codex` and
  `oc-ds`; `examples/zh/config.json` has them all.
- **It edits its own skills.** Hermes's self-improvement can change files in its own `skills` folder after any
  session, test sessions included. shepherd does not watch or undo that; look there now and then.
- **Characters.** A paste into a Windows program loses symbols such as `→`, `·`, `“ ”` or `✓` (letters of any script and
  full-width punctuation arrive). `send` writes the common ones in ASCII; a message with others goes into a file,
  and Hermes is told to read it.
- **Paths.** Hermes sees Windows paths, so a line that explains the WSL ones is added to its launch prompt
  (`adapters.hermes.prompt_note`; `""` = none). Its file tools can read files inside WSL but not write them;
  logs under `/mnt/<drive>` are the easy case.
- **Records.** Everything is read through `hermes sessions`, about a second per call; tokens and window are the
  numbers of Hermes's own status line. What it does not give (a very long session) is "unknown".

## Operator skill and shepherd up

shepherd needs a code agent to drive it: the **operator** (Claude Code, OpenCode or Codex), with the
skill in [`skills/operator/`](skills/). It starts sessions by role and model, delivers and verifies
every message, relays between tools (Claude Code sessions can message each other, OpenCode and Codex
sessions cannot), watches the inbox and each worker's context length and errors, resumes after a
reboot, and writes a hand-over page daily. It suggests; you decide.

You remember two commands; everything else is the operator's job:

```bash
shepherd op       # the operator in your own terminal (resumed, or the next one after a hand-over)
shepherd up       # (the operator runs it) today's tmux session, live sessions resumed
shepherd attach   # open the tmux session in use; no name to remember
```

Open a chat of your own as the **lead** for each task ([`playbook/lead.md`](playbook/lead.md)); the
operator schedules for it. Agents speak any language: tell them which one you want.

`shepherd doctor` checks tmux, the agent CLIs your roles use, the config, the state folder and the
skill. No tmux: Debian/Ubuntu `sudo apt install tmux`, Fedora `sudo dnf install tmux`, macOS
`brew install tmux`, Windows through WSL. Operator settings: `roles.operator` and the `operator`
section of the config. Install the skill: [`skills/README.md`](skills/README.md).

## Commands

| | |
|---|---|
| `op` / `up` / `attach` | the operator in this terminal (outside tmux) / today's tmux session, live sessions resumed after reading their logs' last status lines (operator in window 0 only with `operator.in_tmux`; `operator.remote_control` starts and resumes it with claude's Remote Control on; while `op` waits for a predecessor's hand-over it says every minute whom it waits for and that one's last step) / open it. Any command replaces a background inbox still running older code |
| `doctor` | check tmux, agent CLIs, config, state dir, operator skill |
| `init` | first-time setup: `--defaults [--lang]` writes a minimal config without questions; without it, the operator sets things up with you (also what `op` does with no config) |
| `name` | the next session name from `naming.make` (letters run on per line; `--reserve` holds it) |
| `start` | start a session in a tmux window; check name, prompt, log path first; then find its native id and the model that answered; `--name auto` makes the name, `{name}` in the prompt and `prompt.footer` are filled in; the default `prompt.footer_text` asks the session to write what it reports into its log as it goes |
| `run` | the same headless; ask once more if the log has no status line |
| `send` | paste a message into a session's window and check it arrived in its transcript; longer than `send.max_bytes`: stored as a file, only "please read <file>" is pasted; `-n` prints the text, window and id, pastes nothing |
| `stamp` / `notify` | a status line with the real time (`status.stamp`) / a session tells the operator: one marked inbox line |
| `usage` | context used per live session (from its transcript) against the window the tool itself works with (Claude Code: its auto-compact window; Codex, OpenCode, Hermes: their own number; if there is none, or the session already uses more than it says: `usage.context_window`, e.g. `{"claude-opus-*": 400000}`), stuck / sent-back counts, hand-over advice at ~80 % / ~90 % |
| `inbox` | scan the logs of registered live sessions; new status lines and requests go to one inbox file. Started in the background by the next shepherd command when it is not running; `--wake` then only waits for a marked line |
| `status` / `check` | read status lines into the registry / check one log |
| `ls` | print the registry (`--md`, `--tsv`, `--all`, `--long`), with it any closed session whose turn still runs (`closed · STILL RUNNING`); first a line naming sessions that replied after their log was last written (from their transcripts), so it gets into the log before it is forwarded, committed, handed over or closed; after the table, a line for each session that last stamped into a log other than the registered one, with the `relog <name> <log>` command that re-registers it |
| `close` / `eod` | stop a session's running turn, close its window, mark it closed (refused while it replied after its log was last written; `--force`). The window alone ends only Claude Code: OpenCode, Hermes and Codex (with its daemon) go on in the background, so `close` interrupts them and checks: `stopped: <id>`, or `NOT STOPPED, the session still runs: <id>` and exit 3. Without `--force` a command an OpenCode session left in the background keeps running and is named; `--keep-window` stops nothing. For an OpenCode session also its tab in OpenCode's own tab bar goes (the session is kept, the old `tabs.json` goes to `tab-backups/` in the state dir) / end-of-day list |
| `resume` | reopen sessions by native id in their own directory, a few at a time, without editor variables; Claude Code's "resume from summary" box is answered (`resume.summary_box.choose`, default the full session) before a session counts as resumed |

## Messages: `send`, `inbox`, `relay`

`send` pastes a message into a registered session's tmux window under a header
`[sender -> to · #id]`, then looks for `#id` in that session's own transcript (Claude Code
jsonl, OpenCode database, Hermes's session export). Still in the input box: one more Enter, never more. Still
missing: exit 3 with "use another channel". No input box in the window (the tool is still starting): `send` waits
30 s for it, for Hermes 120 s (`send.box_wait_seconds`, `send.box_wait_by_tool`), then refuses and pastes nothing; a
window where the tool has exited to a shell is refused at once. Two sends to one session at the same time go one
after the other (the second waits up to `send.lock_wait_seconds`, 180). Every attempt is one line in
`<state_dir>/deliveries.tsv`.

`inbox` scans only the logs of sessions the registry lists as live, so a session with a
new naming scheme is never missed, and appends new status lines and request keywords to
`<state_dir>/inbox.md`. A live session without a log is listed too.

`relay` (off by default, `relay.enabled`): a session writes `RELAY -> <name>`, the text,
then a blank line or `END RELAY`; `inbox` delivers it with `send`, across tools. Guards:
recipient registered and live, each block once, a size cap, a per-pair rate cap.
Anything not delivered stays in the inbox for a human. Details: [docs/dispatch.md](docs/dispatch.md).

## How to work with it

Three short guides, written from day-to-day use with many parallel sessions:

- [Starting sessions and naming them](docs/en/sessions.md) – roles, which model for which role, the prompt shape, names
- [Handing out work and collecting what comes back](docs/en/dispatch-and-inbox.md) – cards, one list of open work, send, status lines, inbox, review
- [Closing, end of day, and resuming](docs/en/closing-and-resume.md)
- [Operating model](docs/en/operating-model.md) – you, a lead chat per task, an operator agent, worker sessions; a day; first-time setup; what we took from similar tools. Lead playbook: [playbook/lead.md](playbook/lead.md); card, launch prompt, worker rules, hand-over templates: [templates/](templates/)

Also in [中文](docs/zh/) and [Deutsch](docs/de/).

## Configuration

One JSON file, the first found of: `--config`, `$SHEPHERD_CONFIG`, `~/.config/shepherd/config.json`,
`./.shepherd/config.json` (current folder). `shepherd up` hands the file it used to the operator as
`$SHEPHERD_CONFIG`, so the operator reads the same one from any folder; `shepherd doctor` prints which file is in use. Anything not given keeps its default ([`shepherd/config.py`](shepherd/config.py)):
roles, naming pattern, prompt first line and log pattern, status words, tmux templates,
`launcher_prefix`, `env_unset`, resume pacing. [`examples/zh/config.json`](examples/zh/config.json) is a complete
Chinese set. Other tools: `"adapters": {"mytool": {"class": "my_module:MyAdapter"}}`, subclassing
`shepherd.adapters.Adapter`.

The registry is `<state_dir>/sessions.tsv` (default `~/.local/state/shepherd/`), one row per session,
written under a file lock: `name role tool model effort window native_id cwd prompt_path prompt_sha256
log_path state started ended note`. States: `running · waiting · done · stuck · closed`, plus shepherd's
own `starting · unverified · failed`.

## Platforms and agents

| Platform | Claude Code | Codex | OpenCode |
|---|---|---|---|
| Linux | 🟡 native Ubuntu 24.04 host with tmux 3.4 (2026-12): `doctor`, `init --defaults`, all 292 tests incl. the real-tmux smoke test (start → send → inbox → resume, stand-in agent) green; Claude Code itself not run there; no CI | 🟡 same; headless only | 🟡 same |
| WSL2 | ✅ 2026-11: started sessions, native session id verified, messages delivered | ❔ headless adapter tested with fakes only | ✅ 2026-11: started sessions and delivered messages; ❔ delivery check and `resume` did not read the OpenCode 2.0 session store at the time (fix in progress) |
| macOS | 🟡 tmux available (`brew install tmux`), POSIX only; not tested | 🟡 same | 🟡 same |
| Windows (native) | ❌ needs tmux; use WSL2 | ❌ | ❌ |

Hermes Agent: ✅ WSL2, 2026-12, Hermes 1.1.1 on Windows: started, named, messages delivered (idle and busy), resumed, one-shot run · ❔ Hermes on Linux / macOS.

✅ tested (evidence) · 🟡 inferred (reason) · ❌ unsupported · ❔ not tested. “CI” means a GitHub-hosted runner, not a real machine of that kind.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

No model is called: claude, opencode, codex, hermes and tmux are fakes in `tests/fakes/`.

## Related tools

Four small tools from the same workflow. Each works on its own.

- [wombat-gate](https://github.com/liyifreddy/wombat-gate): queues Git commits from agents sharing one working tree, each commit limited to named paths.
- [dingo-pack](https://github.com/liyifreddy/dingo-pack): admits heavy jobs on one machine under memory limits and flags processes stuck in the kernel.
- [boobook-watch](https://github.com/liyifreddy/boobook-watch): keeps unattended GPU job chains on rented machines moving and says when one stops.
- [shepherd-dispatch](https://github.com/liyifreddy/shepherd-dispatch) (this repo): runs several CLI coding agents in tmux from one operator agent, with an inbox and resume after restarts.

## License

MIT
