# 私人学伴总体架构

[产品需求](PRD.md) · [开发路线图](ROADMAP.md) · [M8 集成与恢复架构图](tdd/08-integration-stability.md#1-集成与恢复架构图) · [M7 后台委托架构图](tdd/07-background-tasks.md#1-后台委托架构图) · [M6 自主陪伴架构图](tdd/06-autonomy.md#1-自主陪伴架构图) · [M5 记忆系统架构图](tdd/05-memory.md#1-记忆系统架构图) · [M4 平级频道](tdd/04-channels.md) · [M3.5 基础架构收敛](tdd/03.5-runtime-convergence.md) · [学伴文档](README.md)

## 1. 设计理念 · 大道至简，持续迭代

**先把最小的通用机制做扎实，再接入具体业务。后续每一次扩展，都从现有机制解决不了的实际问题出发。**

> “从明天起，每晚八点，按我最近的错题出一道线代题。”

如果把“出一道线代题”换成“回顾今天学了什么”，系统里哪些地方应该跟着变？

学伴要读的材料、要做的判断、最后说的话都会变。两种委托对系统的要求却很相似。用户关掉网页，安排得保留下来。八点到了，系统得知道把这件事交给谁。执行中途服务重启，还得知道从哪里继续。

以调度为例，**先让一个普通事件跑通**。它能按时触发，重复提交只排一次队，中断后能恢复。再把学伴的约定接进来。Scheduler 扫描到期的安排，Worker 领取事件，调用对应的处理函数。选哪道题、怎样讲解、此刻是否适合打扰用户，都由学伴判断。

引入新机制前先看 Claude 公开的设计，再查 DeepTutor 已经具备的能力。只有现有机制解决不了具体问题时，才增加一层实现。第 4 节用两种定时安排说明这个取舍。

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

先判断用户改变了什么，再决定要改动哪一部分。

| 用户的新要求 | 变化在哪里 | 设计选择 |
| --- | --- | --- |
| “每周日晚上八点，帮我总结这一周。” | 事项和频率变了 | 复用每周日程和约定到期事件。学伴侧要验证能否取得这一周的学习记录 |
| “我还要写毕设，分开聊吧。” | 两件事需要各自保持进度 | [M4 的频道](#频道和渠道)各自保存对话和安排，沿用同一位学伴、同一套调度器 |
| “今天这道题你可以再跟进一次。” | 授权学伴决定何时回来查看进展 | M3.5 在主频道验证一次授权。服务端绑定本次练习，学伴提出时间，到点后根据最新作答决定是否联系 |
| “每周都检查一下，有值得读的论文再告诉我。” | 到点检查和通知用户有了不同条件 | M6 复用每周触发。学伴按用户的要求决定是否联系，查不到资料时保留未知状态 |
| “这周帮我留意开题进度，有需要时可以主动找我。” | 用户授权一个关注方向，学伴可以选择检查时机 | M6 用 Heartbeat 周期唤醒，允许在授权期内提议一次更早的检查。换成线代复习时沿用同一条路径 |
| “你先整理材料，我们接着聊。” | 一项工作需要跨过本轮对话继续执行 | [M7 后台委托](tdd/07-background-tasks.md)让每项任务在同一收件箱里独立排队，原频道继续对话，最后收回结果 |
| “改成每月一号晚上八点。” | 现有日程只支持单次、每日和每周 | 若要支持按月重复，就给通用日程补上按月计算的能力。出题和总结都能使用 |

怎么检验调度器是否足够通用？[调度测试](../../tests/services/companion/test_scheduler.py)用了一件与学习无关的事。系统登记一次索引刷新，重启后仍能按时把事件交给处理函数。另一项测试让同一个处理函数接收即时事件和定时事件。两项测试都无需调用模型或发送消息。

## 4. 总体架构

**什么触发一次执行，执行时用到什么，结束后留下什么？** 沿着这三个问题读图。Claude 文中的一次 Run 对应 DeepTutor 的一次 Turn。在私人学伴里，**频道本身就承载这段连续对话**。每次提问、约定到期或获准跟进，都可能在该频道开启一次 Turn。

下图是目标架构。[M4](tdd/04-channels.md) 已把出题、授权跟进和 Web 投递扩展到多个平级频道。用户可在原频道为下一次交付授权一次跟进。飞书私聊已完成[真实分段联测](tdd/04-channels.md#7-验收记录)。虚线表示预留的学习事件入口。[M6](tdd/06-autonomy.md) 把周期观察和稍后复查接到现有定时器上。扫描和消费已分成两个循环，运行在同一个进程中。见[路线图](ROADMAP.md)。

```mermaid
%%{init: {"flowchart": {"subGraphTitleMargin":{"bottom":12,"top":5}, "nodeSpacing": 26, "rankSpacing": 29, "padding": 8, "curve": "basis"}}}%%
flowchart TB
    subgraph Start["什么触发一次 Turn"]
        A["用户约定 · Schedule"] --> T[("timers · 未来的安排")]
        F["一次授权跟进 · Follow-up"] --> T
        T --> S["Scheduler · 到期入队"] --> I[("Event Inbox · 持久收件箱")]
        U["Web / IM 用户消息"] --> I
        B["M6 · Heartbeat<br/>周期检查或稍后复查"] --> T
        E["学习事件"] -.-> I
    end
    subgraph Run["一次 Turn 怎样执行"]
        W["Worker 领取事件<br/>按类型调用处理函数"] --> G{"执行条件满足？"}
        G -->|频道事件| H["指定频道中的一次 Turn<br/>Harness + Agent Loop"]
        G -->|执行任务| J["M7 · 任务独立执行<br/>按委托读取材料、保存进度"]
        G -->|否| X["跳过或延期"]
        M[("账户记忆<br/>与学习资料")] --> H
        N[("学伴记忆<br/>与当前频道笔记")] <--> H
        P["工具与执行能力<br/>逐次检查权限"] <--> H
    end
    I --> W
    subgraph End["本轮留下什么"]
        K["Worker 复核并保存结果"] --> R["对话回复与历史"]
        K --> O["主动消息与任务回信 · Outbox"]
        K --> Q["静默结束"]
        R & O --> V["用户 · Web / IM"]
        V -->|用户回复| I2[("回到 Inbox")]
        C["M7 · 创建 Task"] -->|task_start| I2
        D["M7 · 保存任务结果"] -->|task_completed| I2
        O -->|原题可见且已获准跟进| T2[("写入 timers")]
        K -->|"M6 · 安排一次静默复查"| T2
    end
    H --> K
    H -->|委托| C
    J --> D
    classDef store fill:#edf5ff,stroke:#4477a6,color:#173b60
    classDef turn fill:#fff2de,stroke:#c66a22,color:#743a11,stroke-width:2px
    class T,I,M,N,I2,T2 store
    class H turn
    style Start fill:#f2f6fa,stroke:#ced9e1,color:#23374c
    style Run fill:#fdf7ee,stroke:#e8d8c2,color:#54360e
    style End fill:#f2f8f5,stroke:#cbded5,color:#224431
    classDef default fill:#ffffff,stroke:#8a9ba8,color:#213547
```

图底部的 `timers` 和 Inbox 指向顶部同一张定时器表和同一个收件箱。小林在普通 Chat 或私人学伴里约好每晚八点出题，系统把时间和事项存进 `timers`。八点到了，Scheduler 把本次到期事件写进 Inbox，Worker 领取后交给学伴。学伴核对约定、联系权限和学习记录，再决定本轮怎么做。日常对话可以更新学伴记忆和当前频道笔记，后台履约时对两者只读。见 [M5 记忆系统架构图](tdd/05-memory.md#1-记忆系统架构图)。

如果小林允许再跟进一次，学伴可以在出题时提出半小时后回来看看。原题在 Web 可见时，系统才登记这次跟进。半小时后，Worker 在原频道开启**新的 Turn**，查看小林是否已经答完。问题已解决就静默结束。两轮之间模型可以停止运行。

**M6 多了一种情况。** 小林授权学伴这周留意开题进度。上午学伴知道她下午答辩，决定等到结束后再看。这时没有消息发出，复查的依据来自小林仍然有效的授权。到点后照常入队，读取最新进展。详见[这两次检查的区别](tdd/06-autonomy.md#2-用户授权了什么)。

**M7 把耗时的工作交给独立的任务。** 图中有两封方向相反的信。频道委托工作，`task_start` 交给任务。任务存好结果，`task_completed` 交回原频道。两封信都走同一个 Inbox，只有频道里的学伴决定怎样告诉用户。见 [M7 架构图](tdd/07-background-tasks.md#1-后台委托架构图)。

### 为什么两种 Timer 都经过 Inbox？

[Anthropic 的两张架构图](https://claude.com/resources/articles/building-always-on-agents)对应两种部署方式。区别在于谁负责按时启动运行。

| 方案 | 用户约定到期 | 学伴跟进到期 |
| --- | --- | --- |
| Claude Managed Agents | 托管的 [Scheduled Deployments](https://platform.claude.com/docs/en/managed-agents/scheduled-deployments) 可直接启动 Session，绕过应用侧 Inbox | 应用保存定时器，到期入队，再定位会话 |
| DeepTutor 采用自建方案 | 已接入。Worker 从 Inbox 领取 `agreement_due`，履行这次约定 | [已在主频道验证](tdd/03.5-runtime-convergence.md#4-学伴怎样安排下一次跟进)。Worker 从同一个 Inbox 领取 `follow_up_due`，回到来源频道复核进展 |

[持续关注](tdd/06-autonomy.md#3-一次检查怎样结束)也经过这条路径。用户确认的周期定时器保存关注范围和截止时刻。学伴提出的复查引用这项授权，到期都产生 `heartbeat_due`。三种触发共用一张 `timers` 表、同一套领取和恢复规则。这样，小林在出题或跟进期间说“今晚算了”，都能用同一频道的输入版本拦下过时的结果。**Schedule 表示用户的安排，Scheduler 是扫描所有定时器的程序。**

## 5. 共用执行引擎

DeepTutor 已经能完成一轮推理和工具调用。学伴需要补上两件事。每轮开始时，由 Harness 决定用什么身份、看哪些材料、能调用哪些工具。轮次之间，由外层循环保存进度，等下一件事发生。下面从公共执行引擎向外看这两层。

### 5.1 公共 Agent Loop

[AgenticLoopPipeline.run](../../deeptutor/agents/loop/pipeline.py) 组装工具和模型配置。默认路径由 [AgentLoop.run](../../deeptutor/agents/loop/agent_loop.py) 装入资料与扩展上下文，再经 [AgentLoopHost](../../deeptutor/agents/loop/loop_host.py) 和 [Python 调度器](../../deeptutor/agents/loop/python_scheduler.py) 执行模型请求、工具调用、结束检查和预算控制。公共层继续负责模型协议、成本、工具分发和恢复。其他引擎路径需单独验证钩子行为。

标准 Chat 入口已有 [TurnApplicationService](../../deeptutor/app/service.py) 协调持久 Turn、取消和回放。私人学伴沿用 `TurnEngine` 和 `TurnInbox`。一轮可能消费多条输入，主动候选还需要等待交付决定。[CompanionInbox](../../deeptutor/services/companion/companion_inbox.py) 保存消费关系与结果，[PartnerSessionStore.project_turn](../../deeptutor/services/partners/sessions.py) 负责写入可见记录。两种路径的恢复能力见[第 7 节](#收件箱事件和会话事件)。

### 5.2 Partner Harness

同一道题会经过三次不同的判断。到期出题时，学伴读本次约定和学习快照。小林回复“我觉得是 3”时，学伴读当前频道的对话历史。获准跟进时，学伴按原题消息编号取回题目和后续对话，根据小林最新的答复决定是否还需要帮助。联测中曾把昨天的对话一起带进出题请求，结果学伴接着给旧题补提示。现在三种场景分别准备上下文，共用执行引擎。详见[回归用例](../../tests/services/partners/test_companion_agreements.py)和 [M1 技术设计](tdd/01-partner-harness.md)。

- [PartnerRunner.process_message](../../deeptutor/services/partners/runtime.py) 核对学伴归属和会话身份。私人对话选择 `partner`，沿用 Web 和 IM 的流式输出与历史保存。普通 Partner、群聊和 Handoff 继续走 `chat`。
- 同一 Runner 的 `run_proactive` 核对触发事件、约定和学习记录，在触发事件所属频道生成[候选结果](../../deeptutor/services/partners/proactive.py)。内部执行单独消费流事件。[学伴处理函数](../../deeptutor/services/companion/runtime.py)通过 `generate_candidate` 在约定所有者的身份下调用该入口。

两条路径都经 `TurnEngine → ChatOrchestrator → PartnerCapability → PartnerLoopPipeline → Agent Loop`。公共引擎连接模型和工具。能力调用、子智能体委托继续沿用 DeepTutor 的权限和执行接口。

| 组件 | 职责 |
| --- | --- |
| [PartnerCapability](../../deeptutor/capabilities/partner/capability.py) | 接管已校验的私人学伴 Turn，发出一次标准结果或报告失败 |
| [PartnerLoopPipeline](../../deeptutor/capabilities/partner/pipeline.py) | 组装人格、行为规则和工具范围，每次主动请求模型前复核有效性 |
| [PartnerExtension](../../deeptutor/capabilities/partner/loop.py) | 识别受信的学伴会话，为用户对话加载讲题和交流方式 |
| [PartnerProactiveExtension](../../deeptutor/capabilities/partner/loop.py) | 提供学习快照和履约规则，暂存输出，在工具调用前检查有效性，按授权处理静默 |

稳定的人格与规则进入系统提示。主动执行按本轮简报和学习快照出题，可以读取授权记忆。已获一次授权的原始 Turn 可以用 `set_follow_up` 提出跟进。跟进 Turn 可用 `stay_quiet` 静默结束，本次授权到此用完。提交结果时，`CompanionInbox.record_turn` 在同一事务核对执行权、输入版本和约定修订号。

```text
构造 UnifiedContext，确认本轮身份与触发场景
  → 选择启用的扩展，按权限组装工具和提示词
  → 公共循环在每次模型请求前读取追加输入、检查有效性
  → 按需执行工具，保存真实回执，检查结束条件
  → 返回 reply、silent、superseded，或通过标准错误事件报告 failed
```

### 5.3 Partner 外层 Loop

**Scheduler 只管时间，Inbox 保存待办和处理进度，Worker 把领到的事做完。** 初期在一个进程中运行扫描和消费两个循环，共用 SQLite。Worker 等待模型返回时，扫描可以继续。两边共享的事件循环和数据库仍可能因阻塞或锁竞争而相互影响。

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 18, "rankSpacing": 28, "padding": 9, "subGraphTitleMargin":{"bottom":10,"top":4}}}}%%
flowchart LR
    subgraph Clock["扫描循环"]
        T[("timers")] -->|扫描| S["Scheduler<br/>run_scanner"]
    end
    S -->|"入队并推进日程"| I[("Inbox")]
    U["即时输入"] --> I
    subgraph Consume["消费循环"]
        W["Worker<br/>execute"] --> H["处理函数<br/>按需启动 Turn"]
        H -->|"返回决定"| K["Worker 确认<br/>_commit"]
    end
    I -->|"领取与续租"| W
    K -->|"确认、延期或失败"| I
    style Clock fill:#f2f6fa,stroke:#ced9e1,color:#23374c
    style Consume fill:#fdf7ee,stroke:#e8d8c2,color:#54360e
    classDef default fill:#ffffff,stroke:#8a9ba8,color:#213547
```

八点的事件写进 Inbox 后，就算所有 Worker 都在忙，Scheduler 也能继续扫描其他安排。扫描暂时停下时，Worker 还能处理用户消息和已入队的事件。唤醒信号只让它早一点来查，丢失一次信号也不会丢掉事件。

| 职责 | 从哪里看 | 怎样判断这一步完成 |
| --- | --- | --- |
| 时间触发 | [run_scanner → fire_due](../../deeptutor/services/companion/scheduler.py) | 事务已写入事件并推进日程。周二到点后，周一入队的事件仍有自己的编号和版本 |
| 执行权 | [EventQueue.claim_next](../../deeptutor/services/companion/queue.py) | 同一账户和学伴按 [Lane](#同一频道怎样并行工作) 领取事件。`topic` 保留原频道，Lane 控制并发 |
| 处理 | [前台 submit_user](../../deeptutor/services/partners/companion_runtime.py) 和后台 `run_worker` 共用 `execute` | 前台保留输出流，后台按类型分发。处理函数保存必要的进度，交回完成、跳过、延期或失败的决定 |
| 确认 | [Worker 的 _commit](../../deeptutor/services/companion/scheduler.py) 调用 `finish` 或 `defer` | 收件箱核对事件编号和租约，写入成功才返回对应状态。租约已转交时原执行者得到 `lost_lease` |

[M2 调度参数和恢复规则](tdd/02-partner-runtime.md)列出了并发、续租和重试细节。[M3.5 验收记录](tdd/03.5-runtime-convergence.md#6-如何验收)说明如何独立暂停扫描、模拟跨天积压和检查重复执行。

### 一份安排、一次事件和一项学习任务

“每晚八点出题”对应一个周期 Timer，每晚产生一条 `agreement_due`。今晚的题目获准跟进一次，学伴提出半小时后回访。原题发布时，系统登记一个一次性 Timer。半小时后，它产生一条新的 `follow_up_due`。两条事件各有自己的编号，跟进事件通过来源编号找到原题，在原会话开启新的 Turn。

| 要核对的问题 | 从哪份记录判断 |
| --- | --- |
| 还会再次触发吗？ | 查 `timers`。周期安排推进到明晚，一次性跟进到期后标为 `done` |
| 今晚这次处理完了吗？ | 查 `events` 的处理结果。需要确认消息是否已送达时，再查 Outbox 和渠道回执 |
| 小林做完了这道题吗？ | 查原频道的作答和学习记录。发题成功只说明题目已经交付 |

## 6. 调度、追加输入和抢占

用户在学伴讲题时补一句“举个例子”，自然希望学伴接着讲。在学伴准备发题时说“今晚算了”，则希望它停下来。两条消息都应及时收到，具体处理取决于学伴当时在做什么。

当前共用一个数据库的进程合计最多同时执行 8 项。[队列](../../deeptutor/services/companion/queue.py)按 Lane 串行，后台任务合计最多 6 项，同一用户最多 2 项。已就绪的用户消息优先，同一 `topic` 内的用户输入按到达顺序处理。Web 和定时事件在入队前确定所属频道。默认入口沿用 `companion:main`。

### 同一频道怎样并行工作

**频道决定归属，Lane 决定顺序。** `topic` 回答“这项工作属于哪个频道”，`lane_key` 回答“它需要等谁做完”。一个频道里的普通对话仍按顺序进行，每项 Task 有自己的执行通道（Lane）。同一账户和学伴内，一个 Lane 同时只有一位持有效租约的执行者。频道和任务可以并行，权限、资料归属和最终回信都依据原频道。

例如，小林一边等学伴整理对照表，一边问今晚有什么安排。这个提问走频道 Lane。她说“表里加上资料来源”，学伴把这项补充交给任务 Lane。表格完成后，结果事件排回频道 Lane，等当前回答结束再交付。见[同一收件箱的领取规则](tdd/07-background-tasks.md#3-同一收件箱怎样并行工作)。

### 事件身份与重试

即时事件按目标、类型和来源提交 ID 去重。定时事件按 `timer_id + scheduled_at_ms` 去重。后台委托按来源消息和本次操作去重。

| 事件 | 来源及关联方式 | 重复到达时 |
| --- | --- | --- |
| `user_message` | Web 提交标识或 IM 原始消息标识，绑定账号和来源频道 | 复用首次接收记录和输入顺序 |
| `agreement_due` | 约定标识与计划执行时刻，保留约定修订信息 | 同一次到期只入队一次，重试时复核修订号和状态 |
| `follow_up_due`（M3.5） | 一次跟进关联来源事件、Turn 和原频道 | 按来源事件只登记一个定时器。到期只生成一条跟进事件，重试沿用该跟进事件的编号，复核来源与授权 |
| `heartbeat_due`（M6） | 持续授权的编号、版本、所属频道和检查窗口。周期检查和临时复查共用 | 同一授权在同一窗口只检查一次，已由明确约定覆盖的事项优先履约 |
| `task_start` | 委托与首封信一起写入，指向任务 Lane | 同一次委托返回原任务编号 |
| `task_update` | 用户明确补充的要求，带任务编号和要求版本 | 当前执行者按版本读取，重复投递只采纳一次 |
| `task_completed` | 原频道收到任务编号、结果版本和已保存结果的引用 | 核对版本后交付，重试复用同一结果 |
| `LEARNING_EVENT`（后续设计） | 可追溯的学习记录标识和变更版本 | 已观察过的同一变化不重复触发 |

每类去重键都要限定在已核验的账户和学伴范围内。事件还要保留目标频道、最早可执行时间和重试状态。重新领取同一事件可以有新的 Turn ID，但原事件和已完成行动的标识保持稳定。

### 并发规则

| 到达情况 | 运行时责任 |
| --- | --- |
| 空闲时有用户消息 | 校验、去重、入队，启动一次用户 Turn |
| 用户正在提问，又补充要求 | 在下一次模型调用前交给 [TurnInbox](../../deeptutor/services/session/turns/inbox.py)，通过 `drain_user_inputs` 传递。未消费的消息留给下一轮 |
| 主动联系时用户发来消息 | 当前频道的输入版本递增，要求主动 Turn 在安全边界停止。即便返回了候选内容也要在提交时再次核对 |
| 其他频道有新输入 | 不改变本频道的输入版本。涉及共享授权、约定或账户状态变更时另行复核 |
| 用户委托的任务在后台运行 | 普通提问不取消它。完成时将结果引用放回来源频道，避免插入正在流式输出的回答 |
| 等待任务完成期间用户取消或修改要求 | 持久记录要求，执行器确认后更新进度。旧任务版本的完成事件不再按原要求交付 |

外层收件箱（Inbox）记下用户发了哪些消息、先后顺序以及哪一轮接收了它们。TurnInbox 把补充内容交给正在运行的模型循环。若本轮中途退出，接手的进程会根据外层记录判断哪些消息还需要回答。

### 抢占的提交边界

```mermaid
sequenceDiagram
    participant U as 用户
    participant S as Inbox 与 Worker
    participant T as 学伴所在频道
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

## 7. 频道、身份与记忆

### 收件箱事件和会话事件

小林连发三条消息“给我出一道题”“线性代数的”“难一点”。如果三条消息都被同一轮读到，学伴可以只回答一次。收件箱保留三条输入，执行记录则按这一轮里的模型请求、工具调用和返回结果展开。

| 记录 | 回答的问题 | 进程重启后怎么用 |
| --- | --- | --- |
| Inbox Event | 哪些事情还等着处理？ | Worker 读取事件、租约和已保存的结果，接手未完成的工作 |
| Session Event（执行日志） | 这轮执行已经做到哪一步？ | 公共 Chat 能回放已保存的事件。私人学伴目前在生成结束后保存结果和历史，执行中的工具轨迹只在内存里 |

[Scaling Managed Agents](https://www.anthropic.com/research/managed-agents) 把执行日志保存在 Harness 之外。[DeepTutor 的中断实验](tdd/03.5-runtime-convergence.md#会话执行到哪一步可以恢复)显示，进程重启后，即使公共 Chat 能回放工具结果，原来的 Turn 仍会以 `worker_lost` 结束。私人学伴已保存答案时只需补写历史或投递。若刚调用完只读工具，接手者会从原始输入重跑。可能发生写入且结果不明时，系统保留 `effects_unknown` 等待核对。

### 频道和渠道

**频道决定接着聊什么，渠道决定在哪里收发。** 小林在 Web 的线代频道约好每天做一道题，随后切到毕设频道讨论实验。八点收到飞书通知，她引用题目回答“秩是 3”。再打开 Web，线代频道里有这一问一答，毕设频道还停在实验方案。

下图是 M4 的产品结构。**主频道、线性代数、毕业设计平级。** 每个频道从第一轮一直聊下去。主频道是默认入口，还能汇总各处的安排，点开就回到原频道。

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 24, "rankSpacing": 32, "padding": 14}}}%%
flowchart TB
    P["同一位私人学伴<br/>共享偏好、习惯与长期目标"]
    P --- A["主频道<br/>日常交流与全局查看"]
    P --- B["线性代数<br/>课程学习"]
    P --- C["毕业设计<br/>长期项目"]
    A --> D["对话　今天有哪些安排？<br/>笔记　本周学习计划<br/>约定　周日回顾<br/>任务　整理本周待办"]
    B --> E["对话　这个矩阵的秩是 3<br/>笔记　已学完行变换<br/>约定　每晚八点出题<br/>任务　整理易错题"]
    C --> F["对话　对照实验怎么做？<br/>笔记　确定实验方案<br/>约定　周五检查进度<br/>任务　整理实验结果"]
    classDef shared fill:#e5f3ee,stroke:#458476,color:#143f39,stroke-width:1.6px
    classDef peer fill:#eaf2fc,stroke:#537eaf,color:#153b62,stroke-width:1.5px
    classDef local fill:#fbfcfe,stroke:#afc2d6,color:#263e57,text-align:left
    class P shared
    class A,B,C peer
    class D,E,F local
    linkStyle default stroke:#7892a8,stroke-width:1.5px
```

- **一句话放在哪里？** “以后讲题多举例”是这位学伴各频道共用的偏好。“第三章先写实验”留在毕设笔记里。对话历史按频道保存，其他频道按权限查阅，有需要再取原文。
- **谁能改？** 当前频道只改自己的笔记。主频道汇总时保留每项的来源。小林若要继续改实验方案，可以回到毕设频道处理。
- **一次执行归谁？** 每个 Turn 直接属于一个频道。历史接口中的 `session_key` 沿用频道标识，频道下没有第二级 Session。Web 和飞书可以进入同一频道，回复地址分别保留。

[频道表](../../deeptutor/services/companion/channels.py)只保存归属、标识、名称、笔记和归档状态。对话沿用原历史文件，约定沿用 Timer。已绑定飞书私聊引用一道题时，服务端用 `parent_id` 查出原发送回执，再沿 `outbox.event_id` 读回 `events.topic`。即使另一频道刚刚发过题，回复仍归原题。见 [M4 执行图](tdd/04-channels.md#2-消息怎样回到原频道)。任务视图列出已有定时任务。后台委托在原频道里查询和调整。

<details>
<summary>查阅对象与归属</summary>

| 对象 | 生命周期与职责 |
| --- | --- |
| 学伴 | 一个账户一个私人学伴。复用[身份与人格服务](../../deeptutor/services/companion/identities.py)，验证归属和工作区，不凭名字或 ID 前缀授予权限。 |
| 频道 | 直接承载对话、笔记、任务和约定。学伴用运行时已有的 `topic` 标识频道。 |
| 通信渠道 | Web、微信、飞书等收发入口。代码中的 `channel` 用于区分这些入口。 |
| Timer | 一项未来的触发安排，保存目标、时间规则和到期时要提交的事件。一个定时器可以触发多次。 |
| Inbox Event | 一次可去重的输入，例如一条用户消息、某次到期或一份任务结果。追加消息可以被已有 Turn 消费。 |
| Session Event | Turn 中的一条执行记录，例如一次工具调用的结果。按执行顺序追加。 |
| Turn | 一次执行，可包括多轮模型请求和工具调用。沿用 DeepTutor 的 Turn 术语。 |
| Agreement | 用户授权的未来安排，拥有时间规则、内容、来源和所属频道。一个周期约定可多次到期。 |
| Task | 一项持续追踪的委托，可以跨 Turn。执行方式、是否在后台、何时触发分别决定。 |
| Lane | Inbox 用来控制执行顺序的内部标识。用户仍在原频道里聊天。 |
| Action 与消息 | Action 回执说明工具实际做了什么。消息是准备给用户看的内容，投递回执说明消息去了哪里。 |

调度时用账户、私人学伴和频道共同限定执行范围。每次进入执行器还要验证工作区与资料访问权。前端传来的会话键、工具参数和历史内容均不能作为授权依据。

</details>

登录账户或已绑定的 IM 身份决定能访问哪位学伴。定位频道后才能读私有记录。若飞书回复可能对应两道题，先确认用户在答哪一道。详见[跨端路由](tdd/04-channels.md#4-怎样确定一条飞书回复属于哪里)。

### 学伴怎样使用记忆

**账户记忆单向提供给学伴。** 普通 Chat 记住小林在准备考研，学伴出题时就能参考这个目标。小林只对学伴说“以后叫我小吴”，这句话对学伴的各频道生效。普通 Chat 看不到这条私人偏好、频道笔记和学伴对话。

[现有工具](../../deeptutor/tools/partner_memory.py)分开读取账户记忆和学伴记忆，分别把个人偏好写进学伴记忆、项目进展写进当前频道笔记。[学习快照](../../deeptutor/services/companion/snapshot.py)提供近期活动、错题和复习信息。缺少记录时，学伴无法据此判断用户是否学习。

**账户记忆怎么整理？** [快照采集](../../deeptutor/services/memory/snapshot/adapters.py)跳过私人学伴，避免把频道对话写入账户摘要和长期记忆。群聊和接力的可执行工具中也排除了私人记忆工具。

**什么时候能查原文？** 「检索历史对话」默认开启。日常对话和到期任务共用 `partner_search`，每次查询都按最新设置核验账户、频道和来源权限。关闭开关后，学伴仍可使用当前频道上下文、已有记忆、频道笔记和随约定保存的原题。是否可以主动联系用户由约定和跟进授权决定。见[记忆系统架构图](tdd/05-memory.md#1-记忆系统架构图)和[验收记录](tdd/05-memory.md#4-验收记录)。

## 8. 约定、任务与授权

“每晚八点出题”是一份约定，“今晚八点到了”是一次事件。如果用户另请学伴花半小时整理错题，这项工作还需要跟踪进度。[后台任务](tdd/07-background-tasks.md)保存已完成的步骤和最新要求。

当前的 [AgreementSpec](../../deeptutor/services/companion/contracts.py) 只有事项 `content` 和日程 `schedule`。日程包含时区、时间和重复规则。当前一份约定对应一条 `timers` 记录。约定服务把事项和来源放在 `agreement_due` 的载荷里，与管理页共用同一份时间和状态。

```mermaid
sequenceDiagram
    participant U as 用户
    participant P as 学伴
    participant S as Scheduler
    participant T as timers
    participant I as Inbox
    participant W as Worker
    participant D as 频道与 Outbox
    U->>P: 每晚八点按错题出一道线代题
    P->>T: 约定服务校验去重，登记定时器
    T-->>P: 返回编号和下次触发时间
    P-->>U: 确认安排，结束本轮
    S->>T: 扫描已到期的安排
    rect rgb(240, 246, 252)
        Note over S,I: 同一数据库事务
        S->>I: 写入今晚的 agreement_due
        S->>T: 推进到明晚八点
    end
    W->>I: 领取事件
    I-->>W: 事件和租约
    W->>P: 处理函数复核约定，开启出题 Turn
    P-->>W: 返回候选题目
    W->>D: 检查并保存，按消息标识写入所属频道
    W->>I: 持有效租约确认本次完成
    D-->>U: 题目可回看，按需通知 IM
```

- [AgreementService.create](../../deeptutor/services/companion/agreements.py) 可能返回 `created`、`exists` 或 `rejected`。[约定工具](../../deeptutor/capabilities/partner/agreements.py) 确认记录生效且有下次执行时间后，用回执结束创建约定的 Turn。重复提交已暂停的约定时，保留暂停状态，继续对话。
- `TimerService.fire_due` 在事务内记录到期事件并推进日程。一次性约定标为 `done` 只说明到期已处理，超过宽限期时对应事件可能是 `skipped`。是否出题、送达需另查。周期安排的每次触发按约定和计划时刻区分。旧 cron 与新约定迁移时只应有一个入口负责触发。
- **谁决定跳过哪一项？** 学伴用[约定工具](../../deeptutor/capabilities/partner/agreements.py)查看当天的安排，结合对话选择，指代不清时先问用户。[单次跳过](tdd/03.5-runtime-convergence.md#3-让用户只跳过指定的一次)按约定编号、修订号和计划时刻定位一个事件，保留后续日程。若已开始出题，按第 6 节处理失效与重评。
- **谁决定主动联系？** [M6 自主陪伴](tdd/06-autonomy.md)中，用户用自己的话说明关注事项并授权。程序检查权限、时机、重复执行和预算。Agent 按需查阅材料，判断当前是否能帮上忙。发送或登记复查前，再检查授权和频道是否仍有效。
- 明确交付和条件约定共用 `agreement_due`。前者应履约，后者允许检查后静默。持续关注使用 `heartbeat_due`，无须为错题、开题等具体场景定义事件类型。学伴提出新的学习计划，仍须用户同意才能写成约定。
- [M7 后台委托](tdd/07-background-tasks.md)由学伴判断用户是否需要持续跟进，或等待是否过长。用户明确指定执行方式时优先照办。任务凭委托内容和获准引用执行，沿用原权限，按需带上已完成的进度。浏览器断开只影响任务进度的查看。
- 任务有独立的要求版本。用户补充或取消后，执行者在下一次可中断时处理，保存结果和频道交付时都要复核。详见[干预与交付](tdd/07-background-tasks.md#4-用户改口时如何处理)。

## 9. 结果、投递与故障恢复

如果小林在网页上已经看到了题，飞书的发送请求却超时了，这次约定算完成了吗？所属频道已有题目，飞书是否收到仍待核实。把这两个事实分开记录，恢复时就知道该查哪一份回执，也能避免重新出题。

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
    direction LR
    state "本次事件" as Event {
        direction TB
        [*] --> 就绪
        就绪 --> 执行中: 取得执行权
        执行中 --> 就绪: 延期或等待重评
        执行中 --> 已结束: 完成、静默或跳过
        执行中 --> 失败: 不可恢复
        执行中 --> 已保存: 候选与待投递记录落库
        已保存 --> 已结束: Web 可见后确认
    }
    state "按需发送的 IM 通知" as Notice {
        direction TB
        [*] --> 待发送
        待发送 --> 渠道已确认: 收到回执
        待发送 --> 待发送: 明确失败且可重试
        待发送 --> 结果待核对: 超时或缺少回执
        待发送 --> 停止发送: 取消或不可重试
    }
    Event --> Notice: 已发布且需要通知
```

[EventQueue](../../deeptutor/services/companion/queue.py) 记录收件和执行。M3 使用 [Outbox](../../deeptutor/services/partners/companion_delivery.py) 分别保存 Web 可见时间、已读时间、外部通知状态和渠道回执。

1. 保存候选内容时，同一事务创建唯一的待投递记录。写入所属频道前复核执行权、输入版本和约定状态。在同一写事务中统计当日已发布数并登记可见时间，每条消息只占用一次额度。
2. 会话由 [PartnerSessionStore.project_turn](../../deeptutor/services/partners/sessions.py) 协调 JSONL 写入。文件锁和逐条稳定标识使重复投影能跳过已写记录。SQLite 和 JSONL 分别持久化，故障恢复可重放投影。
3. 飞书通知只领取 Web 已发布且事件已提交的消息。明确失败按原消息标识重试。超时或缺少回执时进入 `unknown`，等待核对。
4. 进程恢复只接管已失去有效执行权的工作。Web 已可见时补记事件完成，随后只推进渠道通知。详见 [M2 执行与恢复](tdd/02-partner-runtime.md) 和 [M3 约定与交付](tdd/03-agreements-delivery.md)。

### M8 如何验证整条链路？

晚上八点，到了出线代题的时间，毕设表格也整理好了。小林一边在 Web 追问表格，一边在飞书引用上一道线代题。把服务停在“Web 已保存，飞书回执还没回来”的时刻，再从同一份数据启动。

沿着[集成与恢复架构图](tdd/08-integration-stability.svg)核对三件事。

1. **这是谁的哪件事？** 用账户、学伴和频道确定归属。飞书引用按原消息回执找题，任务用完成事件回到委托频道。
2. **哪一步已经完成？** 用事件编号找到执行结果，再用消息编号核对会话和外部通知。输入未变时复用已保存的候选。频道已经写入原文时，沿用原文并补登记首次可见时间。回执未知时保留未知状态。
3. **现在还应该做吗？** 恢复时再查执行权、输入版本和当前授权。用户已经取消的工作、被新要求取代的结果和已失效的通知各有对应的处理位置。

最容易混淆的是两次写入之间的空隙。小林说“换个主题”时，草稿还没公开，就连同跟进提议一起撤下。如果她已经看到了原题，频道文件就可能比数据库回执早一步。收件时先核对原消息编号，这样飞书收到的题和 Web 上的一致。见[两种顺序的回归测试](../../tests/services/partners/test_companion_integration.py)和[实测记录](tdd/08-integration-stability.md#7-验收记录)。

## 10. 设计决策与后续验证

| 取舍 | 依据 | 对应验证 |
| --- | --- | --- |
| 一张定时器表，多种事件 | 时间规则和到期扫描可复用，处理函数解释载荷 | 新事件在重启后触发，失败只重试这次，旧约定沿用原编号 |
| 专属 Harness 复用公共循环 | 推理、工具协议、预算和错误处理已由公共层维护 | 同样的输入分别走普通 Chat、功能型 Partner 和私人学伴，检查身份、工具和结果来源 |
| 用户输入入队时递增版本 | 只看最后一条可见消息会漏掉执行中的用户改口 | 在生成中、提交前、提交后分别插入本频道与其他频道的消息 |
| Inbox 统一控制并发，频道对话串行 | 保持对话顺序，M7 给耗时任务独立的 Lane | 同频道一边工作一边聊天、跨频道隔离、共享上限竞争、重启后旧执行者迟到 |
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

当时已支持约定、持久事件、暂停、免打扰、频率检查和投递重试。当时默认的 `TemplateBrain` 只生成模板文字，M3.5 已将它移除。基线缺少适配器尝试加载的 `deeptutor.services.partners.companion_delivery`，相关[集成测试](../../tests/services/companion/test_with_module_c.py)当时跳过。M3 已实现该模块。

### 基线与后续改动

| 基线事实 | 风险 | 处理方式 |
| --- | --- | --- |
| 用户入口与调度器分别加锁 | 用户已说“今晚不做”，旧题仍可能交付 | 两类事件共享收件箱和同一频道的执行权，用户消息入队即生效 |
| [原有契约](../../deeptutor/services/companion/contracts.py)按学伴串行，主动消息进入 `companion:main` | 不同主题互相阻塞，结果可能落错位置 | 先以主会话兼容旧数据，再引入主题归属和频道级并行 |
| [InboundMessage.session_key](../../deeptutor/partners/bus/events.py)默认由通信渠道与聊天 ID 派生 | 同一用户跨设备和渠道时上下文可能断开 | 先验证账户绑定，再解析逻辑频道，单独记录回复地址 |
| [Partner 模块清单](../../deeptutor/modules/manifests/partners.json)原先只有创建与群聊扩展 | 切换能力名后，Runner 仍可能丢失最终文本 | M1 已同步调整能力路由、结果识别和中间事件可见性 |
| [CompanionStore](../../deeptutor/services/companion/store.py)使用 SQLite，Partner 历史使用 JSONL | 两次写入之间崩溃会漏发或重复写入 | 在一处持久化提交决定，再按消息标识补写历史、投递和对账 |

</details>
