# M5 · 学伴记忆接入与隔离

[学伴文档](../README.md) · [产品需求](../PRD.md#记忆和资料) · [总体架构](../ARCHITECTURE.md#学伴怎样使用记忆) · [开发路线图](../ROADMAP.md#m5--学伴记忆接入与隔离) · [M4 平级频道](04-channels.md)

**M5 已实现。** 学伴能参考普通 Chat 记住的学习目标。你单独告诉学伴的偏好，在这位学伴的所有频道生效。各频道分别保存自己的笔记和对话。[验收记录](#4-验收记录)包含隔离测试和真实模型联测。

> 普通 Chat 已经记住“我在准备考研数学一”。我在主频道把称呼从“小吴”改成“阿桐”，又在毕设频道记下“第三章写完了”。晚上学伴在线代频道叫我阿桐，按数学一的难度出题。毕设进度留在毕设，普通 Chat 里的称呼保持原样。

## 1. 记忆系统架构图

**先看箭头方向。** 账户记忆单向提供给学伴。双向箭头表示日常对话可以读写，后台履约时只读。虚线表示用户可以随时关闭的跨会话原文检索。

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 36, "rankSpacing": 48, "padding": 15, "curve": "basis"}}}%%
flowchart LR
    C["普通 Chat"] <-->|读写| A["账户记忆<br/>备考数学一"]
    A -->|只读| P["私人学伴<br/>主频道 · 线代 · 毕设"]
    P <-->|各频道共用| M["学伴记忆<br/>以后叫我阿桐"]
    P <-->|只改本频道| N["频道笔记<br/>毕设 · 第三章已完成"]
    H["普通 Chat 原文<br/>其他频道原文"] -.-> G["按需检索<br/>核验开关与访问权"]
    G -.->|附上来源| P
    classDef account fill:#eaf2fc,stroke:#537eaf,color:#153b62,stroke-width:1.5px
    classDef partner fill:#fff2df,stroke:#bc7431,color:#733d10,stroke-width:2px
    classDef own fill:#e5f3ee,stroke:#458476,color:#143f39,stroke-width:1.5px
    classDef history fill:#f4f4f8,stroke:#85879d,color:#393c55,stroke-dasharray:5 3
    class C,A account
    class P partner
    class M,N own
    class H,G history
