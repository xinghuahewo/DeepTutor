# 私人学伴总体架构

[产品需求](PRD.md) · [开发路线图](ROADMAP.md) · [M3.5 基础架构收敛](tdd/03.5-runtime-convergence.md) · [学伴文档](README.md)

## 1. 设计理念 · 大道至简，持续迭代

**先把最小的通用机制做扎实，再接入具体业务。后续每一次扩展，都从现有机制解决不了的实际问题出发。**

> “从明天起，每晚八点，按我最近的错题出一道线代题。”

如果把“出一道线代题”换成“回顾今天学了什么”，系统里哪些地方应该跟着变？

学伴要读的材料、要做的判断、最后说的话都会变。两种委托对系统的要求却很相似。用户关掉网页，安排得保留下来。八点到了，系统得知道把这件事交给谁。执行中途服务重启，还得知道从哪里继续。

以调度为例，**先让一个普通事件跑通**。它能按时触发，重复提交只排一次队，中断后能恢复。再把学伴的约定接进来。调度器只需知道何时触发、交给谁处理。选哪道题、怎样讲解、此刻是否适合打扰用户，都由学伴判断。

### 为什么删掉了“任务类别”

早期创建约定时，模型还要选任务类别。有一次，用户说“三分钟后给我出一道线性代数题”。约定正文写的是出题，类别却选了“提醒”。三分钟后，用户只收到了一条提醒。

同一件事有了两份互相矛盾的描述。现在创建约定只需说明**什么时候、做什么**。到了约定时间，学伴读取原来的要求和最新学习记录，再决定怎么做。这样，“先讲清矩阵的秩，再出一道题，等我作答”也能用同一条路径完成。[这两种请求都做过复验](tdd/03-agreements-delivery.md)。

## 2. 一份约定，为什么需要两层循环？

**第一天，小林约好每天练一道题。** 她在普通 Chat 里提出开头的要求。系统保存约定，告诉她具体事项、时区和下次执行时间，这轮对话就可以结束了。明天白天她可能又做了几道题，等到晚上选题，才能用上这些新记录。

**第二天晚上八点，学伴发来一道题。** 假设最近的错题里，小林总把非零行的数量当成矩阵的秩。学伴据此挑了一道求秩题，矩阵的三行都非零，第三行恰好是第二行的两倍。

小林回了一句“我觉得是 3”。这时最有用的上下文是她刚看到的那道题。学伴可以接着问“比较一下第二行和第三行，它们提供了几条独立的信息？”出题时要看最近的学习记录，讲题时要接上刚才的对话。

**第三天，题还没发出，小林说“今晚算了”。** 系统把“每晚八点”这份安排和“今晚这一次”分开记录。小林只想休息一天，学伴就只跳过今晚，明晚照常。

小林感觉自己一直在和同一位学伴交流。**维持这种连续性，靠的是保存下来的约定、会话和执行结果。** 两次交互之间，模型可以停下来。这就解释了为什么系统里有两层循环。

- **外层循环**跨越多次交互。它接收消息和到期事件，安排先后，记录处理进度。有些事件处理完就能结束，比如跳过今晚这一次。
- **内层循环**完成一轮工作（Turn）。学伴通过 Partner Harness 准备本轮材料、工具和权限，复用 DeepTutor 的公共 Agent Loop 调用模型和工具。

## 3. 新需求应该改哪里？

先判断用户改变了什么。下面几种需求看起来都和定时有关，真正需要改动的地方却不同。

| 用户的新要求 | 变化在哪里 | 设计选择 |
| --- | --- | --- |
| “每周日晚上八点，帮我总结这一周。” | 事项和频率变了 | 复用每周日程和约定到期事件。学伴侧要验证能否取得这一周的学习记录 |
| “今天这道题你可以再跟进一次。” | 授权学伴决定何时回来查看进展 | M3.5 拟用一次性定时器回到原会话，读取题目和后续回复，再决定是否联系 |
| “每周都检查一下，有值得读的论文再告诉我。” | 到点检查和通知用户有了不同条件 | 后续复用每周触发。学伴判断论文是否值得读，按约定决定要不要发消息 |
| “改成每月一号晚上八点。” | 现有日程只支持单次、每日和每周 | 若要支持按月重复，就给通用日程补上按月计算的能力。出题和总结都能使用 |

