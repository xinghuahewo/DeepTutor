# M1 技术设计 · 让私人学伴独立执行一次 Turn

[学伴文档](../README.md) · [产品需求](../PRD.md) · [总体架构](../ARCHITECTURE.md) · [开发路线图](../ROADMAP.md)

**状态**　M1 已实现并在隔离账户验证。第 7 节给出脚本化测试入口、真实模型样例和本阶段的验证范围。[M3.5](03.5-runtime-convergence.md) 已统一候选生成接口，在主会话验证了一次授权跟进。

## 1. 交付目标与边界

用同一个公共 Agent Loop 走通两种执行。

| 场景 | 输入 | 可验收的输出 |
| --- | --- | --- |
| 用户对话 | 已验证的私人学伴会话，用户问“怎么求矩阵的秩？” | 学伴按自己的身份流式回答，重开会话只有一份答案，普通 Chat 和其他 Partner 不变 |
| 主动出题 | 受控触发器交给学伴一份已授权的每日一题约定，附带模拟或测试账户的学习快照 | 得到一道可作答的候选题。Web、IM、未读计数、会话历史均无提前发布的内容 |

再用允许静默的条件通知验证学伴可以正常结束而不发消息。用模拟版本变化验证执行失效。M1 的主动路径只产出候选结果。实际调度、持久版本、约定创建、通知投递在 M2、M3 接入。M1 不改造普通 Chat 的记忆体系、群聊、公共助教或后台任务引擎。

## 2. 沿源码追踪一次对话

以“怎么求矩阵的秩”为例。

1. Web 通过 [PartnerManager.send_message](../../../deeptutor/services/partners/manager.py) 传入登录用户。IM 通过 [PartnerRunner.run → _handle_inbound](../../../deeptutor/services/partners/runtime.py) 解析发送者绑定。两者都进入 `process_message`。
2. `_companion_scope → _verified_scope` 确认身份。Runner 按账户和会话加锁，在 `_run_turn → _execute_turn → _build_context` 组装 [UnifiedContext](../../../deeptutor/core/context.py)。`metadata["source"]` 表示 Partner 入口，`active_capability` 决定本轮能力，工作区输出目录使用同一能力名。
3. [TurnEngine.execute](../../../deeptutor/runtime/turn_engine.py) 调用 [ChatOrchestrator.handle](../../../deeptutor/runtime/orchestrator.py)。入口设置了 `runtime.answer_by` 时先执行 Handoff，其余情况按能力名查找注册表。
4. [PartnerCapability.run](../../../deeptutor/capabilities/partner/capability.py) 核对服务端上下文，再调用 [PartnerLoopPipeline](../../../deeptutor/capabilities/partner/pipeline.py)。[公共 Pipeline](../../../deeptutor/agents/loop/pipeline.py) 准备工具、模型和执行路径。[AgentLoop.run](../../../deeptutor/agents/loop/agent_loop.py) 负责请求和工具调用，默认使用 [Python 调度器](../../../deeptutor/agents/loop/python_scheduler.py)。
5. 流式事件回到 `_execute_turn`。Runner 按本轮预期来源取最终答案，`process_message` 追加一问一答。再次打开会话时，[PartnerSessionStore](../../../deeptutor/services/partners/sessions.py) 提供相同内容。

开发前的 Runner 固定选择 `chat`，也只识别 `chat` 的最终结果。M1 同时调整分派、工作区和结果读取。单改分派会出现模型已有回复，历史却没有最终答案的问题。

## 3. 路由与身份

**先验证归属，再选择能力。** 现有[学伴身份服务](../../../deeptutor/services/companion/identities.py)通过 `get_companion → _load_companion` 核对 `owner_id`，并检查 `is_companion` 或兼容的 `soul_origin` 来源标记。首次创建才需要 `get_or_create_companion`。

Runner 从已验证账户查找学伴，核实 Partner 标识和工作区，借助[交互作用域](../../../deeptutor/services/partners/interaction.py)绑定记忆与会话。未绑定的 IM 用户可在私聊中使用 `/link`，绑定码和回复只留在原渠道。

