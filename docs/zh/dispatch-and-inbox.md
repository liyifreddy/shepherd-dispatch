# 派活与收件

> 任务卡、唯一的待办总表、送话并核到、状态行、收件箱、验收交件。命令：`send`、`inbox`、`status`、`check`。

## 没有卡不派活

聊天里一句「把那个修一下」，三天后没人记得，也没人说得清算不算做完。卡是验收的依据、交接的依据，也是查重的依据。

```markdown
# 卡 <号> · <名字>
查重：<以前哪张卡 / 哪份文档说过什么；本卡新在哪>
> 派给：<角色 / 工具> · 先读：<文件 · 节（读法）> · 只准写：<路径> · 不准：<…>

## 为什么做
回答什么问题；每种结果改变哪个决定。
## 做什么
分步；每步写清「先出草案等确认」还是「直接做」。
## 判据
可核对的条件。事先写几种结果：做成 · 没做成 · 被别的问题挡住 · 对不上任何一种。写之前先算一遍能不能达到。
## 交
交什么、放哪、谁验收。碰到 <…> 停下回报。
```

每张卡共用的停下条件：清单外的改动；要动别人的文件、会话或共用配置；超出已有授权花钱或占稀缺资源；对外发布；判据互相矛盾。

## 唯一的待办总表

最贵的错不是做错，是定了的事没进清单。只记一张表：

```markdown
| 号 | 件 | 谁 / 卡 | 状态 | 下一步 / 等什么 |
|----|----|---------|------|----------------|
```

- 一出现就当场加一行：人的决定、台上的待办、别的线交过来的事。
- 回人之前扫一遍「在做 / 等条件」的行。
- 开工、收工各全表过一遍。
- 行不消失，最后只能是「完」或「不做」（写原因和谁说的）。

## 送话并核到

往 tmux 窗口里贴字会悄悄失败：会话正忙、字躺在输入框里、漏了一个字符。所以送和核是一个动作：

```bash
shepherd send A-1118-ab001-parser-cc --file reply-3.md
shepherd send A-1118-ab001-parser-cc --text "用 tests/data 里的样例，不连线上接口。"
```

`send` 先看输入框：里面有字（有人正在敲）就拒（`refused · input box not empty`），什么都不贴、不按；只有一种例外：框里正好是这一句、没有别的字（上一次 send 贴进去、回车丢了，`<state_dir>/last_paste.json` 记着它的内容和号，也记着工具给它画的 `[Pasted text #N …]`），这时不拒、不再贴，补一次回车，照它原来的号核到；前后多了字、占位的编号不同、只看得见一部分，都照拒。框是空的才加抬头 `[发话人 -> 收话人 · #号]` 贴进去，再去会话自己的记录里找这个号；还在输入框里就补按一次回车；仍然没到就退 3（「改走别的通道」），不连按回车或 Esc。每次投递在 `<state_dir>/deliveries.tsv` 记一行。`send -n` 是演练：打印带抬头的全文、目标窗口、输入框现状和要核的号，不贴不按、不记投递。细节见 [`../dispatch.md`](../dispatch.md)。

对方正忙时话先进它的待发队列：Claude Code 屏上显示「Queued」、会话记录里记一笔排队（opencode 记在 pending 表）。`send` 认出来就算送到，结果写 `queued`（退出码 0）：这一轮做完它会读到，别重发。

看输入框时带颜色抓屏（`capture-pane -e`），并看光标：光标前面的字算打的；光标后面的字，只有画法和这个工具的提示字一样时才不算（Claude Code、Codex：暗色；opencode：占位字用框下面一行的淡色；Hermes：斜体、同一种颜色；`send.ghost_sgr` 可以另加颜色）。拿不准就拒。屏上没有输入框就先等（30 秒，Hermes 120 秒），等不到就拒；窗口里是 shell 时从不往里贴。

回复第一行写给谁，末尾写「如果你不是 <名字>，只回『发错了』，别的什么都不做」。贴错窗口是常事，这句让对方能自己认出来。

会话之间不直接互发。A 要 B 知道的事，写进自己的日志，从那里送过去：人用一条 `send` 送；或者打开 `relay`，由 `inbox` 把 `RELAY -> <名字>` 段投过去（默认关；只投给登记在跑的会话，一段只投一次；不投给自己；段里遇到状态行就到此为止，状态行照常进收件箱；超过 `relay.max_lines` 行还没闭合的段不投，报进收件箱）。

## 状态行

每个会话在日志末尾只留**一行**状态行，状态变了就改这一行：

```text
[status 14:05] done · 解析器能处理空文件；测试绿；分支好了
```

固定状态：`running · waiting · done · stuck · closed`。用什么词都行，在 `status.aliases` 里映射过去（中文一套见 `examples/zh/config.json`）。一行要说清在做什么、几点完、要谁定什么；`stuck` 和 `waiting` 一定写清卡在哪、等什么。

```bash
shepherd status -v     # 把每个在跑会话的最后一行读进登记表
shepherd check --log notes/ab001.md
```

## 收件箱

```bash
shepherd inbox            # 常驻；--once 只扫一轮
```