怎么检验调度器是否足够通用？[调度测试](../../tests/services/companion/test_scheduler.py)用了一件与学习无关的事。系统登记一次索引刷新，重启后仍能按时把事件交给处理函数。另一项测试让同一个处理函数接收即时事件和定时事件。两项测试都无需调用模型或发送消息。

## 4. 总体架构

读图时可以沿着小林第三天的经历走一遍。八点到了，定时器把“该出题了”放进收件箱。小林发来的“今晚算了”也进了同一个收件箱。**用户的新消息一入队就生效。** 即使模型已经开始出题，学伴也能在提交前发现她改了主意。

图中展示目标架构。当前已接入用户消息和约定到期。虚线表示拟新增的路径，其中从投递回到定时器的连线是 [M3.5 的授权跟进](tdd/03.5-runtime-convergence.md#4-学伴怎样安排下一次跟进)。主会话和 Web 投递已在本地验证，飞书私聊使用模拟通道验证，真实收发待验收。多频道和共享记忆的进度见[路线图](ROADMAP.md)。

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 18, "rankSpacing": 48, "padding": 9, "curve": "basis"}}}%%
flowchart TB
    TM[("timers · 定时安排")]
    subgraph Entry["交互入口"]
        WEB[Web]
        IM[微信 / 飞书等 IM]
        CHAT[普通 Chat]
    end
    WEB & IM --> U
    CHAT -->|登记约定| TM
    TM -->|到期扫描| A

    subgraph Events["事件来源"]
        U[用户消息]
        A[定时事件]
        L[学习事件]
        H[Heartbeat]
        T[后台任务完成]
    end

    subgraph Runtime["Partner Runtime · 外层 Loop"]
        IN[("events · 持久化 Inbox")]
        S[全局调度器 · 领取与分发]
        G["学伴处理函数<br/>权限与执行条件检查"]
        SESSION[频道与会话管理]
        CTX[上下文组装]
        IN --> S --> G --> SESSION --> CTX
    end
    U & A --> IN
    L & H & T -.-> IN

    MEM[("共享记忆 · 用户画像<br/>会话历史 · 学习资料与记录<br/>约定与任务")]
    MEM -->|按需读取| CTX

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

    LOOP --> RESULT[执行结果]
    RESULT --> CHECK[有效性检查与保存]
    CHECK --> OUT[Outbox]
    CHECK --> WRITE["更新历史、约定与任务"]
    OUT --> PUBLIC["Web / IM"]
    OUT -.->|"M3.5 · 确认可见后登记跟进"| TM
