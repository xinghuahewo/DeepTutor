"""Cross-module contracts for the 学伴 (companion) MVP.

This file is the single source of truth for how modules A, B and C talk to
each other. Change it only through a PR that all three owners approve; see
``docs-for-dev/companion/CONTRACTS.md`` for the prose version and the
reasoning behind each rule.

Ownership (PRD v1 numbering):

* A — 学伴大脑 (F1 default companion, F2 companion chat, F8 question choice
  and grading). Provides :class:`CompanionBrain`.
* B — 约定与调度 (F3 create, F4 fulfil, F7 manage, calendar, migration).
  Provides :class:`AgreementService` and :class:`CompanionScheduler`.
* C — 触达 (F5 WeChat + Feishu, F6 unread, delivery fallback). Provides
  :class:`CompanionDelivery`.

Rules every implementation must keep:

1. Timers only enqueue. A due agreement becomes one :class:`CompanionEvent`;
   nothing calls ``PartnerRunner.process_message`` from a cron callback.
2. One turn at a time per companion, user messages first. Only B's
   scheduler calls :meth:`CompanionBrain.run_turn`.
3. The gate runs before the LLM call. Daily cap, pause and quiet hours are
   checked by B before A is invoked.
4. Proactive messages land only in the companion conversation
   (:data:`COMPANION_SESSION_KEY`), written with the user's actor.
5. "Do not send" is a first-class result: the gate may skip, and A may
   return ``status="silent"``. Both are recorded, neither raises.

Nothing in this module talks to storage or the network. Mocks live in
:mod:`deeptutor.services.companion.mocks`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable

# The companion is one long-lived conversation, never split per session.
COMPANION_SESSION_KEY = "companion"

# ``PartnerConfig.kind`` value that marks a partner as a companion. Old
# Partner lists filter it out; the companion entry shows only this kind.
COMPANION_PARTNER_KIND = "companion"

# ``CronOwner.kind`` value for jobs that belong to a companion agreement.
COMPANION_CRON_OWNER_KIND = "companion"

ScheduleKind = Literal["once", "daily", "weekly"]
AgreementStatus = Literal["active", "paused", "done", "deleted"]
AgreementSource = Literal["companion", "chat", "list", "migrated"]
EventKind = Literal["agreement", "daily_question", "user_message"]
EventStatus = Literal["queued", "running", "done", "skipped", "failed"]
TurnStatus = Literal["ok", "silent", "error"]
DeliveryStatus = Literal["sent", "web_only", "failed"]
GateDecision = Literal["allow", "skip_cap", "skip_paused", "skip_quiet"]

# Lower number runs first. User messages always pre-empt queued proactive work.
PRIORITY_USER_MESSAGE = 0
PRIORITY_PROACTIVE = 10


def agreement_event_id(agreement_id: str, scheduled_at_ms: int) -> str:
    """Deterministic id of one firing of one agreement.

    Used as the queue's unique key, so a restart or a duplicate cron tick can
    never produce a second message for the same firing.
    """
    if not agreement_id or ":" in agreement_id:
        raise ValueError("agreement_id must be non-empty and contain no ':'")
    if scheduled_at_ms <= 0:
        raise ValueError("scheduled_at_ms must be a positive epoch-ms value")
    return f"agreement:{agreement_id}:{scheduled_at_ms}"


# ── Data shapes ─────────────────────────────────────────────────────


@dataclass(frozen=True)
class Companion:
    """A's view of one user's companion (backed by a ``kind=companion`` partner)."""

    companion_id: str  # the backing partner_id
    user_id: str
    persona_preset: str  # e.g. "classmate" / "senior" / "sharp"
    language: str = ""
    timezone: str = ""  # IANA name; B parses agreement times in this zone


@dataclass(frozen=True)
class AgreementSchedule:
    kind: ScheduleKind
    # "once": the exact instant. "daily"/"weekly": the first local occurrence.
    at_ms: int | None = None
    local_time: str | None = None  # "HH:MM" for daily/weekly
    weekdays: tuple[int, ...] = ()  # 0=Monday … 6=Sunday, weekly only
    tz: str = ""  # IANA zone; required


@dataclass(frozen=True)
class AgreementSpec:
    """What the user asked for, before it is stored."""

    content: str  # e.g. "复习线代第三章"
    schedule: AgreementSchedule
    kind: Literal["reminder", "daily_question"] = "reminder"


@dataclass(frozen=True)
class Agreement:
    agreement_id: str
    user_id: str
    companion_id: str
    spec: AgreementSpec
    status: AgreementStatus
    source: AgreementSource
    next_run_at_ms: int | None = None
    last_fired_at_ms: int | None = None


@dataclass(frozen=True)
class CreateAgreementResult:
    """``needs_confirm`` means the time or content was vague: ask, do not store."""

    status: Literal["created", "needs_confirm", "rejected"]
    agreement: Agreement | None = None
    confirm_question: str = ""  # e.g. "是明晚 20:00 吗？"
    error: str = ""


@dataclass(frozen=True)
class CompanionEvent:
    """One unit of work in a companion's queue (owned by B)."""

    event_id: str
    companion_id: str
    user_id: str
    kind: EventKind
    priority: int
    content: str  # agreement content, or the user's own words
    agreement_id: str | None = None
    scheduled_at_ms: int | None = None
    # user_message only: where the reply goes back (C fills these in).
    channel: str = "web"
    channel_chat_id: str = ""
    channel_message_id: str = ""