IM 绑定确认的是发信人。Runner 还会核对接收消息的会话类型。例如飞书使用 `chat_type=p2p`，企业微信使用 `chat_type=single`，钉钉使用 `conversation_type=1`。只有能确认是私聊的消息才进入私人学伴。对于缺少会话类型、也无法从渠道地址确认私聊的消息，Runner 在读取会话前结束处理。

| 入口 | 实际路由 |
| --- | --- |
| 已验证的本人私人学伴对话 | `active_capability="partner"`，工作区能力与事件来源同步使用 `partner` |
| 内部主动触发 | 仅受信适配器可构造，使用同一能力并附带主动执行上下文 |
| 普通 Chat、功能型 Partner、Web 群聊、Handoff | 沿用原路由和权限。Handoff 显式传入 `handoff=True`，转交后的内层执行仍走 `chat` |
| 非本人、未绑定的私有请求、发往私人学伴的 IM 群消息、伪造的触发字段 | 在读取记忆和调用模型前拒绝，不能回退到拥有更宽权限的身份 |

[partners.json](../../../deeptutor/modules/manifests/partners.json) 声明内部能力 `partner`、扩展 `partner_core` 和 `partner_proactive`、工具 `stay_quiet`、`set_follow_up` 以及模块打包路径。[内置能力目录](../../../deeptutor/runtime/bootstrap/builtin_capabilities.py) 保留服务端分派入口。[能力注册表](../../../deeptutor/runtime/registry/capability_registry.py) 在公开模式列表中过滤内部能力。直接指定能力名还须通过 [require_scope](../../../deeptutor/capabilities/partner/scope.py) 的身份、会话、工作区与事件可见性校验。

## 4. 组件和输入契约

### 4.1 一次 Turn 的组件

| 组件 | 主要职责 | 复用位置 |
| --- | --- | --- |
| `PartnerCapability` | 验证执行范围，启动 Pipeline，处理被取代的执行，统一发出结果 | [TurnCapability](../../../deeptutor/core/capability_protocol.py) |
| `PartnerLoopPipeline` | 指定提示词、工具可见范围、请求前的有效性检查 | [MasteryLoopPipeline](../../../deeptutor/capabilities/mastery/pipeline.py) 的继承方式 |
| `PartnerExtension` | 每次私人学伴 Turn 激活，为用户提问加载专属交流方式 | [LoopExtension](../../../deeptutor/capabilities/protocol.py) |
| `PartnerProactiveExtension` | 仅在主动 Turn 加载学习快照，复核有效性，注入授权参数，控制输出和静默 | [已有扩展的输出钩子](../../../deeptutor/capabilities/partner_group/capability.py) |

扩展按 [active_loop_capabilities](../../../deeptutor/capabilities/registry.py) 的机制注册、激活。可变状态放在 `context.extension("partner")` 的本轮命名空间，避免跨账户或并行 Turn 共享状态。

### 4.2 输入与可见性

| 输入 | 权威来源 | 模型需要知道的内容 |
| --- | --- | --- |
| 身份、工作区、权限、回复目标 | 已验证的服务端执行环境 | 人格、交流语言和可用能力。原始账户标识、物理路径、内部回调不进入提示词 |
| 用户原话与当前历史 | 用户消息和当前会话 | 用户提出的问题、相关前文与附件 |
| 主动事件 | [Trigger](../../../deeptutor/services/companion/contracts.py) 与服务端约定 | 约定内容、本地时间、是否迟到、需要完成的事项 |
| 学习依据 | [get_learning_snapshot](../../../deeptutor/services/companion/snapshot.py) 与有权读取的资料 | 与本题相关的错题、近期主题、已知偏好。缺少依据时不能声称观察到了某个错误 |
| 执行控制 | 由调用者传入的本次执行范围 | 是否允许静默可作为规则说明。版本检查、工具授权和回执校验由程序执行 |

[PartnerScope](../../../deeptutor/capabilities/partner/scope.py) 随当前会话传入。用户提问时 `proactive=None`，主动执行时携带本轮独有的 `ProactiveCheck`，包含触发器、学习快照、有效性回调和静默状态。工具参数中的 `_partner_check` 由[公共分发层](../../../deeptutor/runtime/agentic/tool_dispatch.py)保留，只有扩展能注入受信对象。