```

在图的中间，调度器把事件交给学伴。到这里，问题从“现在轮到谁”变成了“这件事现在还应该做吗，应该怎么做”。学伴核对约定、免打扰时段和额度，再决定是否启动一轮执行。

图的下半段把**生成内容**和**交给用户**分开。题目通过最后一次检查才会进入主会话。如果随后飞书明确返回发送失败，投递层可以拿原题重试，省去重新出题，也让两端的题目保持一致。

图中还有一条回到定时器的路。假设小林同意学伴跟进今天的练习，学伴在出题时可以提出半小时后再看一次。学伴收到原题的可见回执后登记跟进。半小时后学伴重新看这道题和小林的回复，已经解决就静默结束。等待期间无需保留正在运行的模型。

## 5. 共用执行引擎

DeepTutor 已经能完成一轮推理和工具调用。学伴需要补上两件事。每轮开始时，由 Harness 决定用什么身份、看哪些材料、能调用哪些工具。轮次之间，由外层循环保存进度，等下一件事发生。下面从公共执行引擎向外看这两层。

### 5.1 公共 Agent Loop

[AgenticLoopPipeline.run](../../deeptutor/agents/loop/pipeline.py) 组装工具和模型配置。默认路径由 [AgentLoop.run](../../deeptutor/agents/loop/agent_loop.py) 装入资料与扩展上下文，再经 [AgentLoopHost](../../deeptutor/agents/loop/loop_host.py) 和 [Python 调度器](../../deeptutor/agents/loop/python_scheduler.py) 执行模型请求、工具调用、结束检查和预算控制。公共层继续负责模型协议、成本、工具分发和恢复。其他引擎路径需单独验证钩子行为。

标准 Chat 入口已有 [TurnApplicationService](../../deeptutor/app/service.py) 协调持久 Turn、取消和回放。私人学伴沿用 `TurnEngine` 和 `TurnInbox`。一轮可能消费多条输入，主动候选还需要等待交付决定。[CompanionInbox](../../deeptutor/services/companion/companion_inbox.py) 保存消费关系与结果，[PartnerSessionStore.project_turn](../../deeptutor/services/partners/sessions.py) 负责写入可见记录。普通 Chat 的应用服务继续管理自己的会话。

### 5.2 Partner Harness

同一道题，出题和讲题需要的材料不同。到期出题时，学伴读本次约定和当前学习快照。小林回复“我觉得是 3”时，学伴读主会话历史，找到她正在回答的题目。联测中曾把昨天的对话一起带进出题请求，结果学伴接着给旧题补提示。现在这两条路径分别准备上下文，共用执行引擎。详见[回归用例](../../tests/services/partners/test_companion_agreements.py)和 [M1 技术设计](tdd/01-partner-harness.md)。

- [PartnerRunner.process_message](../../deeptutor/services/partners/runtime.py) 核对学伴归属和会话身份。私人对话选择 `partner`，沿用 Web 和 IM 的流式输出与历史保存。普通 Partner、群聊和 Handoff 继续走 `chat`。
- 同一 Runner 的 `run_proactive` 核对触发事件、约定和学习记录，使用主会话生成[候选结果](../../deeptutor/services/partners/proactive.py)。内部执行单独消费流事件。[学伴处理函数](../../deeptutor/services/companion/runtime.py)通过 `generate_candidate` 在约定所有者的身份下调用该入口。

| 组件 | 职责 |
| --- | --- |
| [PartnerCapability](../../deeptutor/capabilities/partner/capability.py) | 接管已校验的私人学伴 Turn，发出一次标准结果或报告失败 |
| [PartnerLoopPipeline](../../deeptutor/capabilities/partner/pipeline.py) | 组装人格、行为规则和工具范围，每次主动请求模型前复核有效性 |
| [PartnerExtension](../../deeptutor/capabilities/partner/loop.py) | 识别受信的学伴会话，为用户对话加载讲题和交流方式 |
| [PartnerProactiveExtension](../../deeptutor/capabilities/partner/loop.py) | 提供学习快照和履约规则，暂存输出，在工具调用前检查有效性，按授权处理静默 |

稳定的人格与规则进入系统提示。主动执行按本轮简报和学习快照出题，可以读取授权记忆。静默仅向受控的可选联系开放。提交结果时，`CompanionInbox.record_turn` 在同一事务核对执行权、输入版本和约定修订号。

```text
构造 UnifiedContext，确认本轮身份与触发场景
  → 选择启用的扩展，按权限组装工具和提示词
  → 公共循环在每次模型请求前读取追加输入、检查有效性
  → 按需执行工具，保存真实回执，检查结束条件
  → 返回 reply、silent、superseded，或通过标准错误事件报告 failed
```

### 5.3 Partner 外层 Loop

**外层 Loop 决定事件何时执行。** 处理函数可以直接完成事件，也可以在会话中启动一次 Turn。一个 Turn 可以多次调用模型和工具，也能读入多条用户消息。

```mermaid
flowchart TB
    T[("timers · 未来的安排")] -->|到期| I[("events · 同一个收件箱")]
    U["Web / IM"] -->|入队并记录输入版本| I
    I --> L["claim_next<br/>取得主题执行权"]
    L -->|原请求优先| F["前台 · 实时回复"]
    L -->|未保留或保留过期| B["后台 · 按事件类型分发"]
    B -->|接手用户消息| F
    B -->|约定到期| A["学伴 · 复核后生成候选"]
    B -.->|"M3.5 · 跟进到期"| R["回到原会话<br/>查看后续进展"]
    R -.->|仍需帮助且获准联系| A
    R -.->|已解决| Z["静默结束"]
    B -->|其他类型| H["已注册的处理函数"]
    F --> S["会话历史"]
    A -->|通过提交检查| O["Outbox · 待投递"]
    O --> S
