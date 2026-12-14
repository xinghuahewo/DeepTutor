# M4 · 平级频道与跨渠道接续

[学伴文档](../README.md) · [分步计划](../ROADMAP.md#m4--平级频道与跨渠道接续) · [频道结构图](../ARCHITECTURE.md#频道和渠道) · [M3.5 执行机制](03.5-runtime-convergence.md)

**M4 已实现，Web 和飞书实测见[验收记录](#7-验收记录)。** 一个私人学伴可以同时陪用户做几件长期的事。每个频道就是一段持续对话，直接包含多次 Turn。主频道负责日常交流和全局查看，和其他频道平级。

> 小林在「线性代数」约好每晚八点出题，接着去「毕业设计」讨论实验。八点，她在飞书引用题目回答“秩是 3”。这句话应该接在线代题后面。半小时后，获准跟进的学伴也应该去线代频道看她的答题进展。

**频道决定读写哪段对话、哪份约定。渠道决定把答复送到哪里。** 小林切换页面后，正在执行的事仍属于原频道。

## 1. 一个频道要保存什么

| 范围 | 保存什么 | 小林看到的效果 |
| --- | --- | --- |
| 账户和学伴 | 同一位学伴、可用的账户记忆、联系设置和每日主动消息上限 | “讲解时多举例”在各频道都适用。开三个频道仍共用同一份联系额度 |
| 每个频道 | 自己的对话、笔记、约定、任务归属和未读状态 | 毕设写到第三章。线代做到第二题。各自打开就能继续 |
| 一次 Turn | 本轮输入、可用材料、工具调用和结果 | 一轮可以收到几条补充要求，结束后对话留在原频道 |
| 一次收发 | Web 请求或已绑定 IM 的收件人、消息编号与回执 | 在飞书引用题目后，回复发回该私聊，Web 也能回看 |

**主频道是默认入口。** 小林想知道“今天有哪些安排”，在主频道就能看到线代和毕设两处的约定与定时任务。每项标出来源，点开就回到原频道。主频道也有自己的对话和笔记。

**跨频道按需读，笔记只写当前频道。** 小林在毕设频道问“线代学到哪一步了”，学伴可以按权限查线代笔记，必要时再读取相关原文。回答留在毕设，线代历史和笔记都保持原样。要把一句话转到线代，先明确目标，再由线代频道接收并处理。跨频道转交的交互方式留待后续确定。

M4 复用已有记忆，提供频道笔记和有明确来源的查阅。[M5](05-memory.md) 验证学伴记忆隔离，统一普通 Chat 和其他频道的历史检索授权。自动提炼、增量处理和遗忘由通用记忆系统后续设计。主动联系沿用 M3.5 的一次授权，扩大授权范围归 M6。M4 只确定委托归属和回到原频道的路径，后台运行、进度与取消归 M7。

## 2. 消息怎样回到原频道

读图时先看入口。**用户消息在进入 Inbox 前确定频道，定时事件在创建 Timer 时就有了频道。** 两条路汇合后，共用原有的 Worker 和 Agent Loop。

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 24, "rankSpacing": 30, "padding": 11, "wrappingWidth": 270}}}%%
flowchart TB
    W["Web<br/>用户打开的频道"] --> R["核验身份和频道归属"]
    F["已绑定的飞书私聊<br/>引用的原消息"] --> R
    R -->|归属不明| ASK["请用户确认频道"]
    R -->|目标已确定| I[("持久化 Inbox<br/>账户 · 学伴 · 频道")]
    T["约定或获准的跟进<br/>Timer 保存原频道"] -->|到期入队| I
    I --> Q["Worker 按频道领取与复核<br/>同频道串行 · 跨频道可并行"]
    Q --> H["原频道的一次 Turn<br/>Harness + Agent Loop"]
    M["账户记忆与学伴记忆<br/>本频道的记录与笔记"] -.->|按需读取| H
    H --> K["复核权限、租约与输入版本"]
    K --> A["用户对话<br/>写回原频道 · 答复提问端"]
    K --> B["主动消息 · Outbox<br/>写回原频道 · 按设置通知"]
    K --> C["静默结束<br/>记录处理结果"]
    classDef default fill:#ffffff,stroke:#8da2b6,color:#203950
    classDef key fill:#eaf2fc,stroke:#537eaf,color:#153b62,stroke-width:1.5px
    classDef run fill:#fff2df,stroke:#bc7431,color:#733d10,stroke-width:1.7px
    classDef result fill:#e5f3ee,stroke:#458476,color:#143f39
    class R,I,Q key
    class H run
    class A,B,C result
    linkStyle default stroke:#7990a5,stroke-width:1.4px