### 4.3 主动出题的调用方式

服务端在已认证的用户作用域内调用以下入口。隔离测试先创建约定，推进时钟让 `fire_due` 入队，再用 `claim_next` 领取这一条事件。

```python
candidate = await runner.run_proactive(trigger, is_current=is_current, snapshot=snapshot)
```

- [verified_brief](../../../deeptutor/services/partners/proactive.py) 按账户查当前约定。[CompanionInbox.matches_agreement](../../../deeptutor/services/companion/companion_inbox.py) 查这次领取的事件，核对目标、类型、约定版本、计划时刻、正文和迟到标识。一次性约定入队后可以是 `done`，周期约定的下一次计划时间不能单独授权生成。缺省快照由 [get_learning_snapshot](../../../deeptutor/services/companion/snapshot.py) 读取。
- 约定到期时，简报提供用户约定的事项和当地时间，`runtime_snapshot` 提供最新学习快照。学伴结合这些信息决定如何执行，例如从“把非零行数当成秩”这一错因出发，给出行向量相关的矩阵。用户接着作答时再加载 `companion:main` 的可见前文。
- 用户提问沿用 [compose_enabled_tools](../../../deeptutor/agents/_shared/tool_composition.py) 的工具开关、权限及 Partner 记忆工具。主动执行的工具注册表默认开放 `partner_read`。获准跟进的原始约定额外开放 [set_follow_up](../../../deeptutor/capabilities/partner/tools.py)。`follow_up_due` 和服务端可选的 `custom` 检查额外开放 `stay_quiet`。跟进 Turn 不能再安排下一轮。
- 人格、讲题方式和主动简报由[中文提示词](../../../deeptutor/capabilities/partner/prompts/zh/personal_agent.yaml)与[英文提示词](../../../deeptutor/capabilities/partner/prompts/en/personal_agent.yaml)共同维护。Chat 提供通用协议。

## 5. 执行与返回协议

### 5.1 有效性检查

1. `run_proactive` 先校验身份、触发器和快照归属，检查本次计算是否仍然有效。
2. 进入能力、每次模型请求前、工具执行前、生成结束后分别检查 `is_current()`。一旦返回假，[Superseded](../../../deeptutor/capabilities/partner/scope.py) 会在能力边界转成失效结果。M1 由调用者提供检查函数，M2 接入持久输入版本，并在提交处再核验。
3. `stay_quiet` 只设置本轮状态。`final_text_override` 据此返回空串。模型意外空答时，公共循环会重试。重试耗尽后的通用错误提示由学伴 Pipeline 转为失败，防止错误文字成为候选题。
4. 实验性 [TypeScript 原生路径](../../../deeptutor/agents/loop/native_adapter.py) 缺少等价的模型请求前检查。主动执行使用 TypeScript 调度与 Python 钩子的兼容路径，用户提问沿用已有引擎选择。

### 5.2 最终结果

Pipeline 使用 `event_source="partner"` 和 `emit_result=False`，由能力统一调用一次 [emit_capability_result](../../../deeptutor/agents/_shared/capability_result.py)。[StreamBus.result](../../../deeptutor/runtime/stream_bus.py) 把结果写入 RESULT 的 `event.metadata`。其中 `partner_outcome` 表示业务结果，`response` 与 `completed` 沿用公共协议。

| 业务结果 | 公共事件 | Runner 与外层运行时的责任 |
| --- | --- | --- |
| `reply` | RESULT，`completed=true`，有正文 | 用户对话沿原渠道回传。主动执行只返回候选内容，M2 再复核 |
| `silent` | RESULT，`completed=true`，空文本，具有显式静默决定 | 不回填草稿、工具提示、思考信息或兜底文字，不调用备用模型 |
| `superseded` | RESULT，`completed=true`，空文本，带失效标记 | 正常结束本次计算，不当成已交付。M2 等新消息处理完再评估 |
| `failed` | 标准 ERROR 与失败 DONE，或公共未完成协议 | 保留失败原因和重试属性。不得把失败伪装成静默、承诺或成功 |