```

| 入口 | 从接收到执行 |
| --- | --- |
| 即时事件 | [Scheduler.submit](../../deeptutor/services/companion/scheduler.py) 写入收件箱并唤醒本进程。Web 和 IM 通过 [submit_user → admit](../../deeptutor/services/partners/companion_runtime.py) 保留实时输出 |
| 定时事件 | [TimerService.fire_due](../../deeptutor/services/companion/timers.py) 把本次触发写入收件箱，同时推进日程 |
| 领取与分发 | 前后台共用 [EventQueue.claim_next](../../deeptutor/services/companion/queue.py)。后台 `Scheduler.run_forever → _dispatch → _execute` 按类型调用已注册的处理函数 |
| 学伴接入 | [CompanionRuntime](../../deeptutor/services/companion/runtime.py) 注册 `user_message` 和 `agreement_due`。前者恢复失联的前台请求，后者检查约定、免打扰和额度，按需调用 M1，再将有效结果交给 M3 |

[外层循环技术设计](tdd/02-partner-runtime.md)给出了扫描周期、并发名额、租约、错过触发时的处理方式，以及接入新事件的示例。上图实线是现有路径，虚线是 M3.5 设计。

### 两种定时安排，共用一套调度

| 安排 | 谁选择时间 | 下一轮需要什么 |
| --- | --- | --- |
| 用户约定（Schedule） | 用户说“半小时后提醒我”或“每晚八点出题” | 约定事项、计划时刻和当前学习依据。到期履行本次约定 |
| 学伴跟进（Follow-up，M3.5 拟新增） | 学伴在已获授权的事项内提出下一次检查时间 | 来源会话、原事项和后续进展。到期再判断是否需要发消息 |

“单次、每日、每周”描述时间规则。“履行约定、检查进展”描述到期后要做什么。两种安排都可以只触发一次。调度器只根据时间规则推进日程，学伴按事件类型恢复上下文。具体时序见 [M3.5 技术设计](tdd/03.5-runtime-convergence.md#4-学伴怎样安排下一次跟进)。

## 6. 调度、追加输入和抢占

用户在学伴讲题时补一句“举个例子”，自然希望学伴接着讲。在学伴准备发题时说“今晚算了”，则希望它停下来。两条消息都应及时收到，具体处理取决于学伴当时在做什么。

共用一个数据库的进程合计最多同时执行 8 项。同一主题串行处理，不同主题可并行。已就绪的用户消息优先，同一主题内的用户输入按到达顺序处理。

### 事件身份与重试

即时事件按目标、类型和来源提交 ID 去重。定时事件按 `timer_id + scheduled_at_ms` 去重。下表前两类已接入，其余为后续设计。

| 事件 | 来源及关联方式 | 重复到达时 |
| --- | --- | --- |
| `user_message` | Web 提交标识或 IM 原始消息标识，绑定账号和来源会话 | 复用首次接收记录和输入顺序 |
| `agreement_due` | 约定标识与计划执行时刻，保留约定修订信息 | 同一次到期只入队一次，重试时复核修订号和状态 |
| `follow_up_due`（M3.5） | 一次跟进关联来源事件、Turn 和原会话 | 按来源事件去重登记。到期后重用原事件，复核来源与授权 |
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

外层收件箱（Inbox）记下用户发了哪些消息、先后顺序以及哪一轮接收了它们。TurnInbox 把补充内容交给正在运行的模型循环。若本轮中途退出，接手的进程会根据外层记录判断哪些消息还需要回答。

### 抢占的提交边界

```mermaid
sequenceDiagram
    participant U as 用户
    participant S as 收件箱与调度器
    participant T as 学伴主会话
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

**频道决定接着聊哪件事，渠道决定在哪里收发消息。** 小林从 Web 换到飞书，仍然在回答同一道题。等她将来为毕业设计单开一个频道，论文讨论和线代练习就各有一段历史。两个频道里的学伴仍是同一位，像“讲解时多举例”这样的稳定偏好可以共享。

当前先用一个主会话承接私人学伴的对话和约定。下图展示未来增加主题频道和后台任务后，各项记录的归属。

```mermaid
flowchart LR
    P["一个私人学伴"] --> Main["主会话"]
    P --> Topic["多个主题频道"]
    Main --> S["各自的 Session"]
    Topic --> S
    S -->|连续对话| R["多次 Turn"]
    Topic -->|可登记| A["周期约定 · 一个 Timer"]
    A -->|每次到期| E["事件"]
    E -->|触发或追加到| R
    R -->|可启动| T["后台任务"]
    T -->|完成后回到来源主题| E
    C["Web 与 IM"] -->|绑定身份后定位| S
```

