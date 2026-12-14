# DeepTutor 私人学伴

[开发者手册](../README.md) · [产品需求](PRD.md) · [总体架构](ARCHITECTURE.md) · [路线图](ROADMAP.md) · [M8 技术设计](tdd/08-integration-stability.md)

私人学伴把用户在一次对话里提出的学习安排，变成未来可以履行、修改和取消的约定。第一条验收路径从“每天晚上八点按我的错题出一道线代题”开始，到用户在常用渠道收到题目并接着回答为止。

**M8 已跑通真实飞书和 Web 接续。** 用户引用较早的线代题，只回了一个“2”，学伴接上原题并自动回信一次。重开 Web，线代保留完整问答，毕设仍有一条未读。[真实飞书联测](tdd/08-integration-stability.md#真实飞书联测)记录了收发时间和题面偏差。[验收记录](tdd/08-integration-stability.md#7-验收记录)另列本地集成、故障恢复、隔离、性能和持续观察结果。

**M7 后台委托已实现。** 学伴整理材料时，小林可以留在原频道问别的问题，也可以随时补充要求。先看[后台委托架构图](tdd/07-background-tasks.md#1-后台委托架构图)，再看[验收记录与模型表现](tdd/07-background-tasks.md#6-如何验收)。

**M6 自主陪伴已实现并完成隔离验收。** 小林允许学伴这周留意开题进度。到了检查时间，学伴可以发一条有用的消息，保持安静，或晚点再看。见[自主陪伴架构图](tdd/06-autonomy.md#1-自主陪伴架构图)和[验收记录](tdd/06-autonomy.md#6-验收记录)。

**M5 学伴记忆已完成隔离环境验收。** 学伴可参考账户已有的学习目标，单独告诉学伴的称呼在各频道通用。「检索历史对话」默认开启，用户可以随时关闭。见[记忆系统架构图](tdd/05-memory.md#1-记忆系统架构图)和[验收记录](tdd/05-memory.md#4-验收记录)。

**M4 平级频道已实现。** 打开「伙伴 → 我的学伴」，可以在线代频道定练习，在毕设频道记实验。回到主频道能查看各处的安排。飞书引用原题时，学伴按原消息回执找回频道。见[频道结构图](ARCHITECTURE.md#频道和渠道)、[执行图](tdd/04-channels.md#2-消息怎样回到原频道)和[真实飞书分段联测记录](tdd/04-channels.md#7-验收记录)。

**M3.5 五项开发已完成。** 在主会话里，小林可以只跳过今晚的练习。若本次练习额外获准跟进，学伴可在原题发布后回来查看进展。已完成时静默，仍需帮助时给一条提示。用户可以在 Web 约定旁给下一次交付授权。见[真实模型验证](tdd/03.5-runtime-convergence.md#一次授权跟进的验证记录)、[中断实验](tdd/03.5-runtime-convergence.md#会话执行到哪一步可以恢复)和[路线图](ROADMAP.md)。

**M1 已实现**　[私人学伴对话](../../deeptutor/services/partners/runtime.py)和[主动候选结果](../../deeptutor/services/partners/proactive.py)都通过 [PartnerCapability](../../deeptutor/capabilities/partner/capability.py) 调用公共循环。前者可以回看，后者只返回给服务端调用者。[M1 验证记录](tdd/01-partner-harness.md)包含回归命令和真实模型样例。

**M2 已实现**　[定时器](../../deeptutor/services/companion/timers.py)记录未来安排，到点后把事件写入[持久收件箱](../../deeptutor/services/companion/queue.py)。即时事件和定时事件按类型交给处理函数。单一约定下已验证只跳过今晚。见 [M2 调度图与接入示例](tdd/02-partner-runtime.md)。

**M3 Web 出题已复验**　普通 Chat 和私人学伴可以创建约定。打开「伙伴 → 我的学伴」能查看主会话、未读状态、约定和主动消息设置。[M3 验证记录](tdd/03-agreements-delivery.md)包含真实模型出题、模拟飞书私聊接续和浏览器验证。学习小结的三组实测见 [M8 记录](tdd/08-integration-stability.md#学习小结与后台交接)。真实飞书的跨端验证见 M4。

## 从哪里开始

| 需要回答的问题 | 先读 | 在哪里维护 |
| --- | --- | --- |
| 用户能做什么，首版怎样算可用？ | [产品需求](PRD.md) | 用户场景、授权边界、P1 至 P7、待定产品问题 |
| 谁触发一轮执行，学伴读什么，最后留下什么？ | [总体架构图](ARCHITECTURE.md#4-总体架构) | 定时器和即时事件的共用路径、会话、权限和投递 |
| 当前做到哪一步，下一步依赖什么？ | [路线图](ROADMAP.md) | M0 至 M8 的状态、依赖、验收条件及证据入口 |
| 怎样让私人学伴独立执行一次 Turn？ | [M1 技术设计](tdd/01-partner-harness.md) | 调用链、改动位置、可信输入、返回协议、测试与回退 |
| 新事件怎样接入调度器？ | [M2 技术设计](tdd/02-partner-runtime.md) | 触发、持久化、执行、可靠性和学伴接入 |
| 约定到期后怎样送达并接续回答？ | [M3 技术设计](tdd/03-agreements-delivery.md) | 来源与回执、主会话、未读、通知重试与验收 |
| Scheduler 和 Worker 怎样配合，重启后从哪里继续？ | [M3.5 技术设计](tdd/03.5-runtime-convergence.md) | 两个循环、事件确认、会话恢复、单次跳过与授权跟进 |
| 换到飞书后，学伴怎么知道我在回答哪道题？ | [M4 技术设计](tdd/04-channels.md) | 平级频道、执行顺序、约定归属、跨端回复和笔记边界 |
| 我只告诉学伴的事，普通 Chat 能看到吗？ | [M5 技术设计](tdd/05-memory.md) | 账户记忆、学伴记忆、频道笔记和历史检索权限 |
| 学伴什么时候可以主动找我？ | [M6 技术设计](tdd/06-autonomy.md) | 条件约定、持续授权、Heartbeat、静默复查和预算 |
| 后台任务还在跑，原频道怎么继续聊天？ | [M7 技术设计](tdd/07-background-tasks.md) | 委托、独立排队、进度交接、追加与取消、结果回传 |
| 服务重启后，怎样查清一条提醒有没有送到？ | [M8 技术设计](tdd/08-integration-stability.md) | 端到端验收、中断恢复、数据隔离、性能与真实渠道验证 |

**阅读约定**　产品需求描述目标体验。架构和技术设计中标明的提案、伪代码及拟新增路径均不代表已经可用。查看实现时以当前检出的代码、模块清单和测试为准。

## 用同一场景读懂两层循环

- **八点到期。** 按[外层 Loop](ARCHITECTURE.md#53-partner-外层-loop)，Scheduler 扫描定时器，把这次到期写入 Inbox。Worker 领取事件后交给学伴。
- **学伴出题。** Partner Harness 准备本轮材料和权限，公共 Agent Loop 调用模型与工具。Worker 核实结果并保存，主动消息进入 Outbox。
- **八点半再看一次。** 若用户授权跟进，学伴可以提出一次检查。它和每日出题共用定时器表和 Inbox。到点后在原会话开启新一轮，看到用户已完成练习就静默结束。这一步在 M3.5 验证。

## 仓库入口

[用户消息](../../deeptutor/services/partners/companion_runtime.py)与[定时事件](../../deeptutor/services/companion/scheduler.py)都通过 `EventQueue.claim_next` 取得执行权。继续开发时可对照[公共架构](../ARCHITECTURE.md)、[工具与能力契约](../TOOLS_AND_CAPABILITIES.md)、[模块声明](../../deeptutor/modules/manifests/partners.json)及[测试指南](../TESTING.md)。

后续阶段的技术设计按需放入 `tdd/`。在本页和对应里程碑添加链接，避免在多份文档内重复维护同一接口或进度。