```

| 什么时候 | 频道从哪里来 | 本次执行留下什么 |
| --- | --- | --- |
| 下午在 Web 约好出题 | 服务端核验小林选中的「线性代数」 | 约定的 Timer 记下线代频道。切到毕设、给频道改名都不改变它 |
| 晚上八点 | Scheduler 将 Timer 的目标带入 `agreement_due` | Worker 在原频道出题。题目在 Web 发布时，若事先获准且学伴提出跟进，就登记一次跟进 Timer。通知成功后保留飞书回执 |
| 八点十分在飞书引用题目 | 通过被引用消息的回执找回原题及其频道 | 在原题后追加作答和学伴回复。毕设的输入版本、未读状态都不变 |
| 八点半获准的跟进到期 | `follow_up_due` 继承原题频道和消息编号 | 从原题开始核对最新作答。已经解决就静默，仍需帮助才提示一次 |

## 3. 现有代码能复用到哪里

**整条链只传一个频道标识。** Web 选中的频道、到期事件的目标和历史文件的键指向同一段对话。给频道改名只改一条记录。主频道的历史、约定和回执沿用原位置。

改造前的对照实验发现，[EventQueue.claim_next](../../../deeptutor/services/companion/queue.py) 已按账户、学伴和 `topic` 互斥领取。[admit](../../../deeptutor/services/partners/companion_runtime.py) 当时只传了历史键，两个频道在入队时都采用默认值。M4 补齐入口和执行前的核验，保留原有队列和 Worker。

| 在一条消息持有租约时，再提交另一频道的消息 | 两条消息的输入版本 | 第二条能否同时执行 |
| --- | --- | --- |
| 改造前，历史键不同，两条消息都排在主频道 | 1、2 | 否 |
| 改造后，线代与毕设各自入队 | 1、1 | 能。线代生成中，毕设可以先完成 |

### 频道标识

[学伴库](../../../deeptutor/services/companion/store.py)只增加一张 `companion_channels` 表。[Channels](../../../deeptutor/services/companion/channels.py) 用账户、学伴和稳定的 `topic` 查找名称、笔记和归档状态。新频道在第一句话之前就可以存在。主频道沿用 `companion:main`，首次写笔记时才需要新建这一行。

| 字段 | 用处 |
| --- | --- |
| `Target.topic`、`timers.topic`、`events.topic` | 保存工作归属，决定领取顺序和输入版本 |
| `PartnerScope.session_key`、历史接口的 `session_key` | 按同一个标识在 [PartnerSessionStore](../../../deeptutor/services/partners/sessions.py) 中读写历史 |
| `UnifiedContext.session_id` | [PartnerRunner._build_context](../../../deeptutor/services/partners/runtime.py) 给公共引擎传入 `partner:{partner_id}:{session_key}` |
| `InboundMessage.channel`、收件人、消息编号 | 确认通信渠道和回复地址 |

**频道下面没有 Session。** 通用会话列表过滤频道，旧链接仍能打开对应频道。旧会话接口的分支、删除和归档操作不能改动频道历史。

### 从 Web 发一条消息

1. [StudyCompanion](../../../web/components/partners/StudyCompanion.tsx) 通过 `POST /api/partners/companion/open` 打开学伴。每个浏览器标签页分别记住当前选择。[频道栏](../../../web/components/partners/StudyChannels.tsx) 用 `POST /channels` 新建频道，用 `PATCH /channels/{topic}` 改名、保存笔记、归档或恢复。两个相对地址都在 `/api/partners/companion` 下。
2. [PartnerChat](../../../web/components/partners/PartnerChat.tsx) 用当前频道的标识连接对话流。[HTTP 和 WebSocket 入口](../../../deeptutor/api/routers/partners.py)解析请求。[PartnerRunner._companion_scope → _verified_scope](../../../deeptutor/services/partners/runtime.py) 核对账户、学伴、工作区和频道。显式指定失效频道时拒绝请求。
3. [submit_user → admit](../../../deeptutor/services/partners/companion_runtime.py) 传递频道和回复渠道。[enqueue_user](../../../deeptutor/services/companion/companion_inbox.py) 在入队事务里再检查频道是否开放，防止归档和发送同时发生。随后由 `claim_next → Scheduler.execute → execute_user` 执行。
4. `PartnerRunner._run_turn → _execute_turn → _build_context` 读取本频道历史，交给 `TurnEngine.execute`。结果由 `PartnerSessionStore.project_turn` 按原频道和稳定消息编号写入。切换页面后返回的旧结果仍归原频道。重启时 `recover_user` 根据持久化目标复核身份。

**同一频道按序，跨频道可并行。** 同一来源的连续文本可以并入当前轮。换了渠道、工作区、频道或被引用的原题，就按顺序另开一轮。线代说“今晚不用出题了”只影响线代这次执行。全局并发上限、联系额度和免打扰由原机制统一管理。

### 从约定到主动投递

| 调用链 | 频道怎样传下去 |
| --- | --- |
| [AgreementTool.execute](../../../deeptutor/capabilities/partner/agreements.py) → [manage_agreement](../../../deeptutor/services/companion/management.py) → [AgreementService.create](../../../deeptutor/services/companion/agreements.py) | 工具从当前执行上下文取频道。查询、去重、修改与单次跳过都核对归属。两个频道可以各自约好“每晚八点复习”。普通 Chat 新建约定沿用主频道 |
| [TimerService.fire_due](../../../deeptutor/services/companion/timers.py) → [Inbox](../../../deeptutor/services/companion/events.py) → [CompanionRuntime._run_proactive](../../../deeptutor/services/companion/runtime.py) | Timer 把目标传给事件。`_trigger` 和 `matches_agreement` 保留并复核频道。`run_proactive` 在原频道建立本轮上下文 |
| [FollowUpService.authorize_once → schedule → source](../../../deeptutor/services/companion/follow_ups.py) | 服务端为指定约定的本次执行授权。跟进继承来源事件的频道，到期复核原约定、事件与跟进的归属，从原题开始读后续作答 |
| [CompanionDeliveryService.publish → _notify](../../../deeptutor/services/partners/companion_delivery.py) | 结果写回事件所属频道。未读和通知通过 `outbox.event_id` 找到该频道。`mark_read` 只确认同一频道内截至指定消息的未读项。发送前再次核对绑定、权限与联系设置 |

### 笔记和全局查看

- **写笔记。** Web 可编辑当前频道的笔记。[PartnerMemorizeTool](../../../deeptutor/tools/partner_memory.py) 的 `op=channel` 只向执行所在频道追加进展。稳定偏好继续使用原有学伴记忆。
- **查别处的进展。** [PartnerExtension.pre_loop_seed](../../../deeptutor/capabilities/partner/loop.py) 只加入当前频道的名称和笔记。`partner_search` 默认查当前频道，指定其他频道时限定在本人同一学伴可访问的频道内。重名且无法唯一确定时请用户明确来源。结果保留来源名称。
- **看全局。** [学伴状态接口](../../../deeptutor/api/routers/companion.py)的 `channels` 带有各自的未读状态。`agreements` 和 `tasks` 返回原频道。主频道汇总开放频道的约定和已有定时任务，点来源即可回到对应频道。日历模块关闭时任务列表为空。M7 再接入后台委托。

## 4. 怎样确定一条飞书回复属于哪里

**当前消息编号用于去重，被引用消息的编号用于定位原题。** 如果先发了线代题，后发了毕设题，发送顺序无法说明用户在答哪一道。

1. [飞书适配器](../../../deeptutor/partners/channels/feishu.py)保留本条 `message_id` 和引用的 `parent_id`。[PartnerRunner._identify](../../../deeptutor/services/partners/runtime.py) 核验私聊发送者、学伴所有者和当前选定的通知账号。
2. [quoted_message](../../../deeptutor/services/partners/companion_delivery.py) 在同一账户、学伴、收件人和本次绑定内查找与 `parent_id` 一致的 `outbox.im_receipt`。沿 `outbox.event_id` 取回原题的频道和 Web 消息编号。
3. 事件沿用该频道入队。执行前再核验绑定和来源，从原题所在位置读取历史。答复写到同一频道，回给发送人。重试相同输入沿用已接收的记录。相同编号携带冲突的引用时拒绝重投。

| 私聊情况 | 处理 |
| --- | --- |
| 唯一匹配到仍可访问的原题 | 接续原题所在频道 |
| 有引用但无回执、匹配到多条，或引用了没有主动投递回执的普通消息 | 提醒用户引用原题或到 Web 对应频道继续。保留各频道原历史 |
| 当前选定的已绑定私聊发来新消息，没有引用 | 暂定进入主频道 |
| 群聊、未绑定、已解绑或账号不符 | 私人频道对该消息不可用 |

## 5. 旧数据和失败时怎么办

- **旧主频道原地保留。** 继续读 `companion:main` 的历史、Timer、事件和回执。旧客户端省略频道时沿用默认入口。旧渠道独立留下的历史保留原归属。
- **重复、迟到和重启。** 复用租约、输入版本、历史投影去重和通知重试。旧执行者失去租约后无法提交。已有结果时只补写缺少的记录。外部发送结果不明时等待核对。
- **归档。** 主频道始终开放。其他频道有活动约定、跟进、启用的关联定时任务、在途对话或待投递通知时，先暂停相关安排或等待执行结束。归档保留历史和笔记。恢复后原有暂停状态不变。
- **回退。** 先停止新建频道，保留已有频道的读写与投递。回退到只认识主频道的版本前，先停止多频道消费与投递，核对在途事件，保留新数据。

## 6. 逐步验收

先从两个频道各发一条消息，检查入队记录的 `topic` 与各自的历史键是否一致。出题时选在允许联系的时段，另测两个频道争用每日最后一个名额，确认只能发布一条。

| 步骤 | 怎样复现 | 通过条件 |
| --- | --- | --- |
| M4.1 频道与 Web | 打开旧主频道，新建线代和毕设，各发一条消息。给线代改名、刷新并切回。再用另一账户请求同一标识 | 主频道旧消息可读，新频道各自只有一段对话。改名后标识不变。另一账户读写均失败 |
| M4.2 执行隔离 | 两个标签页同时发消息，一边流式输出时在另一边追加输入。中途重启并让旧执行者迟到。见 [Inbox 测试](../../../tests/services/companion/test_inbox.py) | 两频道能同时执行，同频道顺序稳定。中断恢复后每条消息只出现一次。停止或改口只影响当前频道 |
| M4.3 约定与跟进 | 两频道建相同约定，今晚跳过一项。在次日出题前仅给线代授权一次跟进。两题发布后只打开线代，答完原题。见[约定](../../../tests/services/partners/test_companion_agreements.py)和[跟进测试](../../../tests/services/partners/test_companion_follow_ups.py) | 当晚只发另一项，次日两项仍有效。跟进只读原题后的作答，已解决时静默。另一频道仍未读 |
| M4.4 跨端接续 | 两频道先后发题，在飞书引用较早的一题。重复回调，再模拟回执缺失和解绑 | 只在较早那题的频道追加一次答复。Web 可回看。来源不清先确认，解绑后无法读取私有内容。分别记录模拟与真实收发 |
| M4.5 笔记与全局查看 | 在毕设频道查线代进度，修改本频道笔记。从主频道打开线代约定，再尝试归档线代频道 | 读到指定进度，修改只落在当前频道。汇总项能定位原记录。归档后旧记录保留，原安排不会转投主频道 |

## 7. 验收记录

2026 年 12 月 13 日在隔离的 DeepTutor 数据目录联测。Web 使用 Chromium 和真实后端，模型为 DeepSeek Flash。自动化测试使用临时数据库，涉及时间推进、并发、模型行为或失败重试时使用可控输入。

### 一次真实飞书接续

| 步骤 | 实际结果 |
| --- | --- |
| 通过 Web 接口在线代、毕设各建一个一次性约定 | 两个 Timer 分别到期。学伴生成两题，先写 Web，再经 Outbox 发到同一条已绑定的飞书测试私聊。两次发送各尝试一次，取得两个不同回执 |
| 用户在第二题到达后引用较早的线代题，回复“秩是 2” | 引用的 `parent_id` 与第一条回执一致。M4 在原题后解释了二阶单位矩阵的秩 |
| 重放这条真实回复 | 原来的执行结果可重读。没有第二次生成、重复历史或新的出站消息 |
| 核对 Web 和飞书 | 隔离实例重启后，浏览器里线代有原题、作答和答复共 3 条，毕设只有自己的题，主频道 0 条。读线代后毕设仍有 1 条未读。飞书确认补发答复的收件私聊和所引用的用户消息都匹配 |

**真实链路的边界。** 测试机器人原有实例继续接收长连接推送。它看不到隔离实例中的原题，所以曾自动追问“哪道题”。本次通过飞书消息接口取回用户真实引用，按入站事件格式交给 `FeishuChannel._on_message → PartnerRunner._handle_inbound`。验收脚本第一次把“正在思考”当成最终结果，实际答案已写入历史。经用户同意，脚本读取同一结果，通过飞书回复接口补发一次，标记为“M4 验收”。本次覆盖了真实收发、引用匹配和 Web 接续。独立部署时仍要验证由 M4 直接接收长连接事件、自动回信且只出现一次。

### 自动化与浏览器验证

| 范围 | 验证结果 |
| --- | --- |
| [频道与飞书模拟](../../../tests/services/partners/test_companion_channels.py) | 账户隔离、同频道顺序、不同频道并发、重启和迟到执行者、跳过一次、跟进静默、未读与每日额度通过。飞书模拟用例覆盖不同原题、重复回调、冲突引用、缺失回执和解绑。另用官方 SDK 解析模拟 WebSocket 帧，验证消息总线、自动执行、Web 历史和引用回信请求。该用例用本地替身接收最终请求 |
| [Web 频道](../../../web/tests/partner-companion.spec.tsx)和[对话流](../../../web/tests/partner-chat-continuity.spec.tsx) | 两个浏览器标签页分别刷新后仍停在线代、毕设。旧书签可以打开对应频道。新建、改名、归档、恢复、主频道跳转和 390 像素宽的手机布局已验证 |
| 真实模型与频道笔记 | 在毕设询问线代下一步，读到“练矩阵的秩”，线代原对话条数不变。指定工具追加“下周先整理实验数据”，只更新了“本周复盘”的笔记 |

### 回归命令

在独立的 `DEEPTUTOR_HOME` 下运行。后端相关用例 1,106 项通过，Partner 组件 68 项通过，前端 Node 测试 1,441 项通过。类型检查、改动文件的 Ruff 与 ESLint、语言资源检查通过。

```bash
python -m pytest -q tests/services/companion tests/services/partners \
  tests/api/test_partners_router.py tests/api/test_partners_channel_schema.py \
  tests/api/test_partner_groups_router.py tests/cli/test_docs_contract.py \
  tests/capabilities/test_mastery_loop_pipeline.py
cd web
npm run test:unit -- tests/partner*.spec.tsx
npm run test:node
npm run typecheck
npm run i18n:check
```