<details>
<summary>查阅对象与归属</summary>

| 对象 | 生命周期与职责 |
| --- | --- |
| 学伴 | 一个账户一个私人学伴。复用[身份与人格服务](../../deeptutor/services/companion/identities.py)，验证归属和工作区，不凭名字或 ID 前缀授予权限。 |
| 主题频道 Topic | 组织长期话题。主会话是默认主题。每个主题有独立的对话、任务、约定和笔记。 |
| 通信渠道 Channel | Web、微信、飞书等收发入口。回复地址与主题分别解析。 |
| Session | 保存一段连续对话。多个渠道可以访问同一逻辑会话。 |
| Timer | 一项未来的触发安排，保存目标、时间规则和到期时要提交的事件。一个定时器可以触发多次。 |
| Event | 一次可去重的输入，例如一条用户消息、某次到期或一份任务结果。追加消息可以被已有 Turn 消费。 |
| Turn | 一次执行，可包括多轮模型请求和工具调用。沿用 DeepTutor 的 Turn 术语。 |
| Agreement | 用户授权的未来安排，拥有时间规则、内容、来源和目标主题。一个周期约定可多次到期。 |
| Task | 一项持续追踪的委托，可以跨 Turn。执行方式、是否在后台、何时触发分别决定。 |
| Action 与消息 | Action 回执说明工具实际做了什么。消息是准备给用户看的内容，投递回执说明消息去了哪里。 |

调度时用账户、私人学伴和逻辑主题共同限定执行范围。每次进入执行器还要验证工作区与资料访问权。前端传来的会话键、工具参数和历史内容均不能作为授权依据。

</details>

先以登录账户或已绑定 IM 身份确认学伴，再定位目标主题。Web 和 IM 的同一主题共用对话历史。保留独立回复地址，避免把私人回复广播到其他端。没有确定身份、工作区或目标主题时，不把私有信息交给模型或错误的收件人。

- [记忆服务](../../deeptutor/services/memory/)已有原始事件、模块摘要和长期记忆三层。目标是普通 Chat 和学伴共享长期信息，每个频道单独保存对话细节。短期要求不能直接写成长久偏好。
- [现有 Partner 记忆工具](../../deeptutor/tools/partner_memory.py)读取共享与私人记忆，写入私人记忆，搜索当前 Partner 的历史。账户级写入、跨 Chat 检索、开关和访问范围都需要另行实现验证。
- [学习快照](../../deeptutor/services/companion/snapshot.py)提供近期活动、错题和复习信息。当快照为空时，学伴只知道自己缺少记录。
- 明确纠正优先于旧事实，记录来源和适用范围。后台提炼的增量粒度、遗忘后能否再次召回或提炼历史均待定，详见 [PRD](PRD.md)。

## 8. 约定、任务与授权

“每晚八点出题”是一份约定，“今晚八点到了”是一次事件。如果用户另请学伴花半小时整理错题，这项工作还需要跟踪进度。后续的后台任务会记录它已经做到哪一步。

当前的 [AgreementSpec](../../deeptutor/services/companion/contracts.py) 只有事项 `content` 和日程 `schedule`。日程包含时区、时间和重复规则。当前一份约定对应一条 `timers` 记录。约定服务把事项和来源放在 `agreement_due` 的载荷里，与管理页共用同一份时间和状态。

```mermaid
sequenceDiagram
    participant U as 用户
    participant P as 学伴
    participant A as 约定服务
    participant T as 定时器服务
    participant I as 收件箱
    participant S as 调度器
    participant D as 会话与渠道
    U->>P: 每晚八点按错题出一道线代题
    P->>A: 创建约定
    A->>T: 校验去重后登记定时器
    A-->>P: 返回编号和下次触发时间
    P-->>U: 确认安排，结束本轮
    S->>T: 扫描到期定时器
    T->>I: 写入本次事件，同一事务推进日程
    S->>I: 领取事件
    I-->>S: agreement_due
    S->>P: 调用已注册的处理函数
    P->>P: 复核约定和额度，开启新一轮出题
    P->>D: 保存有效结果，按消息标识投递
    D-->>U: 可回复的一道题
```

