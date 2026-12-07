# 学伴 MVP 总体技术方案（v0.1 草案）

> 依据：《学伴 MVP PRD v1》；代码基准 `HKUDS/DeepTutor@partner-dev` `3d54286`（2026-12-06）。
> 行号以该提交为准；标"推断"的是未在代码里验证的判断。分工与原则见 [README.md](README.md)，接口见 [CONTRACTS.md](CONTRACTS.md)。

## 1. 一句话方案

学伴 = 每个用户一个 `kind=companion` 的 partner。所有"到点"只往该学伴的事件队列里投一条事件，
由学伴自己的单飞执行器按"用户消息优先"逐条处理；执行前过闸门（上限/暂停/安静时段），
A 跑完把结果写进学伴对话，再交给 C 决定发不发、发到哪。

## 2. 核心链路

```mermaid
flowchart TB
  subgraph B[B 约定与调度]
    create["① 创建约定<br/>Chat / 学伴对话 / 列表页"] -->|到点| enqueue["② cron 回调只入队<br/>event_id 唯一"]
    enqueue --> worker["③ 学伴执行器<br/>单飞 · 用户消息优先"]
    worker --> gate{"④ 闸门<br/>上限 N / 暂停 / 安静时段"}
    gate -->|拒绝| skipped["skipped + 埋点"]
  end
  subgraph A[A 学伴大脑]
    turn["⑤ run_turn<br/>性格 + 学习快照 + 历史<br/>写入学伴对话（带 actor）"]
  end
  subgraph C[C 触达]
    inbound["用户消息入站<br/>Web，或 IM 经 /link 识别"]
    deliver["⑥ deliver<br/>sent / web_only / failed<br/>未读 +1"]
  end
  gate -->|通过| turn
  turn -->|ok：B 调 deliver| deliver
  turn -->|silent：不发，只记埋点| skipped
  inbound -->|user_message 高优先| worker
```

用户消息不过闸门，回复走原渠道。普通 Chat 里建的约定，提醒只落学伴对话。

## 3. 复用与新做

| 现有能力 | 位置 | 结论 |
| --- | --- | --- |
| partner 实体、Soul、会话存储 | `services/partners/manager.py`（`PartnerConfig` L257，`workspace_id` L266）、`sessions.py`、`interaction.py` | 复用；学伴 = partner + `kind=companion`，绑定用户 `workspace_id` |
| 跑一个 turn | `PartnerRunner.process_message`（`runtime.py` L318） | 复用，只由 B 的执行器经 A 调用 |
| 调度 | `services/cron/`（at/every/cron，SQLite WAL，leader 执行） | 复用存储与下次时间计算；回调改为只入队 |
| 学习上下文 | 主 Chat 在 `services/session/turns/executor.py` L597–611 注入 memory 与 learning_journal | partner turn 目前不注入（`_build_context` L705），A 补上 |
| 账号关联 | `services/partners/links.py`（`/link`） | 复用，IM 回复据此进入用户自己的学伴对话 |
| 微信扫码、飞书 | `weixin_onboarding.py`、`partners/channels/feishu.py` | 复用；飞书需 app_id/secret（L315） |
| 新做 | — | 学伴标记与入口隔离、约定表、事件队列与执行器、闸门、未读、主渠道、发送结果、埋点 |

## 4. 数据模型

| 存储 | 字段 | owner |
| --- | --- | --- |
| `PartnerConfig` 新增 | `kind`（`partner`/`companion`）、`persona_preset`、`greeting`、`timezone` | A |
| `PartnerConfig` 新增（A 代加） | `primary_channel`、`recipients: {channel: recipient_id}` | C |
| `PartnerConfig` 新增（A 代加） | `daily_cap`、`quiet_hours`、`paused` | B |
| `agreements` 表 | `id, user_id, companion_id, content, schedule, status(active/paused/done/deleted), source(companion/chat/list/migrated), cron_job_id, created_at, last_fired_at` | B |
| `companion_events` 表 | `event_id(PK), companion_id, kind, payload, priority, status(queued/running/done/skipped/failed), attempts, scheduled_at, started_at, finished_at, result` | B |
| `daily_counters` 表 | `companion_id, local_date, sent_count` | B |
| `deliveries` 表 | `message_id, channel, status, error, attempts, sent_at` | C |
| `read_cursor` 表 | `companion_id, user_id, last_read_message_id, unread_count` | C |
| `CronOwner` | `kind` 加 `"companion"`、`companion_id`；`key` → `companion:{id}` | B |

新表放 `companion.sqlite3`（WAL，与 cron 同目录）。注意 `PartnerConfig` 加字段要三处同步：
dataclass、`save_config` 序列化、`_MERGEABLE_FIELDS`（L575）。

