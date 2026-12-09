# 使用模式：一个人 + 指挥聊天 + 总务 agent + 一群会话

> 各角色怎么配合、一天怎么走、第一次怎么配、从同类借了什么。
> 模板：[`../../templates/`](../../templates/) · 指挥手册：[`../../playbook/lead.md`](../../playbook/lead.md)（英文，可直接贴进聊天；指挥会用你的语言回）。

## 谁是谁

| 谁 | 是什么 | 做什么 | 不做什么 |
|---|---|---|---|
| **你** | 人 | 守两道闸：方向（选哪条路、花钱、花额度）和放行（上贵机器、合进交付、对外）；回答「请指挥定」里转上来的事 | 平时不敲 shepherd 命令 |
| **指挥（lead）** | 一个聊天，一个任务一个（几件事就开几个） | 和你对齐、写卡、给总务编号下令、验收、记你的原话和决定 | 不跑命令；不全量读日志 |
| **总务（operator）** | 一个 code agent（如 Claude Code），在 tmux 第 0 个窗口，装了 operator 技能 | 用 shepherd 起、贴话、续起、关会话；盯收件箱；跨工具转话；每天交接 | 不做决定；不读秘钥；不做没编号的事 |
| **执行会话** | tmux 窗口里的 Claude Code / OpenCode / Codex | 一张卡一个会话；写日志、状态行、请求关键词 | 不互相直接发话；不写卡外路径 |
| 可选工人 | 带浏览器的调研 agent（如 Hermes）、云端会话 | 调研、长时间无人值守地读 | 由人手贴起，按名字登记 |

为什么要总务：Claude Code 会话之间能互发，但发不到 OpenCode、Codex；聊天里的指挥按不了终端的键。总务是唯一一个「每句话都投到、并核到」（`shepherd send`）的地方，不管对面是哪家工具。

## 流程图

```text
            你
             │  拍板（两道闸）· 把指挥的话贴给总务
             ▼
   ┌──────────────────┐     编号的一条话      ┌───────────────────────────┐
   │ 指挥（聊天）       │ ────────────────────▶ │ 总务（tmux 第 0 窗）         │
   │ 卡 · 验收 · 待办表 │ ◀──────────────────── │ shepherd start/send/close  │
   └──────────────────┘   登记表 + 收件箱       │ shepherd inbox · resume    │
          ▲  只读被点名的日志段                    └─────────────┬─────────────┘
          │                                                   │ 起 · 贴（核到）
          │                          ┌─────────┐ ┌─────────┐ ┌─────────┐
          └──── 日志（状态行、请求关键词）│ claude  │ │ opencode│ │ codex   │  第 1..n 窗
                                     └─────────┘ └─────────┘ └─────────┘
```

执行会话和 shepherd 之间的约定：[`templates/worker-rules.md`](../../templates/worker-rules.md)（中文版 [`examples/zh/worker-rules.md`](../../examples/zh/worker-rules.md)）。收件箱只认照它写的行。

## 你只记两条命令

```bash
shepherd op       # 在自己的终端里：续起今天的总务；上一任交接了就新开下一任
shepherd op       # 新开的总务由 shepherd 在后台按首句找原生 id、核模型，填好后状态转 running（operator.bind_wait_seconds，默认 600）
shepherd attach   # 打开放执行会话的 tmux 会话（不用记会话名）
```
总务不在 tmux 里，tmux 只放它起的会话。其余都是总务用的，它的第一步是 `shepherd up`（建今天的 tmux 会话、续起在跑的会话）（`up` / `attach` / `doctor` 和总务技能见 README「总务技能包和 shepherd up」一节）。

## 一天

1. **早上 / 重启后**：在终端敲 `shepherd op`；总务起来先 `shepherd up` 把其他会话拉回来（先读各日志最后一条状态行，只续还没完的；完成、已关闭、已移交的不续；`up -n` 同样列出）；第一条 shepherd 命令发现收件箱没在跑会自己在后台起一个；要看执行会话就 `shepherd attach`。总务读昨天的交接页、`shepherd ls` 和收件箱，报还开着什么、什么在等你。
2. **指挥**：每个任务开（或照交接页的开场话新开）一个指挥聊天；它先回「我理解的任务 / 打算怎么做 / 缺什么」，你把要定的定掉。
3. **派活**：指挥写卡和编号的话，你贴给总务（一条话一件事）；总务 `shepherd start` 起会话，逐个报「核到」。
4. **白天**：执行会话写日志，状态行用 `shepherd stamp` 打（时刻是真的），要总务看的用 `shepherd notify`；收件箱收「完成 / 等待 / 受阻 / 请决定」并叫醒总务（`inbox --wake`）；总务定时或被问时把登记表和收件箱贴给指挥；指挥只读被点到的日志段。你只回答闸口上的问题。
5. **交件**：完成 → 指挥验收（回原文抽核；要对外的派没参与的会话独立核）→ 过了 `shepherd close`。
6. **上下文长了**：执行会话写交接段、停下等；总务起接班会话。总务和指挥自己也一样：到上下文约 80% 准备、90% 交接，或按天交接。
7. **晚上**：你说「收工」，总务跑 `shepherd eod --handover`，照交接清单（`templates/handover-operator.md`：关已完成的会话、登记、归档、提交、写交接页、从模板生成下一任起跑话、写交接状态行）一步步走；哪步没过就停下说缺什么，下一任起跑话就位才标已移交。
   没交接就过了夜（忘了、机器断了）：第二天早上的 `shepherd op` 先补交接——上一任还在跑，就打印一段「请交接」的话让你贴过去；不在了，就无头续起它、把话发进去，等它交接（默认 20 分钟），再起下一任。你只敲 `shepherd op`。重启后 `shepherd op`，再由总务 `shepherd up` 按原生 id 续起。

