"""Configuration: built-in English defaults, overridden by one JSON file.

Lookup order for the file: --config, $SHEPHERD_CONFIG, ~/.config/shepherd/config.json,
./.shepherd/config.json. The first one found is used, nothing is merged between them.
`shepherd up` passes the file it used to the operator as $SHEPHERD_CONFIG. JSON (not TOML) so Python 3.9 needs nothing
outside the standard library. Keys not given keep their defaults; dicts merge.
"""
import copy
import json
import os

DEFAULTS = {
    # Where sessions.tsv, locks and raw headless output live.
    "state_dir": "~/.local/state/shepherd",
    # role -> tool + model + effort. Model names live only here, never in code.
    "roles": {
        "lead": {"tool": "claude", "model": "opus", "effort": "medium"},
        "worker": {"tool": "claude", "model": "sonnet", "effort": "medium"},
        "bulk": {"tool": "opencode", "model": "opencode-go/deepseek-v4.1-flash"},
        # The code agent that runs shepherd for you (`shepherd up` starts it in window 0).
        "operator": {"tool": "claude", "model": "opus", "effort": "medium"},
    },
    # The operator session. {mmdd} {date} {name} {state_dir} {log} {handover_dir}
    # {skill} are filled in. "prompt_file" (a path) replaces "prompt" when given.
    # in_tmux false (default): the operator runs outside tmux, in the user's own terminal, started or
    #   resumed there by `shepherd op`; `up` only makes the tmux session and resumes the other sessions.
    # in_tmux true: `up` also starts the operator in window 0.
    # name may hold {seq} / {seq:03d}: `op` fills it with the highest number seen in earlier operator
    #   names + 1.
    "operator": {
        "role": "operator",
        "in_tmux": False,
        # remote_control true: `op` starts (and resumes) the operator with the tool's Remote Control
        #   on, named after the operator (claude: --remote-control <name>). Tools without it ignore it.
        #   For the other sessions: start.remote_control, or a role's own "remote_control".
        "remote_control": False,
        "rc_first_time_msg": "remote control on as {name}; if {tool} asks to enable Remote Control (y/n), answer y once in this terminal",
        "name": "operator-{mmdd}",
        "cwd": "~",
        "log": "{state_dir}/operator/{name}.md",
        "handover_dir": "{state_dir}/handover",
        "prompt_file": "",
        # Hand-over. handover_checklist: the end-of-day checklist (default: the repo's
        #   templates/handover-operator.md). prompt_template: launch prompt with fields to fill for the
        #   next operator ({name} {prev} {prev_id} {handover} {checklist} {date} {mmdd} {log} {skill}
        #   {handover_dir}); `eod --handover` writes it to launch_file and points prompt_file at it.
        # handover_words: status words that mean "handed over" (state done + note handed-over).
        # handover_glob: hand-over pages inside handover_dir. handover_timeout: seconds `op` waits for a
        #   resumed predecessor to hand over. handover_request: the message that asks it to.
        "handover_checklist": "",
        "prompt_template": "",
        "launch_file": "{handover_dir}/launch_after_{prev}.md",
        "handover_words": ["handed over"],
        "handover_glob": "*.md",
        "handover_timeout": 1200,
        # While op waits for that hand-over it prints one progress line every handover_progress_seconds:
        # whom it waits for, how long, and the last step in the predecessor's transcript (fields {prev}
        # {min} {max} {ago} {time} {what}). handover_failed_msg: what it prints when the wait ends without
        # a hand-over ({prev} {res} {max} {time} {what} {out} {resume}).
        "handover_progress_seconds": 60,
        "handover_progress_msg": "  waiting for {prev} to hand over · {min} of {max} min · its last step "
                                 "({time}, {ago} ago): {what}",
        "handover_failed_msg": "{prev} did not hand over ({res}; limit {max} min). Its last step ({time}): {what}. "
                               "Headless output: {out}. Next: open it by hand ({resume}), let it finish the "
                               "hand-over there (the checklist, then `shepherd eod --handover`), then run "
                               "`shepherd op` again; or raise operator.handover_timeout if it was only slow.",
        "handover_request": "You are being asked to hand over now ({prev}). Work through the hand-over "
                            "checklist {checklist} from the top, run `shepherd eod --handover` until it passes, "
                            "and end your log {log} with the hand-over status line. Then stop.",
        "prompt": "You are {name}, new session, the operator: the code agent that runs shepherd for the user.\n"
                  "Log: {log}\n"
                  "Read the operator skill first ({skill}). Then read the newest hand-over page in {handover_dir} "
                  "if there is one, run `shepherd up` (brings back the other sessions), `shepherd ls` and "
                  "`shepherd inbox --once`, and report to the user in their language: what is live, what waits "
                  "for them. Start or close nothing else before that.\n",
    },
    "naming": {
        # Optional regex every session name must match ("" = any name without whitespace).
        "pattern": "",
        # Optional: name must end with "-<suffix>" for its tool, e.g. {"claude": "cc"}.
        "tool_suffix": {},
        # Group of `pattern` holding a session's short id (e.g. "B" in "B-1118-..."). In a log shared
        # by several sessions, the inbox gives a line to a session only when it carries the session's
        # full name or this short id (ids shorter than 2 characters are not used: too easy to hit).
        "short_group": "code",
        # `shepherd name` / `start --name auto`: make the next name. Fields: {line} {letter} {mmdd}
        # {date} {card} {num} (the digits of --card, zero-padded to num_width) {desc} {suffix}
        # (naming.tool_suffix of the tool).
        # {letter} runs through `letters`; after the last one comes round 2: round_format with
        # {letter} {round} ("A2" ... "Z2", then "A3" ...), or {lead} {letter} for "AA" ... "AZ", "BA" ... scope "line": the sequence never restarts for a
        # line; "day": it restarts every day. The next letter is the one after the highest found among
        # registered names (reserved ones too).
        # round_wrap N: the shown round is round % N ("Z9" is followed by "A0", then "A1" ...); the next
        # letter then follows the line's most recently registered name.
        # lines: {"<line>": {...}} lays its own keys over these for that --line only, e.g.
        # {"R": {"round_wrap": 10}}; other lines keep the rule above.
        "make": {
            "template": "{line}{letter}-{mmdd}-{card}-{desc}",
            "letters": "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
            "round_format": "{letter}{round}",
            "scope": "line",
            "num_width": 0,
            "default_tool": "claude",
        },
    },
    "prompt": {
        # First non-empty line of every prompt must start with this; it is also what
        # `start` searches for in the tool's session files to find the native id.
        "first_line": "You are {name}",
        # Regex with one group: the session's log path, written inside the prompt.
        "log_re": r"(?i)\blog(?:\s+file)?\s*[:=]?\s*((?:[A-Za-z]:[\\/]|/|~/)[^\s;,)]+?\.md)",
        # Fixed ending added to every prompt by `start` / `run`: footer (a file) and / or footer_text.
        # Not added when the prompt already holds it, or holds one of footer_skip_if.
        # {name} and {log} are filled in. A prompt may also hold {name}, filled in at start.
        "footer": "",
        "footer_text": "Keep your log {log} current while you work: whenever you report key information, a stage "
                       "result, a decision or a change of plan to anyone (the user typing in your window, or a "
                       "message the operator pasted in), write it into your log at the same time. Quick answers "
                       "and small talk need not go in; no running diary. When there is a new decision or a "
                       "change of plan, also append a fresh status line (`shepherd stamp <word> · <note> --log "
                       "{log}`): that wakes the operator, who passes it on.",
        "footer_skip_if": [],
    },
    "status": {
        # A status line in a session log. Groups: time (optional), word.
        # Accepted: "[status 10:00] done · x", "- [status UTC 10:00] done · x", "Status: done · x".
        "line_re": r"(?i)^(?:[-*]\s*)?(?:\[status[^\]]*?(?:(?P<time>\d{1,2}:\d{2})[^\]]*)?\]\s*|status\s*:\s*)(?P<word>[^·|]+?)\s*[·|]\s*\S",
        # Words seen in logs -> the fixed states below. Matching ignores case.
        "aliases": {
            "running": "running", "working": "running",
            "waiting": "waiting", "waiting for lead": "waiting", "waiting for human": "waiting",
            "waiting-lead": "waiting", "waiting-human": "waiting",
            "done": "done", "delivered": "done",
            "stuck": "stuck", "blocked": "stuck",
            "closed": "closed",
            "handed over": "done",
        },
        # `shepherd stamp WORD · NOTE` prints a status line with the real time. Fields: {time} (HH:MM)
        # {date} {word} {note} {name} {code}. stamp_shared is used instead when the session's log is
        # shared with another live session (the inbox then needs the name in the line).
        # timezone: an IANA name (e.g. "Asia/Tokyo"); "" = the machine's.
        "stamp": "[status {time}] {word} · {note}",
        "stamp_shared": "[status {time}] {word} · {name} · {note}",
        "timezone": "",
    },
    # The registry (sessions.tsv) is read with no lock; a write waits for the lock at most
    # lock_timeout seconds (0 = for ever), then says who holds it (lock_busy_msg: {file} {pid} {what}
    # {secs} {hint}) and exits 5. inbox.md writes (inbox, notify, ack, rotate) wait the same.
    "registry": {
        "lock_timeout": 15,
        "lock_busy_msg": "{file} lock held by pid {pid} ({what}) for {secs}s; nothing done. Next: {hint}",
    },
    "tmux": {
        "bin": "tmux",
        "session": "agents-{mmdd}",
        "window": "{name}",
        # Keep the window open with a shell after the agent exits.
        "keep_window": True,
        # Seconds every tmux call may take (0 = no limit). A server spinning at 100% CPU answers
        # nothing; then shepherd says so (hung_msg: {pid} {secs} {cmd}) instead of hanging with it.
        "timeout": 10,
        "hung_msg": "tmux server not answering (pid {pid}) after {secs}s on `tmux {cmd}`; "
                    "kill it (kill -KILL {pid}), then `shepherd up` rebuilds the session",
    },
    # max_live: at most this many sessions live at once (the operator not counted); `start` refuses more.
    # 0 = no limit. Memory decides in practice: about 1-2 GB per Claude Code session.
    "limits": {"max_live": 0},
    # Written by `shepherd init`, read by the operator, not by shepherd's other commands:
    #   "lang": "en" | "zh" | "de"; "leads": [{"name": ..., "owns": ...}];
    #   "setup": {"stage": "chat" | "trial" | "done", "purpose": ...} (chat / trial: `op` continues setup).
    # Prepended to every agent command, e.g. ["dingo-pack", "session", "--name", "{name}", "--max", "8G", "--"].
    "launcher_prefix": [],
    # Environment variables removed before starting or resuming an agent (exact names or "PREFIX*").
    # CLAUDECODE / CLAUDE_CODE_*: set when shepherd itself runs inside a Claude Code session; the child
    #   would think it is nested. VSCODE_*: set when shepherd runs from a VS Code terminal; the agent then
    #   talks to that editor's IPC socket / git askpass helper, which is gone after a reboot or when the
    #   editor closes, and the tmux server keeps them for every later window.
    "env_unset": ["CLAUDECODE", "CLAUDE_CODE_*", "VSCODE_*"],
    # started_msg: printed after a successful start ({name} {card}: --card, else the pattern's "card" group).
    # card_format: how {card} is spelled there ({card} as given; {line} {num}: e.g. "{line}-{num}").
    # cwd: the project directory `start` / `run` / `resume` use when no --cwd is given (a role's own
    #   "cwd" wins); empty = operator.cwd when the config sets one, else the caller's directory (with a
    #   hint). ask_re: regexes for a first-run question in the new window (a "trust this folder" box);
    #   seen while waiting, `start` stops at once with ask_msg ({dir} {cwd}) and answers nothing.
    "start": {"wait_seconds": 90, "poll_seconds": 3, "started_msg": "started {name} (card {card})",
              "card_format": "{card}", "cwd": "",
              # true: every session `start` / `resume` / `up` opens has the tool's Remote Control on, under
              # its own name (a role's own remote_control: true / false wins; the operator has its own key)
              "remote_control": False,
              "ask_re": [r"(?i)trust (this|the files in this) folder", r"(?i)a project you created or one you trust",
                         r"(?i)do you trust"],
              "ask_msg": "the window is asking whether to trust {dir}: the cwd is probably wrong; "
                         "close it and start again with --cwd {cwd}"},
    # resume: sessions open in waves of `parallel`, gap_seconds between two starts; each wave is checked
    # (its windows show the input box within verify_seconds) before the next; max_batch: at most this
    # many per call (0 = all). gate_cmd: run once before a batch, nonzero = nothing resumed ({n}: how
    # many, {mem}: n x mem_per_session in MB), e.g. ["dingo-pack", "run", "--heavy", "--threads", "1",
    # "--mem", "{mem}", "--timeout", "2m", "--", "true"]; [] = no gate. nudge is sent with --nudge after
    # nudge_wait seconds. table_words: the two words of the result table.
    # cannot_banner: first line of `resume` / `up` when registered sessions cannot be resumed ({n});
    # cannot_ls_banner: first line of ls / status / up / op while live sessions have no usable id ({n} {names}).
    "resume": {"gap_seconds": 3, "parallel": 4, "max_batch": 0, "verify_seconds": 60, "nudge_wait": 15,
               "gate_cmd": [], "mem_per_session": "1G", "gate_timeout": 300,
               "table_words": ["resumed", "not resumed"],
               "cannot_banner": "CANNOT RESUME {n} registered session(s):",
               "cannot_ls_banner": "{n} registered session(s) cannot be resumed after a reboot ({names}): "
                                   "shepherd backfill -n",
               # summary_box: Claude Code asks, when a large session is resumed, whether to resume from a
               # summary (its default, which compacts the session) or the full session as-is. resume / up
               # recognise the box (detect_re on screen, options matching option_re) and pick `choose`:
               # "full" (full_re), "summary" (summary_re) or "ask" (leave the box for a human). Until the
               # box is answered the session is not reported resumed and nothing is sent to it.
               "summary_box": {"detect_re": r"(?i)\bresume from summary\b",
                               "option_re": r"^\s*(?P<cursor>[❯>›])?\s*(?P<num>\d+)\.\s+(?P<text>\S.*?)\s*$",
                               "full_re": r"(?i)resume full session", "summary_re": r"(?i)resume from summary",
                               "choose": "full",
                               "stopped_msg": "stopped at the 'resume from summary' choice box ({why}); answer it "
                                              "in the window (tmux attach, or: tmux send-keys -t {window} Down "
                                              "Enter for the full session), then shepherd send"},
               "nudge": "You were restarted. Read the last section of your log {log} and the current state, "
                        "then continue where you stopped. If nothing is left, append one status line and stop."},
    "headless": {"timeout": 1800, "max_fix": 1, "limit": 2,
                 "fix_message": "Your log {log} does not end with a status line ({why}). "
                                "Append one line in the form of the status format, then stop."},
    "eod": {
        # Processes that look like background wait loops; listed by `eod`.
        "loop_patterns": [r"\buntil\b.*\bsleep\b", r"\bwhile\b.*\bsleep\b", r"^sleep \d{3,}", r"\bwatch\s+-n"],
    },
    # `shepherd send`: paste a message into a registered session's tmux window, then verify.
    "send": {
        # Header put on top of every message; {id} is the message id searched for in the
        # receiving session's transcript to verify delivery.
        "header": "[{sender} -> {to} · #{id}]",
        "relay_header": "[{sender} -> {to} (via shepherd) · #{id}]",
        "min_bytes": 1, "max_bytes": 8000,
        # Longer than max_bytes: the text is stored in spill_dir (with --file: that file is used as it
        # is) and only spill_text is pasted ({path} {bytes} {sender} {to}). spill false: refuse instead.
        "spill": True,
        "spill_dir": "{state_dir}/msgs",
        "spill_text": "Please read {path} ({bytes} bytes, from {sender}).",
        "verify_seconds": 8, "poll_seconds": 1,
        # Seconds between paste and the Enter key; then one more Enter at most.
        "enter_delay": 1,
        # Lines at the bottom of the pane looked at to see whether the text is still in the input box.
        "pane_lines": 12,
        # Not in the transcript but queued (the session was busy; it reads the message when its turn
        # ends): result "queued", counted as sent. Seen in the tool's own queue records (Claude Code:
        # queue-operation / queued_command; opencode: pending / inbox tables), or on screen: the
        # message id on a pane line near one matching queued_re.
        "queued_re": r"(?i)\bqueued\b",
        "sender": "human",
        # No input box on screen (the tool is still starting, or its box is not one shepherd knows): send
        # waits this long for it, by_tool first, then refuses and pastes nothing. A window where the tool has
        # exited and a shell waits is refused at once. input_re "" turns reading the box, and this, off.
        "box_wait_seconds": 30,
        "box_wait_by_tool": {"hermes": 120},
        # One send at a time per session: a second one waits this long for the first, then is refused.
        "lock_wait_seconds": 180,
        # Hermes writes a message sent into a running turn into its record only when it takes it, often at the
        # end of that turn: how long send looks for it before it says sent-unverified.
        "turn_wait_seconds": 60,
        # A message for a Hermes that runs a turn: "queue" (Tab: it waits in Hermes's queue and is read after the
        # turn) or "steer" (Enter: into the running turn; Hermes can drop it when the turn is just ending).
        # `send --steer` does the latter for one message.
        "hermes_busy": "queue",
        # Before pasting, the last pane line matching this is read as the input box; if its
        # "input" group is not empty (someone typed there), send refuses and presses nothing.
        "input_re": r"^\s*[│|]?\s*[>❯›]\s?(?P<input>.*?)\s*[│|]?\s*$",
        # A box drawn as a bar on its left with no prompt sign (opencode 2.x: "┃  text" over a
        # "┃  Build · model" footer): bar_chars are the bar, bar_footer_re matches the footer
        # text; the bar lines above it are the input. Empty bar_chars: off.
        "bar_chars": ["┃"],
        "bar_footer_re": r"^\S+ · \S",
        # The box is read by the cursor: text before it was typed; text after it is a hint only when
        # drawn as the tool draws hints (Claude Code, Codex: dim; OpenCode: its placeholder in the
        # footer's muted colour; Hermes: italic, in one colour). Anything unclear is refused. Optional override, empty by default:
        # foreground codes (e.g. "38;5;246") whose text after the cursor also counts as a hint.
        "ghost_sgr": [],
    },
    # `shepherd inbox`: scan logs of live registered sessions, append what needs a human.
    "inbox": {
        "file": "{state_dir}/inbox.md",
        "interval": 60,
        # Case-insensitive substrings; a log line containing one goes to the inbox.
        # Status lines (status.line_re) always do.
        # A session that replied (to a message typed or pasted in) more than reply_after_log_minutes
        # after its log last changed: ls / status / up / op / inbox unread print reply_after_log_banner,
        # and close refuses without --force. Read from the tool's own transcript (claude .jsonl,
        # opencode.db, codex rollout); what cannot be read is "unknown", never guessed. 0 = off.
        "reply_after_log_minutes": 5,
        "reply_after_log_banner": "REPLIED AFTER ITS LOG: {items} (a hint: ask it to put what it said into its "
                                  "log before you forward it, commit, hand over or close it)",
        "reply_after_log_item": "{name} replied {reply}, log last written {log}",
        "reply_unknown_item": "{name}: reply time unknown ({why})",
        # The log a session last stamped into (`stamp --log`) when it is not the registered one; the
        # check then compares with the newer of the two.
        "other_log_item": "{name} last stamped log {seen}, not the registered {log} (to re-register: "
                          "shepherd relog {name} {seen})",
        "close_refused_msg": "{item}: what it said after that may be missing from its log; ask it to add it, "
                             "then close (or close --force)",
        "keywords": ["please decide", "please review", "please forward", "need a decision", "stuck", "blocked"],
        "max_line": 360,
        # Lines in these states (or with a keyword) are marked with attention_mark in the inbox
        # and end `inbox --wake`.
        # The operator's own log never wakes it.
        "attention_states": ["done", "waiting", "stuck"],
        "attention_mark": "!!",
        # A looping inbox writes {state_dir}/inbox_heartbeat.json every pass. When it is missing,
        # stale (no pass for max(3 x interval, stale_seconds)), its process is gone or it exited
        # on --wake, `ls` / `status` / `eod` / `up` / `op` print dead_banner as their first line.
        "warn_dead": True,
        "stale_seconds": 0,
        "dead_banner": "INBOX NOT RUNNING ({why}); start it: {cmd}",
        "start_cmd": "shepherd inbox --wake  (as a background job of the operator)",
        # autostart: when no looping inbox is running, every shepherd command (but inbox, init, stamp,
        # notify, check, and commands run inside a session shepherd started) starts one in the
        # background, alone (inbox.lock), output in {state_dir}/inbox.out. `inbox --wake` then only
        # watches the inbox file for new marked lines. Env SHEPHERD_INBOX_AUTOSTART=0 switches it off.
        "autostart": True,
        "replaced_msg": "inbox replaced by the new version (old pid {old}, new pid {pid})",
        # A hung resident inbox (heartbeat older than the grace above, process there, still holding
        # inbox.lock) is replaced by the next shepherd command (as autostart above), or by hand with
        # `shepherd inbox restart`: TERM, term_wait seconds, KILL, kill_wait seconds; a process that is
        # still there (stuck in the kernel, state D) gets its lock files renamed aside
        # (*.stuck-<pid>-<time>) and ls / status / up / op print bypass_banner first while it lives.
        # Each pass: the registry is read once with no lock, every log in a helper thread with
        # log_timeout seconds (no answer: skipped, tried next pass); after pass_budget seconds the
        # remaining logs wait for the next pass; a pass not done in pass_timeout seconds writes every
        # thread's Python stack to inbox.out, one line saying so to the inbox, and exits (0 = off).
        "log_timeout": 5,
        # The registry is read in a helper thread too: no answer in registry_timeout seconds and the
        # pass is skipped with one line in inbox.out (tried again next pass) instead of hanging.
        "registry_timeout": 20,
        "pass_budget": 60,
        "pass_timeout": 150,
        "term_wait": 3,
        "kill_wait": 3,
        "how_words": {},
        "hung_replaced_msg": "the inbox (pid {old}) was hung ({why}); {how} it and started a new one (pid {pid})",
        "hung_stopped_msg": "the lock was held by the hung inbox (pid {old}); {how} it, trying again",
        "restart_msg": "inbox restarted: old pid {old} ({how}), new pid {pid}",
        "bypass_banner": "INBOX pid {pid} HUNG AND COULD NOT BE KILLED (state {state}) since {when}; its locks "
                         "were moved aside ({files}), a new inbox runs; the stuck process stays until a reboot",
        "autostart_msg": "inbox was not running ({why}); started it in the background (pid {pid})",
        # Every marked line carries a short id (#abc12). `inbox unread` lists the ones not acked,
        # `inbox ack ID ...` / `--all-before HH:MM` ticks them. `inbox --wake` prints all unread lines
        # when it exits; `ls` / `status` / `up` / `op` print unread_banner first while any are unread,
        # and `eod --handover` stops before step 1.
        "unread_banner": "inbox unread {n}: shepherd inbox unread",
        "unread_footer": "unread {n}; when done: shepherd inbox ack <id ...> (or --all-before HH:MM)",
        # Other tools' alert files read every pass, e.g. a watchdog's one-line-per-alert log:
        # [{"path": "...", "source": "watchdog", "mark": true}]. New lines go in as "<source>: <line>",
        # marked (wake the operator) unless mark is false. A missing file is skipped; a file that got
        # shorter is read again from the top, lines already taken in are skipped (fingerprint).
        # Reads run in a helper thread with watch_timeout seconds; a hung file is skipped this pass,
        # so a disk in trouble never stalls the inbox. Nothing under /proc is read.
        # The inbox file gets a "## YYYY-MM-DD" heading per day. Once a day the inbox moves lines older than
        # archive_days days (and lines from before the first heading) to archive_dir/<day>.md, except
        # marked lines not acked yet; so the file stays small. 0 = never move. `shepherd inbox rotate`: now.
        "archive_days": 2,
        "archive_dir": "{state_dir}/inbox-archive",
        "watch_files": [],
        "watch_timeout": 3,
        # While a marked line from a watch file is unread, ls / status / up / op print this first.
        "alert_banner": "{source} ALERT: {text}",
        # The waker: the operator's background `inbox --wake` (its exit wakes the operator). In Claude
        # Code that is a Bash call with run_in_background; a session in Code Mode (only the REPL tool)
        # refuses it there, and a command that outlives a short timeout moves to the background instead.
        # It keeps {state_dir}/waker.json while it waits. warn_no_waker: while an operator is registered and no
        # waker waits, every shepherd command run outside a worker session prints no_waker_banner first.
        # `inbox --wake` ends with rearm_line. stop_hook: `shepherd hook stop` (a Claude Code Stop hook,
        # acts only on the operator: $SHEPHERD_ROLE is operator.role and $SHEPHERD_NAME a registered,
        # open operator, both set by `op`; a session with the role but another name is let go) blocks it from
        # ending its turn while no waker waits, with stop_hook_msg; it waits stop_hook_wait seconds for a
        # waker that is just starting and lets go after stop_hook_max_blocks blocks in a row. Any error:
        # it lets go.
        "warn_no_waker": True,
        "no_waker_banner": "NOBODY WAITS ON THE INBOX ({why}): start `shepherd inbox --wake` "
                           "(run_in_background; in Code Mode: $`shepherd inbox --wake`.timeout(3000))",
        "rearm_line": "re-arm: shepherd inbox --wake (run_in_background; in Code Mode: $`shepherd inbox --wake`.timeout(3000))",
        # one waker at a time: a new `inbox --wake` replaces the waiting one (waker_replaced_msg in the
        # new one, waker_gone_line last in the old one); ls / status say many_wakers_banner first when
        # more than one waits ({n} {pids}), e.g. old ones started with `&`.
        "waker_replaced_msg": "replaced the waiting inbox --wake (pid {old}); this one waits now",
        "waker_gone_line": "replaced by a newer inbox --wake; nothing to do, do not re-arm",
        # `inbox --wake` run in a worker session (not the operator) starts nothing and says this
        "not_operator_waker": "you are not the operator ({name}); no inbox --wake needed, nothing started",
        "many_wakers_banner": "{n} inbox --wake are waiting (pids {pids}); one is enough: start one more "
                              "`shepherd inbox --wake` (as a background job, no &) and it replaces them all",
        "stop_hook": True,
        "stop_hook_msg": "The inbox waker is not running ({why}). Start `shepherd inbox --wake` as a background "
                         "job (run_in_background; in Code Mode: $`shepherd inbox --wake`.timeout(3000)) first, "
                         "then stop.",
        "stop_hook_wait": 3,
        "stop_hook_max_blocks": 3,
    },
    # Session-to-session messages written in logs, delivered by `inbox` through `send`.
    "relay": {
        "enabled": False,
        # A block starts with a line matching start_re (group "to") and ends at a blank line
        # or a line equal to end_marker.
        "start_re": r"^RELAY\s*(?:->|→)\s*(?P<to>\S+)\s*$",
        "end_marker": "END RELAY",
        "max_bytes": 4000,
        # Each of send's waits (another send, the input box, a running Hermes turn) is at most this long for
        # a relay: the inbox stands still meanwhile, and what was not delivered is a line in it.
        "wait_seconds": 20,
        # A block still open after max_lines body lines is reported to the inbox as unclosed.
        # A status line (status.line_re) inside a block always ends the block.
        "max_lines": 40,
        # At most max_per_window deliveries between the same two sessions (either way) per window_seconds.
        "max_per_window": 3, "window_seconds": 600,
    },
    # `shepherd usage`: context use per live session, and error counts from its log.
    "usage": {
        # Context window, in tokens. First the number the tool itself works with: Claude Code's
        # auto-compact window (where it compacts, what its own percentage is of) or the model's full
        # window, from its settings and caches; codex: model_context_window in the session file;
        # opencode: limit.context in its model list (opencode_models: another file to read it from);
        # hermes: context_length in its session export.
        # Only when that cannot be read: context_window {model pattern: tokens}, a wildcard for a family
        # ({"claude-opus-*": 400000}) or a regex; then windows [[pattern, tokens]] (first match wins);
        # then default_window. 0 = unknown: usage shows "unknown window" and no percentage, and
        # `shepherd doctor` says once per model what to set. A session using more tokens than the tool's
        # number: that number is wrong, and a configured one that holds them counts; without one no
        # percentage, and a note.
        "context_window": {},
        "windows": [[r"\[1m\]|-1m\b", 1000000]],
        "opencode_models": "",
        "default_window": 0,
        "warn": 0.80,     # of the real window: write the hand-over page
        "stop": 0.90,     # of the real window: stop taking work, hand over, start fresh
        # No usage field readable: tokens ~= transcript bytes / bytes_per_token (marked "est").
        "bytes_per_token": 8,
        # Case-insensitive substrings counted in the log. "stuck" also counts status lines in state stuck.
        "stuck_keywords": ["stuck", "blocked"],
        "sent_back_keywords": ["sent back", "returned by review", "rejected", "correction:"],
        "errors_warn": 3,  # stuck + sent back at or above this -> propose hand-over / fresh start
        "advice": {
            "warn": "write the hand-over page now",
            "stop": "stop new work; finish hand-over, start a fresh session",
            "errors": "repeated mistakes; propose to the lead: hand over or start fresh",
        },
    },
    # Per-tool options; "class" may point to a plug-in adapter "module:Class".
    "adapters": {
        "claude": {"bin": "claude", "args": [], "name_args": []},
        "opencode": {"bin": "opencode", "args": [], "headless_args": ["--standalone"]},
        "codex": {"bin": "codex", "args": []},
        # bin "": `hermes` on this system, else hermes.exe (Hermes on Windows, started from WSL).
        # prompt_note: line added to every launch prompt; null = for hermes.exe how WSL paths look from
        # Windows, "" = none. sessions_timeout: seconds one `hermes sessions` call may take.
        "hermes": {"bin": "", "args": [], "prompt_note": None, "sessions_timeout": 30},
    },
}

