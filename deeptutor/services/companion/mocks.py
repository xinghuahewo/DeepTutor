"""In-memory mocks of every contract in :mod:`.contracts`.

Each module develops against the other two modules' mocks until the
2026-12-10 thin end-to-end milestone, then swaps in its real provider through
:mod:`.providers`. Mocks must keep the contract's semantics (idempotency,
never raising on "no data", "silent" results) so tests written against them
stay valid for the real implementations.
"""

from __future__ import annotations

from dataclasses import replace
import itertools

from deeptutor.services.companion.contracts import (
    Agreement,
    AgreementSource,
    AgreementSpec,
    Companion,
    CompanionEvent,
    CreateAgreementResult,
    DeliveryResult,
    GateDecision,
    LearningSnapshot,
    OutboundCompanionMessage,
    Trigger,
    TurnResult,
)


class MockCompanionBrain:
    """Module A stand-in: fixed-copy turns, one companion per user."""

    def __init__(self) -> None:
        self._companions: dict[str, Companion] = {}
        self._turns: dict[str, TurnResult] = {}
        self._ids = itertools.count(1)
        self.conversation: list[tuple[str, str]] = []  # (companion_id, text)

    def get_or_create_companion(self, user_id: str) -> Companion:
        if user_id not in self._companions:
            self._companions[user_id] = Companion(
                companion_id=f"companion-{user_id}",
                user_id=user_id,
                persona_preset="classmate",
                timezone="Asia/Shanghai",
            )
        return self._companions[user_id]

    def get_learning_snapshot(self, user_id: str) -> LearningSnapshot:
        return LearningSnapshot(user_id=user_id)

    async def run_turn(self, companion_id: str, trigger: Trigger) -> TurnResult:
        if trigger.event_id in self._turns:
            return self._turns[trigger.event_id]
        if trigger.kind == "daily_question":
            # No learning data in the mock: PRD F8 says do not send a question.
            result = TurnResult(status="silent")
        else:
            text = f"说好的时间到啦：{trigger.content}"
            message_id = f"msg-{next(self._ids)}"
            self.conversation.append((companion_id, text))
            result = TurnResult(status="ok", text=text, message_id=message_id)
        self._turns[trigger.event_id] = result
        return result


class MockAgreementService:
    """Module B stand-in for the agreement store."""

    def __init__(self) -> None:
        self._rows: dict[str, Agreement] = {}
        self._ids = itertools.count(1)

    def create(
        self, user_id: str, spec: AgreementSpec, source: AgreementSource
    ) -> CreateAgreementResult:
        if not spec.content.strip():
            return CreateAgreementResult(status="rejected", error="content is required")
        if not spec.schedule.tz:
            return CreateAgreementResult(status="rejected", error="timezone is required")
        if spec.schedule.kind == "once" and not spec.schedule.at_ms:
            return CreateAgreementResult(status="needs_confirm", confirm_question="是几点呢？")
        agreement = Agreement(
            agreement_id=f"agr{next(self._ids)}",
            user_id=user_id,
            companion_id=f"companion-{user_id}",
            spec=spec,
            status="active",
            source=source,
            next_run_at_ms=spec.schedule.at_ms,
        )
        self._rows[agreement.agreement_id] = agreement
        return CreateAgreementResult(status="created", agreement=agreement)

    def list_for_user(self, user_id: str) -> list[Agreement]:
        return [
            row for row in self._rows.values() if row.user_id == user_id and row.status != "deleted"
        ]

    def _get(self, user_id: str, agreement_id: str) -> Agreement:
        row = self._rows.get(agreement_id)
        if row is None or row.user_id != user_id or row.status == "deleted":
            raise KeyError(agreement_id)
        return row

    def update(self, user_id: str, agreement_id: str, spec: AgreementSpec) -> Agreement:
        row = replace(self._get(user_id, agreement_id), spec=spec)
        self._rows[agreement_id] = row
        return row

    def pause(self, user_id: str, agreement_id: str) -> Agreement:
        row = replace(self._get(user_id, agreement_id), status="paused")
        self._rows[agreement_id] = row
        return row

    def resume(self, user_id: str, agreement_id: str) -> Agreement:
        row = replace(self._get(user_id, agreement_id), status="active")
        self._rows[agreement_id] = row
        return row

    def delete(self, user_id: str, agreement_id: str) -> bool:
        try:
            row = self._get(user_id, agreement_id)
        except KeyError:
            return False
        self._rows[agreement_id] = replace(row, status="deleted")
        return True


class MockCompanionScheduler:
    """Module B stand-in for the queue and gate (no worker loop)."""

    def __init__(self, *, daily_cap: int = 5) -> None:
        self.daily_cap = daily_cap
        self.sent_today: dict[str, int] = {}
        self.paused: set[str] = set()
        self.queue: dict[str, CompanionEvent] = {}

    def enqueue(self, event: CompanionEvent) -> bool:
        if event.event_id in self.queue:
            return False
        self.queue[event.event_id] = event
        return True

    def gate(self, event: CompanionEvent) -> GateDecision:
        if event.kind == "user_message":
            return "allow"
        if event.companion_id in self.paused:
            return "skip_paused"
        if self.sent_today.get(event.companion_id, 0) >= self.daily_cap:
            return "skip_cap"
        return "allow"


class MockCompanionDelivery:
    """Module C stand-in: no IM bound, everything is web-only and unread."""

    def __init__(self) -> None:
        self.results: dict[str, DeliveryResult] = {}
        self._unread: dict[tuple[str, str], set[str]] = {}
        self.owner_of: dict[str, str] = {}  # companion_id -> user_id

    async def deliver(self, companion_id: str, message: OutboundCompanionMessage) -> DeliveryResult:
        if message.message_id in self.results:
            return self.results[message.message_id]
        if not message.proactive:
            result = DeliveryResult(status="sent", channel=message.reply_channel or "web")
        else:
            user_id = self.owner_of.get(companion_id, "")
            self._unread.setdefault((companion_id, user_id), set()).add(message.message_id)
            result = DeliveryResult(status="web_only", channel="web")
        self.results[message.message_id] = result
        return result

    def mark_read(self, companion_id: str, user_id: str, message_id: str) -> None:
        self._unread.get((companion_id, user_id), set()).discard(message_id)

    def unread_count(self, companion_id: str, user_id: str) -> int:
        return len(self._unread.get((companion_id, user_id), set()))


__all__ = [
    "MockAgreementService",
    "MockCompanionBrain",
    "MockCompanionDelivery",
    "MockCompanionScheduler",
]