扫的是**登记表里**没关的会话的日志，不写死文件通配，所以换了字头的新会话不会漏。新出现的状态行、「受阻」、找操作手的请求、自定义关键词追加进 `<state_dir>/inbox.md`。登记在跑却找不到日志的也列出来。收过的行（会话 + 行文本，状态行自带时刻）不收第二遍：日志里删行、改行变短、从头重读时也只收没见过的。

常驻的收件箱每轮写 `<state_dir>/inbox_heartbeat.json`。没有这个文件、超过三轮没更新、进程没了、或 `--wake` 退出后没再挂，`ls`、`status`、`eod`、`up`、`op` 第一行就打 `inbox.dead_banner`：后台收件箱死了，下一次谁跑 shepherd 都会看到。`inbox.warn_dead: false` 关掉。

到了预计时刻还没有完成证据，就当它出事了，马上去看，不是「再等一会儿」。

### 未办与已办

每条标记行（`!!`）带一个短 id，例如 `- [ ] 14:05 !! w1: 【状态 14:05】已交 · 卡 7 #k3x9a`。`shepherd inbox unread` 列出所有还没勾的标记行（全量、不截断），末行「未办 N 条」；`shepherd inbox ack <id …>` 勾掉（变 `- [x]`），`--all-before HH:MM` 勾掉那个时刻之前的全部未办。`inbox --wake` 退出时把全部未办行打出来，不只是刚来的那条。有未办时 `ls`、`status`、`up`、`op` 第一行打 `inbox.unread_banner`，`eod --handover` 停在第 1 步前把它们列出来。措辞在 `inbox.unread_banner`、`inbox.unread_footer`。`unread` 和 `ack` 只读一遍文件（线性时间）。

收件箱按天加标题行 `## YYYY-MM-DD`。常驻收件箱每天一次把超过 `inbox.archive_days` 天（默认 2；第一个标题之前的老行也算老）的行挪进 `inbox.archive_dir`（`<state_dir>/inbox-archive/<日期>.md`），没勾的标记行留着不挪，首页保持小。`shepherd inbox rotate` 立刻做一次；`archive_days: 0` 永不挪。

## shepherd 替你记着的几件事

天天用下来，靠人记、靠手写容易出错的，现在由工具做：

