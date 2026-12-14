# 私人学伴总体架构

[学伴文档](README.md) · [产品需求](PRD.md) · [路线图](ROADMAP.md) · [M1 技术设计](tdd/01-partner-harness.md)

**状态**　第 2 节保留提交 `1b990341` 的开发前基线，第 5.2 节对应已实现的 M1。第 4 节的总体架构和第 5.3 节起的外层 Loop 描述目标行为，交付进度见[路线图](ROADMAP.md)。公共运行时的现行约定见 [DeepTutor 架构](../ARCHITECTURE.md)。

## 1. 设计目标

同一位学伴既能立即接住用户的问题，又能在明天八点按约定送来一道合适的题。两次交互可能隔着进程重启、不同的客户端和更新过的学习记录。需要跨时间保留的是约定、身份、会话、行动回执和待交付结果。

公共 Agent Loop 负责跑完一次 Turn。Partner Harness 决定学伴每轮看到什么、能做什么、何时结束。外层 Loop 管理事件、调度、抢占、授权和交付。服务等待事件时无需保持模型调用。

## 2. M1 开发前的实现与缺口

### 用户消息

- Web HTTP 由 [partner_chat_http](../../deeptutor/api/routers/partners.py) 进入 [PartnerManager.send_message](../../deeptutor/services/partners/manager.py)。WebSocket 新消息走 `partner_chat_ws → start_web_turn → _drive_web_turn → send_message`。同会话已有 Web Turn 时，`start_web_turn` 可能直接报忙。
- IM 走 [PartnerRunner.run](../../deeptutor/services/partners/runtime.py) → `consume_inbound → _handle_inbound`。Web 和 IM 在 `process_message` 汇合。
- `process_message` 识别身份，按使用者和 `session_key` 加锁，调用 `_run_turn → _execute_turn → _build_context`。默认 `active_capability="chat"`。经 [TurnEngine.execute](../../deeptutor/runtime/turn_engine.py) → [ChatOrchestrator.handle](../../deeptutor/runtime/orchestrator.py) → [ChatCapability.run](../../deeptutor/agents/chat/capability.py) → [AgenticChatPipeline](../../deeptutor/agents/chat/agentic_pipeline.py) 进入公共循环。
- 当时的 Runner 消费流式事件，按 `source="chat"` 取最终结果。常规双人会话在模型返回后才调用 [PartnerSessionStore.append](../../deeptutor/services/partners/sessions.py) 追加用户和助手记录。IM 过程中也可能发布进度提示。

### 主动消息

[服务启动](../../deeptutor/services/companion/module_service.py) → [CompanionScheduler.run_forever](../../deeptutor/services/companion/runtime.py) → `tick` → [AgreementService.fire_due](../../deeptutor/services/companion/agreements.py) → `drain` → [EventQueue.claim_next](../../deeptutor/services/companion/queue.py) → `_process → gate → Brain.run_turn → record_turn → Delivery.deliver`。

已有约定、持久事件、暂停、免打扰、频率检查和投递重试。默认 [TemplateBrain](../../deeptutor/services/companion/providers.py) 只生成模板文字。当前树缺少适配器尝试加载的 `deeptutor.services.partners.companion_delivery`，不能据此声称已接通主动投递。相关[集成测试](../../tests/services/companion/test_with_module_c.py)在模块不存在时跳过。

### 基线与后续改动

| 基线事实 | 风险 | 处理方式 |
| --- | --- | --- |
| 用户入口与调度器分别加锁 | 用户已说“今晚不做”，旧题仍可能交付 | 两类事件共享收件箱和同一频道的执行权，用户消息入队即生效 |
| [现有契约](../../deeptutor/services/companion/contracts.py)按学伴串行，主动消息进入 `companion:main` | 不同主题互相阻塞，结果可能落错位置 | 先以主会话兼容旧数据，再引入主题归属和频道级并行 |
| [InboundMessage.session_key](../../deeptutor/partners/bus/events.py)默认由通信渠道与聊天 ID 派生 | 同一用户跨设备和渠道时上下文可能断开 | 先验证账户绑定，再解析逻辑频道，单独记录回复地址 |
| [Partner 模块清单](../../deeptutor/modules/manifests/partners.json)原先只有创建与群聊扩展 | 切换能力名后，Runner 仍可能丢失最终文本 | M1 已同步调整能力路由、结果识别和中间事件可见性 |
| [CompanionStore](../../deeptutor/services/companion/store.py)使用 SQLite，Partner 历史使用 JSONL | 两次写入之间崩溃会漏发或重复写入 | 在一处持久化提交决定，再按消息标识补写历史、投递和对账 |

