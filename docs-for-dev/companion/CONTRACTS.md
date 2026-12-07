# 学伴 MVP 接口契约

> 代码版：`deeptutor/services/companion/contracts.py`（以代码为准，本文解释语义）。
> 改契约 = 同时改代码、本文和 `tests/services/companion/test_contracts.py`，三位 owner 都 approve。

## 调用关系

| 接口 | 提供方 → 调用方 | 同步/异步 | 错误与兜底 | 幂等 |
| --- | --- | --- | --- | --- |
| `CompanionBrain.get_or_create_companion(user_id)` | A → B、C、API | 同步 | 失败抛错，前端提示重试 | 每用户只一个 |
| `CompanionBrain.run_turn(companion_id, Trigger)` | A → B（只有 B 的执行器调用） | 异步 | 不抛；失败 `status="error"` | 同一 `event_id` 只写一次对话 |
| `CompanionBrain.get_learning_snapshot(user_id)` | A 内部 | 同步 | 无数据返回空快照 | 只读 |
| `AgreementService.create(user_id, spec, source)` | B → cron 工具、学伴对话、普通 Chat、列表页 | 同步 | 时间模糊返回 `needs_confirm` + 追问文案 | — |
| `AgreementService.update / pause / resume / delete` | B → 列表页、对话工具 | 同步 | 不存在：`KeyError` / `False` | 天然幂等 |
| `CompanionScheduler.enqueue(event)` | B → cron 回调、C 的入站 | 同步，只写库 | 写库失败抛错 | `event_id` 唯一；重复返回 `False` |
| `CompanionScheduler.gate(event)` | B 内部 | 同步 | — | 用户消息恒 `allow` |
| `CompanionDelivery.deliver(companion_id, msg)` | C → B | 异步 | 不抛；未绑 IM → `web_only`；失败 → `failed` + `error`，消息仍在 Web 且未读 | 同一 `message_id` 只发一次 |
| `CompanionDelivery.mark_read / unread_count` | C → API、前端 | 同步 | — | 幂等 |
| `track(event, **props)` | 共同 → 所有模块 | 同步 | 不抛 | — |

## 约束

- A 只负责"想"并把结果写进对话：不直接调 C，也不被 cron 直接调用。
- "不发"是一等结果：B 的闸门可以在调 A 之前拒绝（`skip_*`），A 也可以返回 `silent`（如每日一题无学习数据）。两者都记埋点。
- 事件 id：到点事件用 `agreement_event_id(agreement_id, scheduled_at_ms)`；用户消息用渠道消息 id。
- 优先级：`PRIORITY_USER_MESSAGE` < `PRIORITY_PROACTIVE`，数字小的先跑。
- 学伴对话固定 `COMPANION_SESSION_KEY = "companion"`，写入带用户 actor。

## Mock 与注册

- `mocks.py` 给每个接口一个内存实现，语义与契约一致（幂等、可 silent、不抛）。
- `providers.get_*()` 默认返回 mock；各 owner 在自己模块启动时调用 `providers.set_*()` 注册真实实现。
- 真实实现完成后，把它加进 `test_contracts.py` 里对应 fixture 的 `params`，同一组语义测试必须通过。
