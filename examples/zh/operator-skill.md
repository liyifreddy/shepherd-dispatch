# 总务技能 · 中文用词（配 `examples/zh/config.json`）

技能正文用 `skills/operator/SKILL.md`，不另写一份；这里只对词。agent 跟用户说同一种语言：
用户想用中文，开头说一句「用中文跟我说」就行。

| 技能里的词 | 中文这套 | 配置键 |
|---|---|---|
| operator | 总务（管事的 code agent，tmux 第 0 窗口） | `operator`、`roles.operator` |
| lead | 指挥（每个任务一个聊天） | — |
| worker session | 执行会话 | — |
| `You are <name>` | 「你是 <名>，新开」 | `prompt.first_line` |
| `Log: <path>` | 「日志：<路径>」 | `prompt.log_re` |
| running / waiting / done / stuck / closed | 跑着 / 等指挥、等人 / 已交 / 卡住 / 已关 | `status.aliases` |
| `please forward: <to> · …` | 「请总务转 <谁> · …」（「请转」也认） | `inbox.keywords` |
| `please decide` / `please review` | 「请指挥定」「请小指挥定」/「请指挥看」 | `inbox.keywords` |
| `stuck` 超 10 分钟 | 「卡住」，单报总务 | `inbox.keywords` |
| `RELAY -> <名>` … `END RELAY` | 「转话 → <名>」…「转话完」 | `relay.start_re`、`relay.end_marker` |
| 请求编号 `#41` | 「总-41」 | — |
| hand-over page | 交接页 | `operator.handover_dir` |

总务起跑话（`operator.prompt` 的中文版，已放进 `config.json`）：

```text
你是 {name}，新开，总务：替用户跑 shepherd 的 code agent。
日志：{log}
先读总务技能（{skill}）。再读 {handover_dir} 里最新的交接页（有的话），跑 `shepherd ls` 和
`shepherd inbox --once`，用用户的语言报：什么在跑、什么等谁。读完之前不起、不关会话。
```
