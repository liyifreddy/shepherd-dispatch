"""Language packs for first-time setup and `shepherd init`: en, zh, de.

Each pack holds the words shepherd writes into a new config (status words, request keywords, the
first line of a prompt, the log pattern) and the texts it prints or writes during setup. Pick one
with `shepherd init --lang xx` or at the first question of first-time mode. Everything here can be
changed afterwards in the config; nothing in the rest of shepherd depends on the language.
"""

LANGS = ("en", "zh", "de")

ASK_LANG = "Language / 语言 / Sprache?  en = English · zh = 中文 · de = Deutsch  [en]: "

PACKS = {
    "en": {
        "config": {
            "prompt": {"first_line": "You are {name}"},
            "status": {"aliases": {"running": "running", "waiting": "waiting", "done": "done", "stuck": "stuck",
                                   "closed": "closed", "handed over": "done"}},
            "inbox": {"keywords": ["please decide", "please review", "please forward", "need a decision",
                                   "stuck", "blocked"]},
            "operator": {"handover_words": ["handed over"]},
        },
        "words": ["running", "waiting", "done", "stuck", "closed"],
        "status_example": "[status 14:05] done · what you did",
        "probe_title": "Agent tools on this machine",
        "cols": ("tool", "found", "runs", "logged in", "shepherd"),
        "yes": "yes", "no": "no", "unknown": "?",
        "adapter_yes": "supported", "adapter_headless": "headless only", "adapter_no": "no adapter (plug one in)",
        "tmux_missing": "tmux is missing. Sessions run in tmux windows; install it first:",
        "no_cli": "No agent CLI found that shepherd can start (Claude Code or OpenCode). Install one, log in "
                  "once by hand, then run this again.",
        "login_hint": "'?' = shepherd cannot tell (the login may live in a keychain); start the tool once by hand to check.",
        "wrote": "wrote {path}",
        "exists": "a config already exists: {path} (use --force to replace it; the old one is kept as a backup)",
        "next_op": "next: shepherd op",
        "defaults_done": "minimal config: operator {op} · worker {worker}.",
        "starting_setup": "starting the operator to set things up with you ({tool}). It asks a few questions, "
                          "writes the config, runs `shepherd doctor`, then walks one trial session with you.",
        "continue_setup": "first-time setup is not finished (stage: {stage}); the operator continues it.",
        "finished": "first-time setup done. From now on: `shepherd op` every morning.",
        "setup_prompt": (
            "You are {name}, new session, the operator: the code agent that runs shepherd for the user.\n"
            "Log: {log}\n"
            "This is FIRST-TIME SETUP (stage: {stage}). Speak English unless the user switches.\n"
            "Read the section \"First-time setup\" of the operator skill ({skill}) and follow it.\n"
            "What shepherd found on this machine:\n{probe}\n"
            "Config draft: {config}. Write the answers to {answers} and run `shepherd init --answers {answers}`; "
            "then the trial session; then `shepherd init --finish`.\n"),
        "launch_operator": (
            "You are {name}, new session, the operator: the code agent that runs shepherd for the user.\n"
            "You take over from {prev} (native id {prev_id}); it no longer takes requests.\n"
            "Log: {log}\n"
            "Read first: the operator skill ({skill}); the hand-over page {handover} (all of it; \"open\" is a "
            "snapshot, check each item); the last part of {prev_log}.\n"
            "Start of shift, in this order:\n"
            "1. `shepherd up` (today's tmux session; live sessions resumed);\n"
            "2. re-arm the inbox (`shepherd inbox --wake` in the background) and the waits the page lists as open;\n"
            "3. read the inbox from where {prev} stopped;\n"
            "4. first report: tmux session name (`shepherd attach`), then each open item with its state now.\n"
            "End of day: the checklist {checklist}, then `shepherd eod --handover`.\n"),
        "launch_worker": (
            "You are <name>, new session.\n"
            "Card: <path to the card> - read it first, then the files it lists under \"Read first\".\n"
            "Log: <absolute path to this session's log>.md\n\n"
            "Rules: write each step to your log. End every reply with one status line:\n"
            "[status HH:MM] <running | waiting | done | stuck> · <one line>\n"
            "Need a person: write \"please decide: ...\" in the log and stop. Write only what the card allows.\n"),
        "handover": (
            "# Hand-over checklist: operator\n\n"
            "`shepherd eod --handover` walks it and stops at the first gap; run it again until it says handed over.\n\n"
            "1. Close what is delivered (`shepherd status`, then `shepherd close <name>`).\n"
            "2. Register: session table, request numbers, lessons - wherever this setup keeps them.\n"
            "3. Archive: check the draft `eod --handover` writes in the hand-over folder.\n"
            "4. Commit the files you were asked to commit, by name.\n"
            "5. Hand-over page in the hand-over folder: done today / open and who it waits for / first things / lessons.\n"
            "6. Next launch prompt: filled by `eod --handover` (automatic).\n"
            "7. End your log with: [status HH:MM] handed over · <one line>\n"),
        "trial_card": (
            "# Trial card\n\nWrite one line \"hello from <your name>\" to your log, then end with a status line "
            "in state done. Nothing else.\n"),
    },
    "zh": {
        "config": {
            "prompt": {"first_line": "你是 {name}",
                       "log_re": "(?:日志|[Ll]og)\\s*[:：]?\\s*((?:[A-Za-z]:[\\\\/]|/|~/)[^\\s；;，,）)]+?\\.md)",
                       "footer_text": "日志 {log} 边做边写：每次向人报告关键信息、阶段结果、决定或改口（不管是用户直接在窗口里问的，"
                                      "还是总务贴进来的），同时写进日志；随口的答复和闲话不用写，也不要流水账。有新决定或改口，"
                                      "再打一行状态行（`shepherd stamp <词> · <说明> --log {log}`），它会叫醒总务转出去。"},
            "status": {"line_re": "(?i)^(?:[-*]\\s*)?(?:【状态[^】]*?(?:(?P<time>\\d{1,2}:\\d{2})[^】]*)?】\\s*"
                                  "|\\[status[^\\]]*?(?:(?P<time2>\\d{1,2}:\\d{2})[^\\]]*)?\\]\\s*"
                                  "|(?:状态|status)\\s*[:：]\\s*)(?P<word>[^·|]+?)\\s*[·|]\\s*\\S",
                       "aliases": {"进行中": "running", "等待": "waiting", "完成": "done", "受阻": "stuck",
                                   "已关闭": "closed", "已移交": "done"}},
            "inbox": {"keywords": ["请决定", "请审", "请转", "受阻"],
                      "dead_banner": "收件箱没在跑（{why}），挂上：{cmd}",
                      "start_cmd": "shepherd inbox --wake（总务的后台任务）",
                      "unread_banner": "收件箱未办 {n} 条：shepherd inbox unread",
                      "unread_footer": "未办 {n} 条；办完 `shepherd inbox ack <id …>`（或 --all-before HH:MM）",
                      "alert_banner": "{source} 告警：{text}",
                      "no_waker_banner": "没人在等收件箱（{why}）：挂 shepherd inbox --wake"
                                         "（run_in_background；Code Mode 里用 $`shepherd inbox --wake`.timeout(3000)）",
                      "rearm_line": "重挂：shepherd inbox --wake"
                                    "（run_in_background；Code Mode 里用 $`shepherd inbox --wake`.timeout(3000)）",
                      "waker_replaced_msg": "已换掉原来在等的叫醒器（pid {old}），现在由这个等",
                      "waker_gone_line": "被新起的叫醒器换掉了；不用做什么，别重挂",
                      "not_operator_waker": "你不是总务（{name}），不用挂 inbox --wake；没起叫醒器，别重试",
                      "many_wakers_banner": "叫醒器 {n} 个（pid {pids}）：只该有一个；再起一个 `shepherd inbox --wake`"
                                            "（放后台，不加 &）会把它们都换掉",
                      "stop_hook_msg": "叫醒器没挂（{why}），先挂 `shepherd inbox --wake`（run_in_background；Code Mode 里用 "
                                       "$`shepherd inbox --wake`.timeout(3000)），再歇",
                      "how_words": {"stopped": "停掉", "killed": "强杀掉", "bypassed": "杀不掉、把锁换名绕开",
                                    "gone": "发现它已不在"},
                      "hung_replaced_msg": "收件箱（pid {old}）卡死了（{why}），已{how}、另起一个（pid {pid}）",
                      "hung_stopped_msg": "锁被卡死的收件箱（pid {old}）握着，已{how}，再试一次",
                      "restart_msg": "收件箱已重起：旧 pid {old}（{how}），新 pid {pid}",
                      "bypass_banner": "收件箱 pid {pid} 卡死且杀不掉（状态 {state}，{when} 起），锁已换名绕开（{files}），"
                                       "新收件箱在跑；卡住的进程要等重启才会消失",
                      "reply_after_log_banner": "日志之后又回复过：{items}（只是提示：转给指挥、提交、换班、关窗之前，"
                                                "先让它把说过的补进日志）",
                      "reply_after_log_item": "{name} {reply} 回复过，日志最后改于 {log}",
                      "reply_unknown_item": "{name}：回复时间未知（{why}）",
                      "other_log_item": "{name} 最近写的日志是 {seen}，和登记的 {log} 不一样"
                                        "（改登记：shepherd relog {name} {seen}）",
                      "close_refused_msg": "{item}：之后说的可能没进日志；先让它补，再关（或 close --force）"},
            "registry": {"lock_busy_msg": "{file} 的锁被 pid {pid}（{what}）握着 {secs} 秒，没办；下一步：{hint}"},
            "resume": {"cannot_banner": "续不起的在册会话 {n} 个：", "table_words": ["续上", "没续上"],
                       "cannot_ls_banner": "{n} 个在册会话重启后续不起（{names}）：shepherd backfill -n",
                       "summary_box": {"stopped_msg": "停在「Resume from summary」选项框（{why}）：到窗口里选"
                                                      "（tmux attach；或 tmux send-keys -t {window} Down Enter 选原样续起），"
                                                      "再 shepherd send"}},
            "tmux": {"hung_msg": "tmux 服务器没响应（pid {pid}，等了 {secs} 秒：tmux {cmd}）；"
                                 "可 kill -KILL {pid} 后 shepherd up 重建"},
            "operator": {"handover_words": ["已移交"],
                         "handover_progress_msg": "  在等 {prev} 交接 · 已 {min} 分钟（上限 {max}）· 它最后一步（{time}，{ago} 前）：{what}",
                         "handover_failed_msg": "{prev} 没交接（{res}；上限 {max} 分钟）。它最后一步（{time}）：{what}。"
                                                "无头输出：{out}。下一步：手动打开它（{resume}），让它在那里把交接做完"
                                                "（照清单，再 `shepherd eod --handover`），然后再跑 `shepherd op`；"
                                                "只是慢的话调大 operator.handover_timeout。"},
        },
        "words": ["进行中", "等待", "完成", "受阻", "已关闭"],
        "status_example": "【状态 14:05】完成 · 做了什么",
        "probe_title": "本机的 agent 工具",
        "cols": ("工具", "装了", "能跑", "登录", "shepherd"),
        "yes": "是", "no": "否", "unknown": "?",
        "adapter_yes": "支持", "adapter_headless": "只能无头", "adapter_no": "没适配（可接插件）",
        "tmux_missing": "没装 tmux。会话都跑在 tmux 窗口里，先装：",
        "no_cli": "没找到 shepherd 能起的 agent（Claude Code 或 OpenCode）。装一个、手动登录一次，再跑一遍。",
        "login_hint": "「?」= shepherd 看不出来（登录可能存在钥匙串里）；手动起一次那个工具就知道。",
        "wrote": "写了 {path}",
        "exists": "已有配置：{path}（要换加 --force；旧的留作备份）",
        "next_op": "下一步：shepherd op",
        "defaults_done": "最小配置：总务 {op} · 干活 {worker}。",
        "starting_setup": "起总务带你配（{tool}）：问几个问题，写配置，跑 `shepherd doctor`，再带你走一遍试用会话。",
        "continue_setup": "第一次配置还没完（阶段：{stage}），总务接着带。",
        "finished": "第一次配置完成。以后每天早上 `shepherd op`。",
        "setup_prompt": (
            "你是 {name}，新开，总务：替用户跑 shepherd 的 code agent。\n"
            "日志：{log}\n"
            "这是第一次配置（阶段：{stage}）。用中文跟用户说，除非用户换语言。\n"
            "先读总务技能（{skill}）「First-time setup」一节，照它做。\n"
            "shepherd 在本机探测到的：\n{probe}\n"
            "配置草稿：{config}。把回答写进 {answers}，跑 `shepherd init --answers {answers}`；"
            "再走试用会话；最后 `shepherd init --finish`。\n"),
        "launch_operator": (
            "你是 {name}，新开，总务：替用户跑 shepherd 的 code agent。接 {prev}（原生 id {prev_id}），它交接后不再接活。\n"
            "日志：{log}\n"
            "先读：总务技能（{skill}）；交接页 {handover}（全读，「挂着的」是快照，逐项实读）；{prev_log} 最后一段。\n"
            "开班照这个顺序：\n"
            "1. `shepherd up`（建当天 tmux 会话、续起在跑的会话）；\n"
            "2. 重挂收件箱（后台 `shepherd inbox --wake`）和交接页列的等待；\n"
            "3. 从 {prev} 停下的地方补看收件箱；\n"
            "4. 首报：tmux 会话名（`shepherd attach`），交接页「挂着的」逐项实况。\n"
            "收工：照 {checklist} 做，跑 `shepherd eod --handover`。\n"),
        "launch_worker": (
            "你是 <名字>，新开。\n"
            "卡：<卡的路径>——先读它，再读卡上「先读」列的文件。\n"
            "日志：<这个会话日志的绝对路径>.md\n\n"
            "规矩：每一步写进日志。每次回复末尾一行状态行：\n"
            "【状态 HH:MM】<进行中 | 等待 | 完成 | 受阻> · <一句话>\n"
            "要人定的：日志里写「请决定：…」然后停。只写卡上准写的地方。\n"),
        "handover": (
            "# 交接清单：总务\n\n"
            "`shepherd eod --handover` 照它走，缺哪步就停；补上再跑，直到它说已移交。\n\n"
            "1. 关掉已完成的会话（`shepherd status`，再 `shepherd close <名字>`）。\n"
            "2. 登记：会话表、请求编号、当天教训——放在你这套约定的地方。\n"
            "3. 归档：看 `eod --handover` 在交接目录写的草稿。\n"
            "4. 提交让你提交的文件，点名提交。\n"
            "5. 交接页写在交接目录：今天做完的 / 挂着的和在等谁 / 接班先做的 / 教训。\n"
            "6. 下一任的起跑话：`eod --handover` 自动填。\n"
            "7. 日志末尾写：【状态 HH:MM】已移交 · <一句话>\n"),
        "trial_card": "# 试用卡\n\n往日志写一行「你好，我是 <你的名字>」，然后用一条「完成」状态行结尾。别的都不做。\n",
    },
    "de": {
        "config": {
            "prompt": {"first_line": "Du bist {name}",
                       "log_re": "(?i)\\blog(?:datei|\\s+file)?\\s*[:=]?\\s*((?:[A-Za-z]:[\\\\/]|/|~/)[^\\s;,)]+?\\.md)",
                       "footer_text": "Halte dein Log {log} beim Arbeiten aktuell: Wenn du jemandem wichtige Informationen, ein "
                                      "Zwischenergebnis, eine Entscheidung oder eine Planänderung mitteilst (dem Benutzer in "
                                      "deinem Fenster oder auf eine Nachricht, die der Operator eingefügt hat), schreib es "
                                      "gleichzeitig ins Log. Kurze Antworten und Smalltalk nicht; kein Protokoll jedes "
                                      "Schritts. Bei einer neuen Entscheidung oder Änderung zusätzlich eine Statuszeile "
                                      "(`shepherd stamp <Wort> · <Notiz> --log {log}`): sie weckt den Operator, der sie "
                                      "weitergibt."},
            "status": {"aliases": {"läuft": "running", "wartet": "waiting", "fertig": "done", "hängt": "stuck",
                                   "geschlossen": "closed", "übergeben": "done"}},
            "inbox": {"keywords": ["bitte entscheiden", "bitte prüfen", "bitte weiterleiten", "hängt", "blockiert"],
                      "dead_banner": "POSTEINGANG LÄUFT NICHT ({why}); starten: {cmd}",
                      "start_cmd": "shepherd inbox --wake  (als Hintergrundjob des Operators)",
                      "unread_banner": "Posteingang offen {n}: shepherd inbox unread",
                      "unread_footer": "offen {n}; erledigt: shepherd inbox ack <id …> (oder --all-before HH:MM)",
                      "alert_banner": "{source} ALARM: {text}",
                      "no_waker_banner": "NIEMAND WARTET AUF DEN POSTEINGANG ({why}): `shepherd inbox --wake` "
                                         "starten (run_in_background; im Code Mode: "
                                         "$`shepherd inbox --wake`.timeout(3000))",
                      "rearm_line": "neu starten: shepherd inbox --wake (run_in_background; im Code Mode: "
                                    "$`shepherd inbox --wake`.timeout(3000))",
                      "waker_replaced_msg": "den wartenden Wecker (pid {old}) ersetzt; jetzt wartet dieser",
                      "waker_gone_line": "von einem neueren Wecker ersetzt; nichts zu tun, nicht neu starten",
                      "not_operator_waker": "du bist nicht der Operator ({name}); kein inbox --wake nötig, nichts gestartet",
                      "many_wakers_banner": "{n} Wecker warten (pids {pids}); einer genügt: noch ein "
                                            "`shepherd inbox --wake` (im Hintergrund, ohne &) ersetzt alle",
                      "stop_hook_msg": "Der Wecker läuft nicht ({why}). Erst `shepherd inbox --wake` im Hintergrund "
                                       "starten (run_in_background; im Code Mode: $`shepherd inbox --wake`.timeout(3000)), "
                                       "dann aufhören.",
                      "how_words": {"stopped": "beendet", "killed": "hart beendet",
                                    "bypassed": "nicht beendbar, Sperren umbenannt", "gone": "schon weg"},
                      "hung_replaced_msg": "Posteingang (pid {old}) hing ({why}); {how}, neuer läuft (pid {pid})",
                      "hung_stopped_msg": "Die Sperre hielt der hängende Posteingang (pid {old}); {how}, neuer Versuch",
                      "restart_msg": "Posteingang neu gestartet: alte pid {old} ({how}), neue pid {pid}",
                      "bypass_banner": "POSTEINGANG pid {pid} HÄNGT UND LÄSST SICH NICHT BEENDEN (Status {state}, seit "
                                       "{when}); Sperren umbenannt ({files}), ein neuer läuft; der Prozess bleibt bis "
                                       "zum Neustart",
                      "reply_after_log_banner": "NACH DEM LOG GEANTWORTET: {items} (nur ein Hinweis: vor Weiterleiten, "
                                                "Commit, Übergabe oder Schließen ins Log nachtragen lassen)",
                      "reply_after_log_item": "{name} antwortete {reply}, Log zuletzt {log}",
                      "reply_unknown_item": "{name}: Antwortzeit unbekannt ({why})",
                      "other_log_item": "{name} schrieb zuletzt ins Log {seen}, eingetragen ist {log} "
                                        "(umtragen: shepherd relog {name} {seen})",
                      "close_refused_msg": "{item}: was danach gesagt wurde, fehlt vielleicht im Log; erst nachtragen "
                                           "lassen, dann schließen (oder close --force)"},
            "registry": {"lock_busy_msg": "Sperre {file} seit {secs} s von pid {pid} ({what}) gehalten; nichts "
                                          "getan. Weiter: {hint}"},
            "resume": {"cannot_banner": "NICHT FORTSETZBAR: {n} registrierte Sitzung(en):",
                       "table_words": ["fortgesetzt", "nicht fortgesetzt"],
                       "cannot_ls_banner": "{n} registrierte Sitzung(en) nach einem Neustart nicht fortsetzbar "
                                           "({names}): shepherd backfill -n",
                       "summary_box": {"stopped_msg": "steht im Auswahlfenster 'Resume from summary' ({why}): im Fenster "
                                                      "antworten (tmux attach, oder tmux send-keys -t {window} Down Enter "
                                                      "für die ganze Sitzung), dann shepherd send"}},
            "tmux": {"hung_msg": "tmux-Server antwortet nicht (pid {pid}, {secs} s bei `tmux {cmd}`); "
                                 "mit kill -KILL {pid} beenden, dann baut `shepherd up` die Sitzung neu"},
            "operator": {"handover_words": ["übergeben"],
                         "handover_progress_msg": "  warte auf die Übergabe von {prev} · {min} von {max} min · letzter "
                                                  "Schritt ({time}, vor {ago}): {what}",
                         "handover_failed_msg": "{prev} hat nicht übergeben ({res}; Grenze {max} min). Letzter Schritt "
                                                "({time}): {what}. Ausgabe: {out}. Weiter: von Hand öffnen ({resume}), "
                                                "die Übergabe dort beenden (Checkliste, dann `shepherd eod --handover`), "
                                                "dann wieder `shepherd op`; war es nur langsam: operator.handover_timeout erhöhen."},
        },
        "words": ["läuft", "wartet", "fertig", "hängt", "geschlossen"],
        "status_example": "[Status 14:05] fertig · was erledigt wurde",
        "probe_title": "Agent-Werkzeuge auf diesem Rechner",
        "cols": ("Werkzeug", "gefunden", "startet", "angemeldet", "shepherd"),
        "yes": "ja", "no": "nein", "unknown": "?",
        "adapter_yes": "unterstützt", "adapter_headless": "nur headless", "adapter_no": "kein Adapter (per Plug-in)",
        "tmux_missing": "tmux fehlt. Sitzungen laufen in tmux-Fenstern; zuerst installieren:",
        "no_cli": "Kein Agent-CLI gefunden, das shepherd starten kann (Claude Code oder OpenCode). Eines "
                  "installieren, einmal von Hand anmelden, dann noch einmal ausführen.",
        "login_hint": "„?“ = shepherd kann es nicht sehen (die Anmeldung liegt evtl. im Schlüsselbund); das Werkzeug "
                      "einmal von Hand starten.",
        "wrote": "geschrieben: {path}",
        "exists": "es gibt schon eine Konfiguration: {path} (--force ersetzt sie; die alte bleibt als Sicherung)",
        "next_op": "weiter: shepherd op",
        "defaults_done": "minimale Konfiguration: Operator {op} · Arbeitsrolle {worker}.",
        "starting_setup": "der Operator richtet alles mit Ihnen ein ({tool}): ein paar Fragen, dann Konfiguration, "
                          "`shepherd doctor` und eine Probesitzung.",
        "continue_setup": "die Ersteinrichtung ist noch nicht fertig (Stufe: {stage}); der Operator macht weiter.",
        "finished": "Ersteinrichtung fertig. Ab jetzt jeden Morgen `shepherd op`.",
        "setup_prompt": (
            "Du bist {name}, neue Sitzung, der Operator: der Code-Agent, der shepherd für den Nutzer bedient.\n"
            "Log: {log}\n"
            "Das ist die ERSTEINRICHTUNG (Stufe: {stage}). Sprich Deutsch, außer der Nutzer wechselt.\n"
            "Lies im Operator-Skill ({skill}) den Abschnitt „First-time setup“ und folge ihm.\n"
            "Was shepherd auf diesem Rechner gefunden hat:\n{probe}\n"
            "Konfigurationsentwurf: {config}. Schreib die Antworten nach {answers} und führe "
            "`shepherd init --answers {answers}` aus; dann die Probesitzung; dann `shepherd init --finish`.\n"),
        "launch_operator": (
            "Du bist {name}, neue Sitzung, der Operator: der Code-Agent, der shepherd für den Nutzer bedient.\n"
            "Du übernimmst von {prev} (native ID {prev_id}); es nimmt keine Aufträge mehr an.\n"
            "Log: {log}\n"
            "Zuerst lesen: den Operator-Skill ({skill}); die Übergabeseite {handover} (ganz; „offen“ ist eine "
            "Momentaufnahme, jeden Punkt prüfen); den letzten Teil von {prev_log}.\n"
            "Schichtbeginn, in dieser Reihenfolge:\n"
            "1. `shepherd up` (heutige tmux-Sitzung; laufende Sitzungen fortgesetzt);\n"
            "2. Posteingang wieder starten (`shepherd inbox --wake` im Hintergrund) und die offenen Wartepunkte;\n"
            "3. den Posteingang ab der Stelle lesen, an der {prev} aufgehört hat;\n"
            "4. erste Meldung: Name der tmux-Sitzung (`shepherd attach`), dann jeder offene Punkt mit Stand jetzt.\n"
            "Feierabend: die Checkliste {checklist}, dann `shepherd eod --handover`.\n"),
        "launch_worker": (
            "Du bist <Name>, neue Sitzung.\n"
            "Karte: <Pfad zur Karte> - zuerst lesen, dann die Dateien unter „Zuerst lesen“.\n"
            "Log: <absoluter Pfad zum Log dieser Sitzung>.md\n\n"
            "Regeln: jeden Schritt ins Log. Jede Antwort endet mit einer Statuszeile:\n"
            "[Status HH:MM] <läuft | wartet | fertig | hängt> · <eine Zeile>\n"
            "Braucht es einen Menschen: „bitte entscheiden: …“ ins Log schreiben und anhalten. Nur schreiben, "
            "was die Karte erlaubt.\n"),
        "handover": (
            "# Übergabe-Checkliste: Operator\n\n"
            "`shepherd eod --handover` geht sie durch und hält an der ersten Lücke; danach erneut ausführen, bis "
            "es „übergeben“ meldet.\n\n"
            "1. Gelieferte Sitzungen schließen (`shepherd status`, dann `shepherd close <Name>`).\n"
            "2. Eintragen: Sitzungstabelle, Auftragsnummern, Lehren - dort, wo dieses Setup sie führt.\n"
            "3. Archiv: den Entwurf prüfen, den `eod --handover` in den Übergabeordner schreibt.\n"
            "4. Die Dateien committen, die du committen sollst, einzeln benannt.\n"
            "5. Übergabeseite im Übergabeordner: heute erledigt / offen und auf wen es wartet / zuerst / Lehren.\n"
            "6. Start-Prompt des nächsten Operators: füllt `eod --handover` (automatisch).\n"
            "7. Das Log endet mit: [Status HH:MM] übergeben · <eine Zeile>\n"),
        "trial_card": ("# Probekarte\n\nSchreib eine Zeile „Hallo von <dein Name>“ ins Log und schließe mit einer "
                       "Statuszeile im Zustand fertig. Sonst nichts.\n"),
    },
}


def pack(lang):
    return PACKS.get(lang or "en", PACKS["en"])
