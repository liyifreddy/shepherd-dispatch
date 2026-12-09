# Operating model: one person, a lead chat, an operator, many sessions

> How the pieces fit, a day walked through, first-time setup, and what we took from similar tools.
> Templates: [`../../templates/`](../../templates/) · lead playbook: [`../../playbook/lead.md`](../../playbook/lead.md).

## Who is who

| who | what it is | does | does not |
|---|---|---|---|
| **you** | the person | guard two gates: direction (which way, money, quota) and release (expensive machines, merging, anything public); answer `please decide` | type shepherd commands day to day |
| **lead** | a chat conversation, one per task (several tasks → several leads) | lines up with you, writes cards, numbers its requests to the operator, reviews deliveries, keeps the decision log | run commands; read every log |
| **operator** | a code agent (e.g. Claude Code) in tmux window 0, with the operator skill | starts, messages, resumes and closes sessions with shepherd; watches the inbox; forwards across tools; hands over daily | decide; read secrets; act outside a numbered request |
| **worker sessions** | Claude Code / OpenCode / Codex sessions in tmux windows | do one card each; write the log; status lines; request keywords | message each other directly; write outside the card |
| optional workers | browser research agents (e.g. Hermes), cloud sessions | research, long unattended reading | — (started by hand, registered by name) |

Why an operator at all: Claude Code sessions can message each other, but not OpenCode or Codex
sessions; and a chat lead cannot press keys in a terminal. The operator is the one place where every
message is delivered *and verified* (`shepherd send`), whatever tool is on the other end.

## The flow

```text
            you
             │  decisions (two gates) · pasting lead requests
             ▼
   ┌──────────────────┐   numbered requests    ┌───────────────────────────┐
   │ lead (chat)      │ ─────────────────────▶ │ operator (tmux window 0)   │
   │ cards · review   │ ◀───────────────────── │ shepherd start/send/close  │
   │ work list        │  registry + inbox      │ shepherd inbox · resume    │
   └──────────────────┘                        └─────────────┬─────────────┘
          ▲  reads only rows / lines that point at a log     │ start · send (verified)
          │                                                  ▼
          │                         ┌─────────┐ ┌─────────┐ ┌─────────┐
          └──── logs (status lines, │ worker  │ │ worker  │ │ worker  │  tmux windows 1..n
                request keywords) ◀─│ claude  │ │ opencode│ │ codex   │
                                    └─────────┘ └─────────┘ └─────────┘
```

Contract between workers and shepherd: [`templates/worker-rules.md`](../../templates/worker-rules.md)
(log path, status line, five words, request keywords). The inbox only sees what follows it.

## You remember two commands

```bash
shepherd op       # in your own terminal: resume today's operator, or start the next one once the last handed over
shepherd op       # a new operator's native id is found in the background by its first line (model checked), then running (operator.bind_wait_seconds, 600)
shepherd attach   # open the tmux session with the other sessions (no need to know its name)
```
The operator is not in tmux; tmux holds only the sessions it starts. Everything else is the operator's
job: its first step is `shepherd up` (today's tmux session, live sessions resumed). (`up`, `attach`, `doctor` and the operator skill are described in
the README section "Operator skill and shepherd up".)

## A day

1. **Morning / after a reboot**: `shepherd op` in your terminal; the operator runs `shepherd up` to bring
   back the other sessions (it first reads each log's last status line and resumes only what is still
   open: delivered, closed and handed-over sessions stay closed; `up -n` lists the same); the first
   shepherd command also starts the background inbox if it is not running; `shepherd attach` when you
   want to watch them. The operator reads yesterday's hand-over page, runs
   `shepherd ls` and the inbox, and reports what is live and what waits for you.
