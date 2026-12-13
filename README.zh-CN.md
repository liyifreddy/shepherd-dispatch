# shepherd-dispatch

[English](README.md) · 中文 · [Deutsch](README.de.md)

[![test](https://github.com/liyifreddy/shepherd-dispatch/actions/workflows/test.yml/badge.svg)](https://github.com/liyifreddy/shepherd-dispatch/actions/workflows/test.yml) [![PyPI](https://img.shields.io/pypi/v/shepherd-dispatch)](https://pypi.org/project/shepherd-dispatch/)

**一个人带一群终端 AI 会话时用的会话台账 + 投递员。**
你说这个会话是哪个*角色*，shepherd 用对应的工具和模型在 tmux 窗口里起它，记下工具自己的原生会话 id 和实际回话的模型；替你把话送进会话并核实收到；把各会话日志里的状态行和请求收进一个收件箱；机器重启后一条命令把会话都接回来。

它不替人做决定。Python ≥ 3.9，只用标准库。交互会话支持 Claude Code 和 OpenCode，无头运行另支持 Codex，别的工具可以插进来。

## 管到哪为止

| | shepherd-dispatch | [wombat-gate](https://github.com/liyifreddy/wombat-gate) | [dingo-pack](https://github.com/liyifreddy/dingo-pack) | [boobook-watch](https://github.com/liyifreddy/boobook-watch) |
|---|---|---|---|---|
| 管 | 会话：起、送话、状态、关、续起 | 提交：只交点名路径、一个队、每张卡一个 worktree | 本机：重活的内存和 CPU 名额、会话内存护栏 | 远程 GPU 机：看门、跑链、关机标记 |
| 不管 | 提交、分内存、看 GPU | 起 agent | 决定跑什么 | 管会话 |

在配置里接起来：把 `dingo-pack session … --` 写进 shepherd 的 `launcher_prefix`，会话的提交走 wombat-gate。

## 上手三步

1. **装**：`pip install shepherd-dispatch`（Python ≥ 3.9，零依赖），再装 Claude Code 的总务技能：
   `shepherd skill install`（拷到 `~/.claude/skills/shepherd-operator`；OpenCode / Codex 见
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

## 总务技能包和 shepherd up

shepherd 要有一个 code agent 来开：**总务**（Claude Code、OpenCode 或 Codex 都行），装上
[`skills/operator/`](skills/) 的技能。它按角色和模型起会话、投话并核到、在工具之间转话（Claude Code
会话之间能互发，跟 OpenCode、Codex 的会话发不了）、盯收件箱和各会话的上下文长度、出错次数，重启后续起，
每天写交接页。它不替人做决定。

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
| `op` / `up` / `attach` | 在当前终端起总务（不进 tmux）/ 建今天的 tmux 会话、先读各日志最后一条状态行再续起没完的会话（`operator.in_tmux` 为真时总务才起在第 0 窗口；`operator.remote_control` 为真时新起和续起都带 claude 的 Remote Control）/ 打开它。重装后任何命令会把还跑旧代码的后台收件箱换成新的 |
| `doctor` | 查 tmux、agent CLI、配置、状态目录、总务技能 |
| `init` | 第一次配置：`--defaults [--lang]` 不问、一步写最小配置；不带就由总务带你配（没配置时 `op` 也走这条） |
| `name` | 按 `naming.make` 排出下一个会话名（每条线字母接着走；`--reserve` 占住） |
| `start` | 在 tmux 窗口起会话；先核名字、prompt、日志路径，再找原生 id 和实际回话的模型；`--name auto` 由工具排名字，起跑话里的 `{name}` 和 `prompt.footer` 自动填上 |
| `run` | 无头版；日志没有状态行就再问一次 |
| `send` | 把话贴进会话窗口，并在它的会话记录里核到；超过 `send.max_bytes` 存成文件、只贴「请读 <文件>」；`-n` 只打印全文、目标窗口和用来核的号，不贴不按 |
| `stamp` / `notify` | 打一行带真实时刻的状态行（`status.stamp`）/ 会话直接告诉总务：收件箱里一行标记行 |
| `usage` | 各在跑会话的上下文用量（读会话记录）、受阻 / 退回次数；到 ~80 % / ~90 % 给一句建议 |
| `inbox` | 扫登记表里在跑会话的日志，新状态行和请求进一个收件箱文件。没在跑时下一条 shepherd 命令在后台起一个；`--wake` 这时只等标记行 |
| `status` / `check` | 状态行读进登记表 / 核一份日志 |
| `ls` | 打登记表（`--md`、`--tsv`、`--all`、`--long`） |
| `close` / `eod` | 关会话和窗口 / 收工清单 |
| `resume` | 按原生 id 在原目录续起会话，分批、去掉编辑器带进来的环境变量 |

## 传话：`send`、`inbox`、`relay`

`send` 把一段话加抬头 `[发话人 -> 收话人 · #号]` 贴进登记表里那个会话的 tmux 窗口，再到它自己的会话记录（Claude Code 的 jsonl、OpenCode 的库）里找这个号。还躺在输入框里就补一次 Enter，不连按；仍不到退 3，提示改走别的通道。每次投递记一行 `<state_dir>/deliveries.tsv`。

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

✅ 实测（附证据）· 🟡 推断（附理由）· ❌ 不支持 · ❔ 没测。「CI」指 GitHub 托管的运行机，不是一台真的该平台机器。

## 自测

```bash
python3 -m unittest discover -s tests -v
```

不调任何模型：claude、opencode、codex、tmux 都是 `tests/fakes/` 里的假的。

## 相关工具

四个出自同一套工作流的小工具，每个都能单独用。

- [wombat-gate](https://github.com/liyifreddy/wombat-gate)：让共用一个工作树的 agent 排队提交 Git，每次提交只含点名的路径。
- [dingo-pack](https://github.com/liyifreddy/dingo-pack)：在内存上限下给单机上的重活准入，并标出卡在内核里的进程。
- [boobook-watch](https://github.com/liyifreddy/boobook-watch)：让租来的机器上无人看守的 GPU 任务链接着跑，停了会告诉你。
- [shepherd-dispatch](https://github.com/liyifreddy/shepherd-dispatch)（本仓）：由一个调度 agent 在 tmux 里带多个命令行编程 agent，有收件箱，重启后能续起。

## 许可

MIT