## 3. 对象与归属

```mermaid
flowchart LR
    P["一个私人学伴"] --> Main["主会话"]
    P --> Topic["多个主题频道"]
    Main --> S["各自的 Session"]
    Topic --> S
    S -->|连续对话| R["多次 Turn"]
    Topic -->|可登记| A["周期约定"]
    A -->|每次到期| E["事件"]
    E -->|触发或追加到| R
    R -->|可启动| T["后台任务"]
    T -->|完成后回到来源主题| E
    C["Web 与 IM"] -->|绑定身份后定位| S
```

主会话和主题频道都能拥有约定和任务。图中以一个主题的周期约定为例，来源主题决定结果归属，学习资料的访问权仍取决于账户和工作区。

| 对象 | 生命周期与职责 |
| --- | --- |
| 学伴 | 一个账户一个私人学伴。复用[身份与人格服务](../../deeptutor/services/companion/identities.py)，验证归属和工作区，不凭名字或 ID 前缀授予权限。 |
| 主题频道 Topic | 组织长期话题。主会话是默认主题。每个主题有独立的对话、任务、约定和笔记。 |
| 通信渠道 Channel | Web、微信、飞书等收发入口。回复地址与主题分别解析。 |
| Session | 保存一段连续对话。多个渠道可以访问同一逻辑会话。 |
| Event | 一次可去重的输入，例如一条用户消息、某次到期或一份任务结果。追加消息可以被已有 Turn 消费。 |
| Turn | 一次执行，可包括多轮模型请求和工具调用。沿用 DeepTutor 的 Turn 术语。 |
| Agreement | 用户授权的未来安排，拥有时间规则、内容、来源和目标主题。一个周期约定可多次到期。 |
| Task | 一项持续追踪的委托，可以跨 Turn。执行方式、是否在后台、何时触发分别决定。 |
| Action 与消息 | Action 回执说明工具实际做了什么。消息是准备给用户看的内容，投递回执说明消息去了哪里。 |

调度时用账户、私人学伴和逻辑主题共同限定执行范围。每次进入执行器还要验证工作区与资料访问权。前端传来的会话键、工具参数和历史内容均不能作为授权依据。

## 4. 总体架构

```mermaid
flowchart TB
    subgraph Entry["交互入口"]
        WEB[Web]
        IM[微信 / 飞书等 IM]
        CHAT[普通 Chat]
    end

    subgraph Events["事件来源"]
        U[用户消息]
        A[约定到期]
        L[学习事件]
        H[Heartbeat]
        T[后台任务完成]
    end

    WEB & IM --> U
    CHAT --> AG

    subgraph Runtime["Partner Runtime · 外层 Loop"]
        IN[持久化 Inbox]
        S[全局调度器]
        G[权限与执行条件检查]
        SESSION[频道与会话管理]
        CTX[上下文组装]

        IN --> S --> G --> SESSION --> CTX
    end

    U & A & L & H & T --> IN

    subgraph Harness["Partner Harness"]
        PC[PartnerCapability]
        PP[PartnerLoopPipeline]
        EXT[PartnerExtension]
        PRO[PartnerProactiveExtension]

        PC --> PP
        EXT & PRO --> PP
    end

    CTX --> PC

    subgraph Engine["DeepTutor 公共执行能力"]
        LOOP[Agent Loop]
        MODEL[LLM]
        TOOLS[Tools]
        CAP[Capabilities]
        SUB[SubAgent]

        LOOP <--> MODEL
        LOOP <--> TOOLS
        LOOP --> CAP
        LOOP --> SUB
    end

    PP --> LOOP

    subgraph State["长期状态与数据"]
        MEM[(共享长期记忆)]
        PROFILE[(用户画像)]
        HIS[(会话历史)]
        KB[(学习资料与记录)]
        AG[(约定)]
        TASK[(任务)]
    end

    MEM & PROFILE & HIS & KB & AG --> CTX

    LOOP --> RESULT[执行结果]
    RESULT --> CHECK[有效性检查与保存]
    CHECK --> OUT[Outbox]
    CHECK --> HIS
    CHECK --> AG
    CHECK --> TASK

    AG --> A
    TASK --> T
    OUT --> WEB
    OUT --> IM
```