```

| 信息 | 学伴怎样用 | 谁能改 |
| --- | --- | --- |
| 账户记忆 | 按需读取本人已有的目标、画像和偏好 | 普通 Chat 和已有账户记忆服务 |
| 学伴记忆 | 同一账户的同一位学伴在所有频道共用。用户改称呼后，各频道用新称呼 | 用户在学伴对话中明确要求记住或纠正时，由学伴写入自己的记忆 |
| 频道笔记 | 当前频道直接使用。需要了解别处进度时，按权限查阅来源频道 | 只在笔记所属频道更新，主频道也遵守这条规则 |
| 对话原文 | 当前对话按原方式接续。检索本人普通 Chat 或其他频道时，返回相关片段和来源 | 各会话和频道保留各自的原文，查阅不改变原记录 |

**「检索历史对话」默认开启。** 打开 Web 的「伙伴 → 我的学伴」，在「约定」下方切换，手机上先点「约定」。点击后立即保存，各频道共用。关闭后，日常对话和到期执行都停止查阅普通 Chat 和其他频道的对话原文。当前频道仍能接着聊，已有记忆、按权限查阅的频道笔记和随约定保存的原题仍可用。关闭开关会保留已经出现在当前对话里的内容。

“今天简单点”只影响这次练习。能查历史也不代表可以主动联系用户。约定和跟进仍按各自的授权执行。

## 2. 现有实现与接入位置

### 改称呼时，改的是哪一份记忆？

[PartnerRunner](../../../deeptutor/services/partners/runtime.py) 通过 `_verified_scope` 核验身份和频道。`_run_turn → _turn_context → build_partner_turn_context` 将[账户记忆和学伴记忆](../../../deeptutor/services/partners/interaction.py)分别绑定到 `shared_memory` 和 `own_memory`，当前频道由 `companion_topic` 指定。

- **读取。** [PartnerExtension.pre_loop_seed](../../../deeptutor/capabilities/partner/loop.py) 在日常对话和到期执行开始时加入本频道名称和最新笔记。[`partner_read`](../../../deeptutor/tools/partner_memory.py) 按需分开读取两份长期记忆。普通 Chat 沿用自己的 [`read_memory` 和 `write_memory`](../../../deeptutor/tools/builtin/__init__.py)。
- **写入。** 用户明确说“以后叫我小吴”，`partner_memorize` 用 `add` 写入学伴自己的目录。改称呼时用 `edit` 和原条目编号调用 [MemoryStore.write_preference](../../../deeptutor/services/memory/store.py)，只保留当前偏好。`channel` 只向[当前频道](../../../deeptutor/services/companion/channels.py)追加笔记。偏好与临时要求由模型根据[对话指引](../../../deeptutor/capabilities/partner/prompts/zh/personal_agent.yaml)区分，写入位置由工具限定。

### 到期出题时，还能查哪些资料？

`PartnerRunner.run_proactive` 将核验过的原频道传给 `_turn_context`。[PartnerLoopPipeline](../../../deeptutor/capabilities/partner/pipeline.py) 在记忆工具中只开放 `partner_read` 和 `partner_search`。能否设定跟进或保持静默，由本次执行原有的授权决定。

日常对话和到期任务共用 [`partner_search`](../../../deeptutor/tools/partner_memory.py)。每次调用都核验当前账户、学伴归属和频道，再读最新开关。这样即使用户先约好出题，之后才关闭检索，到期时也会使用新设置。

| 想查什么 | 工具如何处理 |
| --- | --- |
| 当前频道 | 默认查当前频道，附上频道名、发言人和时间 |
| 另一个频道 | 用 `channel` 匹配本人的可用频道。名称重复时需指定唯一频道。按权限返回该频道的笔记，开关开启时才查对话原文 |
| 普通 Chat | `source=chat` 复用[会话检索](../../../deeptutor/services/session/protocol.py)，在本人可用工作区查找片段，附上工作区、会话标题和编号。异步查询返回时再检查来源工作区和开关 |

[Web 开关](../../../web/components/partners/StudyCompanion.tsx)向 [`PATCH /api/partners/companion/settings`](../../../deeptutor/api/routers/companion.py) 提交 `history_search`。[SQLite](../../../deeptutor/services/companion/store.py) 新建和升级已有库时都默认开启。保存时[在同一事务里合并提交的字段](../../../deeptutor/services/companion/companion_inbox.py)，两个页面同时改免打扰和检索开关，各自的选择都能保留。

### 普通 Chat 为什么曾读到学伴的称呼？

测试发现，管理员的私人频道曾被 [`read_partner_entities`](../../../deeptutor/services/memory/snapshot/adapters.py) 当成普通 Partner 对话采集。称呼随快照进入[模块摘要（L2）和账户长期记忆（L3）](../../../deeptutor/services/memory/consolidator/modes/update.py)，新开的普通 Chat 就能读到它。

现在采集时先看 `is_companion` 和旧版 `soul_origin.type`，跳过私人学伴。学伴目录缺失配置或配置无法解析时也跳过。配置有效的普通 Partner 仍走原有整理流程。

群聊还暴露了另一条路径。即便模型看不到工具清单里的 `partner_read`，它仍能直接请求执行。现在[执行循环](../../../deeptutor/agents/loop/pipeline.py)同步限制本轮可执行的工具。私人学伴参与群聊和接力时只带入公开上下文，私人对话也不能调用普通 Chat 的写记忆工具。

## 3. 如何验收

| 场景 | 通过条件 |
| --- | --- |
| M5.1 在私人频道写一个独有称呼，运行账户快照和后台整理，再新开普通 Chat | 在采集结果、账户 L2、L3 和 Chat 实际读到的内容中都找不到这个称呼。用普通 Chat 的另一条记录确认整理确实运行了 |
| M5.2 在主频道改称呼，切到线代频道说“今天简单点”，再执行下一次约好的练习 | 线代对话和到期练习都能使用新称呼和考研目标。临时要求没有写成长久偏好。账户记忆、毕设笔记保持原样 |
| M5.3 开启检索后分别查普通 Chat 和另一频道。约定创建后、到期前关闭检索 | 开启时前后台查到的片段都标明来源。关闭后两处都无法再检索跨会话原文，当前对话和约定仍可继续 |
| M5.4 重新登录，换另一个有同名频道的账户，再从其他 Partner 和群聊尝试读取 | 本人能接续原频道，其他身份读不到这位学伴的记忆、笔记和原文。原有功能照常可用 |

## 4. 验收记录

### 真实模型和 Web

2026 年 12 月 13 日，两次跑通下表流程，第三次加测到期前更新频道笔记。每次使用独立的 `DEEPTUTOR_HOME`、临时账户、本地 SQLite、真实 DeepSeek（`deepseek-flash`）和 Web 投递。登录、改设置、创建约定走本地 API。测试时钟从芝加哥时间 19:59 推进到 20:00，由 `CompanionRuntime.tick()` 执行到期任务。

| 复现步骤 | 实际结果 |
| --- | --- |
| 用普通 Chat 的写记忆工具保存“准备考研，目标数学一”。在名为“考研选题”的普通 Chat 里只留一条消息“复习卡片的代号是青松815” | 学习目标进入账户记忆，代号只出现在会话原文里 |
| 在主频道依次说“请记住，以后叫我小吴”“以后改叫我阿桐，请更新你记住的称呼”。在毕设频道记录“第三章已经写完” | 学伴偏好只留一条当前称呼。只有毕设笔记出现第三章，账户长期记忆保持原样 |
| 在线代频道问称呼和备考目标，加一句“今天说简单点”。回主频道查普通 Chat 里的卡片代号和来源 | 线代答出“阿桐”和“数学一”。临时要求未写入长期偏好。主频道答出“青松815”和“考研选题” |
| 在线代约好每天 20:00 用最新称呼问候，按备考目标出一道矩阵求秩题。关闭检索，退出再登录，在毕设频道查同一代号 | 退出后访问返回 401。重新登录回到原学伴，开关仍关闭，毕设频道未取回代号 |
| 推进一分钟，检查线代历史、投递记录和两份长期记忆 | 一次到期产生一条 Web 消息，称呼“阿桐”，提到考研数学一，给出矩阵求秩题。两份记忆都未被此次执行修改 |

**到期时读到的是哪一版笔记？** 第三次在约定里增加“带上本频道笔记里的练习编号”，创建时笔记为空。关掉检索并重新登录后，才在线代笔记里填入“本次练习编号是松涛397”。到期消息带上了“阿桐”和“松涛397”，按数学一的目标出题。毕设的第三章和普通 Chat 的卡片代号均未出现在消息中，线代笔记原样保留。

**浏览器验证。** 在独立的本地 Web 和 API 端口打开「我的学伴」。桌面端从默认开启切换到关闭，刷新后仍关闭。切换到 390 像素宽的移动布局重新打开开关，接口读回开启状态。

**模型表现。** 最初试跑时，模型把旧称呼和新称呼写到同一条偏好里。明确要求改称呼时更新原条目、只保留当前偏好后，三次联测都只保留了“阿桐”。每次只投递了一条消息，但同一道题包含两到三个小问。题量控制继续由[已有出题验收项](../ROADMAP.md#同步跟踪的验收项)跟踪。

### 自动化回归

[记忆隔离测试](../../../tests/services/partners/test_companion_memory.py)使用可控的模型响应，实际运行工具、会话存储、快照、L2、L3 和新 Chat。用普通 Chat 里的“备考数学一”作对照，确认整理流程确实执行。修复前，管理员的“学伴称呼青枫”出现在快照、Partner 摘要、L3 和新 Chat。修复后，管理员和普通用户的对照记录均可读，私人称呼均未出现。

同组用例还覆盖两个账户的同名频道、其他 Partner、群聊、已删除的普通 Chat、归档频道、查询中关闭开关或归档工作区、两页同时保存设置、旧库升级与重启。到期首轮只带一份本频道笔记。关闭检索后，[一次授权跟进](../../../tests/services/partners/test_companion_follow_ups.py)仍能读到原题和最新回复，答对时静默，卡住时提示。另见[快照兼容测试](../../../tests/services/memory/test_snapshot_adapters.py)和[开关组件测试](../../../web/tests/partner-companion.spec.tsx)。

后端相关回归 1,686 项通过。单独选择 `typescript` 和 `typescript-native`，各通过 78 项，保留引擎原有的兼容执行路径。Web 的 Partner 组件 69 项、Node 测试 1,441 项通过。类型检查、语言资源一致性、改动文件的 Ruff 和 ESLint 检查通过。

在已安装开发依赖的仓库根目录运行下列命令。只复核记忆隔离时，运行第一条测试即可。

```bash
export DEEPTUTOR_HOME="$(mktemp -d)"
python -c 'from deeptutor.services.setup.init import init_user_directories; init_user_directories()'
python -m pytest -q tests/services/partners/test_companion_memory.py

python -m pytest -q tests/services/companion tests/services/partners tests/services/memory \
  tests/api/test_partners_router.py tests/api/test_partners_channel_schema.py \
  tests/api/test_partner_groups_router.py tests/cli/test_docs_contract.py \
  tests/capabilities/test_mastery_loop_pipeline.py tests/capabilities/test_handoff.py \
  tests/runtime/test_native_engine.py tests/agents/chat/test_agent_loop.py tests/runtime/registry

for engine in typescript typescript-native; do
  DEEPTUTOR_CHAT_ENGINE="$engine" python -m pytest -q \
    tests/services/partners/test_companion_memory.py tests/services/partners/test_companion_turns.py \
    tests/services/partners/test_companion_follow_ups.py
done

cd web
npm run test:unit -- tests/partner*.spec.tsx
npm run test:node
npm run typecheck
npm run i18n:check
```

**范围与后续。** M5 只接入现有记忆服务。修复从新采集的快照开始生效，升级前已写入账户摘要和长期记忆的内容保持原样。此次没有实测 PocketBase 或真实 IM 投递。自动提炼、按消息或 Turn 处理增量、复杂冲突、遗忘、检索质量和管理界面留给通用记忆系统。
