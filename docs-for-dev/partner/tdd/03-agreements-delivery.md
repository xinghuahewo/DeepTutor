# M3 技术设计 · 约定与交付

[路线图](../ROADMAP.md) · [产品验收](../PRD.md) · [执行与恢复](02-partner-runtime.md) · [M3.5 基础架构收敛](03.5-runtime-convergence.md)

**进度**　指定时间出题与复合约定已通过 Web 复验。[M8 小结复测](08-integration-stability.md#学习小结与后台交接)覆盖未作答、已作答与长日志中的错题。下文保留 M3 的模拟记录，真实飞书收发见 [M4 联测](04-channels.md#7-验收记录)。

## 验收入口

按已确定的 P1 至 P7，在以下入口检查用户能观察到的结果。

| 场景 | 入口 | 验收依据 |
| --- | --- | --- |
| P1 | 本人学伴、会话历史、未读入口 | 重登仍是同一人，其他账号不可读 |
| P2 | 普通 Chat、私人学伴、约定清单和旧定时任务 | 创建只有一份，回执给出时区、下次时间、来源和当前状态。管理操作作用于本人的约定 |
| P3、P4 | 到期扫描、学习快照、用户改口、主会话 | 题目有真实学习依据，用户改口后只有有效的内容可见 |
| P5 | 绑定私聊入站、飞书发送回执、Web 会话 | 关闭页面后仍能收到题目，回复能接续原题，重新打开 Web 可回看 |
| P6、P7 | 主动消息设置、模拟时钟、重启、发送失败与超时 | 检查免打扰和限额。每次交付只写一条 Web 记录，失败只重试渠道，发送结果未知时保留待核对状态 |

## 从约定到答题

以“每天北京时间晚上八点，按最近错题出一道线代题，没有错题就练矩阵求秩”为例。

1. 用户在普通 Chat 或私人学伴说出这项安排。[AgreementExtension](../../../deeptutor/capabilities/partner/agreements.py) 为普通对话或本人学伴挂载 `companion_agreement`，由服务端传入账户、来源会话和本轮上下文。已经进入旧定时任务的请求、群聊和主动出题过程沿用各自的工具范围。
2. [manage_agreement](../../../deeptutor/services/companion/management.py) 解析任务和本地时间，核对本人学伴。页面和工具共用这个入口。[AgreementService.create](../../../deeptutor/services/companion/agreements.py) 在同一事务中检查来源标识和已有安排，登记 `agreement_due` 定时器或返回已有约定。一次性任务按绝对时刻比较，周期任务按当地时间、时区和星期比较。回执包含约定编号、内容、来源、频率、时区、状态和下次时间。修改或暂停会改变版本。
3. [AgreementTool.execute](../../../deeptutor/capabilities/partner/agreements.py) 收到 `created` 或 `exists`，并确认约定状态为 `active` 且有下次执行时间后，返回 `ToolResult(terminate_turn=True)`。公共循环直接展示事项、频率、下次时间和时区，以此结束当前 Turn。完整回执保留在 `metadata.agreement` 中。参数不全、旧任务冲突、重复提交已暂停的约定时都可继续对话。
4. 到点后，[TimerService.fire_due](../../../deeptutor/services/companion/timers.py) 在同一事务里把事件写入收件箱并推进日程。[Worker](../../../deeptutor/services/companion/scheduler.py) 通过 `claim_next` 领取事件，由 `execute` 调用 [CompanionRuntime._run_proactive](../../../deeptutor/services/companion/runtime.py)。学伴检查版本、主动消息开关、免打扰和当地当日额度，通过后由 [generate_candidate](../../../deeptutor/services/partners/companion_runtime.py) 调用 [PartnerRunner.run_proactive](../../../deeptutor/services/partners/runtime.py)，在新的 Turn 中根据约定和[学习快照](../../../deeptutor/services/companion/snapshot.py) 出题。生成后再次检查执行条件。
5. [CompanionInbox.record_turn](../../../deeptutor/services/companion/companion_inbox.py) 在保存候选内容的事务里写入一条 Outbox 记录。[CompanionDeliveryService.publish](../../../deeptutor/services/partners/companion_delivery.py) 再次核对执行权和额度，用稳定的消息标识调用 [project_turn](../../../deeptutor/services/partners/sessions.py)，将题目写入本人的 `companion:main`。保存可见时间后，未读数和当日额度各增加一次。
6. 用户在网页选择已绑定的飞书私聊后，投递记录保存收件人和本次绑定时间。[FeishuChannel.send_companion](../../../deeptutor/partners/channels/feishu.py) 使用从消息标识派生的请求 UUID。私聊回复由 `PartnerRunner._identify` 复核发送者和绑定关系，进入同一条主会话。用户可以在 Web 回看题目、作答和后续讲解。

## 事项和日程

工具和网页共用 `content` 与日程字段。一次性安排用 `frequency=once`，`at` 可填写当地日期时间。工具也可用 `+3m`、`+2h` 表达相对时长。服务端从处理工具请求时起计算到期时刻，优先按账户时区展示。每日和每周按当地时间计算，周计划另有星期列表。

所有约定用同一份[到期简报](../../../deeptutor/capabilities/partner/prompts/zh/personal_agent.yaml)。约定服务在创建定时器时指定事件类型 `agreement_due`。需要交付正文时，执行器读取约定、学习快照，以及原频道在约定时区当天的近期发言。发言保留角色与时间，主动消息使用首次发布时间。用户回复时按原频道继续对话。

一份约定对应 `timers` 中的一条记录。约定清单按账户和事件类型查询，创建和修改按事项和日程去重。旧页面传来的类别由兼容入口忽略。[M2 迁移](02-partner-runtime.md#旧库升级)保留约定编号、来源引用和已入队事件的执行进度。

“今晚算了”由普通 Chat 和私人学伴共用的约定工具处理。学伴用 `list` 查看当天的安排，确认目标后用 `skip_once` 跳过一次。工具返回具体事项及执行结果，本轮结束。已发出的消息保留在原会话，仍可取消的通知停止重试。详见 [M3.5 单次跳过](03.5-runtime-convergence.md#3-让用户只跳过指定的一次)。

## Web 入口和回执

打开「伙伴 → 我的学伴」。[学伴页](../../../web/components/partners/StudyCompanion.tsx) 复用 [PartnerChat](../../../web/components/partners/PartnerChat.tsx)。手机上可在主会话和约定清单间切换。[接口](../../../deeptutor/api/routers/companion.py) 使用当前账户解析学伴。

| 请求 | 处理 |
| --- | --- |
| `GET /api/partners/companion/state` | 查询当前学伴、未读数、约定、联系设置和最近一次渠道状态。首次访问前返回空状态 |
| `POST /api/partners/companion/open` | 打开或创建本人的主会话。尚未设置时区时采用浏览器的 IANA 时区 |
| `POST /api/partners/companion/agreements` | 支持创建、列举、修改、暂停、恢复、取消和单次跳过。传 `action=skip_once` 时带上 `list` 返回的 `agreement_id`、`scheduled_at` 和 `revision`。时间或版本不匹配返回 422。旧任务明确冲突时返回 409 |
| `PATCH /api/partners/companion/settings` | 调整主动消息开关、免打扰时段、时区、每日上限和飞书通知目标。默认仅 Web |
| `POST /api/partners/companion/read` | 当前页面可见并加载到目标消息后才确认已读。更新范围截止于请求携带的消息标识 |

普通 Chat 和私人学伴通过约定工具登记新安排。旧 cron 继续按原计划执行。启用日历模块时，检查本人原会话或本人学伴的旧任务，按标准化内容、一次性时刻或可展开的每日和每周计划判断冲突。用户先取消旧任务，再保存新约定。归属不明、语义近似或复杂的 cron 留待人工核对，现阶段没有批量迁移。

## 恢复和重试

- Web 投影通过文件锁和消息标识去重。进程在写入 JSONL 后退出，下次投影可补齐缺失的记录。当 Web 已经确认可见，恢复只补记事件完成状态并推进渠道通知。
- 原题获准跟进一次时，[发布服务](../../../deeptutor/services/partners/companion_delivery.py) 把首次可见时间写入消息元数据，在登记 Web 回执的事务内插入跟进 Timer。重启补记沿用首次可见时间。通知重试会复核来源、授权和最新输入。见 [M3.5 验证记录](03.5-runtime-convergence.md#一次授权跟进的验证记录)。
- 每次发送前复核绑定、用户权限、暂停状态、约定版本和安静时段。解绑后再次绑定同一账号，旧待发消息仍属于此前那次绑定。
- 飞书明确拒绝或当前没有可用通道时，分别等待 1 分钟、5 分钟重试。第三次仍失败则记为 `failed`。通知重试复用原文和请求 UUID。
- 飞书返回消息编号才记为 `delivered`。超时、缺少回执或进程在发送中退出时保留 `unknown`，等待核对。Web 记录、未读数和每日额度保持不变。

## 本地验证记录

| 场景 | 方法与结果 |
| --- | --- |
| P1 | 隔离账户重复打开得到同一个学伴，另一账户无法读取历史或取消约定。本地 Chromium 进入页面前显示 1 条未读，打开后为 0，刷新并从侧栏进入仍能看到原题 |
| P2 | [创建和管理测试](../../../tests/services/partners/test_companion_agreements.py) 验证两种会话、按日和一次性约定、重复提交、编辑、暂停与恢复、取消、旧每日任务及工作日计划冲突。浏览器在桌面和 390 像素手机布局检查了页面 |
| P3 | 隔离账户使用 `deepseek-flash`，普通 Chat 真实调用工具创建每晚八点的约定。模拟第一天只有“求特征值”这一条错题，模型给出一个三阶矩阵让用户求特征值。第二天清空练习数据，模型按约定给出一个四行四列矩阵让用户求秩 |
| P4 | [外层循环测试](../../../tests/services/partners/test_companion_runtime.py) 验证生成中改口与单次跳过，后续周期保留 |
| P5 | 真实模型生成两次，飞书 SDK 的发送端使用本地替身。模拟已绑定用户在私聊请求提示，模型继续解释求秩，Web 读回两道题、一条用户回复和一条提示。真实收发见 [M4](04-channels.md#7-验收记录) |
| P6、P7 | [调度和投递测试](../../../tests/services/companion/test_with_module_c.py) 覆盖额度、时钟、权限变更、重启、明确失败与超时。模拟重试复用同一请求，Web 只保存一次，模型只执行一次。另见[前端用例](../../../web/tests/partner-companion.spec.tsx) |

联测发现，直接把昨天的对话当成本次出题的上下文，模型会给旧题追加提示。每日题改用当前学习快照和约定，回归测试检查旧提示未混入当天的出题请求。模型效果记录来自这组样例，持续学习效果仍需用户观察。

本地回归可在已安装项目依赖和飞书 SDK 的隔离环境运行。

```bash
python -m pytest -q tests/services/companion tests/services/partners tests/api/test_partners_router.py
cd web
npm run test:unit -- tests/partner*.spec.tsx
```

### 普通 Chat 指定发题时刻（P2、P3）

首次 Web 验收时，用户指定芝加哥时间 22:59 出一道矩阵求秩题，普通 Chat 直接给出了题目，约定列表为空。复测还发现，模型有时会在创建成功后继续解题，把题目一并写进 Chat 回复。

对明确指定发题时刻的请求，[AgreementExtension](../../../deeptutor/capabilities/partner/agreements.py) 在本轮提示中说明交付时间，暂存模型草稿。模型直接输出题目时，公共循环给它一次补调约定工具的机会。工具确认已经排期后直接结束本轮。缺少时区时可以继续追问。即时出题、引用的原话、考试时间等背景信息沿用普通对话流程。

2026 年 12 月 12 日使用独立账户、Chromium、`deepseek-flash` 和真实时钟复验。该测试账户的免打扰开始时间设为 23:50，所有时刻均为芝加哥当地时间。

| 验收动作 | 观察结果 |
| --- | --- |
| 在普通 Chat 发送「今天芝加哥时间 23:13，请直接给我出一道矩阵求秩题，只出一次。」 | 第一次调用多传了 `title`，校验拒绝后模型自行纠正。清单中只有一条来自 Chat 的单次练习题约定，刷新后 Chat 只显示回执。 |
| 关闭网页，等到约定时刻后重新打开 | 23:13:07 学伴主会话新增一道三阶矩阵求秩题，该约定执行一次，未读从 1 变为 0。 |

### 旧版分类下的同时到期测试（P2、P3）

同日晚使用两个独立测试账户，免打扰从 23:55 开始。每轮从三个普通 Chat 分别约好同一时刻的三项任务，确认收到回执后关闭全部测试页面。两轮均使用 Chromium、`deepseek-flash` 和真实时钟。

| 约定时刻（芝加哥时间） | 创建时 | 学伴主会话收到消息的时间 |
| --- | --- | --- |
| 23:31 | 三次请求都多传了 `title`，校验后模型自行修正，每项只保存一次 | 23:31:06、23:31:09、23:31:17 |
| 23:34 | 补全工具说明里的创建参数后，三次请求各调用一次工具，普通 Chat 只显示回执 | 23:34:03 提醒、23:34:06 学习小结、23:34:11 出题。每条事件只领取一次，重新打开主会话后未读从 3 变为 0 |

两个账户都没有学习记录，学伴在小结中询问当天进展。两轮都出现了在提醒发出几秒后就追问落实情况的现象。第二轮还提到明天会再联系，实际没有次日约定。后续修复与真实模型表现见 [M8 复测](08-integration-stability.md#学习小结与后台交接)。

### 按事项执行的复验（P2、P3）

此前「三分钟后给我出一道线性代数题」在工具参数中同时出现了出题正文和 `kind=reminder`，到点只收到提醒。[回归测试](../../../tests/services/partners/test_companion_agreements.py) 保留了这组相互矛盾的输入。现有工具只向模型提供事项和日程。即使收到旧参数，定时器也只投递约定内容，模型在领取后才执行。

2026 年 12 月 12 日使用独立 Web 账户、Chromium、`deepseek-flash` 和真实时钟。测试账户的免打扰时段为芝加哥时间 12:00 至 12:10。关闭所有测试页面后，三条事件均只领取和投递一次，重新打开学伴主会话，未读数从 3 降至 0。

| 操作 | 结果（芝加哥时间） |
| --- | --- |
| 首次用原句登记，中途重启测试后端 | 23:50:15 到期，23:50:22 收到方程组题。第一版回执按上海时区显示，还自行加了难度。随后调整相对时间的时区选择和工具说明。 |
| 复验「三分钟后给我出一道线性代数题」 | 23:48:50 工具接到 `+3m`，按账户时区登记为 23:51:50。23:51:57 收到一道三阶矩阵题，要求求特征值、特征空间和判断能否对角化，另有一道求逆的附加小问。 |
| 一分钟后用两句话解释矩阵的秩，再出一道二阶矩阵求秩题，等我作答 | 23:50:00 到期，23:50:05 在同一条学伴消息中收到两句话的解释、二阶矩阵和问题，留给用户作答。 |

**后续真实 IM 验收**　[M4 的飞书记录](04-channels.md#7-验收记录)包含两道题的真实回执、用户引用作答、Web 回看和一次经授权的补发。这里的 M3 本地记录使用模拟飞书。
