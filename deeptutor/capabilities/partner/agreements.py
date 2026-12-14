"""按当前用户的明确请求管理学伴约定。"""

from datetime import datetime
import json
import re
from typing import Any

from deeptutor.capabilities.partner.scope import PartnerScope, require_scope
from deeptutor.capabilities.protocol import PromptBlock
from deeptutor.core.context import UnifiedContext
from deeptutor.core.tool_protocol import BaseTool, ToolDefinition, ToolResult
from deeptutor.multi_user.context import get_current_user_or_none

_SCHEDULE_TERMS = (
    r"提醒|约定|每天|每日|每晚|每周|每个星期|定时|到时|到点|remind|schedule|every |daily|weekly"
)
_DELAY = r"(?:[0-9一二三四五六七八九十两百]+(?:分钟|小时)后|\bin \d+ (?:minutes?|hours?)\b)"
_ACTIONS = {
    "create": rf"{_SCHEDULE_TERMS}|{_DELAY}|[0-9一二三四五六七八九十两]+[点時时分].*(提醒|出|复习|问|发|叫|找|总结)|\d[:：]\d|tomorrow",
    "pause": r"暂停|先停|停一下|pause|suspend",
    "resume": r"恢复|重启|重新开始|继续|resume|restart",
    "cancel": r"取消|删除|删掉|停掉|cancel|delete|remove",
    "update": r"改|调整|换成|推迟|提前|change|move|update|reschedule",
}
_DISCUSSION = r"假如|假设|如果我(说|想|要)|举[一个]*例|示例|能不能实现|怎么设置|不要|不用|不想|别再|算了|不做了|what if|example|do not|don't|how (can|do)"

# 仅当时刻直接修饰交付动作时，才在漏调工具后要求重试。
_CLOCK = r"(?<!\d)(?:[01]?\d|2[0-3])[:：][0-5]\d(?!\d)"
_DELIVERY_AT = re.compile(
    rf"(?:{_CLOCK}|{_DELAY}|[0-9一二三四五六七八九十两]{{1,3}}点(?:半|[0-9一二三四五六七八九十两]{{1,3}}分)?)"
    r"[\s，,]*(?:(?:请|直接|准时|再)\s*)*"
    r"(?:给我|帮我|为我|提醒我|总结|(?:出|发|推送)(?:给我)?(?:题|练习题|[0-9一二三四五六七八九十两几]*[道组套个][^。！？\n，,]{0,40}题))"
    rf"|\b(?:send|give|ask|remind|help) me [^.!?\n]{{0,64}}(?:\bat {_CLOCK}|{_DELAY})",
    re.I,
)


def _requested(action: str, text: str) -> bool:
    if action == "list":
        return True
    if re.search(_DISCUSSION, text, re.I):
        return False
    if action == "create" and re.search(
        r"取消|暂停|恢复|改成|改为|cancel|pause|resume|reschedule", text, re.I
    ):
        return False
    return bool(
        re.search(_ACTIONS[action], text, re.I)
        or (action == "create" and _DELIVERY_AT.search(text))
    )


class AgreementExtension:
    name = "companion_agreements"
    owned_tools = ("companion_agreement",)
    suppressed_tools = ("cron",)
    buffers_visible_output = False
    _expect_create = False

    def is_active(self, context: UnifiedContext) -> bool:
        if context.runtime.private_events or not context.session_id:
            return False
        if context.active_capability == "partner":
            scope = context.extension("partner").get("scope")
            return isinstance(scope, PartnerScope) and scope.proactive is None
        if (
            (context.active_capability or "chat") != "chat"
            or context.metadata.get("source") in ("partner", "partner_group", "cron")
            or context.metadata.get("cron_job_id")
            or context.metadata.get("_cron_job_id")
        ):
            return False
        actor = get_current_user_or_none()
        if not actor:
            return False
        from deeptutor.services.partners.interaction import (
            actor_for_account,
            get_partner_turn_context,
        )

        if get_partner_turn_context() is not None:
            return False
        state = context.extension(self.name)
        if state.get("account") != actor.id:
            state.update(account=actor.id, available=actor_for_account(actor.id) is not None)
        return bool(state.get("available"))

    def system_block(
        self, context: UnifiedContext, *, language: str, prompts: dict[str, Any]
    ) -> PromptBlock:
        return PromptBlock(
            self.name,
            (
                "用户约好时间和事项后，用 companion_agreement 交给私人学伴。"
                "content 用用户的原话简短记录要做的事和明确提出的条件，具体做法留给学伴到时决定。"
                "例如“三分钟后给我出一道线性代数题”填 content=给我出一道线性代数题、"
                "at=+3m、frequency=once。相对时间由系统按用户时区计算。"
                "具体时刻缺少时区时先问清。创建成功后，工具直接向用户确认安排并结束本轮。"
                if language.startswith("zh")
                else "Use companion_agreement for explicit scheduling requests. Keep content to the "
                "action and conditions the learner specified, in their own words. The companion decides "
                "how to carry it out when due. For a three-minute delay use frequency=once and at=+3m. "
                "Clarify the time zone for local times. A successful creation confirms "
                "the schedule and ends this turn."
            ),
        )

    def pre_loop_seed(self, context: UnifiedContext) -> str:
        # 扩展按 Turn 创建。可能写入约定时，等工具选择明确后再发布本轮草稿。
        text = context.user_message
        delivery = _DELIVERY_AT.search(text)
        self.buffers_visible_output = (
            (delivery is not None or bool(re.search(_SCHEDULE_TERMS, text, re.I)))
            and _requested("create", text)
            and not re.search(
                r'现在|当前|刚才|[「“"‘`]', text[: delivery.start()] if delivery else text
            )
        )
        self._expect_create = self.buffers_visible_output and delivery is not None
        if not self._expect_create:
            return ""
        return (
            "用 companion_agreement 登记用户指定的时间和事项。单次的 frequency 用 once。学伴到点执行。"
            if context.language.startswith("zh")
            else "Use companion_agreement to schedule the requested task. Use frequency once for a single delivery. "
            "The companion will carry out the task at the scheduled time."
        )

    def tool_round_output_policy(
        self, context: UnifiedContext, final_text: str, tool_names: tuple[str, ...]
    ) -> str:
        if self._expect_create or (
            self.buffers_visible_output and "companion_agreement" in tool_names
        ):
            return "discard"
        return ""

    def finish_instruction(self, context: UnifiedContext, final_text: str) -> str:
        if not self._expect_create or context.extension(self.name).get("create_attempted"):
            return ""
        if final_text.rstrip().endswith(("？", "?")) and re.search(
            r"时区|time ?zone", final_text, re.I
        ):
            return ""
        return (
            "请先调用 companion_agreement 创建约定，学伴将在约定时间执行任务。"
            if context.language.startswith("zh")
            else "Call companion_agreement to schedule the task for the requested time."
        )

    def augment_kwargs(
        self, tool_name: str, kwargs: dict[str, Any], context: UnifiedContext
    ) -> dict[str, Any]:
        if tool_name == "companion_agreement":
            kwargs["_agreement_context"] = context
        if tool_name == "cron":
            kwargs.pop("_cron_owner", None)
        return kwargs