- **收件箱自己在。** 没有常驻收件箱在跑（从没起、被杀、机器重启）时，下一条 shepherd 命令——`op`、`up`、`ls`、`status` 等，除 `inbox`、`init`、`stamp`、`notify`、`check`——在后台单例起一个（`inbox.lock`；输出在 `<state_dir>/inbox.out`），并在 stderr 说一句。shepherd 起的会话里跑的命令不起，免得收件箱挂在干活会话底下。关掉：`inbox.autostart: false` 或 `SHEPHERD_INBOX_AUTOSTART=0`。
- **`inbox --wake` 只盯着。** 常驻收件箱在跑时，`shepherd inbox --wake` 不扫日志、不写心跳，只等收件箱文件里出现新的标记行就退出。没人盯着时标上的行，下一次 `--wake` 一起来就叫醒（`<state_dir>/wake_offset.json`）。只当会叫醒 agent 的后台任务跑，不要在 shell 里加 `&`：那样退出了也叫不醒谁。Claude Code 里用 Bash 的 `run_in_background`；Code Mode 会话不收这个参数，用 ``await $`shepherd inbox --wake`.timeout(3000)``（3 秒后自动转后台）。
- **叫醒器登记在册。** `inbox --wake` 等着的时候写 `<state_dir>/waker.json`（pid、时刻），退出时删掉；它的末行就是重挂命令（`inbox.rearm_line`）。有总务在册、却没有叫醒器在等时，在执行席以外跑的任一 shepherd 命令第一行打 `inbox.no_waker_banner`（`inbox.warn_no_waker: false` 关掉）。Claude Code 的总务另有 Stop 钩子 `shepherd hook stop`：只认总务本人——`$SHEPHERD_ROLE` 等于 `operator.role` **且** `$SHEPHERD_NAME` 是登记表里没关、没交的总务名（`shepherd op` 两个都带；只有角色、完全没名字的也算，那是旧版 `op` 起的总务）——且没有叫醒器在等，就挡住这一轮结束、回 `inbox.stop_hook_msg`；别的会话、出任何错、连挡 `inbox.stop_hook_max_blocks` 次之后都放行。`inbox.stop_hook: false` 关掉。`shepherd hook snippet` 打出 settings.json 那一条，`shepherd doctor` 查它装没装。叫醒器只归总务：执行席里跑 `inbox --wake` 只打 `inbox.not_operator_waker`、退 0，不碰在等的那个。
- **会话不继承身份。** `start` / `resume` 在会话自己的命令行上写死 `SHEPHERD_ROLE=<它的角色>`（没角色就去掉）和 `SHEPHERD_NAME=<它的名字>`，盖过 shell 或 tmux 服务器里带来的；tmux 服务器起的时候不带这两个，`up` 还会从服务器全局环境里去掉它们（`tmux set-environment -g -u`）——否则从总务 shell 起的服务器会把总务的角色传给之后开的每个窗口。
- **收件箱卡死不挡路。** 读登记表不拿锁（写都是先写临时文件再一次换名，读到的总是完整的一版）；写登记表（`start`、`close`、`send` 等）等锁最多 `registry.lock_timeout` 秒（默认 15），等不到就说「锁被 pid X（是什么）握着 N 秒」、退出码 5，不干等；收件箱文件的锁同样限时。收件箱每一轮：每份日志在辅助线程里读、最多 `inbox.log_timeout` 秒（默认 5，读不动就这轮跳过、记一行、下轮再试）；花满 `inbox.pass_budget` 秒（60）剩下的留到下轮；一轮超过 `inbox.pass_timeout` 秒（150）还没完，就把所有线程的 Python 栈写进 `inbox.out` 并自己退出（证据留下、锁放掉）。心跳超过宽限、进程还在、还握着 `inbox.lock` 的常驻收件箱算卡死：下一条 shepherd 命令（或某条命令等锁时发现持锁的就是它）自动先 TERM、再 KILL，换一个新的；还杀不掉（卡在内核、D 状态）就把它握着的锁文件换名成 `*.stuck-<pid>-<时刻>` 绕开，`ls` / `status` / `up` / `op` 第一行一直报 `inbox.bypass_banner`，直到那个进程消失。手动：`shepherd inbox restart`。
- **要人看的都叫醒。** 标 `!!` 的：状态落在 `inbox.attention_states`（默认 `done`、`waiting`、`stuck`，所以 `status.aliases` 里映射到 `waiting` 的词都算）的状态行、带 `inbox.keywords` 的行、`notify` 行。总务自己的日志不叫醒它自己。
- **共用日志不串。** 几个在跑的会话写同一份日志时，一行只有带上这个会话的全名或短号（`naming.pattern` 里 `naming.short_group` 那一组，只用 2 个字符以上的；`B2` 不算 `B`）才算它的。`start` 发现日志已是别的会话的会提醒；还是一会话一份最好。
- **长话存文件。** `send` 超过 `send.max_bytes` 时存进 `send.spill_dir`（默认 `<state_dir>/msgs/<名>_<时刻>.md`），只贴 `send.spill_text`（「请读 <文件>（N 字节，<发话人>）」这一类），照常核到。`--file` 给的就直接指那个文件。`send.spill: false` 则照旧拒绝。
- **时刻不手写。** `shepherd stamp 完成 · 测试全过` 按 `status.stamp` 的格式打出带真实时刻的状态行（`--log L` 顺便追加进日志；别的时区用 `status.timezone`）；状态词不在 `status.aliases` 里时照写，同时提醒一行、列出认得的词，加 `--strict` 就拒；共用日志时用带名字的 `status.stamp_shared`。`shepherd notify "完成，请审"` 以会话名（`start`、`resume` 设的 `$SHEPHERD_NAME`，没有就 `--from`）直接往收件箱写一行标记行。

## 验收交件

会话说「做完了」是它的判断，不是证据；退出码 0 不等于结果文件里有东西。

1. 只拿交上来的东西，站在接收方的位置：找得到、看得懂、用得起来吗？
2. 进结论的每个数字有第二来源。
3. 每道自动检查先喂过一次坏输入、真变红过；报绿时写查了多少个。
4. 「只准写」以外一个没动；判据逐条有结果。
5. 结论没写过头。

抽几条回原文核（对 / 走样 / 错 / 核不到——写找过哪里），精力花在容易错又贵的地方。独立核之前先写下核方和被核方共用了什么（同一个 prompt、同一份数据、同一套定义），选能切断那一样的核法；切不断就写明。总判三种：可用 · 改后可用 · 退回。判不过就给原作者写修补指令，由原作者修，负责验收的一方不自己动手改。


**别的工具的告警文件（`inbox.watch_files`）。** 每项 `{"path": …, "source": "dingo", "mark": true}`。收件箱每轮读这些文件新加的整行，记成 `<source>: <原行>`，默认标 `!!`（叫醒 `--wake`）。文件不在就跳过；变短了（截断、轮转）从头读，按指纹去重。读文件在子线程里、超时 `inbox.watch_timeout` 秒就这轮跳过，不读 /proc——盘出事时收件箱不跟着卡住。有未办的告警时 `ls` 等第一行先打 `inbox.alert_banner`（最新一条），再打未办条数。默认空列表。

## 叫醒器只许一个

`shepherd inbox --wake` 起来先拿 `<state_dir>/waker.lock`。同一份配置上已经在等的叫醒器（锁的持有者、`waker.json` 里的 pid、或 /proc 里找到的，例如以前用 `&` 起的）收到 SIGUSR1，打 `inbox.waker_gone_line`（「被新起的叫醒器换掉了；不用做什么，别重挂」）后退 0；5 秒不退就 KILL。同时挂着不止一个时，`ls`、`status` 第一行报 `inbox.many_wakers_banner`（「叫醒器 N 个……」）。`--wake` 只放后台起（做法见上），不加 `&`。