STATES = ["running", "waiting", "done", "stuck", "closed"]
# Set by shepherd itself, never read from logs.
INTERNAL_STATES = ["starting", "unverified", "failed", "reserved", "released"]


def merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merge(out[k], v)
        else:
            out[k] = v
    return out


def preset(over):
    """The language pack's config words for `language` (or the older `lang`): en, zh or de.

    Merged between the built-in defaults and the file, so a config only has to say
    `"language": "zh"` and write the keys it wants different."""
    lang = (over or {}).get("language") or (over or {}).get("lang")
    if not lang:
        return {}
    from . import i18n
    if lang not in i18n.LANGS:
        raise SystemExit("config: language must be one of %s, not %r" % (", ".join(i18n.LANGS), lang))
    return i18n.PACKS[lang]["config"]


def data_path(*parts):
    """A file shipped with shepherd (templates/..., skills/...): inside the installed package
    (shepherd/data/), else at the top of a source checkout."""
    here = os.path.dirname(os.path.abspath(__file__))
    for base in (os.path.join(here, "data"), os.path.dirname(here)):
        p = os.path.join(base, *parts)
        if os.path.exists(p):
            return p
    return os.path.join(here, "data", *parts)


def find_file(explicit=None):
    for p in (explicit, os.environ.get("SHEPHERD_CONFIG"), "~/.config/shepherd/config.json",
              ".shepherd/config.json"):
        if p and os.path.isfile(os.path.expanduser(p)):
            return os.path.abspath(os.path.expanduser(p))
    return None


def load(explicit=None):
    path = find_file(explicit)
    if explicit and not path:
        raise SystemExit("config file not found: %s" % explicit)
    over = {}
    if path:
        with open(path, encoding="utf-8") as f:
            over = json.load(f)
    cfg = merge(DEFAULTS, preset(over))
    cfg = merge(cfg, over)
    # a role set to null in the file removes a built-in one (`shepherd init` writes only the roles in use)
    cfg["roles"] = {k: v for k, v in cfg["roles"].items() if v}
    cfg["_path"] = path
    if os.environ.get("SHEPHERD_STATE_DIR"):
        cfg["state_dir"] = os.environ["SHEPHERD_STATE_DIR"]
    cfg["state_dir"] = os.path.expanduser(cfg["state_dir"])
    cfg["inbox"]["file"] = os.path.expanduser(cfg["inbox"]["file"].format(state_dir=cfg["state_dir"]))
    return cfg


def state_of(cfg, word):
    """Map a raw status word to one of STATES, or None if unknown."""
    w = " ".join(word.split()).lower()
    for k, v in cfg["status"]["aliases"].items():
        if " ".join(k.split()).lower() == w:
            return v
    return w if w in STATES else None