以“每晚八点按错题出一道线代题”为例，用户在普通 Chat 提出明确要求后，约定服务保存安排。到点时，调度器从 Inbox 领取到期事件，检查权限和执行条件，定位学伴会话，按需读取学习记录。Partner Harness 通过公共 Agent Loop 生成候选题目。

提交前，运行时再次检查约定是否有效、用户是否改口。通过检查的题目保存到目标会话，由 Outbox 安排 Web 展示和按需推送 IM。图中从约定、任务回到事件来源的两条连线，分别在约定到期和后台任务完成时触发。

## 5. 共用执行引擎

### 5.1 公共 Agent Loop

[AgenticLoopPipeline.run](../../deeptutor/agents/loop/pipeline.py) 组装工具和模型配置。默认路径由 [AgentLoop.run](../../deeptutor/agents/loop/agent_loop.py) 装入资料与扩展上下文，再经 [AgentLoopHost](../../deeptutor/agents/loop/loop_host.py) 和 [Python 调度器](../../deeptutor/agents/loop/python_scheduler.py) 执行模型请求、工具调用、结束检查和预算控制。公共层继续负责模型协议、成本、工具分发和恢复。其他引擎路径需单独验证钩子行为。

标准 Chat 入口已有 [TurnApplicationService](../../deeptutor/app/service.py) 协调持久 Turn、取消和回放。第 2 节的现有 Partner 入口直接调用 TurnEngine。M1 沿用入口做能力接入。M2 设计持久执行时优先复用应用服务，先验证账户、会话、事件可见性和历史存储适配，避免两个入口各自提交同一条可见消息。

### 5.2 Partner Harness

M1 已接入两条路径，详细接口和测试见 [M1 技术设计](tdd/01-partner-harness.md)。

- [PartnerRunner.process_message](../../deeptutor/services/partners/runtime.py) 核对学伴归属和会话身份。私人对话选择 `partner`，沿用 Web 和 IM 的流式输出与历史保存。普通 Partner、群聊和 Handoff 继续走 `chat`。
- 同一 Runner 的 `run_proactive` 核对触发事件、约定和学习记录，使用主会话生成[候选结果](../../deeptutor/services/partners/proactive.py)。内部执行单独消费流事件。外层调度器尚未调用该入口。

| 组件 | 职责 |
| --- | --- |
| [PartnerCapability](../../deeptutor/capabilities/partner/capability.py) | 接管已校验的私人学伴 Turn，发出一次标准结果或报告失败 |
| [PartnerLoopPipeline](../../deeptutor/capabilities/partner/pipeline.py) | 组装人格、行为规则和工具范围，每次主动请求模型前复核有效性 |
| [PartnerExtension](../../deeptutor/capabilities/partner/loop.py) | 识别受信的学伴会话，为用户对话加载讲题和交流方式 |
| [PartnerProactiveExtension](../../deeptutor/capabilities/partner/loop.py) | 提供学习快照和履约规则，暂存输出，在工具调用前检查有效性，按授权处理静默 |

稳定的人格与规则进入系统提示。主动执行按本轮简报和学习快照出题，可以读取授权记忆。静默仅向受控的可选联系开放。提交结果前的持久版本复核由 M2 接入。

```text
构造 UnifiedContext，确认本轮身份与触发场景
  → 选择启用的扩展，按权限组装工具和提示词
  → 公共循环在每次模型请求前读取追加输入、检查有效性
  → 按需执行工具，保存真实回执，检查结束条件
  → 返回 reply、silent、superseded，或通过标准错误事件报告 failed
```

### 5.3 Partner 外层 Loop

收件、调度、执行彼此独立。模型运行期间仍能接收消息。下面仅描述顺序和事务边界，函数名均为伪代码。