## 第一次怎么配

要有 Python ≥ 3.9、tmux，和至少一个手动登录过的 agent 工具（交互会话用 Claude Code 或 OpenCode；Codex 只做无头）。

1. **装**：`pip install .`，再装总务技能（`skills/README.md`）。
2. **没有配置时敲 `shepherd op`**，进第一次模式：
   1. **选语言**：English、中文、Deutsch。之后的提问、生成的模板、新配置里的状态词都用这个语言（`--lang xx` 跳过这一问）；
   2. **本机有什么**：一张表，列 tmux 和它认得的 agent 工具（Claude Code、OpenCode、Codex、Gemini CLI、Qwen Code、Aider、Cursor CLI）：装没装、能不能跑（`--version`）、登没登录（只看凭据文件 / key 变量在不在，什么都不读；`?` = 看不出）、shepherd 能拿它做什么。缺 tmux 给你这个系统的安装命令；一个能用的都没有就说明白、停下；
   3. **总务带你聊**（先写一份草稿配置，`setup.stage: chat`）：用来干什么、项目目录、日志放哪、要几个指挥各管什么（名字你起）、干活的角色各用哪个工具 / 模型（按探测表给建议）、一次最多开几个。剧本是技能里「First-time setup」一节；
   4. 它把回答写进一个文件，跑 `shepherd init --answers <文件>`：按你的语言写配置、下一任总务的起跑话模板、交接清单、干活会话的起跑话模板，再跑 `shepherd doctor`；
   5. **试用会话**：起一个只有一行卡的干活会话，带你走一遍 起 → 贴话（`send`，核到）→ 交（收件箱出它的完成行）→ 收（`status`、`close`），然后 `shepherd init --finish`。半路停了，下次 `shepherd op` 从同一步接着来。
3. **不想聊**：`shepherd init --defaults [--lang en|zh|de]` 探测本机、一步写最小配置（一个总务、一种干活角色，用第一个能跑的 agent 工具），打印「下一步：shepherd op」。
4. **指挥**：每个任务开一个聊天，贴 [`playbook/lead.md`](../../playbook/lead.md)，再加一行「任务：… 待办表：… 卡放在：…」。

一个人管几条线的整套配置，照着改比从零配省事：[`examples/multi-line-desk/`](../../examples/multi-line-desk/)。

tmux 一句话：关了终端会话照跑，每个 agent 一个窗口。装：Debian/Ubuntu `sudo apt install tmux`，Fedora `sudo dnf install tmux`，macOS `brew install tmux`，Windows 在 WSL 里装（`wsl --install` 后照 Ubuntu）。看：`shepherd attach` 后 `Ctrl-b w` 列窗口、`Ctrl-b 数字` 跳过去、`Ctrl-b d` 退出来（都还在跑）。

语言：agent 跟你说同一种语言；状态词和关键词按配置不变。

## 和 wombat / dingo / boobook 的分工

| 工具 | 管什么 | 和 shepherd 在哪接上 |
|---|---|---|
| shepherd-dispatch | 会话：起、话、状态、关、续起 | — |
| wombat-gate | 共用仓里的提交；一张卡一个 worktree | 卡写「只准写：自己的 worktree」，会话经它提交 |
| dingo-pack | 本机内存/CPU 名额、会话内存护栏 | `launcher_prefix` 写 `dingo-pack session … --` |
| boobook-watch | 远端 GPU 机器、实验链 | 它的事件文件可以作为收件箱的另一个来源 |

## 从同类借了什么

| 同类 | 借了 | 改了 | 刻意不做 |
|---|---|---|---|
| Claude Code agent view / agent teams | 含「等输入」的状态；指挥 + 队员；按原生 id 续起 | 状态来自会话自己写的日志，跨工具 | 默认每会话一个 worktree（隔离按需交 wombat） |
| claude-squad、ccmanager、agent-deck | tmux 窗口；状态灯；崩溃后恢复 | 状态是带理由的一行字，不是猜的忙/闲 | 再做一个 TUI |
| vibe-kanban、claude-task-master | 先写任务再让 agent 跑 | 卡多了「先读 / 只准写 / 判据 / 停下条件」和验收人 | 看板服务、数据库 |
| GitHub Agent HQ | 多家 agent 一个入口 | 本机、免费、用你已有的订阅 | 托管、绑 GitHub |
| OpenHands Agent Canvas | 一个控制点管多种 agent | 控制点是一个 code agent + 一份纯文本登记表 | 要跑 Docker/VM 平台 |
| BMAD、MetaGPT、CrewAI（角色） | 角色各有文档 | 角色映射到配置里的工具 + 模型 + effort；验收也是角色 | 固定的角色流水线 |
| cmux 通知环、Happy、Dispatch | 有事要你时告诉你 | 收件箱文件，指挥读它而不读全部日志 | 手机推送、远程遥控 |
| Jules / Devin / Factory / Warp 云端舰队 | 多任务并行 | 并行受本机（dingo）和你的注意力约束 | 云机器、按任务计费 |

它们都没有、这套补上的：一件活一张卡、带状态行和请求关键词的日志、核到的投递、不由作者自己做的验收、交接页。