2. **Lead**: open the lead chat for each task (or the new lead with the hand-over's opening message).
   It replies "understood · plan · missing"; you settle the open questions.
3. **Work goes out**: the lead writes cards and numbered requests; you paste them to the operator
   (one message, one action). The operator starts sessions (`shepherd start`) and confirms each one is
   verified.
4. **During the day**: workers write logs and stamp their status lines (`shepherd stamp`), and may
   `shepherd notify` the operator; the inbox collects `done`, `waiting`, `stuck`, `please decide` and
   wakes the operator (`inbox --wake`).
   The operator pastes the registry / inbox to the lead at fixed times or on request; the lead reads a
   log only when a line points at it. You answer only gate questions.
5. **Delivery**: `done` → the lead reviews (back to sources, independent checker for anything public).
   Accepted → `shepherd close`.
6. **Long contexts**: a worker writes a hand-over section and waits; the operator starts the successor.
   The operator and the lead hand over the same way at ~80–90 % of their context or daily.
7. **Evening**: you say "end of day"; the operator runs `shepherd eod --handover` and works through the
   hand-over checklist (`templates/handover-operator.md`: close delivered sessions, register, archive,
   commit, hand-over page, next launch prompt from the template, hand-over status line). It stops at the
   first gap and only marks itself handed over when the next prompt is in place.
   If it did not (you forgot, the machine went down), the next morning's `shepherd op` gets the hand-over
   first: the old operator still running → it prints a request for you to paste there; gone → it resumes
   it headless with the request, waits (default 20 min), then starts the next operator. You only type
   `shepherd op`. After a reboot: `shepherd op`, then the operator's `shepherd up` resumes live sessions by native id.

## First-time setup

You need Python ≥ 3.9, tmux and at least one agent CLI you have logged in to once by hand
(Claude Code or OpenCode for interactive sessions; Codex for headless runs).

1. **Install**: `pip install .`, and the operator skill (`skills/README.md`).
2. **`shepherd op`** with no config starts first-time mode:
   1. **language**: English, 中文 or Deutsch. Questions, the templates it writes and the status words
      in the new config use it (`--lang xx` skips the question);
   2. **what is on this machine**: a table of tmux and the agent CLIs it knows (Claude Code, OpenCode,
      Codex, Gemini CLI, Qwen Code, Aider, Cursor CLI): installed, runs (`--version`), logged in (only
      whether a credentials file or key variable exists; nothing is read; `?` = cannot tell), and what
      shepherd can do with it. tmux missing: install lines for your system. No usable CLI: it says so
      and stops;
   3. **the operator talks you through it** (a draft config is written first, `setup.stage: chat`):
      what you use it for, the project directory, where logs go, how many leads and what each owns (you
      name them), worker roles and which CLI / model each uses (suggested from the table), at most how
      many sessions at once. The skill's section "First-time setup" is its script;
   4. it writes your answers to a file and runs `shepherd init --answers <file>`: the config, a launch
      prompt template for the next operator, a hand-over checklist and a worker launch prompt template,
      in your language, then `shepherd doctor`;
   5. **a trial session**: it starts one worker with a one-line card and walks you through
      start → message (`send`, verified) → delivered (the inbox shows its done line) → collected
      (`status`, `close`). Then `shepherd init --finish`. Stop halfway and `shepherd op` picks it up
      at the same step.
3. **No questions**: `shepherd init --defaults [--lang en|zh|de]` probes the machine and writes a
   minimal config (one operator and one worker role, on the first agent CLI that runs), then prints
   "next: shepherd op".
4. **Lead chats**: open a chat per task, paste [`playbook/lead.md`](../../playbook/lead.md) and one line:
   "Task: … Work list: … Cards go in: …".

A complete setup for one person running several lines of work, to change rather than start from
scratch: [`examples/multi-line-desk/`](../../examples/multi-line-desk/).

tmux in one breath: sessions keep running when you close the terminal, each agent gets its own window.
Install: Debian/Ubuntu `sudo apt install tmux`, Fedora `sudo dnf install tmux`, macOS
`brew install tmux`, Windows: inside WSL (`wsl --install`, then the Ubuntu line). Look around:
`shepherd attach`, then `Ctrl-b w` (list windows), `Ctrl-b <number>` (jump), `Ctrl-b d` (detach,
everything keeps running).

Language: the agents speak whatever you speak to them; status words and keywords stay as configured.

## Next to wombat, dingo, boobook

| tool | looks after | meets shepherd at |
|---|---|---|
| shepherd-dispatch | sessions: start, messages, status, close, resume | — |
| wombat-gate | commits in a shared checkout; one worktree per card | cards say "Write only: your worktree"; sessions commit through it |
| dingo-pack | local memory/CPU for heavy jobs; session memory guards | `launcher_prefix: ["dingo-pack", "session", …, "--"]` |
| boobook-watch | remote GPU machines, run chains | its events file can be another inbox source |

## What we took from similar tools

From the surveys of ~37 tools (multi-agent session managers, orchestration platforms, frameworks):

| tool | we borrowed | we changed | we deliberately do not |
|---|---|---|---|
| Claude Code agent view / agent teams | states incl. "needs input"; a lead + teammates; resume by native id | states come from the worker's own log, across tools, not one vendor | worktree per session by default (wombat-gate does isolation on request) |
| claude-squad, ccmanager, agent-deck | tmux windows; status lights; restore after crash | status = a written line with a reason, not a guessed busy/idle | a TUI; you stay in tmux and chat |
| vibe-kanban, claude-task-master | write the task before the agent runs | a card also has "Read first / Write only / Done when / Stop when" and a reviewer | a board server or a database |
| GitHub Agent HQ / mission control | one place for agents from several vendors | local, free, your existing subscriptions | hosting, GitHub dependency |
| OpenHands Agent Canvas | many agent kinds behind one control point | the control point is a code agent plus a plain registry file | Docker / VM platform to run |
| BMAD-METHOD, MetaGPT, CrewAI (roles) | roles with their own documents | roles map to tool + model + effort in config; review is a role too | a fixed pipeline of roles |
| cmux (notification ring), Happy, Dispatch | get told when something needs you | the inbox file; the lead reads it, not every log | phone push, remote control |
| Jules / Devin / Factory / Warp (cloud fleets) | many tasks in parallel | parallelism bounded by your machine (dingo) and your attention | cloud machines, per-task billing |

What none of them has, and this kit adds: a written card per job, a log with status lines and request
keywords, delivery that is verified, review by someone other than the writer, and hand-over pages.
