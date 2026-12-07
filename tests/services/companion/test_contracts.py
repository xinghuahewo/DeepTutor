"""Contract tests for the 学伴 MVP (T12).

These lock the shapes and semantics in ``deeptutor/services/companion/contracts.py``.
A failing field-set test means a contract changed: update
``docs-for-dev/companion/CONTRACTS.md`` and get all three module owners to
approve the PR before changing the expected set here.

Real providers should be run through the same semantic tests by adding them
to the ``*_impls`` fixtures once they exist.
"""

from __future__ import annotations

import asyncio
from dataclasses import fields

import pytest

from deeptutor.services.companion import contracts as c
from deeptutor.services.companion import providers
from deeptutor.services.companion.mocks import (
    MockAgreementService,
    MockCompanionBrain,
    MockCompanionDelivery,
    MockCompanionScheduler,
)


def _names(cls) -> set[str]:
    return {f.name for f in fields(cls)}


# ── shapes ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("cls", "expected"),
    [
        (c.Trigger, {"event_id", "kind", "content", "agreement_id", "scheduled_at_ms", "channel"}),
        (c.TurnResult, {"status", "text", "message_id", "error"}),
        (c.DeliveryResult, {"status", "channel", "error"}),
        (
            c.OutboundCompanionMessage,
            {"message_id", "text", "proactive", "reply_channel", "reply_chat_id"},
        ),
        (
            c.CompanionEvent,
            {
                "event_id",
                "companion_id",
                "user_id",
                "kind",
                "priority",
                "content",
                "agreement_id",
                "scheduled_at_ms",
                "channel",
                "channel_chat_id",
                "channel_message_id",
            },
        ),
        (
            c.Agreement,
            {
                "agreement_id",
                "user_id",
                "companion_id",
                "spec",
                "status",
                "source",
                "next_run_at_ms",
                "last_fired_at_ms",
            },
        ),
    ],
)
def test_contract_fields_are_locked(cls, expected):
    assert _names(cls) == expected


def test_constants():
    assert c.COMPANION_SESSION_KEY == "companion"
    assert c.COMPANION_PARTNER_KIND == "companion"
    assert c.COMPANION_CRON_OWNER_KIND == "companion"
    assert c.PRIORITY_USER_MESSAGE < c.PRIORITY_PROACTIVE


def test_agreement_event_id_is_deterministic_and_validated():
    assert c.agreement_event_id("a1", 1_765_000_000_000) == "agreement:a1:1765000000000"
    assert c.agreement_event_id("a1", 5) == c.agreement_event_id("a1", 5)
    with pytest.raises(ValueError):
        c.agreement_event_id("", 5)
    with pytest.raises(ValueError):
        c.agreement_event_id("a:1", 5)
    with pytest.raises(ValueError):
        c.agreement_event_id("a1", 0)


def test_empty_snapshot_is_valid():
    snap = c.LearningSnapshot(user_id="u1")
    assert snap.is_empty
    assert not c.LearningSnapshot(user_id="u1", weak_points=["特征值"]).is_empty


# ── providers satisfy the protocols ─────────────────────────────────


def test_mocks_satisfy_protocols():
    assert isinstance(MockCompanionBrain(), c.CompanionBrain)
    assert isinstance(MockAgreementService(), c.AgreementService)
    assert isinstance(MockCompanionScheduler(), c.CompanionScheduler)
    assert isinstance(MockCompanionDelivery(), c.CompanionDelivery)


def test_provider_registry_defaults_to_mocks_and_accepts_overrides():
    providers.reset_providers()
    try:
        assert isinstance(providers.get_brain(), MockCompanionBrain)
        custom = MockCompanionDelivery()
        providers.set_delivery(custom)
        assert providers.get_delivery() is custom
    finally:
        providers.reset_providers()


# ── semantics every implementation must keep ────────────────────────


@pytest.fixture(params=[MockCompanionBrain])
def brain(request) -> c.CompanionBrain:
    return request.param()


@pytest.fixture(params=[MockCompanionScheduler])
def scheduler(request) -> c.CompanionScheduler:
    return request.param()


@pytest.fixture(params=[MockCompanionDelivery])
def delivery(request) -> c.CompanionDelivery:
    return request.param()


def test_one_companion_per_user(brain):
    assert brain.get_or_create_companion("u1") == brain.get_or_create_companion("u1")


def test_snapshot_never_raises_for_unknown_user(brain):
    assert brain.get_learning_snapshot("nobody").user_id == "nobody"


def test_run_turn_is_idempotent_per_event(brain):
    trigger = c.Trigger(event_id="agreement:a1:1", kind="agreement", content="复习线代")
    first = asyncio.run(brain.run_turn("companion-u1", trigger))
    second = asyncio.run(brain.run_turn("companion-u1", trigger))
    assert first.status == "ok"
    assert second == first


def test_run_turn_can_be_silent(brain):
    trigger = c.Trigger(event_id="dq:1", kind="daily_question", content="")
    result = asyncio.run(brain.run_turn("companion-u1", trigger))
    assert result.status in {"ok", "silent"}
    if result.status == "silent":
        assert result.text == "" and result.message_id == ""


def _event(kind: c.EventKind, event_id: str = "e1") -> c.CompanionEvent:
    return c.CompanionEvent(
        event_id=event_id,
        companion_id="companion-u1",
        user_id="u1",
        kind=kind,
        priority=c.PRIORITY_USER_MESSAGE if kind == "user_message" else c.PRIORITY_PROACTIVE,
        content="x",
    )


def test_enqueue_dedupes_by_event_id(scheduler):
    assert scheduler.enqueue(_event("agreement")) is True
    assert scheduler.enqueue(_event("agreement")) is False


def test_gate_always_allows_user_messages(scheduler):
    assert scheduler.gate(_event("user_message")) == "allow"


def test_deliver_is_idempotent_and_never_raises(delivery):
    msg = c.OutboundCompanionMessage(message_id="m1", text="hi", proactive=True)
    first = asyncio.run(delivery.deliver("companion-u1", msg))
    second = asyncio.run(delivery.deliver("companion-u1", msg))
    assert first.status in {"sent", "web_only", "failed"}
    assert second == first