@dataclass(frozen=True)
class Trigger:
    """What B hands to A for one turn."""

    event_id: str
    kind: EventKind
    content: str
    agreement_id: str | None = None
    scheduled_at_ms: int | None = None
    channel: str = "web"


@dataclass(frozen=True)
class TurnResult:
    """What A hands back to B. A has already written ``text`` to the companion
    conversation when ``status == "ok"``; ``message_id`` names that entry."""

    status: TurnStatus
    text: str = ""
    message_id: str = ""
    error: str = ""


@dataclass(frozen=True)
class OutboundCompanionMessage:
    message_id: str  # the conversation entry A wrote
    text: str
    proactive: bool  # True: primary channel + unread. False: reply on `reply_channel`
    reply_channel: str = ""
    reply_chat_id: str = ""


@dataclass(frozen=True)
class DeliveryResult:
    status: DeliveryStatus
    channel: str = ""
    error: str = ""


@dataclass(frozen=True)
class LearningSnapshot:
    """A-internal context block. Empty lists are valid; never raise for no data."""

    user_id: str
    recent_topics: list[str] = field(default_factory=list)
    weak_points: list[str] = field(default_factory=list)
    due_reviews: list[str] = field(default_factory=list)
    wrong_questions: list[str] = field(default_factory=list)
    journal_markdown: str = ""
    memory_markdown: str = ""

    @property
    def is_empty(self) -> bool:
        return not (
            self.recent_topics
            or self.weak_points
            or self.due_reviews
            or self.wrong_questions
            or self.journal_markdown.strip()
            or self.memory_markdown.strip()
        )


# ── Provider interfaces ─────────────────────────────────────────────


@runtime_checkable
class CompanionBrain(Protocol):
    """Module A. Thinks after being woken; never decides when or where."""

    def get_or_create_companion(self, user_id: str) -> Companion:
        """Exactly one companion per user. Idempotent."""
        ...

    def get_learning_snapshot(self, user_id: str) -> LearningSnapshot:
        """Read-only. Returns an empty snapshot when there is no data."""
        ...

    async def run_turn(self, companion_id: str, trigger: Trigger) -> TurnResult:
        """Run one turn and write it to the companion conversation.

        Must not raise: failures return ``status="error"``. Must be idempotent
        per ``trigger.event_id`` (a retried event never writes twice). Must not
        call C; B forwards the result.
        """
        ...


@runtime_checkable
class AgreementService(Protocol):
    """Module B, synchronous part: the agreement store behind F3 and F7."""

    def create(
        self, user_id: str, spec: AgreementSpec, source: AgreementSource
    ) -> CreateAgreementResult: ...

    def list_for_user(self, user_id: str) -> list[Agreement]: ...

    def update(self, user_id: str, agreement_id: str, spec: AgreementSpec) -> Agreement: ...

    def pause(self, user_id: str, agreement_id: str) -> Agreement: ...

    def resume(self, user_id: str, agreement_id: str) -> Agreement: ...

    def delete(self, user_id: str, agreement_id: str) -> bool: ...


@runtime_checkable
class CompanionScheduler(Protocol):
    """Module B, runtime part: queue, single-flight worker, gate."""

    def enqueue(self, event: CompanionEvent) -> bool:
        """Persist the event. Returns False when ``event_id`` already exists."""
        ...

    def gate(self, event: CompanionEvent) -> GateDecision:
        """Decide before any LLM call. User messages always ``allow``."""
        ...


@runtime_checkable
class CompanionDelivery(Protocol):
    """Module C. Decides where a finished message goes and records the outcome."""

    async def deliver(self, companion_id: str, message: OutboundCompanionMessage) -> DeliveryResult:
        """Never raises. ``web_only`` when no IM is bound; ``failed`` keeps the
        message in the web conversation as unread and records ``error``.
        Idempotent per ``message.message_id``."""
        ...

    def mark_read(self, companion_id: str, user_id: str, message_id: str) -> None: ...

    def unread_count(self, companion_id: str, user_id: str) -> int: ...


def track(event: str, **props: object) -> None:  # noqa: ARG001 - F9 stub
    """F9 analytics entry point shared by all modules. No-op until wired."""
    return None


__all__ = [
    "COMPANION_CRON_OWNER_KIND",
    "COMPANION_PARTNER_KIND",
    "COMPANION_SESSION_KEY",
    "PRIORITY_PROACTIVE",
    "PRIORITY_USER_MESSAGE",
    "Agreement",
    "AgreementSchedule",
    "AgreementService",
    "AgreementSpec",
    "Companion",
    "CompanionBrain",
    "CompanionDelivery",
    "CompanionEvent",
    "CompanionScheduler",
    "CreateAgreementResult",
    "DeliveryResult",
    "LearningSnapshot",
    "OutboundCompanionMessage",
    "Trigger",
    "TurnResult",
    "agreement_event_id",
    "track",
]
