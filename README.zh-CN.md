# 🐕‍🦺 shepherd-dispatch

<p align="center"><img src="https://raw.githubusercontent.com/liyifreddy/shepherd-dispatch/master/docs/img/shepherd-dispatch-banner.jpg" width="100%" alt="德国牧羊犬戴着耳麦坐在牧场边小木屋的调度台前，五个小机器人散在山坡上各干各的，身上都别着对讲机"></p>

[English](README.md) · 中文 · [Deutsch](README.de.md)

[![test](https://github.com/liyifreddy/shepherd-dispatch/actions/workflows/test.yml/badge.svg)](https://github.com/liyifreddy/shepherd-dispatch/actions/workflows/test.yml) [![PyPI](https://img.shields.io/pypi/v/shepherd-dispatch)](https://pypi.org/project/shepherd-dispatch/)

**一个总务替你管一群终端里的 AI 会话；你只跟总务说话。**

分两层：

- **命令行**（`shepherd`）管记账和跑腿：按角色在 tmux 里起会话、每个都记账，替你送话并核实收到，
  把各会话日志里的状态行和请求收进一个收件箱，重启后把会话接回来。它不做决定。
- **总务**是一个 code agent（Claude Code、OpenCode 或 Codex 都可以），装着 shepherd 的技能包
  （[`skills/operator/`](skills/)）跑。它读日志和收件箱，汇总、判断、给建议。人只跟总务说话，拍板的是你。

Python ≥ 3.9，只用标准库。交互会话支持 Claude Code、OpenCode 和 [Hermes Agent](#hermes-agent装在-windows-上也能从-wsl-起)，无头运行另支持 Codex，别的工具可以插进来。

## 为什么要它

![左：没有调度，人在机器人之间来回跑、手里的纸条被风吹走，有的机器人睡着、有的抢同一张卡；右：人坐在长椅上对着对讲机说一句，德牧在调度台转出去，每个机器人在自己的位置干自己的活](https://raw.githubusercontent.com/liyifreddy/shepherd-dispatch/master/docs/img/shepherd-dispatch-before-after.jpg)

会话一多，人就在窗口之间来回跑：贴起跑话、看谁做完了、谁卡住了、谁一小时前问了你一句，机器一重启还得一个个找回来。
有了 shepherd，你对总务说一句，它传下去、记好账，回来的结果再告诉你。

## 能做什么

![六格图：一个总务管全部；按角色起会话、自动记账；谁跟谁都能传话、确认送到；后台一直在听、有事叫醒总务；谁在干什么、谁卡住、谁该换班；重启一条命令接回、换班有交接](https://raw.githubusercontent.com/liyifreddy/shepherd-dispatch/master/docs/img/shepherd-dispatch-features.zh.jpg)

<!-- features:start (generated from docs/img/captions.json) -->

- **一个总务管全部：你只跟它说** – 总务是一个 code agent（Claude Code、OpenCode 或 Codex），装着 shepherd 的技能包；它读日志、汇总、判断、给建议，你只跟它说话。
- **按角色起会话，自动记账** – `shepherd start --role` 按配置选工具、模型和 effort；起之前先查名字、起跑话、日志路径，起来后记下工具自己的会话 id 和实际应答的模型。
- **谁跟谁都能传话，确认送到** – `send` 把话贴进会话的 tmux 窗口，再到那个会话自己的对话记录里核对收到没有；`relay` 把一个会话的话转给另一个，Claude Code 和 OpenCode 会话之间也能转。
- **后台一直在听，有事叫醒总务** – `inbox` 在后台扫所有在跑会话的日志，状态行和请求收进一个收件箱；有做完、卡住或标记的一行（`shepherd notify`）就叫醒总务（`inbox --wake`）。
- **谁在干什么、谁卡住、谁该换班** – `ls`、`status`、`inbox unread`、`usage`：谁在跑、谁卡住、谁在等你确认、谁的上下文快满了（约 80 % / 90 % 提示换班）。
- **重启一条命令接回，换班有交接** – 重启后 `shepherd up` 按会话 id 把在跑的会话一批批接回；`eod --handover` 照交接清单走一遍，填好下一任总务的起跑话。

<!-- features:end -->

图里没画、但也有的：

- **第一次起来陪你配好**：第一次 `shepherd op` 先问语言，列出本机找到的 agent 工具，再跟你一起定角色、目录，走一遍试用会话。
- **手机上也能看**：配置 `operator.remote_control` 打开时，总务起来（和续起）都带 Claude Code 的 Remote Control，用 Claude App 就能看、能回。执行会话也要的话，配 `"start": {"remote_control": true}`（默认关；角色自己写了 `remote_control` 的按角色的）：`start`、`resume`、`up` 开的会话都会打开，弹出要人点的提示在手机上就能点。开了以后，手机的会话列表里会多出这些会话，每个用自己的名字。已经开着的会话要等下次续起，或在它窗口里打 `/remote-control`。Claude Code 第一次会问要不要启用 Remote Control，先在一个会话里答一次。
- **三层**：每个任务一个你自己的指挥聊天 → 总务 → 执行会话。任务卡、起跑话、执行规矩、交接的模板在
  [`templates/`](templates/)，指挥的做法在 [`playbook/lead.md`](playbook/lead.md)。
- **起之前先查**：起会话前先查名字、起跑话、日志路径。
- **真实时间**：`shepherd stamp` 打的状态行带真实时刻，不估。

## 模型怎么选

总务主要是读、汇总、传话，用便宜的模型就够。我们自己的总务先后跑过 OpenCode 接 Opus、OpenCode 接 DeepSeek、Codex，2026 年 11 月中起定在 Sonnet、effort medium，够用。贵的模型留给干难活的会话；
配置里的 `roles` 写每个角色用哪个工具、模型和 effort。

## 管到哪为止

| | shepherd-dispatch | [wombat-gate](https://github.com/liyifreddy/wombat-gate) | [dingo-pack](https://github.com/liyifreddy/dingo-pack) | [boobook-watch](https://github.com/liyifreddy/boobook-watch) |
|---|---|---|---|---|
| 管 | 会话：起、送话、状态、关、续起 | 提交：只交点名路径、一个队、每张卡一个 worktree | 本机：重活的内存和 CPU 名额、会话内存护栏 | 远程 GPU 机：看门、跑链、关机标记 |
| 不管 | 提交、分内存、看 GPU | 起 agent | 决定跑什么 | 管会话 |

在配置里接起来：把 `dingo-pack session … --` 写进 shepherd 的 `launcher_prefix`，会话的提交走 wombat-gate。

## 上手三步

1. **装**：`pip install shepherd-dispatch`（Python ≥ 3.9，零依赖），再装 Claude Code 的总务技能：
   `shepherd skill install`（拷到 `~/.claude/skills/shepherd-operator`；`--force` 覆盖改过的那份，旧的放 `~/.claude/skill-backups/`；OpenCode / Codex 见
   [`skills/README.md`](skills/README.md)，`shepherd skill path` 给出技能所在位置）。从本仓装：改用 `pip install .`。
2. **`shepherd op`**。第一次（还没有配置）先问语言（English、中文、Deutsch），列出本机找到的 agent 工具
   （装没装、能不能跑、登没登录、shepherd 能拿它做什么），再起**总务**（一个 code agent）带你配：用来干什么、
   项目和日志放哪、要几个指挥各管什么、干活的角色各用哪个工具和模型、一次最多开几个。它按你的语言写配置、
   起跑话模板和交接清单，跑 `shepherd doctor`，再带你走一遍试用会话：起 → 贴话 → 交 → 关。不想聊：
   `shepherd init --defaults [--lang en|zh|de]` 一步写最小配置（一个总务、一种干活角色，用找到的第一个 agent 工具）。配置里写 `"language": "zh"`（en|zh|de）就吃那门语言的状态词、横幅和提示句预设，只写要改的键。
3. **用**：跟总务说要起什么；`shepherd attach` 看各会话；说「收工」它就交接；第二天再 `shepherd op`。

一个人同时管几条线（研究 / 写作 / 运维）的整套配置：[`examples/multi-line-desk/`](examples/multi-line-desk/)，想这么用就照着改。

## 手动用（不经总务）

```bash
pip install shepherd-dispatch      # 从本仓装：pip install .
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
shepherd ls                       # 登记表：角色、工具、实际模型、窗口、原生 id、状态
shepherd send fix-parser --text "公开接口别改。"
shepherd status -v                # 读各会话日志末行的状态行
shepherd inbox --once             # 所有在跑日志里新出现的状态行和请求
shepherd close fix-parser
# 重启后：
shepherd resume --all-live --nudge
shepherd eod                      # 收工清单：在跑会话、没登记的窗口、后台等待循环、没交的活
shepherd eod --handover [-n]      # 总务交接：照清单走、生成下一任起跑话、标已移交
```

中文的状态词、第一句「你是 <名字>」和命名规则，整套在 [`examples/zh/config.json`](examples/zh/config.json)。

退出码：`0` 正常 · `1` 工具出错 / 超时 · `2` 输入不对、什么都没起 · `3` 起了但没核到、受阻、或没全部续起。

## Hermes Agent（装在 Windows 上也能从 WSL 起）

角色写 `{"tool": "hermes"}` 就用 [Hermes Agent](https://github.com/NousResearch/hermes-agent)。Hermes 装在 Windows、shepherd 跑在 WSL 里时不用另外配：WSL 里没有 `hermes`，shepherd 就起 `hermes.exe`（WSL 从 Windows 的 `PATH` 里找得到；找不到就写 `"adapters": {"hermes": {"bin": "/mnt/c/.../hermes.exe"}}`）。登录和选模型先在 Hermes 里做一次；角色里不写 `"model"` 就用它自己的默认模型。

两种起法：

| | `shepherd start`（交互式，平时用这个） | `shepherd run`（一次性，`hermes -z`） |
|---|---|---|
| Hermes 客户端里 | 看得到，名字就是 shepherd 的会话名；能看过程，也能在那里接着聊 | 列表里没有（`hermes sessions list --all` 才列出来） |
| `send`、`resume` | 能用 | 没有窗口，答完就结束 |
| 审批 | 按 Hermes 自己的设置，默认 `approvals.mode: smart`：它判断风险低的命令不问就跑，别的在窗口和客户端里问 | 所有命令都不问，直接批准 |

两种都有很多命令（一次性是全部）没人点头就跑，也没有沙箱：适合查资料，不适合改文件、删文件的活。shepherd 从不加 `--yolo`。

和别的工具不一样的地方：

- **会话名**：Hermes 会自己给会话起标题，第一句话写什么名字都不算数。shepherd 一认到会话就用 `hermes sessions rename` 改成会话名，这样改的标题 Hermes 不会再盖掉。标题不能重复：旧会话占着这个名字时，新的叫「名字 (id 开头几位)」。
- **它正忙时**：Hermes 正在跑一轮，`send` 和 `relay` 就按 Tab 而不是回车，话排进它的队列，这一轮做完再读。`send` 报 `queued`，别重发。要改正在跑的这一轮，用 `send --steer`（全都这样就配 `"send": {"hermes_busy": "steer"}`）：按回车，话直接进这一轮，但正好在一轮收尾时送到的，Hermes 可能会丢掉。它在问问题时（审批、选项）`send` 拒发：这时按 Enter 等于替你回答。
- **`send` 可能要等到一分钟**：Hermes 有时到正在跑的那一轮结束才把话记下来，`send` 会等。等完报 `not-delivered` 的，再送一次。
- **会话名后缀**：按工具给会话名加后缀时（`naming.tool_suffix`），Hermes 用 `hm`，和 `cc`、`codex`、`oc-ds` 并列；`examples/zh/config.json` 里都配好了。
- **它会改自己的技能文件**：Hermes 的「自我改进」在任何会话之后都可能改它自己 `skills` 文件夹里的文件，试验用的会话也算。shepherd 不去管，也不会改回来，隔一阵自己看一眼。
- **字符**：往 Windows 程序里贴，`→`、`·`、`“ ”`、`✓` 这类符号会丢（各种文字和全角标点不丢）。常见的 `send` 换成 ASCII 写法；有别的符号时整段存成文件，让 Hermes 去读。
- **路径**：Hermes 看到的是 Windows 路径，所以起跑话末尾会加一段说明 WSL 路径怎么对应（`adapters.hermes.prompt_note`，写 `""` 就不加）。WSL 里面的文件它的文件工具能读不能写；日志放在 `/mnt/<盘符>` 下最省事。
- **会话记录**：都经 `hermes sessions` 读，一次约一秒；用量和窗口是 Hermes 状态栏上的那两个数。它不给的（特别长的会话）标「未知」。

## 总务技能包和 shepherd up

shepherd 要有一个 code agent 来开：**总务**（Claude Code、OpenCode 或 Codex 都行），装上
[`skills/operator/`](skills/) 的技能。它按角色和模型起会话、投话并核到、在工具之间转话（Claude Code
会话之间能互发，跟 OpenCode、Codex 的会话发不了）、盯收件箱和各会话的上下文长度、出错次数，重启后续起，
每天写交接页。它给建议，拍板的是你。

你只记两条命令，其余都是总务的事：

```bash
shepherd op       # 在自己的终端起总务（续起，或上一任交接后新开下一任）
shepherd up       # （总务跑）建好今天的 tmux 会话，把该续的会话续起
shepherd attach   # 打开当前在用的 tmux 会话，不用记会话名
```

每个任务你自己开一个聊天当**指挥**跟进（[`playbook/lead.md`](playbook/lead.md)），总务帮着调度。
agent 什么语言都支持，想用哪种就跟它说。

`shepherd doctor` 查 tmux、各角色用到的 agent CLI、配置、状态目录和技能装没装。没有 tmux：
Debian/Ubuntu `sudo apt install tmux`，Fedora `sudo dnf install tmux`，macOS `brew install tmux`，
Windows 走 WSL。总务的设置在配置的 `roles.operator` 和 `operator` 一节；中文用词见
[`examples/zh/operator-skill.md`](examples/zh/operator-skill.md)；装技能见 [`skills/README.md`](skills/README.md)。

## 命令

| | |
|---|---|
| `op` / `up` / `attach` | 在当前终端起总务（不进 tmux）/ 建今天的 tmux 会话、先读各日志最后一条状态行再续起没完的会话（`operator.in_tmux` 为真时总务才起在第 0 窗口；`operator.remote_control` 为真时新起和续起都带 claude 的 Remote Control；`op` 等上一任交接时每分钟打一行：在等谁、等了多久、它最后一步在做什么）/ 打开它。重装后任何命令会把还跑旧代码的后台收件箱换成新的 |
| `doctor` | 查 tmux、agent CLI、配置、状态目录、总务技能 |
| `init` | 第一次配置：`--defaults [--lang]` 不问、一步写最小配置；不带就由总务带你配（没配置时 `op` 也走这条） |
| `name` | 按 `naming.make` 排出下一个会话名（每条线字母接着走；`--reserve` 占住） |
| `start` | 在 tmux 窗口起会话；先核名字、prompt、日志路径，再找原生 id 和实际回话的模型；`--name auto` 由工具排名字，起跑话里的 `{name}` 和 `prompt.footer` 自动填上；默认的 `prompt.footer_text` 要会话把报出去的关键内容边做边写进日志 |
| `run` | 无头版；日志没有状态行就再问一次 |
| `send` | 把话贴进会话窗口，并在它的会话记录里核到；超过 `send.max_bytes` 存成文件、只贴「请读 <文件>」；`-n` 只打印全文、目标窗口和用来核的号，不贴不按 |
| `stamp` / `notify` | 打一行带真实时刻的状态行（`status.stamp`）/ 会话直接告诉总务：收件箱里一行标记行 |
| `usage` | 各在跑会话的上下文用量（读会话记录），窗口大小用工具自己的数（Claude Code 是它的自动压缩窗口；Codex、OpenCode、Hermes 读它们自己记的；读不到，或会话已经用得比这个数还多，才用 `usage.context_window`，如 `{"claude-opus-*": 400000}`）、受阻 / 退回次数；到 ~80 % / ~90 % 给一句建议 |
| `inbox` | 扫登记表里在跑会话的日志，新状态行和请求进一个收件箱文件。没在跑时下一条 shepherd 命令在后台起一个；`--wake` 这时只等标记行 |
| `status` / `check` | 状态行读进登记表 / 核一份日志 |
| `ls` | 打登记表（`--md`、`--tsv`、`--all`、`--long`），已关却还在后台跑的会话也列出来（`closed · STILL RUNNING`）；先打一行「日志之后又回复过」：哪个会话在日志最后一次改动之后又回复过（读各自的会话记录），好让它在转出、提交、换班、关窗之前补进日志；表后再给每个「最近 stamp 进的日志和登记的不一样」的会话打一行，带改登记的命令 `relog <名> <日志>` |
| `close` / `eod` | 停下会话正在跑的那一轮、关窗、标为已关（它在日志最后一次改动之后又回复过时不关，`--force` 才关）。只关窗口，停得下的只有 Claude Code；OpenCode、Hermes 和带守护进程的 Codex 会在后台接着跑，所以 `close` 会去中断并核实：停了打 `stopped: <id>`，没停住打 `NOT STOPPED, the session still runs: <id>`、退出码 3。OpenCode 会话留在后台的命令，不带 `--force` 只点名、不停；`--keep-window` 什么都不停。OpenCode 会话顺带关掉 OpenCode 自己界面上的标签（会话不删，旧 `tabs.json` 留在状态目录 `tab-backups/`）/ 收工清单 |
| `resume` | 按原生 id 在原目录续起会话，分批、去掉编辑器带进来的环境变量；Claude Code 弹「Resume from summary」选项框时先替它选（`resume.summary_box.choose`，默认原样续起），选完才算续上 |

## 传话：`send`、`inbox`、`relay`

`send` 把一段话加抬头 `[发话人 -> 收话人 · #号]` 贴进登记表里那个会话的 tmux 窗口，再到它自己的会话记录（Claude Code 的 jsonl、OpenCode 的库、Hermes 导出的会话）里找这个号。还躺在输入框里就补一次 Enter，不连按；仍不到退 3，提示改走别的通道。窗口里还没有输入框（工具还在启动）时先等，一般 30 秒，Hermes 120 秒（`send.box_wait_seconds`、`send.box_wait_by_tool`），等不到就拒发，什么都不贴；工具已经退出、窗口里是 shell 的，马上拒发。两段话同时送给一个会话时排队，一段送完再送下一段（后一段最多等 `send.lock_wait_seconds`，180 秒）。每次投递记一行 `<state_dir>/deliveries.tsv`。

`inbox` 只扫登记表里在跑的会话的日志（不靠文件名通配，新命名的会话不会漏），新出现的状态行和请求关键词追加到 `<state_dir>/inbox.md`；登记在跑却找不到日志的也列出来。

`relay`（默认关，`relay.enabled`）：会话在日志里写一行 `RELAY -> <收件会话名>`，下面是正文，到空行或 `END RELAY` 为止；inbox 认出来用 send 投过去，可以跨工具。守住：收件人在登记表里且在跑、一段只投一次、单段大小上限、同一对会话单位时间次数上限；投不到的留在收件箱给人。细节见 [docs/dispatch.md](docs/dispatch.md)。

## 怎么用

三份短文，来自同时带很多会话时实际用下来的做法：

- [起会话与命名](docs/zh/sessions.md)——角色、哪个角色用什么模型、prompt 的形状、命名
- [派活与收件](docs/zh/dispatch-and-inbox.md)——任务卡、唯一的待办总表、送话、状态行、收件箱、验收
- [收工与续起](docs/zh/closing-and-resume.md)
- [使用模式](docs/zh/operating-model.md)：你、每个任务一个指挥聊天、总务 agent、执行会话；一天怎么走；第一次怎么配；从同类借了什么。指挥手册 [playbook/lead.md](playbook/lead.md)；卡、起跑话、固定尾段、交接页模板 [templates/](templates/)

英文版在 [docs/en/](docs/en/)，德语版在 [docs/de/](docs/de/)。

## 配置

一个 JSON 文件，按顺序取第一个找到的：`--config`、`$SHEPHERD_CONFIG`、`~/.config/shepherd/config.json`、`./.shepherd/config.json`（当前目录）。`shepherd up` 把自己用的那份经 `$SHEPHERD_CONFIG` 交给总务，总务在哪个目录都读同一份；`shepherd doctor` 显示实际用的是哪份。没写的保持默认（[`shepherd/config.py`](shepherd/config.py)）：角色、命名正则、prompt 第一句和日志路径的认法、状态词、tmux 模板、`launcher_prefix`、`env_unset`、续起节奏。别的工具：`"adapters": {"mytool": {"class": "my_module:MyAdapter"}}`，继承 `shepherd.adapters.Adapter`。

登记表是 `<state_dir>/sessions.tsv`（默认 `~/.local/state/shepherd/`），一会话一行，加文件锁写：`name role tool model effort window native_id cwd prompt_path prompt_sha256 log_path state started ended note`。状态：`running · waiting · done · stuck · closed`，外加 shepherd 自己用的 `starting · unverified · failed`。

## 平台与 agent

| 平台 | Claude Code | Codex | OpenCode |
|---|---|---|---|
| Linux | 🟡 原生 Ubuntu 24.04 主机 + tmux 3.4 实测（2026-12）：`doctor`、`init --defaults`、全部 292 个测试（含真 tmux 冒烟：start → send → inbox → resume，用替身 agent）绿；那台机上没跑真的 Claude Code；没有 CI | 🟡 同左；只有非交互 | 🟡 同左 |
| WSL2 | ✅ 2026-11：起会话、核到原生会话 id、贴话送到 | ❔ 非交互适配器只用假 codex 测过 | ✅ 2026-11：起会话、贴话送到；❔ 当时送达核对和 `resume` 读不了 OpenCode 2.0 的会话库（在修） |
| macOS | 🟡 有 tmux（`brew install tmux`），只用 POSIX；没测 | 🟡 同左 | 🟡 同左 |
| Windows 原生 | ❌ 要 tmux；请用 WSL2 | ❌ | ❌ |

Hermes Agent：✅ WSL2，2026-12，Windows 上的 Hermes 1.1.1：起会话、改名、贴话送到（空闲和忙时）、续起、一次性运行 · ❔ Linux / macOS 上的 Hermes 没测。

✅ 实测（附证据）· 🟡 推断（附理由）· ❌ 不支持 · ❔ 没测。「CI」指 GitHub 托管的运行机，不是一台真的该平台机器。

## 自测

```bash
python3 -m unittest discover -s tests -v
```

不调任何模型：claude、opencode、codex、hermes、tmux 都是 `tests/fakes/` 里的假的。

## 相关工具

四个出自同一套工作流的小工具，每个都能单独用。

- [wombat-gate](https://github.com/liyifreddy/wombat-gate)：让共用一个工作树的 agent 排队提交 Git，每次提交只含点名的路径。
- [dingo-pack](https://github.com/liyifreddy/dingo-pack)：在内存上限下给单机上的重活准入，并标出卡在内核里的进程。
- [boobook-watch](https://github.com/liyifreddy/boobook-watch)：让租来的机器上无人看守的 GPU 任务链接着跑，停了会告诉你。
- [shepherd-dispatch](https://github.com/liyifreddy/shepherd-dispatch)（本仓）：由一个调度 agent 在 tmux 里带多个命令行编程 agent，有收件箱，重启后能续起。

## 许可

MIT
