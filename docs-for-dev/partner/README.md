# DeepTutor 私人学伴

[开发者手册](../README.md) · [产品需求](PRD.md) · [总体架构](ARCHITECTURE.md) · [路线图](ROADMAP.md) · [首阶段技术设计](tdd/01-partner-harness.md)

私人学伴把用户在一次对话里提出的学习安排，变成未来可以履行、修改和取消的约定。第一条验收路径从“每天晚上八点按我的错题出一道线代题”开始，到用户在常用渠道收到题目并接着回答为止。

**M1 已实现**　[私人学伴对话](../../deeptutor/services/partners/runtime.py)和[主动候选结果](../../deeptutor/services/partners/proactive.py)都通过 [PartnerCapability](../../deeptutor/capabilities/partner/capability.py) 调用公共循环。前者可以回看，后者只返回给服务端调用者。[M1 验证记录](tdd/01-partner-harness.md)包含回归命令和真实模型样例。M2 接入外层调度，M3 完成投递。

## 从哪里开始

| 需要回答的问题 | 先读 | 在哪里维护 |
| --- | --- | --- |
| 用户能做什么，首版怎样算可用？ | [产品需求](PRD.md) | 用户场景、授权边界、P1 至 P7、待定产品问题 |
| 谁负责调度、出题、保存和投递？ | [总体架构](ARCHITECTURE.md) | 当前源码、目标结构、关键时序、并发和恢复决策 |
| 当前做到哪一步，下一步依赖什么？ | [路线图](ROADMAP.md) | M0 至 M8 的状态、依赖、验收条件及证据入口 |
| 怎样让私人学伴独立执行一次 Turn？ | [M1 技术设计](tdd/01-partner-harness.md) | 调用链、改动位置、可信输入、返回协议、测试与回退 |

**阅读约定**　产品需求描述目标体验。架构和技术设计中标明的提案、伪代码及拟新增路径均不代表已经可用。查看实现时以当前检出的代码、模块清单和测试为准。

## 用同一场景读懂两层循环

- **外层 Loop** 在用户发消息、约定到期或任务完成时安排执行。用户临时说“今晚算了”，它负责阻止已过时的题目继续发送。
- **Partner Harness** 规定本轮使用的身份、材料、权限和输出方式。学伴可以读取有权使用的错题，主动出题过程中的工具提示不应打扰用户。
- **公共 Agent Loop** 完成一轮中的模型请求和工具调用。两个时间点各有一次 Turn，约定把它们联系起来。

## 仓库入口

现有的[用户消息处理](../../deeptutor/services/partners/runtime.py)和[约定调度](../../deeptutor/services/companion/runtime.py)是两条路径。继续开发时可对照[公共架构](../ARCHITECTURE.md)、[工具与能力契约](../TOOLS_AND_CAPABILITIES.md)、[模块声明](../../deeptutor/modules/manifests/partners.json)及[测试指南](../TESTING.md)。

后续阶段的技术设计按需放入 `tdd/`。在本页和对应里程碑添加链接，避免在多份文档内重复维护同一接口或进度。
