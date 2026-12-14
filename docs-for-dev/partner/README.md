# DeepTutor 私人学伴

[开发者手册](../README.md) · [产品需求](PRD.md) · [总体架构](ARCHITECTURE.md) · [路线图](ROADMAP.md) · [M3.5 技术设计](tdd/03.5-runtime-convergence.md)

私人学伴把用户在一次对话里提出的学习安排，变成未来可以履行、修改和取消的约定。第一条验收路径从“每天晚上八点按我的错题出一道线代题”开始，到用户在常用渠道收到题目并接着回答为止。

**当前在做 M3.5 · 基础架构收敛。** [单次跳过](tdd/03.5-runtime-convergence.md#3-让用户只跳过指定的一次)已通过隔离测试。今晚有课题总结和矩阵练习时，学伴可以只跳过这次练习，明晚照常。接下来处理跨天积压和事件完成回执，再验证一次授权跟进。

**M1 已实现**　[私人学伴对话](../../deeptutor/services/partners/runtime.py)和[主动候选结果](../../deeptutor/services/partners/proactive.py)都通过 [PartnerCapability](../../deeptutor/capabilities/partner/capability.py) 调用公共循环。前者可以回看，后者只返回给服务端调用者。[M1 验证记录](tdd/01-partner-harness.md)包含回归命令和真实模型样例。

**M2 已实现**　[定时器](../../deeptutor/services/companion/timers.py)记录未来安排，到点后把事件写入[持久收件箱](../../deeptutor/services/companion/queue.py)。即时事件和定时事件按类型交给处理函数。单一约定下已验证只跳过今晚。见 [M2 调度图与接入示例](tdd/02-partner-runtime.md)。

**M3 Web 出题已复验**　普通 Chat 和私人学伴可以创建约定。打开「伙伴 → 我的学伴」能查看主会话、未读状态、约定和主动消息设置。[M3 验证记录](tdd/03-agreements-delivery.md)包含真实模型出题、模拟飞书私聊接续和浏览器验证。学习小结和真实飞书仍待验收。

## 从哪里开始

| 需要回答的问题 | 先读 | 在哪里维护 |
| --- | --- | --- |
| 用户能做什么，首版怎样算可用？ | [产品需求](PRD.md) | 用户场景、授权边界、P1 至 P7、待定产品问题 |
| 谁负责调度、出题、保存和投递？ | [总体架构](ARCHITECTURE.md) | 当前源码、目标结构、关键时序、并发和恢复决策 |
| 当前做到哪一步，下一步依赖什么？ | [路线图](ROADMAP.md) | M0 至 M8 的状态、依赖、验收条件及证据入口 |
| 怎样让私人学伴独立执行一次 Turn？ | [M1 技术设计](tdd/01-partner-harness.md) | 调用链、改动位置、可信输入、返回协议、测试与回退 |
| 新事件怎样接入调度器？ | [M2 技术设计](tdd/02-partner-runtime.md) | 触发、持久化、执行、可靠性和学伴接入 |
| 约定到期后怎样送达并接续回答？ | [M3 技术设计](tdd/03-agreements-delivery.md) | 来源与回执、主会话、未读、通知重试与验收 |
| 只跳过一次、半小时后再跟进，分别该改哪里？ | [M3.5 技术设计](tdd/03.5-runtime-convergence.md) | 已复现的问题、模块职责、一次授权跟进的时序和验收用例 |

**阅读约定**　产品需求描述目标体验。架构和技术设计中标明的提案、伪代码及拟新增路径均不代表已经可用。查看实现时以当前检出的代码、模块清单和测试为准。

## 用同一场景读懂两层循环

- **外层 Loop** 接收事件、分配执行权并恢复中断的工作。学伴处理函数决定是否开一轮对话或交付消息。
- **Partner Harness** 规定本轮使用的身份、材料、权限和输出方式。学伴可以读取有权使用的错题，主动出题过程中的工具提示不应打扰用户。
- **公共 Agent Loop** 完成一轮中的模型请求和工具调用。两个时间点各有一次 Turn，约定把它们联系起来。

## 仓库入口

[用户消息](../../deeptutor/services/partners/companion_runtime.py)与[定时事件](../../deeptutor/services/companion/scheduler.py)都通过 `EventQueue.claim_next` 取得执行权。继续开发时可对照[公共架构](../ARCHITECTURE.md)、[工具与能力契约](../TOOLS_AND_CAPABILITIES.md)、[模块声明](../../deeptutor/modules/manifests/partners.json)及[测试指南](../TESTING.md)。

后续阶段的技术设计按需放入 `tdd/`。在本页和对应里程碑添加链接，避免在多份文档内重复维护同一接口或进度。