## 5. 非功能与风险（已在代码中核实）

| # | 问题 | 代码现状 | 方案 | owner |
| --- | --- | --- | --- | --- |
| R1 | 提醒打断正在进行的聊天 | `process_message` 只有进程内 `asyncio.Lock`（`runtime.py` L310–336），无优先级；Web turn 用跨进程 `.turn.lock`（`manager.py` L79、L1301），cron 路径不拿 | 单飞执行器；用户消息优先；同时持有同一把文件锁 | B |
| R2 | 到点 1 分钟内 | `CronService._tick` 逐个 await（`cron/service.py` L393–400） | 回调只入队；执行器并行消费，全局并发先设 8 | B |
| R3 | 主动消息落错对话 | `_execute_partner_job` 的 `InboundMessage` 不带 actor（`executor.py` L92–99）；主动帧发给 `activity_feed.publish(None, …)`（`manager.py` L873） | 用 `actor_for_account(user_id)`；按 actor 发布 | B / C |
| R4 | 重启不丢不重 | 启动删过期一次性任务（`cron/service.py` L337–351）；跑完才更新 `next_run_at_ms`（L413–433） | 唯一 `event_id`；补入停机期间漏掉的；`running` 事件按"已写对话则只补发送"恢复 | B |
| R5 | 一次性约定"已完成" | `at` 任务默认跑完即删（L255–258） | 状态以 `agreements` 为准 | B |
| R6 | 用户时区 | cron 工具把无时区时间当服务器本地（`cron_tool.py` L47–55）；未找到按用户存的时区（推断） | 学伴配置存 `timezone`，建约定必带 | B |
| R7 | 记录发送失败原因 | `_outbound_router` 失败只打日志（`manager.py` L898–904） | `deliver()` 返回结果，写 `deliveries` | C |
| R8 | 每日上限 N | TDD_A 放在 C、LLM 之后 | 放 B 闸门、LLM 之前 | B |
| R9 | 学伴"懂我" | partner turn 不注入 memory / learning_journal | A 按用户作用域补上，再加错题与掌握度摘要 | A |
| R10 | 渠道接入成本 | 飞书需每个应用的 app_id/secret；每个学伴独立起渠道监听 | 飞书用共享应用按 open_id 路由（待拍板） | C |

已有保护继续沿用：执行中的约定不能再建约定（`cron_tool.py` L107）；提醒措辞不提任务 id（`executor.py` `_reminder_prompt`）；主模型失败切 backup（`runtime.py` `_run_turn`）。

## 6. 文档口径统一

| 冲突 | 建议 |
| --- | --- |
| TDD_A 的 F 编号与 PRD v1 不同 | 一律用 PRD v1 编号 |
| TDD_A 把 cron companion owner、`execute_job` 分支、`deliver_to_companion` 放在 A | 属于 F4 触发与编排，归 B；A 保留"跑一个 turn" |
| TDD_A 让 B 提供 `get_learning_snapshot` | 归 A（上下文的一部分） |
| N 的位置与默认值（PRD 5 条 / TDD_A 1–2 条，放 C） | 放 B 闸门，默认 5 条 |
| 学伴与旧 Partner 隔离未提 | `PartnerConfig.kind` 过滤 |
| 学习总结（周报）在 TDD_A 里是 F5 | 不在 MVP；需要时建一条每周约定 |
| 工期 21 天 vs 10 天计划 | 按 README 里程碑，12-19 验收 |

## 7. 待拍板（带建议值）

| # | 问题 | 建议 | 影响 |
| --- | --- | --- | --- |
| Q1 | 接受按层分工 | 接受，TDD_A 收窄 | A、B |
| Q2 | 每日主动上限 N | 5 条，每日一题计入；用户自建约定超限仍发 | B |
| Q3 | 用户正在聊时到点 | 顺延到本轮结束，最多延 2 分钟 | B |
| Q4 | 停机期间漏掉的约定 | 30 分钟内补发，超过标 missed | B |
| Q5 | 旧 Chat 定时任务 | 迁移为学伴约定（`source=migrated`），可回滚 | B |
| Q6 | 安静时段 | 23:00–07:00 不发非约定消息；用户明确约定的照发 | B |
| Q7 | 飞书接入 | 共享应用按 open_id 路由；微信按现有扫码 | C |
| Q8 | 用户时区来源 | 首次进入学伴时写入浏览器时区，可改 | A、B |
| Q9 | 周报进 MVP | 不进 | A |
| Q10 | 性格预设载体 | Soul 模板，新增同班搭子、温柔学姐、毒舌学霸 | A |
