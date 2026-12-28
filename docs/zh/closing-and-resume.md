# 收工与续起

> 事做完就关会话，停之前看清还有什么在跑，重启后把会话都接回来。命令：`close`、`eod`、`resume`。

## 一任务一会话，做完就关

做完还开着的会话占内存、把「在跑几个」数乱，还容易让人把下一段话贴进错的窗口。

```bash
shepherd close A-1118-ab001-parser-cc            # 标为关闭，关窗
shepherd close A-1118-ab001-parser-cc --keep-window --note "留着答疑"
```

**`close` 关的是什么。** Claude Code 就跑在窗口里，关窗就停。其他几样的窗口只是显示，那一轮跑在后台：OpenCode 2.x 在它的后台服务里，Hermes 在它的 gateway 里，Codex 用守护进程时在守护进程里。所以 `close` 先把那一轮停下再关窗：OpenCode 请后台服务中断（子会话一起），Hermes 在窗口里按 Ctrl+C（排队的话会接着跑，就再按），Codex 按 Esc。然后看着，连续 3 秒没有东西在跑才算停：打 `stopped: <id>`；30 秒还停不住，打 `NOT STOPPED, the session still runs: <id>`，退出码 3；问不出来（`cannot tell …`）也是 3。这几种情况登记表都标已关，只要那一轮还在跑，`ls` 就一直显示 `closed · STILL RUNNING`，再 `close` 一次就再试一次。Hermes 和 Codex 要靠窗口才停得了，窗口已经没了的，`close` 会写明手工怎么停。OpenCode 会话留在后台的命令跑完时，会给会话再开一轮，关了也一样：不带 `--force` 只点名、不动它，带 `--force` 一起停。Hermes、Codex 留在后台的命令不查。`--keep-window` 什么都不停。会话都不删。

`close` 先比一下：会话记录里它最后一次回复（回用户打的或总务贴的话）的时间，和它日志最后一次改动的时间。回复晚了超过 `inbox.reply_after_log_minutes`（5 分钟）就不关、说清楚：那之后说的可能没进日志，而指挥和别的聊天只读日志。先让它补，再关；`--force` 照关。`ls`、`up`、`op`、`inbox unread` 对每个会话都打同一条提示（「日志之后又回复过：…」；`status` 写在那一行后面），转给指挥、提交、换班之前也能看到。读 Claude Code 的会话记录、opencode 的库、codex 的 rollout 文件；读不到的标「回复时间未知」，不瞎报。设 `0` 关掉。

## 日志的收尾段

每份日志最后一段写下一个会话从哪接：做到哪、交付物在哪（完整路径）、下一步、先读什么。整段覆盖，只写现状。下一个会话可能换了模型、换了工具，它只读这一段。

上下文长了或者进了下一阶段，就照这一段新开一个会话接班，不在长对话里续：长上下文更贵，也更容易丢掉前面定过的事。

## 收工清单

```bash
shepherd eod --md
```

总务自己交接时，`shepherd eod --handover` 各步都过了才在登记表里打标记（备注里 `handed-over`）；`shepherd op` **只认这个标记**起下一任，不认日志行。所以先跑 `eod --handover`，再写交接状态行。

打四张清单：

1. 在跑的会话和状态；
2. 不在登记表里的 tmux 窗口；
3. 后台等待循环（`until … sleep`、`while … sleep`、`watch -n`、长 `sleep`）——没人登记过，要么停掉，要么写明故意留着；
4. 还没交的活。

没人停的轮询，盯的机器没了它还在转。会话也不要给自己定「每 15 分钟看一遍」：会话不会自己醒。

## 重启后续起

重启后 tmux 空了，但每个会话的记录还在盘上，登记表里有每个会话的原生 id 和工作目录。

```bash
shepherd resume --all-live              # 所有没交、没关、没失败的
shepherd resume A-1118-ab001-parser-cc B-1118-ab002-docs-cc
shepherd resume --all-live --nudge      # 续起后往每个窗口打一句「读日志最后一段接着做」
shepherd resume --all-live -n           # 只打命令，不起
```

对每个会话：