def _confirmation(receipt: dict[str, Any], language: str) -> str:
    """只展示已保存的安排。任务内容由学伴在到期事件中生成。"""
    due = datetime.fromisoformat(receipt["next_run"])
    when = due.strftime("%Y-%m-%d %H:%M:%S" if due.second else "%Y-%m-%d %H:%M")
    tz = receipt["timezone"]
    existing = receipt["outcome"] == "exists"
    task = receipt["content"]
    if language.startswith("zh"):
        repeat = {"once": "仅一次", "daily": "每天", "weekly": "每周"}[receipt["frequency"]]
        status = "已有相同的" if existing else "已创建"
        return f"{status}约定（{repeat}）「{task}」。下次执行时间为 {when}（{tz}）。"
    repeat = {"once": "one-time", "daily": "daily", "weekly": "weekly"}[receipt["frequency"]]
    status = "Already scheduled" if existing else "Scheduled"
    return f"{status} “{task}” ({repeat}). Next run at {when} ({tz})."


class AgreementTool(BaseTool):
    def get_definition(self) -> ToolDefinition:
        from deeptutor.services.companion.management import AgreementRequest

        schema = AgreementRequest.model_json_schema()
        schema.pop("title", None)
        return ToolDefinition(
            name="companion_agreement",
            description=(
                "Schedule what the learner wants their companion to do later. Creation fields are "
                "action=create, content, frequency, at, timezone and, for weekly schedules, weekdays. "
                "A successful create ends the turn with a receipt. List to find the agreement_id before editing."
            ),
            raw_parameters=schema,
        )

    async def execute(self, **kwargs: Any) -> ToolResult:
        from deeptutor.services.companion.agreements import AgreementNotFound
        from deeptutor.services.companion.identities import CompanionError
        from deeptutor.services.companion.management import AgreementRequest, manage_agreement

        kwargs.pop("event_sink", None)
        context = kwargs.pop("_agreement_context", None)
        if not isinstance(context, UnifiedContext) or not AgreementExtension().is_active(context):
            return ToolResult(success=False, content="Personal session required.")
        scope = require_scope(context) if context.active_capability == "partner" else None
        if kwargs.get("action") == "create":
            context.extension(AgreementExtension.name)["create_attempted"] = True
        try:
            request = AgreementRequest.model_validate(kwargs)
            if not _requested(request.action, context.user_message):
                return ToolResult(success=False, content="needs_confirmation")
            result = manage_agreement(
                request,
                source="companion" if scope else "chat",
                session=context.session_id,
                turn_id=context.runtime.turn_id or str(context.metadata.get("turn_id") or ""),
                partner_id=scope.partner_id if scope else "",
            )
        except (AgreementNotFound, CompanionError, PermissionError):
            return ToolResult(success=False, content="Agreement unavailable.")
        except ValueError as exc:
            return ToolResult(success=False, content=f"needs_confirmation: {exc}")
        scheduled = (
            request.action == "create"
            and result.get("outcome") in ("created", "exists")
            and result.get("status") == "active"
            and bool(result.get("next_run"))
        )
        return ToolResult(
            success=result.get("status") != "legacy_conflict",
            content=_confirmation(result, context.language)
            if scheduled
            else json.dumps(result, ensure_ascii=False),
            metadata={"agreement": result},
            terminate_turn=scheduled,
        )
