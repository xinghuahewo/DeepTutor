# 学伴 MVP（T12）开发约定

> 适用分支：`partner-dev`。三个人各用不同的 AI 编码工具，**本目录是唯一的共享事实来源**。
> 任何工具（Claude Code、Cursor、Codex、Copilot……）开始写学伴相关代码前，先读完本文件、
> [DESIGN.md](DESIGN.md) 和 [CONTRACTS.md](CONTRACTS.md)。

状态：v0.1 草案。第 2 节的按层分工（Q1）**尚待三人确认**，确认前以本文为准但可修改。

## 1. 功能编号

一律使用《学伴 MVP PRD v1》的编号：F1 默认学伴、F2 学伴对话、F3 创建约定、F4 约定履约、
F5 IM 触达（微信+飞书）、F6 未读入口、F7 约定管理、F8 每日一题、F9 数据埋点。
提交信息、注释、TDD 都用这套编号。

## 2. 模块边界（按层分，不按功能分）

| 模块 | 一句话 | PRD 功能 | 只改这些代码 |
| --- | --- | --- | --- |
| A 学伴大脑（何金航） | 醒了之后怎么想 | F1、F2、F8 选题与批改 | `services/companion/{identity,context,brain}.py`；`services/partners/manager.py`；`services/partners/runtime.py`；Soul/性格预设 |
| B 约定与调度（BT.W） | 什么时候醒、该不该醒 | F3、F4 触发与编排、F7、日历、旧任务迁移 | `services/companion/{agenda,events,worker,gate,migration}.py`；`services/cron/*`；`tools/cron_tool.py`；`agents/loop/pipeline.py` 的 cron owner 注入段；`services/calendar/layers.py` |
| C 触达（冯同学） | 怎么送达 | F5、F6、发送失败兜底 | `services/companion/{delivery,unread}.py`；`partners/channels/*`；`services/partners/{weixin_onboarding,channel_onboarding,links}.py`；`manager.py` 的 `_outbound_router` 段 |
| 共同 | — | F9 | 各自代码里调 `contracts.track()` |

**共享文件只由 owner 改**：

| 文件 | owner | 说明 |
| --- | --- | --- |
| `services/companion/contracts.py`、`mocks.py`、`providers.py` | 三人共管 | 改动需三人都 approve，并同步 CONTRACTS.md |
| `services/partners/manager.py` | A | 例外：`_outbound_router`（约 L770–910）归 C。B、C 要加的 `PartnerConfig` 字段由 A 一次加齐 |
| `services/partners/runtime.py` | A | — |
| `services/cron/service.py`、`executor.py` | B | — |
| `modules/manifests/partners.json` | B | 已登记 `deeptutor/services/companion` |

改别人的文件 = 在 PR 里 @ owner，或请 owner 改。

## 3. 核心原则（写代码时必须遵守）

1. **定时器只入队**。cron 回调只调用 `CompanionScheduler.enqueue()`，绝不直接调
   `PartnerRunner.process_message`。
2. **每个学伴同一时间只跑一件事，用户消息优先**。只有 B 的执行器调用
   `CompanionBrain.run_turn()`；用户在聊时，到点事件顺延到本轮结束。
3. **闸门在 LLM 调用之前**。每日上限、暂停、安静时段由 B 判断，被拦的事件记 `skipped`。
4. **主动消息只落学伴对话**（`session_key = "companion"`），写入时必须带用户 actor；
   普通 Chat 里建的约定也不回写原 Chat。
5. **"不发"是正常结果**：闸门 skip 或 A 返回 `silent`，都记埋点，都不抛异常。
6. **重启不丢不重**：事件以 `agreement_event_id()` 为唯一键；状态以数据库为准。
7. **学伴不出现在旧 Partner 列表**：`PartnerConfig.kind == "companion"` 的 partner 在旧入口过滤掉。

## 4. 开发方式

- 每个模块先对着另外两个模块的 mock（`services/companion/mocks.py`）开发；
  真实实现完成后用 `providers.set_*()` 注册，契约测试要能对真实实现跑通。
- 契约测试：`python -m pytest tests/services/companion`。改了 `contracts.py` 的字段，
  `test_contract_fields_are_locked` 会失败，这是故意的。
- 风格沿用仓库：Python 3.11+、`ruff check` / `ruff format`（行宽 100）、
  `from __future__ import annotations`、新增界面文案走 i18n。
- PR 标题前缀 `[T12]`，描述里写对应的 F 编号与模块。

## 5. 里程碑

| 日期 | 里程碑 | 通过标准 |
| --- | --- | --- |
| 12-08 | 骨架 PR 合入、拍板待定问题 | 本目录 + 契约 + mock 进 `partner-dev` |
| 12-10 | mock 端到端打通 | 普通 Chat 说"2 分钟后提醒我" → 约定入库 → 到点入队 → mock turn 写进学伴对话 → Web 未读 +1 |
| 12-15 | 真实联调（Web+微信） | 带学习快照的真实 turn；微信收到并回复，回复进同一段对话；重启不丢不重 |
| 12-17 | 补齐 | 飞书、F8、旧任务迁移、日历、埋点 |
| 12-19 | 验收 | PRD F1–F9 验收条目逐条过 |
| 12-21 | 收官 PR | `[T12]` 收官 |