- 用**登记表里的原生 id**（`claude --resume <id>`、`opencode --session <id>`）；`start` 时没核到 id 的，按 `start` 的办法再在会话文件里找一次；还找不到就列为没续起，从不猜 id。名字按整词比对（`w1` 不会认成 `w10`）；`--dry-run` 不写登记表。id 对应的会话文件已经不在的，跳过并列出来。
- 在会话**自己的工作目录**开新窗口。Claude Code 的会话按目录存，从别的目录续找不到。
- 去掉 `env_unset` 里的变量，默认 `CLAUDECODE`、`CLAUDE_CODE_*`、`VSCODE_*`。前两个让 agent 以为自己跑在另一个 agent 里面；`VSCODE_*` 是从编辑器终端里跑 shepherd 时带进来的：agent 会去连那个编辑器的 IPC 套接字和 git 密码助手，重启后它们已经不在了，而 tmux 服务会把这些变量带给之后开的每个窗口。所以 tmux 服务本身也不带它们起。
- 一条命令续多个：`shepherd resume A B C …` 或 `--from-file 名单.txt`（一行一个名）。先对整批跑一次 `resume.gate_cmd`（内存门，例如 `dingo-pack run --heavy --mem {mem} -- true`，`{mem}` = 个数 × `resume.mem_per_session`），门说不行就一个不续（退 5）。然后按 `resume.parallel`（默认 4，`--parallel`）一波一波开，同一波里彼此隔 `resume.gap_seconds`（默认 3 秒，`--gap`）；每波都核到（窗口在 `resume.verify_seconds` 内出现工具的输入框）再开下一波，窗口一开就退出的算没续上。大的 Claude Code 会话续起时先弹选项框（「Resume from summary (instant, recommended)」/「Resume full session as-is」），它那行带 ❯ 的选项长得像有字的输入框，以前会被当成就绪、接着 send 被拒。现在认得出这个框（`resume.summary_box`），按 `choose` 替它选（默认 `full` 原样续起；`summary` 摘要续起；`ask` 留给人），选完才报「resumed … picked …」。没选或按键不起作用的，报「没续上：停在 Resume from summary 选项框」和下一步，`--send` 也不往里贴。`--send 文件` 给每个开了的窗口贴同一句，和 `shepherd send` 同一套投递（输入框没按时出现的，send 再等一次，还没有就拒发；send 照样不碰有人打了字的框、照样对转录核），每个结果都打出来。最后打一张表：名 · 续上 / 没续上 · 窗口 · 原因。`--max N` 仍可限一次的个数（`resume.max_batch`，0 = 不限）。
- 开窗前把它的日志记成已读到当前末尾（连状态行的指纹）：续起前写的状态行（旧的「已交」）不再进收件箱，只有续起后新写的才进。
- 窗口还开着的跳过（`--force` 另开一个）。

`--nudge` 等 `resume.nudge_wait` 秒后往每个窗口打 `resume.nudge`，默认是「你被重启了，读日志最后一段……接着做」。在等人回话的会话别加，不用打扰它。要确认话送到了，用 `send`。

退出码：`0` 全部续起 · `2` 输入不对 · `3` 这次没续或没核到（窗口还开着、超过 `max_batch`、没见到输入框、`--send` 没核到；stderr 列出）· `4` 有**续不起**的 · `5` 内存门说不行 · `1` tmux 出错或窗口一开就退。

### 续不起的先列出来

没有原生 id、或 id 在工具那边已经找不到的会话，重启后回不来，上下文就丢了。这是事故，不是小事：`resume` 和 `up` 把它们列成表放在**最前面**，退出码 `4`：

```
续不起的在册会话 1 个：
  - B-1201-ab007-import-oc · opencode · no native id registered, none found · look in opencode database …
```

只要有在跑的会话没有可用的 id，`ls`、`status`、`up`、`op` 第一行就打 `resume.cannot_ls_banner`（「N 个在册会话重启后续不起（…）」），趁还没重启补上。

### `shepherd backfill [-n] [名字 …]`

从工具自己的存储里给登记表补原生 id：Claude Code 查会话目录下的会话文件，opencode 查它的数据库（2.x 的 `session_v2` / `session_message`，老版本的 `part` / `message`），按首句（`prompt.first_line`，老起跑话再按到名字为止的短式）找登记之后建的会话。`-n` 只列；不带就写进登记表（备注 `native id backfilled <时刻>`，`starting` / `unverified` 改 `running`）。点名时有 id 的也核一遍。多个匹配取会话目录下最新的，并打出个数。还有找不到的退出码 `3`。

opencode 2.x 的会话存在 `session_v2` / `session_message`，老版本在 `part` / `message`，两样都读。`opencode --session <id>` 遇到不认识的 id 会新建空会话，所以 `resume` 先核 id 在库里。

### tmux 不响应

每次调 tmux 最多等 `tmux.timeout` 秒（默认 10）。tmux 服务器 100% 空转时什么都不回；shepherd 不陪它挂着，退出码 `1`，打 `tmux.hung_msg`（「tmux 服务器没响应（pid N）……」）：kill 掉那个 pid，再 `shepherd up` 重建。收件箱循环照样扫日志。

## 进程护栏

如果 agent 跑在内存护栏下，写进 `launcher_prefix`，`start` 和 `resume` 都会用：

```json
{"launcher_prefix": ["dingo-pack", "session", "--name", "{name}", "--max", "8G", "--"]}
```