[collect_candidate](../../../deeptutor/services/partners/proactive.py) 消费到 DONE 后返回 `PartnerCandidate`，保留可用的 `cost_summary`。失败抛出 `CandidateError`，传递引擎给出的原因、错误码与重试建议，取消则直接传播。

[create_scheduler](../../../deeptutor/services/companion/module_service.py) 注入 [generate_candidate](../../../deeptutor/services/partners/companion_runtime.py)，将同一份 [PartnerCandidate](../../../deeptutor/services/companion/contracts.py) 交给学伴运行时。生成结果、正文、用量和可选的跟进建议一并保留。受控 `custom` 检查验证了静默能力，定时回到来源会话的路径见 [M3.5 设计](03.5-runtime-convergence.md#4-学伴怎样安排下一次跟进)。

### 5.3 可见性与历史

关闭历史保存后，普通消息入口依然会回显用户输入、转发工具提示、通知活动订阅者。主动执行直接组装内部上下文，绕开 IM 入站、用户回调、原有备用模型重试和会话写入。模型文字由扩展暂存。

[TurnRuntimeContext.private_events](../../../deeptutor/core/context.py) 是服务端的本轮标志。[ChatOrchestrator](../../../deeptutor/runtime/orchestrator.py) 据此保留本次调用的本地事件流，跳过公共流注册和完成事件广播。Web、IM、历史与未读状态等到外层确认交付后才更新。

**恢复边界**　[PartnerRunner._execute_turn](../../../deeptutor/services/partners/runtime.py) 直接调用 `TurnEngine.execute`，按需把流事件收集到内存中的 `turn_events`。若进程在只读工具刚返回时退出，接手者从原始输入开始。写操作结果不明时保留 `effects_unknown`。结果已经保存时可以补写会话历史。见 [M3.5 中断实验](03.5-runtime-convergence.md#会话执行到哪一步可以恢复)。

## 6. 源码索引

| 位置 | 主要职责 |
| --- | --- |
| [runtime.py](../../../deeptutor/services/partners/runtime.py) 和 [manager.py](../../../deeptutor/services/partners/manager.py) | 区分个人对话、转交、群聊和内部触发，校验账户、会话和工作区 |
| [scope.py](../../../deeptutor/capabilities/partner/scope.py) 和 [capability.py](../../../deeptutor/capabilities/partner/capability.py) | 核对执行范围，返回一次标准结果 |
| [pipeline.py](../../../deeptutor/capabilities/partner/pipeline.py) | 加载专属提示词、选择工具和引擎，检查请求有效性 |
| [loop.py](../../../deeptutor/capabilities/partner/loop.py) 和 [tools.py](../../../deeptutor/capabilities/partner/tools.py) | 两项扩展、学习背景和静默工具 |
| [prompts.py](../../../deeptutor/services/companion/prompts.py) 和 [proactive.py](../../../deeptutor/services/partners/proactive.py) | 构造简报，核对约定，收集候选结果与失败信息 |

## 7. 测试驱动与验收

先用隔离账户、模拟时钟和脚本化模型复现边界。用真实 Runner 和公共事件总线观察可见结果、回调、持久记录与渠道队列。H1 见[模块测试](../../../tests/modules/test_modules.py)，H2 至 H10 见[学伴专项测试](../../../tests/services/partners/test_companion_turns.py)，H6 另见[公共事件隔离测试](../../../tests/runtime/test_orchestrator.py)。

| 编号 | 测试输入 | 断言 |
| --- | --- | --- |
| H1 | 开启、关闭 Partner 模块，分别运行注册表发现 | 开启时能力及扩展可识别，关闭时不加载可选包，普通 Chat 仍可运行 |
| H2 | 本人对话、普通 Partner、群聊和 Handoff 各一次 | 只有本人私人学伴走专属路径，工作区、工具和事件来源一致 |
| H3 | 非本人、伪造身份、未绑定 IM、模型注入私有参数 | 在私有读取或写入前拒绝，不能借由代理工具或配置绕过 |
| H4 | 模型分块回复一次，另混入无关来源的 RESULT | 用户看到流式内容，最终结果只有一份。重读历史不丢失也不重复 |
| H5 | 触发每日一题，分别提供相关错题和空快照 | 候选结果有一道可作答的题目。无依据时不编造历史，内部简报不出现在历史里 |
| H6 | 允许静默的主动 Turn 先查资料再选择静默 | 无 Web 回调、用户回显、工具提示、附件、未读和 IM 输出。无备用模型调用 |
| H7 | 明确要求出题时请求静默，或模型意外返回空串 | 拒绝不允许的静默，正常补救或报告失败，不能标记履约成功 |
| H8 | 执行前或两次模型请求之间版本变化 | 得到 `superseded`，不误报失败，不继续执行过时步骤 |
| H9 | 模型出错、取消、工具失败与正常完成 | 错误及取消按公共协议处理，成功只发一次最终 RESULT，保留可用成本信息 |
| H10 | 并行运行两个账户，重复执行不同类型的 Turn | 不跨账户复用状态。普通对话不继承上次主动执行的静默决定或输出限制 |

### 回归入口

按[测试指南](../../TESTING.md)安装源码与测试依赖，在仓库根目录执行。第一条覆盖学伴专项、模块和事件隔离，第二条覆盖相关旧路径。

```bash
python -m pytest -q tests/services/partners/test_companion_turns.py tests/modules/test_modules.py tests/runtime/test_orchestrator.py
python -m pytest -q tests/services/partners tests/services/companion tests/api/test_partners_router.py tests/capabilities/test_handoff.py tests/capabilities/test_partner_group_capability.py tests/agents/chat/test_agent_loop.py tests/runtime/test_model_supplied_private_kwargs.py
```

验证 TypeScript 调度前，在 `packages/chat-engine` 安装依赖并构建，再回到仓库根目录执行。

```bash
(cd packages/chat-engine && npm ci && npm run build)
DEEPTUTOR_CHAT_ENGINE=typescript python -m pytest -q tests/services/partners/test_companion_turns.py
DEEPTUTOR_CHAT_ENGINE=typescript-native python -m pytest -q tests/services/partners/test_companion_turns.py -k 'daily_question or optional_check or superseded or empty_model or required_delivery or stop_between or candidate_preserves or proactive_registry or candidate_failure'
```

### 2026-12-12 隔离账户验证

- 脚本化模型覆盖 H1 至 H10。TypeScript 调度通过 32 项学伴专项测试，原生配置下通过 13 项主动路径及相关测试。模块构建后核对了 wheel 中的实现和两份提示词资源。
- 真实模型使用服务端模型标识 `deepseek-flash`。在进程内通过 FastAPI 的 `POST /api/partners/{id}/chat` 提问“三行都是非零向量，为什么矩阵 (1,2)、(2,4)、(0,1) 的秩是 2”。学伴指出第二行是第一行的两倍，第三行与第一行独立。换用另一个 HTTP 客户端请求 `GET /api/partners/{id}/history`，只得到一问一答，来源为 `partner`。
- 以“把非零行数直接当成秩”为模拟错因，按约定触发一次出题。模型给出四行矩阵 (1,2,3,4)、(0,1,2,3)、(2,5,8,11)、(0,1,2,2)，只问矩阵的秩。第三行等于第一行的两倍加第二行，其余三行独立，正确答案是 3。返回候选题后，可见历史仍为两条，IM 输出队列为空。
- 本次验证覆盖 Web HTTP 路由和内部候选生成。IM 绑定、私聊与群聊分流通过模拟入站验证，包含微信、飞书、企业微信、钉钉等渠道。[真实投递测试](../../../tests/services/companion/test_with_module_c.py) 因缺少 `companion_delivery` 适配器跳过。浏览器界面、定时触发、真实 IM 送达和用户回复接续由后续阶段验收。

## 8. 兼容与回退

M1 沿用原有会话和约定存储。遇到身份或输出异常时先停用内部候选调用，保留身份校验。若需回退用户对话，同步恢复工作区能力、执行路由和结果来源，复跑 H2 至 H4，确认旧记录可读、回答只显示一次。统一领取和提交时版本复核见 [M2](02-partner-runtime.md)。
