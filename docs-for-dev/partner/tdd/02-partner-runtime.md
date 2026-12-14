# M2 · 定时器、收件箱与执行调度

**定时器保存未来要触发的事件，收件箱保存已经发生的每一次触发。** 调度器决定谁先执行，处理函数决定具体做什么。

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 18, "rankSpacing": 32, "padding": 9, "curve": "basis"}}}%%
flowchart LR
    T[("timers<br/>未来的安排")] -->|到期| Q[("events<br/>收件箱")]
    E["即时事件"] --> Q
    Q --> W["Worker<br/>按主题领取"]
    W -->|按类型分发| H["处理函数<br/>按需执行 Turn"]
    H --> C["完成或跳过"]
    H --> O["主动消息<br/>交给 Outbox"]
    H -.->|"M3.5 拟接入授权跟进"| T
    classDef core stroke-width:2px
    class T,Q core
```

Worker 按主题领取事件，用户消息优先，同一主题串行，全局最多同时执行 8 项。

一条每日安排在 `timers` 里只有一行。今晚八点到期，系统在 `events` 里登记今晚这一次，并把定时器推到明晚八点。今晚失败、重试或跳过，都只更新今晚的事件。

图中虚线表示 [M3.5 拟接入的跟进](03.5-runtime-convergence.md#4-学伴怎样安排下一次跟进)。M2 已支持登记任意一次性定时事件。学伴在 Turn 中提出下一次检查、到期回到原会话的功能待实施。

## 1. 触发 · 怎么知道到点了？

- **定时事件**　[TimerService.create](../../../deeptutor/services/companion/timers.py) 接收目标、日程和事件。[Schedule](../../../deeptutor/services/companion/schedule.py) 支持一次、每日、每周。按指定时区计算 `next_fire_at_ms`。
- **即时事件**　[Scheduler.submit](../../../deeptutor/services/companion/scheduler.py) 写入同一个收件箱，提交事务后唤醒本进程。Web 和 IM 通过 [admit](../../../deeptutor/services/partners/companion_runtime.py) 额外记录来源会话和输入版本。

[后台主进程](../../../deeptutor/api/main.py) 通过 [start_companion](../../../deeptutor/services/companion/module_service.py) 启动 `Scheduler.run_forever`。启动先扫一次，空闲时最多等 **5 秒** 再扫。同进程有新输入或执行结束会提前唤醒。其他进程提交的事件也能在下轮扫描中被发现。

`TimerService.fire_due` 查找已启用且 `next_fire_at_ms ≤ now` 的定时器。**到点表示可以入队**，真正开跑还取决于主题是否空闲、有没有执行名额。

## 2. 持久化 · 重启后从哪里接着跑？

各进程共用 [SQLite](../../../deeptutor/services/companion/store.py)，默认文件为 `<DEEPTUTOR_HOME>/data/user/companion/companion.sqlite3`。调度的核心只有两张表。

| 表 | 一条记录是什么 | 哪些字段决定下一步 |
| --- | --- | --- |
| `timers` | 一项未来安排 | 目标、事件类型和载荷、时间规则、下次触发时刻、启用状态、修订号 |
| `events` | 一次实际输入或触发 | 计划时刻、最早领取时刻、优先级、状态、尝试次数、租约及来源定时器版本 |

**入队和推进日程共用一个事务。** 提交前中断，下次仍能扫到原定时器。提交后中断，收件箱保留这次事件。一次性定时器变为 `done` 表示日程结束，执行结果查 `events`，消息送达查 [M3 的 Outbox](03-agreements-delivery.md)。

## 3. 执行 · 谁来跑，谁先跑？

前台与后台通过 [EventQueue.claim_next](../../../deeptutor/services/companion/queue.py) 在一个短事务内回收过期租约、检查名额、选中事件并登记执行权。事务提交后再调用处理函数。

| 调度问题 | 当前规则 |
| --- | --- |
| 几个一起跑 | 共享同一数据库的进程合计最多 **8 项**。同一账户、Agent、主题同时只跑 **1 项** |
| 谁排前面 | 同主题用户输入按接收顺序优先处理。后台在可领取的事件中依次比较优先级、计划时刻、输入版本和入库顺序 |
| 谁来执行 | 后台 `_dispatch` 为每条领到的事件启动一个异步任务。`_execute` 根据类型查找已注册的处理函数。未注册的类型记为 `failed / unknown_event_type` |
| 怎样保留实时流 | 接收 Web 或 IM 的进程为新消息保留 60 秒，排队期间每 15 秒续一次，按 ID 尝试领取。失联后后台可接手 |

### 怎样接一种新事件？

以刷新索引为例。同一个处理函数既能接收立即提交的事件，也能按日程触发。下面是接入示例，`scheduler` 为运行中的调度器，`refresh_index` 由调用方提供。

```python
from deeptutor.services.companion.events import Event, Target
from deeptutor.services.companion.schedule import Schedule