```python
def receive(event):
    with transaction():
        if not inbox.insert_once(event):
            return
        if event.is_user_message:
            bump_input_version(event.topic)
    notify_active_turn_or_wake_scheduler(event)

async def dispatch():
    while service_running():
        await wait_for_ready_work_or_capacity()
        while lease := claim_ready_topic_and_event():
            spawn(execute(lease))

async def execute(lease):
    try:
        decision = gate(lease.event)
        if not decision.allowed:
            return defer_or_skip(lease, decision)
        result = await run_partner_turn(lease)
        with transaction():
            if not still_owns_turn(lease):
                return
            if result.superseded or proactive_input_changed(lease):
                return mark_for_review_after_user_turn(lease)
            if not still_authorized(lease):
                return defer_or_skip_after_check(lease)
            record_outcome_and_receipts(lease, result)
            if result.reply:
                enqueue_delivery_once(lease, result)
            finish_inbox_event(lease)
    except ExecutionFailure as failure:
        retry_or_fail_if_owner(lease, failure)
    finally:
        release_if_owner(lease)
```

`claim_ready_topic_and_event` 同时取得本次执行权和当前输入版本。无可用并发名额时等待容量释放，空闲时等待事件或到期时间。事务只覆盖短暂的状态读写，模型、外部工具和网络投递均在事务外执行。结束收件事件仅表示决定已记录，投递仍有自己的状态。

## 6. 调度、追加输入和抢占

同一学伴共享调度、权限和频率额度。各主题分别串行处理前台 Turn，不同主题可并行。优先处理已就绪的用户消息，同一主题内的用户输入按到达顺序处理。后台任务不长期占用前台执行权。

### 事件身份与重试

下表是扩展 [QueuedEvent](../../deeptutor/services/companion/queue.py) 的建议，描述调度所需信息，不预设最终表结构。现有约定触发类型继续表示“出题、提醒或总结”，与下列“为什么被唤醒”分开。

| 事件 | 来源及关联方式 | 重复到达时 |
| --- | --- | --- |
| `USER_MESSAGE` | Web 提交标识或 IM 原始消息标识，绑定账号和来源会话 | 复用首次接收记录和输入顺序 |
| `AGREEMENT_DUE` | 约定标识与计划执行时刻，保留约定修订信息 | 同一次到期只执行一次，重试时复核是否已修改或暂停 |
| `TASK_COMPLETED` | 任务标识与结果版本，携带来源主题和已保存结果的引用 | 重试交付，不重复启动任务 |
| `LEARNING_EVENT` | 可追溯的学习记录标识和变更版本 | 已观察过的同一变化不重复触发 |
| `HEARTBEAT` | 学伴、检查类型和检查窗口 | 合并同一窗口的检查，已有等价约定时避免重复联系 |

每类去重键都要限定在已核验的账户和学伴范围内。事件还要保留目标主题、最早可执行时间和重试状态。重新领取同一事件可以有新的 Turn ID，但原事件和已完成行动的标识保持稳定。

### 并发规则

| 到达情况 | 运行时责任 |
| --- | --- |
| 空闲时有用户消息 | 校验、去重、入队，启动一次用户 Turn |
| 用户正在提问，又补充要求 | 在下一次模型调用前交给 [TurnInbox](../../deeptutor/services/session/turns/inbox.py)，通过 `drain_user_inputs` 传递。未消费的消息留给下一轮 |
| 主动联系时用户发来消息 | 当前主题版本递增，要求主动 Turn 在安全边界停止。即便返回了候选内容也要在提交时再次核对 |
| 其他频道有新输入 | 不改变本频道的输入版本。涉及共享授权、约定或账户状态变更时另行复核 |
| 用户委托的任务在后台运行 | 普通提问不取消它。完成时将结果引用放回来源主题，避免插入正在流式输出的回答 |
| 等待任务完成期间用户取消或修改要求 | 持久记录要求，执行器确认后更新进度。旧任务版本的完成事件不再按原要求交付 |

**两个 Inbox 的责任不同。** 外层 Inbox 保存收到的消息、顺序和消费归属。TurnInbox 只把追加输入交给运行中的模型循环。把消息放进内存队列不等于已经处理。需要在 Turn 结束或恢复时核对哪些输入已被消费，防止丢失或重复回答。

### 抢占的提交边界

```mermaid
sequenceDiagram
    participant U as 用户
    participant S as 收件箱与调度器
    participant T as 线代频道
    participant O as 会话与发件箱
    S->>T: 到期出题，记录输入版本 12
    U->>S: 今晚不做题了
    S->>S: 持久化新消息，版本升至 13
    S-->>T: 请求在安全位置停止
    T-->>S: 旧题返回，仍属于版本 12
    S->>S: 原子复核，旧结果失效
    S->>T: 优先处理新消息
    T-->>S: 回应用户，仅跳过今晚
    S->>O: 保存新回复，保留明天的约定
    O-->>U: 好，今晚休息
```

