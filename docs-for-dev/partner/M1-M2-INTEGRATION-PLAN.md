# 私人学伴整合计划 v2 · 统一运行时与消息交付

[学伴手册](README.md) · [路线图](ROADMAP.md) · [总 Issue #3557](https://github.com/HKUDS/DeepTutor/issues/3557)

**目标**　晚上八点，学伴准备发一道线代题。用户先说「今晚算了」，这次出题就停下，明天的安排照常。题目已经出现在 Web 时，用户可以立即接着聊，即使飞书还在等待回执。进程此时重启，用户也只看到一道题，未读和每日额度各计一次。

**当前进展**　[#3558](https://github.com/HKUDS/DeepTutor/pull/3558) 已合入。P2.1–P2.6 分六次提交到 [#3559](https://github.com/HKUDS/DeepTutor/pull/3559)，[独立差异](https://github.com/xinghuahewo/DeepTutor/compare/0ba6ccaed727ea3d9de060525556cfdc20f91972...6ff2a75c7e761770aaee44e814f279503e227ac7) 从官方合入点 `0ba6ccae` 到 `6ff2a75c`。GitHub 已确认可合并，等待复审。后续六个 PR 仍按原顺序接入。

| 2026-12-15 核对基线 | 已有实现 | 本轮重点 |
| --- | --- | --- |
| 官方 [partner-dev · 0ba6ccae](https://github.com/HKUDS/DeepTutor/tree/0ba6ccaed727ea3d9de060525556cfdc20f91972) | [模块 C #3352](https://github.com/HKUDS/DeepTutor/pull/3352) 已支持 Web、未读、额度和渠道发送。[#3556](https://github.com/HKUDS/DeepTutor/pull/3556) 已提供主会话解析 | 保留现有对外接口，复用身份和会话解析 |
| M1 · 已合入 #3558 | 私人学伴对话、`run_proactive` 与 Slack 私聊修复 | 保留扫码授权与解绑检查，未读同步仅限首次入箱的用户消息 |
| M2 原始提交 · `5b3060f2` | Timer、Inbox、租约、Web 发布与 SQLite Outbox | 两边都新增了 `companion_delivery.py`，合并成一个服务 |

当前 fork 的[调度设计](tdd/02-partner-runtime.md)还包含 M3.5 及之后的实现。变基前用 `gh` 核对目标分支和各 PR 的最新提交，记录原提交号，便于逐项检查改动。完整计划留在 fork，官方 PR 只带本阶段所需的接口说明和验证记录。

## 1. 一条提醒如何送达

**频道执行权保留到 Web 发布完成。** Runtime 决定当前结果能否发布，Delivery 负责写入会话和通知用户。Scheduler 复用现有循环，分别调度 Inbox 和 Outbox。

```mermaid
flowchart TB
    T["Timer 到期"] --> I[("Inbox")]
    U["用户消息"] --> I
    I -->|"claim_next"| S["Scheduler"]
    S -->|"分发事件"| R["Runtime 检查条件与主人身份"]
    R -->|"主动事件"| H["M1 run_proactive · 受限工具"]
    R -->|"真实输入"| CHAT["用户 Turn 与会话历史"]
    AB["A 人格、Brief、学习上下文"] --> H
    H --> K["保存候选结果"]
    subgraph TX["同一个 SQLite 写事务"]
        G{"执行权与输入版本仍有效？"}
        G -->|"有效"| P["Delivery.publish<br/>核对额度，写历史，登记未读和通知"]
    end
    K --> G
    G -->|"用户已插话"| X["让用户消息先执行，再判断原安排"]
    P -->|"提交成功"| W["确认事件，释放频道"]
    W --> O[("Outbox 待发通知")]
    S -->|"on_tick 异步启动"| F["CompanionOutbox.flush"]
    O --> F
    F --> C{"授权和绑定仍有效？"}
    C -->|"暂缓或取消"| D["更新通知状态"]
    C -->|"允许"| A["领取后提交事务，再发飞书或微信"]
    A --> B["保存各段回执或安排重试"]
    classDef store fill:#edf5ff,stroke:#4477a6,color:#173b60
    class I,O store
```

| 调度层 | 采用的机制 |
| --- | --- |
| 触发 | `run_forever()` 收到唤醒立即检查，空闲时每 5 秒兜底扫描。`fire_due()` 在同一事务登记本次事件并推进 Timer |
| 持久化 | `record_turn()` 在同一 SQLite 事务保存候选正文和 Outbox 记录。此时消息尚未公开，IM 不能领取 |
| 执行 | `claim_next()` 按用户、学伴、频道串行，用户消息优先，共享数据库最多同时执行 8 个事件。外部通知由 `on_tick = outbox.flush` 异步处理，独立于这 8 个名额 |
| 可靠性 | Inbox 租约 60 秒，每 20 秒续期。每个调度进程同时最多一个 `flush`，每批查询最多 32 条，逐条复核并条件领取。跨进程以 SQLite 更新成功为准 |

保留 [M2 的调度循环](https://github.com/HKUDS/DeepTutor/blob/5b3060f228fccd89be93312eba33d9e558cc9362/deeptutor/services/companion/scheduler.py#L109-L169)。慢渠道会拖延同批后续通知，聊天可以继续。首版沿用逐条发送，待压测证明有需要再提高发送并发。

## 2. P1 · 先让同一位主人回到同一段对话

**已合入 #3558。** 已解决 `deeptutor/services/partners/runtime.py` 的冲突。保留 `a547c48b` 的 Slack 嵌套元数据识别和配套测试。保留 `run_proactive` 的主人上下文、受限工具和只返回候选结果的约定。

| 场景 | 当前规则 |
| --- | --- |
| Web 私人学伴 | 默认走 `companion:main`。经授权的显式频道沿用原键，恢复历史事件时沿用已保存的会话键。普通 Partner 维持原路由 |
| 单用户部署 | 把 [M2 的本地账户处理](https://github.com/HKUDS/DeepTutor/blob/5b3060f228fccd89be93312eba33d9e558cc9362/deeptutor/services/partners/interaction.py#L35-L56) 前移。仅关闭认证并明确指定 `local-admin` 时解析本地身份 |
| IM 私聊 | 先确认私聊，再从 `links` 查 `channel + sender_id` 对应账户，核对主人、学伴登记和工作区。全部通过后才进入主人会话、清未读并记录回复 |
| 群聊、陌生人、已停用账户 | 隔离私人会话和未读状态。首次绑定指令仍可走现有 `/link` 流程 |

**与模块 C 对齐的兼容变化**　`links` 证明身份，`primary_channel` 和 `channel_recipients` 选择通知去向。手填地址只表示投递偏好。私人通知要求收件人仍绑定当前主人。旧配置只有地址时，Web 继续可用，提示用户完成绑定。手动测试接口保留原返回格式，不因此授予私聊权限。

- [x] 合并 `PartnerRunner` 的私聊判断与 `on_user_reply`，同一条消息仅同步一次未读。核对 `manager.py` 和 `companion_session.py` 的默认会话解析。
- [x] 补齐成功场景需要的主人、学伴登记和工作区。保留无主人、未登记、跨账户和已停用账号的拒绝用例。
- [x] 通过 P1 回归后单独更新 #3558，列出身份兼容变化。保留维护者改动，#3559 已对齐实际合入提交。

## 3. P2 · 统一运行时与消息交付

在 P1 合入点只重放原 M2 的 `5b3060f2`，目标 [#3559](https://github.com/HKUDS/DeepTutor/pull/3559)。从真实用户消息或到期事件出发，每一步只有一个负责执行和恢复的入口。

### A 和 C 的接入边界

| 能力 | 保留 | 调整 |
| --- | --- | --- |
| A 身份、人格和对话 [#3356](https://github.com/HKUDS/DeepTutor/pull/3356)、[#3420](https://github.com/HKUDS/DeepTutor/pull/3420)、[#3556](https://github.com/HKUDS/DeepTutor/pull/3556) | 身份登记、人格、学习上下文、主频道与按需对话 | 普通输入经 Runner 进入 Inbox。触发类型统一使用 `agreement_due`，业务内容留在 Brief |
| A 主动执行 [#3567](https://github.com/HKUDS/DeepTutor/pull/3567) | 有用的内容组装 | 生产路径只调用 M1 的 `run_proactive(trigger, is_current=…, snapshot=…)`。取消平行 Brain、模板兜底、错误文本解析和重复结果类型。回复、静默、失效分别处理，异常沿用重试建议 |
| A 用户入口 [#3602](https://github.com/HKUDS/DeepTutor/pull/3602) | HTTP、人格确认、首次问候的产品需求 | 另案使用真实 `companion_id` 和幂等历史记录。问候不触发用户已回复。约定工具与 #3359、#3560 在 M3 统一，按请求生成幂等标识，避免固定工具名误去重 |
| C 投递 [#3352](https://github.com/HKUDS/DeepTutor/pull/3352) | 扫码、渠道设置、公式渲染、未读、额度、SSE、日志、手动测试 | 拆开 Web 发布与 IM 单次发送。定时消息只由 Outbox 领取、重试和恢复。删除 M2 重复的地址、未读和额度来源 |

### 六个交付步骤与提交记录

| 步骤 | 工作 | 验收 |
| --- | --- | --- |
| [P2.1 · ebb5f519](https://github.com/xinghuahewo/DeepTutor/commit/ebb5f5198f77626c96d95ed69f941796b1d2d067) | 处理 partners 路由、manager、runtime、companion_delivery 四处冲突，保留 P1，补 Slack 嵌套事件去重和私聊恢复 | 真实私聊验证后才回显，重发一次只受理一次 |
| [P2.2 · de3f0236](https://github.com/xinghuahewo/DeepTutor/commit/de3f0236606cf75b1ac0ced2ae652636aa25ba38) | 更新 contracts、providers、module_service 和 Runtime，统一候选调用和异常处理 | 无人登录也能在已验证主人作用域执行，主动工具受限，静默不写历史 |
| [P2.3 · a18c56bd](https://github.com/xinghuahewo/DeepTutor/commit/a18c56bdcd6e2454e867eb494824ae0d7b8c3e91) | 修复入箱、插话与恢复，区分用户回复和系统生成 | 旧稿不能借用新版本发布。用户要求换题会重新生成，单次跳过不改变明天 |
| [P2.4 · 49d4ba7b](https://github.com/xinghuahewo/DeepTutor/commit/49d4ba7b317bbb0739d8b864c8cfe194b07ca2dc) | 统一 C 的计数、发布和历史对账，保留官方旧库升级 | 已可见消息不重写，未读和额度各计一次 |
| [P2.5 · 6802b430](https://github.com/xinghuahewo/DeepTutor/commit/6802b43003f239d057ff12539dd8b5fc7e7e3ecf) | 独立 companion_outbox、单次渠道发送、回执、超时与重试 | 不等待 IM 即可聊天，已成功分段不再发送，解绑后停发 |
| [P2.6 · 6ff2a75c](https://github.com/xinghuahewo/DeepTutor/commit/6ff2a75c7e761770aaee44e814f279503e227ac7) | 联合回归、故障注入、架构文档、静态检查与 PR 更新 | 记录真实基线与测试边界，官方只带接口说明，完整计划留在 fork |

“今晚算了”沿用单次跳过语义。意图识别与执行分开，通用调度不解析学习业务。M3 的授权跟进、M4 频道和 M5–M8 功能都在各自 PR 接入。

### 发布事务如何保护用户插话

Runtime 通过 [PartnerDeliveryAdapter.deliver](https://github.com/xinghuahewo/DeepTutor/blob/6ff2a75c7e761770aaee44e814f279503e227ac7/deeptutor/services/companion/providers.py) 开启 `BEGIN IMMEDIATE`。适配器保管数据库连接，C 同步处理状态和历史。实际调用顺序可简写为以下伪代码。

```python
with store.tx() as conn:
    if not inbox.owns_current(conn, event) or not matches_draft(conn, event):
        return superseded
    result = service.publish(...)  # 写状态文件和会话历史
    if result is None:
        return rate_limited
    actor_id, snapshot, metadata = result
    adapter._save(conn, message_id, snapshot)
service.announce(...)  # 提交后才推送
```

1. **用户先完成入队。** `enqueue_user` 已增加频道输入版本，旧候选无法通过复核。重新领取时，先检查消息是否已写入历史。只撤下未发布的旧稿，等用户这轮结束后重新判断约定。重算只读取同一主人和工作区在这次打断后已提交的主会话要求。次日触发时重新开始。若用户已跳过今晚，保留明天的日程。
2. **发布先取得写锁并完成写入。** 用户消息排在已发布消息之后。记录首次可见时间和通知目标，提交后同步 Web 实时消息。`queue.finish` 确认事件并释放频道。此时 `events.status = delivered` 只表示 Web 已发布，IM 结果另查 Outbox。
3. **写入中途退出。** 嵌套加锁统一按 SQLite → C 状态文件 → 会话 JSONL。SQLite 回滚无法撤销文件写入。按 `message_id` 查历史，已可见就补齐原文、首次可见时间与发布状态。只有预留而无历史时释放对应额度和未读，再按有效性决定是否重试。网络发送和实时推送放在提交后。

从 [M8 的草稿恢复逻辑](https://github.com/HKUDS/DeepTutor/blob/ac45d9aca1665ce221ca635acab5fd8b7872ceec/deeptutor/services/companion/companion_inbox.py#L169-L195) 提前提取上述最小修复。M2 只处理已有的约定事件，跟进、Heartbeat 和后台任务在对应 PR 接入。

### 数据由谁维护

| 数据 | 唯一维护位置 | 读写约定 |
| --- | --- | --- |
| 事件、输入版本、候选正文、租约 | SQLite 的 `events`、`topic_versions` | Runtime 校验执行权，Outbox 按 `event_id` 关联正文 |
| 用户可见内容 | `PartnerSessionStore` 的 JSONL | 沿用 `project_turn` 幂等写入，保留 `message_id`，用于崩溃后核对 |
| 未读、待回复、每日计数 | C 的 `companion_delivery_state.json` | 沿用主人作用域、文件锁和跨进程刷新。Outbox 不再单独统计 |
| 渠道偏好与绑定 | `PartnerConfig` 与 `links` | 取消重复的 `delivery_target` 配置。发布时保存渠道、收件人和 `linked_at` 快照 |
| IM 领取、重试与回执 | SQLite 的 `outbox`、`outbox_parts` | C 日志展示结果。首次登记即标注 `managed_by=outbox`，同 ID 再调用时跳过 C 的旧超时恢复。`web_only` 只用于无需 IM 的消息 |

**数据库范围**　[官方已有的表](https://github.com/HKUDS/DeepTutor/blob/5696aaddb86623830fa4923beb14584b00db0e69/deeptutor/services/companion/store.py)包括 `agreements`、`events`、`settings`。保留旧约定转 Timer、事件字段兼容和原 ID。M2 新表直接改建表语句，开发库无保留需求时使用新的隔离空库。若发现有待保留数据，先保留原库副本，再决定如何导入。

- `outbox` 每条逻辑消息一行，保存 `message_id`、唯一 `event_id`、账户与学伴、`web_at_ms`、`timezone`、接收目标快照、`im_status`、`im_attempts`、`first_attempt_at_ms` 与 `next_try_ms`。
- `outbox_parts` 按 `message_id + part_index` 唯一，保存请求 UUID、分段内容标识、首次尝试时间、发送状态和真实 `im_receipt`。任一分段的回执都能查回逻辑消息。

## 4. 通知什么时候发送，失败后谁来重试

**模型调用前和发布时各查一次额度。** C 增加 `get_proactive_count_today`。Runtime 的 `gate()` 在调用模型前读取，达到上限就跳过。读取失败时记录原因并延期，避免把未知计数当成零。`publish` 在 C 的状态锁内按消息 ID 去重、复核并预留额度，解决两个频道同时抢最后一个名额的问题。

时区由 Runtime 统一解析，优先使用学伴设置，其次是约定时区、服务器时区，最后用 UTC。预检查与发布用同一时区、各自的实际时刻计算当地日期。首次发布时把时区写入 Outbox。重试时若已过该时区的发布日，取消剩余通知，保留 Web 历史。

### 一次领取的边界

1. `flush` 查询 Web 已发布、事件已确认且到达尝试时间的记录。Runtime 提供 `can_notify(conn, event_id)`，Delivery 只接收 `allow`、`defer(next_try_ms)` 或 `cancel`。暂停、删除、改期、跨天会取消，免打扰或同频道用户对话未结束时延期。只跳过今晚时按本次事件 ID 取消待发通知。
2. 在同一写事务里复核执行条件并把仍可领取的记录改为 `sending`，只有更新成功者继续。发送前再核对主人、渠道、接收人和绑定时间。目标变化就取消原通知，禁止把旧内容转发给新地址。
3. 事务外调用 `send_once`。回写时核对 `message_id`、`im_attempts` 和 `sending` 状态，防止迟到的旧回执覆盖新尝试。`sending` 超时先记 `unknown`。已发往外部渠道的请求无法保证撤回。

| 发送结果 | 下一步 |
| --- | --- |
| 收到回执 | 保存真实外部 ID。各段都确认后标记 `delivered`，重试跳过已成功的分段 |
| 明确的临时失败 | 第一次失败后等 1 分钟，第二次后等 5 分钟，合计最多尝试 3 次。每次重试重新核对资格 |
| 永久失败或明确失败已耗尽次数 | 标记 `failed`，在投递日志展示原因。Web 历史、未读和额度保持原值 |
| 飞书结果未知 | 仅在该段首次请求起 1 小时内，确认走带 UUID 的创建接口、相同接收人、相同内容和相同 UUID 时，按剩余次数重试。分段或内容变化、超过窗口或缺少凭据时保留 `unknown`。见[飞书发送消息接口](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/im-v1/message/create?lang=en-US) |
| 微信结果未知 | 当前适配器每次创建新的 `client_id`，保留 `unknown`，不自动补发 |

保留 [C 的公开入口](https://github.com/HKUDS/DeepTutor/blob/5696aaddb86623830fa4923beb14584b00db0e69/deeptutor/services/partners/companion_delivery.py#L1558-L1612) `deliver_proactive_message` 和 `send_via_primary_channel`。手动测试与跨进程命令继续共用发布和单次发送能力，沿用原有结果协议。跨进程等待超时时沿用同一个消息 ID 查询进度，避免新建一条重复消息。定时通知只由 Outbox 驱动重试。

## 5. P3 · 后续六个 PR 怎样接入

M2 通过联合验收后，按原依赖顺序逐个变基，检查每个 PR 相对前一阶段的独立差异。保留现有 PR 编号和总 Issue 关联。

| PR | 接入点 | 必验场景 |
| --- | --- | --- |
| [#3560 · M3 / M3.5](https://github.com/HKUDS/DeepTutor/pull/3560) | 分开扫描和消费，`on_tick` 只挂消费端。首次 Web 发布时间驱动授权跟进 | 跳过一次不影响明天。恢复后同一授权只安排一次跟进 |
| [#3561 · M4](https://github.com/HKUDS/DeepTutor/pull/3561) | 用主人、学伴、渠道绑定与任一分段回执查找原频道 | 引用较早的线代题，只清线代未读，毕设频道不受影响 |
| [#3562 · M5](https://github.com/HKUDS/DeepTutor/pull/3562) | 保留私人笔记与历史检索开关 | 普通 Chat 读不到学伴私有笔记，关闭检索后不调取其他频道原文 |
| [#3563 · M6](https://github.com/HKUDS/DeepTutor/pull/3563) | 从 Runtime 接入授权期限与撤销检查 | 用户撤销授权后，待重试通知停止 |
| [#3564 · M7](https://github.com/HKUDS/DeepTutor/pull/3564) | 保留 `task:<id>` 独立执行通道和完成事件回原频道 | 后台任务不阻塞聊天，交付保留附件、核对版本且免占主动额度 |
| [#3565 · M8](https://github.com/HKUDS/DeepTutor/pull/3565) | 去掉已经前移的重复修复，保留跨进程故障注入与端到端验收 | 重启后不重复发布，Web 与飞书可以接续，引用回到原频道 |

## 6. 验收与回退

### 每次提交要留下什么证据

| 勾选 | 操作 | 检查结果 |
| --- | --- | --- |
| ☑ P1 身份 | 分别用本人、陌生私聊、群聊、仅配置地址的账号、已解绑账号发消息，复测 Slack | 只有已核验的主人私聊进入私人会话。其余路径无法读取历史或清未读 |
| ☑ P1 会话 | 对比默认 Web、合法显式频道和单用户登录，复测关闭与开启认证两种配置 | 主频道键正确，显式键保留。`local-admin` 仅在关闭认证时可用 |
| ☑ P2 主动与入站 | 主人离线执行、静默、重复 Slack 私聊、系统问候 | 主动不清未读，真实消息首次入箱才同步回复。系统问候用不持久化的生成请求验证 |
| ☑ P2 升级 | 用空库、官方旧库副本各启动两次 | 原约定、事件 ID 和设置保留。同一到期时间只产生一个事件 |
| ☑ P2 插话 | 在生成中、保存后、写历史前后分别插入「换成概率题」和「今晚算了」 | 先入队时不发布旧稿。已可见时不重复生成，取消尚未领取的本次通知，次日安排有效 |
| ☑ P2 中断 | 在额度预留后、JSONL 写入后、SQLite 提交后强制退出，再模拟发送进程领取后失联 | 历史、计数、未读最多各增加一次。已可见消息恢复首次发布时间。发送结果未知时按渠道处理 |
| ☑ P2 并发 | 两个发布进程抢同一主人的最后一次额度，两个进程领同一通知，让飞书延迟返回 | 仅一个发布占用额度，同一通知只有一个发送者。用户无需等待 IM 就能继续发言 |
| ☑ P2 重试 | 测试免打扰、跨午夜、解绑再绑、飞书分段部分成功、去重窗口内外、微信超时 | 延期与取消可从记录核对。成功分段不重复发，接收人变化后不外发，未知结果不报成功 |
| ☑ P2 兼容 | 手动测试消息、跨进程命令载荷转交、未读推送和已读接口各跑一轮，同 ID 用模拟时钟推进 120 秒再查询 | 调用方能获取实际发送状态。旧恢复逻辑不会接管 Outbox 消息 |

按新会话规则逐个核对 [M2 的会话测试](https://github.com/HKUDS/DeepTutor/blob/5b3060f228fccd89be93312eba33d9e558cc9362/tests/services/partners/test_companion_runtime.py#L24-L240)。更新默认会话预期，保留显式 `web:main` 的历史恢复用例，以及原有的去重、插话和历史完整性断言。

### 2026-12-15 验收记录

- **联合回归**　Python 1,392 项通过，含 Python、TypeScript 和 TypeScript Native 三条推理恢复路径。`packages/chat-engine` 另跑 76 项通过。外部模型、飞书、微信和 Slack 使用隔离的响应或事件，没有向真实联系人发消息。
- **存储和恢复**　用官方 `0ba6ccae` 的原始建表代码创建带约定、设置和待发布正文的旧库。在副本连续启动两次，核对事件 ID、正文、下一次时间、设置、外键与完整性。新建库按 M2 当前结构初始化。测试在独立临时目录运行。
- **进程验收**　分别在写状态后、写 JSONL 后和提交 SQLite 后强制结束子进程，重启后均只有一条历史、一条未读和一次计数。两个独立进程争抢额度或领取同一通知时，只有一个成功。领取后进程退出且无飞书请求凭据时，通知保留 `unknown`。手动测试命令用隔离进程转交同一消息 ID，读取同一结果。没有启用线上服务。
- **静态检查**　`git diff --check`、架构检查、三个导入约束、Ruff、Bandit 均通过。`pre-commit run --all-files` 只剩 mypy 原有的 4 项错误。两个独立工作树比对文件和错误内容，分别位于 `companion_delivery.py`、`identities.py` 与 `volcengine.py`（两项）。
- **定位入口**　[插话与 Slack 恢复](https://github.com/xinghuahewo/DeepTutor/blob/6ff2a75c7e761770aaee44e814f279503e227ac7/tests/services/partners/test_companion_runtime.py) · [发布、渠道与超时](https://github.com/xinghuahewo/DeepTutor/blob/6ff2a75c7e761770aaee44e814f279503e227ac7/tests/services/companion/test_with_module_c.py) · [仓库检查](https://github.com/HKUDS/DeepTutor/pull/3559/checks)

### 回归命令

在对应 PR 变基后的仓库根目录运行，使用独立测试数据目录和安装了渠道依赖的开发环境。`-rs` 显示跳过原因，测试报告区分模拟渠道与真实私聊结果。

```bash
# P1 重点回归
python -m pytest -q -rs tests/services/partners/test_companion_turns.py \
  tests/services/partners/test_partner_runtime.py \
  tests/services/partners/test_companion_unified_session_and_telemetry.py \
  tests/services/companion/test_with_module_c.py

# P2 联合回归
(cd packages/chat-engine && npm ci --ignore-scripts --no-audit --no-fund && npm test)
python -m pytest -q -rs tests/services/companion tests/services/partners tests/partners \
  tests/api/test_partner*.py tests/api/test_router_loader.py tests/multi_user/test_partner_access.py \
  tests/cli/test_docs_contract.py tests/architecture tests/modules/test_modules.py \
  tests/runtime/test_orchestrator.py tests/agents/chat/test_agent_loop.py \
  tests/agents/chat/test_prompt_identity.py tests/capabilities/test_partner*.py

# P3 在 M8 分支补跑中断恢复和交付基准
python -m pytest -q -rs tests/services/companion/test_process_recovery.py \
  tests/services/partners/test_companion_integration.py
python -m pytest -q -s tests/services/companion/benchmark_delivery.py
```

每个 PR 对照自己的基线执行 `git diff --check`、Ruff、mypy、Bandit 和架构检查。P1 对照最新官方分支，P2 对照已修复的 P1。新增问题随对应提交修复，原有问题单列。记录基线、测试命令、失败及跳过原因，真实联测只使用已授权的测试会话。

### 失败时如何退回

- **合入前**　保留变基前的提交号。若身份隔离、重复发送或旧库升级任一项失败，暂停后续 PR，先修复当前阶段并重跑对应场景。
- **试运行中**　发现外发异常时先暂停通知消费，保留 Outbox 和回执。按 `message_id` 核对已发送、未发送和结果未知三类记录，再恢复消费。
- **回退版本**　升级演练保留同一时点的 SQLite、C 状态文件和会话历史副本。回退前核对升级后新增的消息与回执，避免旧版本重新外发。先在隔离副本验证恢复，再切换实例。