- [AgreementService.create](../../deeptutor/services/companion/agreements.py) 可能返回 `created`、`exists` 或 `rejected`。[约定工具](../../deeptutor/capabilities/partner/agreements.py) 确认记录生效且有下次执行时间后，用回执结束创建约定的 Turn。重复提交已暂停的约定时，保留暂停状态，继续对话。
- `TimerService.fire_due` 在事务内记录到期事件并推进日程。一次性约定标为 `done` 只说明到期已处理，超过宽限期时对应事件可能是 `skipped`。是否出题、送达需另查。周期安排的每次触发按约定和计划时刻区分。旧 cron 与新约定迁移时只应有一个入口负责触发。
- **谁决定跳过哪一项？** 学伴用[约定工具](../../deeptutor/capabilities/partner/agreements.py)查看当天的安排，结合对话选择，指代不清时先问用户。[单次跳过](tdd/03.5-runtime-convergence.md#3-让用户只跳过指定的一次)按约定编号、修订号和计划时刻定位一个事件，保留后续日程。若已开始出题，按第 6 节处理失效与重评。
- 学伴提出的计划经用户同意才可写入。后续接入 Heartbeat 时，学伴先做低成本筛选，匹配授权类别、近期联系和已有约定，排除重复，再决定是否调用模型。明确交付与条件通知采用不同的静默权限。
- 后台执行只改变前台是否等待。学伴选择执行能力，程序校验权限、资源和可用性。资源紧张可排队，能力不可用可重新选择，缺少授权就等待确认。切换到后台不自动触发历史检索或创建新的用户可见频道。
- 后台任务完成后保存结果，按任务标识和结果版本去重。用户补充要求、取消、执行器无法中途改向时如何恢复，留给任务技术设计。

## 9. 结果、投递与故障恢复

如果小林在网页上已经看到了题，飞书的发送请求却超时了，这次约定算完成了吗？主会话里已有题目，飞书是否收到仍待核实。把这两个事实分开记录，恢复时就知道该查哪一份回执，也能避免重新出题。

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
    Executing --> Closed: 处理完成、静默或跳过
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

[EventQueue](../../deeptutor/services/companion/queue.py) 记录收件和执行。M3 使用 [Outbox](../../deeptutor/services/partners/companion_delivery.py) 分别保存 Web 可见时间、已读时间、外部通知状态和渠道回执。

1. 保存候选内容时，同一事务创建唯一的待投递记录。主会话写入前复核执行权、输入版本和约定状态。在同一写事务中统计当日已发布数并登记可见时间，每条消息只占用一次额度。
2. 会话由 [PartnerSessionStore.project_turn](../../deeptutor/services/partners/sessions.py) 协调 JSONL 写入。文件锁和逐条稳定标识使重复投影能跳过已写记录。SQLite 和 JSONL 分别持久化，故障恢复可重放投影。
3. 飞书通知只领取 Web 已发布且事件已提交的消息。明确失败按原消息标识重试。超时或缺少回执时进入 `unknown`，等待核对。
4. 进程恢复只接管已失去有效执行权的工作。Web 已可见时补记事件完成，随后只推进渠道通知。详见 [M2 执行与恢复](tdd/02-partner-runtime.md) 和 [M3 约定与交付](tdd/03-agreements-delivery.md)。

## 10. 设计决策与后续验证

| 取舍 | 依据 | 对应验证 |
| --- | --- | --- |
| 一张定时器表，多种事件 | 时间规则和到期扫描可复用，处理函数解释载荷 | 新事件在重启后触发，失败只重试这次，旧约定沿用原编号 |
| 专属 Harness 复用公共循环 | 推理、工具协议、预算和错误处理已由公共层维护 | 同样的输入分别走普通 Chat、功能型 Partner 和私人学伴，检查身份、工具和结果来源 |
| 用户输入入队时递增版本 | 只看最后一条可见消息会漏掉执行中的用户改口 | 在生成中、提交前、提交后分别插入同主题与其他主题消息 |
| 全局调度，主题内串行 | 保持同一对话顺序，同时避免耗时工作阻塞其他主题 | 两频道并发、单频道追加、共享上限竞争、重启后旧执行者迟到 |
| 结果和投递分开 | 重新生成会改变题目且可能重复行动 | 在结果落库、会话写入、渠道接收三个位置分别模拟中断 |

每次迭代都可以回到开头的例子。把“出一道线代题”换成新的委托，看看哪里需要改动。如果只是学习材料或行动方式变了，就在学伴侧验证。如果缺少一种通用能力，先用独立场景验证它，再接回学伴。

## 附录 · M1 开发前的实现与缺口

<details>
<summary>查看改造前的两条执行路径，以及为什么要把它们合到一起</summary>

以下记录对应提交 `1b990341`。函数名和调用顺序描述当时的实现，文件链接指向当前工作区。现行调用链见第 5 节和 [DeepTutor 公共架构](../ARCHITECTURE.md)。

### 用户消息

- Web HTTP 由 [partner_chat_http](../../deeptutor/api/routers/partners.py) 进入 [PartnerManager.send_message](../../deeptutor/services/partners/manager.py)。WebSocket 新消息走 `partner_chat_ws → start_web_turn → _drive_web_turn → send_message`。同会话已有 Web Turn 时，`start_web_turn` 可能直接报忙。
- IM 走 [PartnerRunner.run](../../deeptutor/services/partners/runtime.py) → `consume_inbound → _handle_inbound`。Web 和 IM 在 `process_message` 汇合。
- `process_message` 识别身份，按使用者和 `session_key` 加锁，调用 `_run_turn → _execute_turn → _build_context`。默认 `active_capability="chat"`。经 [TurnEngine.execute](../../deeptutor/runtime/turn_engine.py) → [ChatOrchestrator.handle](../../deeptutor/runtime/orchestrator.py) → [ChatCapability.run](../../deeptutor/agents/chat/capability.py) → [AgenticChatPipeline](../../deeptutor/agents/chat/agentic_pipeline.py) 进入公共循环。
- 当时的 Runner 消费流式事件，按 `source="chat"` 取最终结果。常规双人会话在模型返回后才调用 [PartnerSessionStore.append](../../deeptutor/services/partners/sessions.py) 追加用户和助手记录。IM 过程中也可能发布进度提示。

### 主动消息

[服务启动](../../deeptutor/services/companion/module_service.py) → [CompanionScheduler.run_forever](../../deeptutor/services/companion/runtime.py) → `tick` → [AgreementService.fire_due](../../deeptutor/services/companion/agreements.py) → `drain` → [EventQueue.claim_next](../../deeptutor/services/companion/queue.py) → `_process → gate → Brain.run_turn → record_turn → Delivery.deliver`。

当时已支持约定、持久事件、暂停、免打扰、频率检查和投递重试。默认 [TemplateBrain](../../deeptutor/services/companion/providers.py) 只生成模板文字。基线缺少适配器尝试加载的 `deeptutor.services.partners.companion_delivery`，相关[集成测试](../../tests/services/companion/test_with_module_c.py)当时跳过。M3 已实现该模块。

### 基线与后续改动

| 基线事实 | 风险 | 处理方式 |
| --- | --- | --- |
| 用户入口与调度器分别加锁 | 用户已说“今晚不做”，旧题仍可能交付 | 两类事件共享收件箱和同一频道的执行权，用户消息入队即生效 |
| [原有契约](../../deeptutor/services/companion/contracts.py)按学伴串行，主动消息进入 `companion:main` | 不同主题互相阻塞，结果可能落错位置 | 先以主会话兼容旧数据，再引入主题归属和频道级并行 |
| [InboundMessage.session_key](../../deeptutor/partners/bus/events.py)默认由通信渠道与聊天 ID 派生 | 同一用户跨设备和渠道时上下文可能断开 | 先验证账户绑定，再解析逻辑频道，单独记录回复地址 |
| [Partner 模块清单](../../deeptutor/modules/manifests/partners.json)原先只有创建与群聊扩展 | 切换能力名后，Runner 仍可能丢失最终文本 | M1 已同步调整能力路由、结果识别和中间事件可见性 |
| [CompanionStore](../../deeptutor/services/companion/store.py)使用 SQLite，Partner 历史使用 JSONL | 两次写入之间崩溃会漏发或重复写入 | 在一处持久化提交决定，再按消息标识补写历史、投递和对账 |

</details>