- 即使用户消息尚未写入 JSONL，入队版本也已生效。重复上报同一条消息只增加一次版本。只给主动 Turn 做这种失效检查，用户 Turn 的补充走 Steering。
- 版本变化只能说明原决定需要复核。用户只是问了别的问题时，原约定仍可能有效。重评必须等新输入处理完，避免反复抢占。只跳过某次履约不修改整份周期安排。
- 提交前失效的草稿不能进入可见会话。提交后若 Web 已可见，发送 IM 前复核尚未发出的主动通知。已送达内容不能保证撤回，渠道请求在途时也有发送结果不明的窗口。

## 7. 会话、身份与记忆

先以登录账户或已绑定 IM 身份确认学伴，再定位目标主题。Web 和 IM 的同一主题共用对话历史。保留独立回复地址，避免把私人回复广播到其他端。没有确定身份、工作区或目标主题时，不把私有信息交给模型或错误的收件人。

- [记忆服务](../../deeptutor/services/memory/)已有原始事件、模块摘要和长期记忆三层。目标是普通 Chat 和学伴共享长期信息，每个频道单独保存对话细节。短期要求不能直接写成长久偏好。
- [现有 Partner 记忆工具](../../deeptutor/tools/partner_memory.py)读取共享与私人记忆，写入私人记忆，搜索当前 Partner 的历史。账户级写入、跨 Chat 检索、开关和访问范围都需要另行实现验证。
- [学习快照](../../deeptutor/services/companion/snapshot.py)提供近期活动、错题和复习信息。空快照不能证明用户没有学习。触发自主联系前应核对依据是否可用。
- 明确纠正优先于旧事实，记录来源和适用范围。后台提炼的增量粒度、遗忘后能否再次召回或提炼历史均待定，详见 [PRD](PRD.md)。

## 8. 约定、任务与授权

**约定负责将来的触发，任务负责一项工作的进展。** 用户可以立即委托一次调研，也可以要求每周调研一次。后者由一个周期约定产生多次执行。创建约定时保存必要背景、来源引用、目标主题、用户时区和时间规则，执行时读取最新有效状态。

```mermaid
sequenceDiagram
    participant U as 用户
    participant P as 学伴
    participant A as 约定服务
    participant S as 调度器
    participant D as 会话与渠道
    U->>P: 每晚八点按错题出一道线代题
    P->>A: 校验用户明确委托后创建
    A-->>P: 返回状态、约定标识和下次执行时间
    P-->>U: 按实际回执确认
    S->>A: 扫描到期约定
    A-->>S: 为本次到期写入唯一事件
    S->>P: 通过权限检查，按最新学习情况出题
    P-->>S: 返回候选题目
    S->>D: 复核通过，保存后投递
    D-->>U: 可回复的一道题
```

- 当前 [AgreementService.create](../../deeptutor/services/companion/agreements.py) 可能返回 `created`、`exists` 或 `rejected`。既有条目可能已暂停。确认前核实归属和状态，不能把命中重复项当作恢复。未来工具调用由运行时校验同意范围、注入身份和登记行动回执。
- `fire_due → _fire_one` 在事务内记录到期事件并推进日程。一次性约定标为 `done` 只说明到期已处理，超过宽限期时对应事件可能是 `skipped`。是否出题、送达需另查。周期安排的每次触发按约定和计划时刻区分。旧 cron 与新约定迁移时只应有一个入口负责触发。
- “今晚算了”只作废本次到期事件。若尚未到点，需按约定标识与计划时刻保存单次跳过决定，扫描时核对。若已开始出题，按第 6 节处理失效与重评。现有 `pause` 和 `delete` 会改变整项约定，均不适用于单次跳过。
- 学伴提出的计划经用户同意才可写入。Heartbeat 先做低成本筛选，匹配授权类别、近期联系和已有约定，排除重复，再决定是否调用模型。明确交付与条件通知采用不同的静默权限。
- 后台执行只改变前台是否等待。学伴选择执行能力，程序校验权限、资源和可用性。资源紧张可排队，能力不可用可重新选择，缺少授权就等待确认。切换到后台不自动触发历史检索或创建新的用户可见频道。
- 后台任务完成后保存结果，按任务标识和结果版本去重。用户补充要求、取消、执行器无法中途改向时如何恢复，留给任务技术设计。