async def refresh(event):
    await refresh_index(event.target, event.payload["page"], request_id=event.event_id)

scheduler.register("index.refresh", refresh)
target = Target(user_id="u1", agent_id="a1", topic="project")
event = Event("index.refresh", {"page": 7})
scheduler.submit(target, event, submission_id="edit-42")
scheduler.timers.create(target, Schedule("daily", "Asia/Shanghai", local_time="20:00"), event)
```

每个执行进程在启动时注册处理函数。`timers.update`、`pause`、`resume` 和 `cancel` 分别负责改期或更新载荷、暂停、恢复、取消。常规处理成功返回 `None`，调度器复核执行权和定时器版本后记为 `completed`。自行保存、延期或跳过的处理函数在更新事件后返回 `Outcome`。事件载荷由处理函数解释。上述路径可以独立运行，见[可执行示例](../../../tests/services/companion/test_scheduler.py)。

**现有接口的风险**　只返回 `Outcome` 会让数据库中的事件仍处于 `running`，租约到期后可再次执行。[M3.5 拟统一提交责任](03.5-runtime-convergence.md#2-谁负责把一次事件处理完)，以数据库写入结果生成回执。

## 4. 可靠性 · 中断、重复、错过怎么办？

| 发生什么 | 怎么恢复 |
| --- | --- |
| 进程在执行中退出 | 租约有效 **60 秒**，每 **20 秒** 续期。下一次领取会回收过期任务。新执行者拿到新令牌，旧执行者无法提交 |
| 两个进程同时扫到八点的安排 | `(timer_id, scheduled_at_ms)` 唯一。同一天八点这次触发只产生一条事件，重试沿用它 |
| 来源重复提交 | 即时事件按目标、类型和 `submission_id` 去重。用户消息按目标、渠道、会话和来源消息 ID 去重，重发沿用原输入版本 |
| 处理函数抛出可重试异常 | 改事件的 `not_before_ms`，依次等 1 分钟、5 分钟。第三次失败后结束。明确不可重试的错误直接结束 |
| 入队后取消、暂停或改期 | 变更使旧修订号失效。执行前和结果提交时核对定时器、目标、状态和版本，过期事件跳过 |

**同一次触发只入队一次，处理函数可能执行多次。** 例如外部服务已保存数据、本地还没记下成功时进程退出。处理函数应使用 `event_id` 识别同一次操作，有回执时先核对回执。

### 八点到期，十点零一分恢复，还会执行吗？

先看八点那条事件有没有入队。补跑窗口只用于定时器扫描。

| 恢复时的情况 | 处理方式 |
| --- | --- |
| 20:00 到期，22:00 首次扫到 | 迟到恰好 2 小时，仍会入队。迟到超过 5 分钟标记 `is_late` |
| 20:00 到期，22:01 首次扫到 | 已超过 2 小时，记录 `skipped / missed` |
| 20:00 已入队，22:01 恢复 | 接着处理原事件，重新检查执行条件 |
| 错过多个周期 | 只对最近一次应用补跑窗口，再计算未来的下一次 |

**已知缺口**　如果周一、周二都已按时入队，直到周二才消费周一事件，[verified_brief](../../../deeptutor/services/partners/proactive.py) 会用已推进的日程拒绝周一事件。复现和修复方向见 [M3.5](03.5-runtime-convergence.md#到期和仍然有效是两次判断)。

## 学伴怎样接入 M2？

[CompanionRuntime](../../../deeptutor/services/companion/runtime.py) 注册 `user_message` 和 `agreement_due` 两个处理函数。前者接手失联的前台消息，后者执行到期约定。当前产品使用 `companion:main` 主会话。

- **用户提问**　[submit_user → execute_user](../../../deeptutor/services/partners/companion_runtime.py) 保留实时输出。[CompanionInbox.enqueue_user](../../../deeptutor/services/companion/companion_inbox.py) 递增 `topic_versions`。模型下一次请求前，`read_inputs` 取出同一来源会话和工作区连续追加的文本，经 [TurnInbox](../../../deeptutor/services/session/turns/inbox.py) 交给本轮。用户中途要求跳过今晚的练习也走这条路径。附件和其他会话的消息另开一轮。
- **约定到期**　[AgreementService.create](../../../deeptutor/services/companion/agreements.py) 核对来源与内容，登记携带事项和来源的 `agreement_due` 定时器。到期后 `_run_agreement` 检查身份、版本、暂停状态、免打扰和每日额度。免打扰只推迟这次事件。主动生成默认限时 60 秒。检查通过后 `generate_candidate → PartnerRunner.run_proactive` 进入 [M1](01-partner-harness.md)。
- **出题时用户改口**　新消息让输入版本从 12 变成 13。`CompanionInbox.record_turn` 拒绝版本 12 的草稿。后台让出执行权，先处理新消息。学伴用 [list 和 skip_once](03.5-runtime-convergence.md#3-让用户只跳过指定的一次) 确认并跳过指定的一次。用户只是问别的问题时，回答后再评估原事件。
- **保存和恢复**　生成成功后，学伴在同一事务保存候选内容和待投递记录，交给 [M3](03-agreements-delivery.md)。恢复时，`turn_done` 只补写缺失的历史或继续投递。Web 已可见就补记事件完成。工具可能已修改数据却没留下结果时，标记 `failed / effects_unknown` 等待核对。

### 旧库升级

首次由新版本打开数据库时，[迁移代码](../../../deeptutor/services/companion/store.py) 在写事务里把 `agreements` 迁入 `timers`，同步更新旧事件的关联字段，随后移除旧表。旧约定的内部定时器 ID 为 `agreement:<原编号>`，对外约定编号、来源引用、执行进度、事件 ID 和消息 ID 延续原值。升级时先停止共用这个库的旧进程，再启动新版本。

### 验证

[通用调度测试](../../../tests/services/companion/test_scheduler.py)覆盖新类型、进程重启、写入中断、重试和取消。[约定测试](../../../tests/services/companion/test_agreements.py)覆盖两种旧库与停机补跑。[收件箱测试](../../../tests/services/companion/test_inbox.py)覆盖双进程竞争和旧租约失效。[学伴回归](../../../tests/services/partners/test_companion_runtime.py)覆盖到期前、生成中、保存后和送达后的改口。

```bash
python -m pytest -q tests/services/companion tests/services/partners/test_companion_{runtime,turns,agreements}.py
(cd web && npm run test:unit -- tests/partner-chat-continuity.spec.tsx tests/partner-companion.spec.tsx)
```

本次重构还用旧版代码创建了一个临时库。保存生成结果和 Outbox 记录后退出，再用新版启动两次。原题只模拟投递一次，模型调用为零，三个编号和下次触发时间保持一致。

2026 年 12 月 12 日的隔离验证使用 `deepseek-flash`、模拟时钟和模拟投递。用户说“今晚算了”后，当晚投递 0 次，次日晚八点收到 1 道矩阵求秩题。真实渠道进度见[路线图](../ROADMAP.md)。
