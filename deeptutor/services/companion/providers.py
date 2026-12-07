"""Where each module plugs in its real implementation.

Until a module registers itself, callers get that module's mock, so the thin
end-to-end path runs from day one. Each owner calls ``set_*`` once from their
own module's start-up code; nobody else calls it outside tests.
"""

from __future__ import annotations

from deeptutor.services.companion.contracts import (
    AgreementService,
    CompanionBrain,
    CompanionDelivery,
    CompanionScheduler,
)
from deeptutor.services.companion.mocks import (
    MockAgreementService,
    MockCompanionBrain,
    MockCompanionDelivery,
    MockCompanionScheduler,
)

_brain: CompanionBrain | None = None  # owner: A
_agreements: AgreementService | None = None  # owner: B
_scheduler: CompanionScheduler | None = None  # owner: B
_delivery: CompanionDelivery | None = None  # owner: C


def get_brain() -> CompanionBrain:
    global _brain
    if _brain is None:
        _brain = MockCompanionBrain()
    return _brain


def get_agreements() -> AgreementService:
    global _agreements
    if _agreements is None:
        _agreements = MockAgreementService()
    return _agreements


def get_scheduler() -> CompanionScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = MockCompanionScheduler()
    return _scheduler


def get_delivery() -> CompanionDelivery:
    global _delivery
    if _delivery is None:
        _delivery = MockCompanionDelivery()
    return _delivery


def set_brain(brain: CompanionBrain) -> None:
    global _brain
    _brain = brain


def set_agreements(service: AgreementService) -> None:
    global _agreements
    _agreements = service


def set_scheduler(scheduler: CompanionScheduler) -> None:
    global _scheduler
    _scheduler = scheduler


def set_delivery(delivery: CompanionDelivery) -> None:
    global _delivery
    _delivery = delivery


def reset_providers() -> None:
    """Back to mocks. Tests only."""
    global _brain, _agreements, _scheduler, _delivery
    _brain = _agreements = _scheduler = _delivery = None


__all__ = [
    "get_agreements",
    "get_brain",
    "get_delivery",
    "get_scheduler",
    "reset_providers",
    "set_agreements",
    "set_brain",
    "set_delivery",
    "set_scheduler",
]