## 9. 结果、投递与故障恢复

### 结果与行动分开记录

| Turn 结果 | 含义 | 后续处理 |
| --- | --- | --- |
| `reply` | 有可见答复 | 检查有效性，持久化目标消息和待投递记录 |
| `silent` | 允许静默且学伴明确选择不联系 | 记录决定，不写可见消息，不发进度或通知 |
| `superseded` | 执行依据已经变化 | 等新输入处理后重评，避免当作模型错误重试 |
| `failed` | 模型、工具或协议错误导致无法完成 | 分类记录错误，只重试可恢复的部分 |

行动回执来自实际服务。已创建的约定和已启动的任务，即使模型随后失败也可能存在。恢复时先按稳定操作标识核实结果，不能重放整轮写操作。未知状态不得直接宣称成功或再次写入。

### 事件与投递分别推进

```mermaid
stateDiagram-v2
    state "就绪" as Ready
    state "执行中" as Executing
    state "结果已保存" as Saved
    state "会话可见" as Visible
    state "待核对或重试" as Retry
    state "已结束" as Closed
    state "失败" as Failed
    [*] --> Ready
    Ready --> Executing: 取得频道执行权
    Executing --> Ready: 延迟或等待新输入处理后重评
    Executing --> Closed: 明确静默或跳过
    Executing --> Failed: 不可恢复或达到重试上限
    Executing --> Saved: 有效回复已持久化
    Saved --> Visible: 按消息标识写入会话
    Visible --> Closed: 仅需 Web 或外部投递成功
    Visible --> Retry: 外部投递未确认
    Retry --> Visible: 对账后只处理未完成渠道
    Retry --> Failed: 确认无法送达
    Closed --> [*]
    Failed --> [*]
```

图示为目标业务状态。现有 [EventQueue](../../deeptutor/services/companion/queue.py) 使用 `pending / running / turn_done / delivered / skipped / failed`。建议沿用已保存结果可单独重试的语义，新增渠道级投递记录。收件事件完成、Web 可见和 IM 送达分别记录。

1. 同库事务复核执行权、输入版本、约定有效性和权限，保存最终决定及逻辑消息，创建唯一 Outbox 项。多频道竞争每日上限时，以原子方式为同一条主动消息预留一次额度。
2. 优先保证目标会话可读，再向指定渠道投递。保留 JSONL 时需新增稳定消息标识、单写入协调与重放检查。崩溃后若文件中已存在该消息，就补记写入状态。现有 `append` 本身不保证跨进程幂等。
3. IM 失败只补发未完成渠道。超时后优先查回执或用渠道支持的幂等键重试。无法查证的结果保留为未知，不能承诺外部渠道恰好送达一次。
4. 进程恢复只接管已失去有效执行权的工作。旧执行者不得覆盖新结果。已保存回复从投递处恢复，未完成执行先检查行动回执和最新输入。事务、执行权续期和额度释放的具体实现属于 M2、M3。

## 10. 设计决策与后续验证

| 取舍 | 依据 | 对应验证 |
| --- | --- | --- |
| 专属 Harness 复用公共循环 | 推理、工具协议、预算和错误处理已由公共层维护 | 同样的输入分别走普通 Chat、功能型 Partner 和私人学伴，检查身份、工具和结果来源 |
| 用户输入入队时递增版本 | 只看最后一条可见消息会漏掉执行中的用户改口 | 在生成中、提交前、提交后分别插入同主题与其他主题消息 |
| 全局调度，主题内串行 | 保持同一对话顺序，同时避免耗时工作阻塞其他主题 | 两频道并发、单频道追加、共享上限竞争、重启后旧执行者迟到 |
| 结果和投递分开 | 重新生成会改变题目且可能重复行动 | 在结果落库、会话写入、渠道接收三个位置分别模拟中断 |

后续开发按[路线图](ROADMAP.md)中的里程碑推进。存储适配、多端频道选择、任务恢复和记忆遗忘仍有独立决策，不能仅凭这份设计推断已经实现。
