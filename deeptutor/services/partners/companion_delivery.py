"""学伴交付。先写入本人的主会话，外部渠道使用同一个逻辑消息标识。"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from deeptutor.multi_user.context import get_current_user
from deeptutor.services.companion.contracts import (
    DeliveryResult,
    delivery_message_id,
)
from deeptutor.services.companion.module_service import get_scheduler
from deeptutor.services.companion.schedule import zone
from deeptutor.services.partners.interaction import actor_for_account, session_store_for

if TYPE_CHECKING:
    from deeptutor.services.companion.queue import QueuedEvent
    from deeptutor.services.companion.runtime import CompanionRuntime


def _day(now: int, name: str) -> tuple[int, int]:
    start = datetime.fromtimestamp(now / 1000, zone(name)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return int(start.timestamp() * 1000), int((start + timedelta(days=1)).timestamp() * 1000)


_COUNT = (
    "SELECT COUNT(*) FROM outbox WHERE user_id=? AND companion_id=?"
    " AND web_at_ms>=? AND web_at_ms<?"
    " AND NOT EXISTS (SELECT 1 FROM events e WHERE e.event_id=outbox.event_id AND e.trigger_type='task_completed')"
)


def _in_workspace(conn, event_id, workspace_id):
    return (
        conn.execute(
            "SELECT 1 FROM background_tasks WHERE reply_event=? AND workspace_id=?",
            (event_id, workspace_id),
        ).fetchone()
        is not None
    )


class CompanionDeliveryService:
    def __init__(self, scheduler: CompanionRuntime):
        self.scheduler = scheduler
        self.store = scheduler.store

    def unread_messages(self, companion_id: str):
        user_id = get_current_user().id
        return self.store.query(
            "SELECT o.message_id,e.topic FROM outbox o JOIN events e USING(event_id)"
            " WHERE o.user_id=? AND o.companion_id=? AND o.web_at_ms IS NOT NULL"
            " AND o.read_at_ms IS NULL ORDER BY o.rowid DESC",
            (user_id, companion_id),
        )

    def get_unread_state(self, companion_id: str) -> dict:
        rows = self.unread_messages(companion_id)
        return {"unread_count": len(rows), "latest_unread": rows[0]["message_id"] if rows else None}

    def mark_read(self, companion_id: str, message_id: str) -> dict:
        user_id = get_current_user().id
        with self.store.tx() as conn:
            seen = conn.execute(
                "SELECT o.rowid,e.topic FROM outbox o JOIN events e USING(event_id)"
                " WHERE o.user_id=? AND o.companion_id=? AND o.message_id=? AND o.web_at_ms IS NOT NULL",
                (user_id, companion_id, message_id),
            ).fetchone()
            if seen:
                conn.execute(
                    "UPDATE outbox SET read_at_ms=? WHERE user_id=? AND companion_id=? AND web_at_ms IS NOT NULL"
                    " AND read_at_ms IS NULL AND rowid<=? AND EXISTS"
                    " (SELECT 1 FROM events WHERE events.event_id=outbox.event_id AND topic=?)",
                    (self.scheduler.now_ms(), user_id, companion_id, seen["rowid"], seen["topic"]),
                )
        return self.get_unread_state(companion_id)

    def set_delivery_target(self, companion_id: str, key: str) -> None:
        from deeptutor.services.partners.links import list_links

        user_id = get_current_user().id
        info = self.scheduler.directory.get(companion_id)
        if not info or info.user_id != user_id:
            raise PermissionError("Companion owner mismatch")
        link = next(
            (
                r
                for r in list_links(companion_id, user_id)
                if r.get("channel") == "feishu" and r["key"] == key
            ),
            None,
        )
        if key and not link:
            raise ValueError("Choose a linked Feishu account")
        with self.store.tx() as conn:
            conn.execute("DELETE FROM delivery_target WHERE companion_id=?", (companion_id,))
            if link:
                conn.execute(
                    "INSERT INTO delivery_target VALUES(?,?,?,?)",
                    (companion_id, user_id, link["sender_id"], link["linked_at"]),
                )
            conn.execute(
                "UPDATE outbox SET im_status='cancelled' WHERE companion_id=? AND im_status IN ('pending','retry') AND (recipient<>? OR linked_at<>?)",
                (
                    companion_id,
                    link["sender_id"] if link else "",
                    link["linked_at"] if link else "",
                ),
            )

    def selected_recipient(self, pid: str, user_id: str) -> str:
        from deeptutor.services.partners.links import list_links

        target = self.store.query(
            "SELECT * FROM delivery_target WHERE companion_id=? AND user_id=?", (pid, user_id)
        )
        if target:
            for link in list_links(pid, user_id):
                if (
                    link.get("channel") == "feishu"
                    and link.get("sender_id") == target[0]["recipient"]
                    and link.get("linked_at") == target[0]["linked_at"]
                ):
                    return target[0]["recipient"]
        return ""

    def quoted_message(
        self, pid: str, user_id: str, sender_id: str, parent_id: str
    ) -> tuple[str, str] | None:
        """只匹配当前私聊绑定期间确认送达的原消息。"""
        rows = self.store.query(
            "SELECT e.topic,o.message_id FROM outbox o JOIN events e USING(event_id)"
            " JOIN delivery_target d ON d.user_id=o.user_id AND d.companion_id=o.companion_id"
            " AND d.recipient=o.recipient AND d.linked_at=o.linked_at"
            " WHERE o.companion_id=? AND o.user_id=? AND o.recipient=?"
            " AND o.im_receipt=? AND o.im_status='delivered' AND o.web_at_ms IS NOT NULL LIMIT 2",
            (pid, user_id, sender_id, parent_id),
        )
        if len(rows) != 1:
            return None
        return rows[0]["topic"], rows[0]["message_id"]

    def receipt(self, pid: str, message_id: str) -> dict:
        rows = self.store.query(
            "SELECT message_id,web_at_ms,im_status,im_receipt,im_attempts FROM outbox WHERE companion_id=? AND user_id=? AND message_id=? AND web_at_ms IS NOT NULL",
            (pid, get_current_user().id, message_id),
        )
        if not rows:
            raise LookupError("Message unavailable")
        return dict(rows[0])

    async def flush(self) -> None:
        """仅领取 Web 已提交且待通知的记录。过期的发送请求保留未知状态。"""
        now = self.scheduler.now_ms()
        with self.store.tx() as conn:
            conn.execute(
                "UPDATE outbox SET im_status='unknown' WHERE im_status='sending' AND next_try_ms<=?",
                (now,),
            )
            batch = conn.execute(
                "SELECT o.*,e.turn_content,e.trigger_type,e.topic FROM outbox o JOIN events e USING(event_id)"
                " WHERE o.im_status IN ('pending','retry') AND o.next_try_ms<=? AND e.status='delivered'"
                " ORDER BY o.next_try_ms,o.rowid LIMIT 32",
                (now,),
            ).fetchall()
        for row in batch:
            await self._notify(row)

    async def _notify(self, row) -> None:
        from deeptutor.services.companion.schedule import in_quiet_hours, quiet_hours_end_ms
        from deeptutor.services.partners.manager import get_partner_manager

        pid, user_id, msg_id = row["companion_id"], row["user_id"], row["message_id"]
        info = self.scheduler.directory.get(pid)
        target = self.selected_recipient(pid, user_id)
        now = self.scheduler.now_ms()
        settings = self.scheduler.queue.get_settings(pid)
        tz = settings.timezone or row["timezone"]
        with self.store.tx() as conn:
            state = "sending"
            due = now + 60_000
            if (
                not info
                or info.user_id != user_id
                or (
                    row["trigger_type"] == "task_completed"
                    and not _in_workspace(conn, row["event_id"], info.workspace_id)
                )
                or not target
                or target != row["recipient"]
                or not conn.execute(
                    "SELECT 1 FROM delivery_target WHERE companion_id=? AND recipient=? AND linked_at=?",
                    (pid, target, row["linked_at"]),
                ).fetchone()
                or settings.paused
                or not self.scheduler.queue.can_notify(conn, row["event_id"], row["trigger_type"])
                or row["web_at_ms"] < _day(now, tz)[0]
            ):
                state = "cancelled"
            elif in_quiet_hours(now, tz, settings.quiet_start, settings.quiet_end):
                state, due = "retry", quiet_hours_end_ms(now, tz, settings.quiet_end)
            elif conn.execute(
                "SELECT 1 FROM events WHERE companion_id=? AND user_id=? AND topic=? AND kind='user_message' AND status IN ('pending','steering','running','turn_done')",
                (pid, user_id, row["topic"]),
            ).fetchone():
                state, due = "retry", now + 5_000
            changed = conn.execute(
                "UPDATE outbox SET im_status=?,next_try_ms=?,im_attempts=im_attempts+? WHERE message_id=? AND im_status IN ('pending','retry') AND next_try_ms<=?",
                (state, due, int(state == "sending"), msg_id, now),
            ).rowcount
            if not changed or state != "sending":
                return
        instance = get_partner_manager().get_partner(pid)
        channels = instance.channel_manager if instance else None
        channel = channels.get_channel("feishu") if channels else None
        receipt = ""
        try:
            if channel:
                receipt = (
                    await asyncio.wait_for(
                        channel.send_companion(target, row["turn_content"], msg_id), 30
                    )
                    or ""
                )
            state = "delivered" if receipt else ("failed" if row["im_attempts"] >= 2 else "retry")
        except Exception:
            # 请求发出后断线，渠道有可能已经收到了这条消息。
            state = "unknown"
        due = self.scheduler.now_ms() + (60_000 if not row["im_attempts"] else 300_000)
        with self.store.tx() as conn:
            conn.execute(
                "UPDATE outbox SET im_status=?,im_receipt=?,next_try_ms=? WHERE message_id=? AND im_status='sending'",
                (state, receipt, due, msg_id),
            )

    def publish(
        self,
        companion_id: str,
        content: str,
        *,
        expected_owner: str,
        message_id: str,
        timezone_name: str,
        trigger_type: str,
        event: QueuedEvent | None,
    ) -> DeliveryResult:
        info = self.scheduler.directory.get(companion_id)
        actor = actor_for_account(expected_owner)
        if not actor or not info or actor.id != info.user_id:
            return DeliveryResult(False, "failed_fallback_web", error_code="partner_not_found")
        history = session_store_for(companion_id, actor)
        queue = self.scheduler.queue
        with self.store.tx() as conn:
            now = self.scheduler.now_ms()
            if (
                event
                and event.turn_done
                and event.user_id == actor.id
                and event.companion_id == companion_id
                and event.trigger_type
                in {"agreement_due", "follow_up_due", "heartbeat_due", "task_completed"}
                and delivery_message_id(event.event_id) == message_id
                and queue.owns_current(conn, event)
            ):
                # 升级前已经保存的候选也可在此接续。
                queue.enqueue_delivery(conn, event)
            row = conn.execute(
                "SELECT o.*,e.turn_content,e.trigger_type,e.topic FROM outbox o JOIN events e USING(event_id) WHERE o.message_id=? AND o.companion_id=? AND o.user_id=?",
                (message_id, companion_id, actor.id),
            ).fetchone()
            if not row or row["turn_content"] != content or row["trigger_type"] != trigger_type:
                return DeliveryResult(False, "failed_fallback_web", error_code="message_mismatch")
            if row["web_at_ms"] is not None:
                return DeliveryResult(True, "web_only", message_id=message_id)
            if (
                not event
                or row["event_id"] != event.event_id
                or row["topic"] != event.topic
                or (
                    trigger_type == "task_completed"
                    and not _in_workspace(conn, event.event_id, info.workspace_id)
                )
                or not queue.owns_current(conn, event)
            ):
                return DeliveryResult(False, "failed_fallback_web", error_code="superseded")
            if event.trigger_type != "task_completed" and (
                conn.execute(
                    _COUNT, (actor.id, companion_id, *_day(now, timezone_name))
                ).fetchone()[0]
                >= info.daily_cap
            ):
                return DeliveryResult(False, "rate_limited", message_id=message_id)
            if event.trigger_type == "follow_up_due" and not history.conversation_history(
                event.topic, from_message_id=event.payload["source_message_id"]
            ):
                return DeliveryResult(False, "failed_fallback_web", error_code="source_unavailable")
            attachments = []
            if trigger_type == "task_completed":
                from deeptutor.services.companion.tasks import result_files

                saved = conn.execute(
                    "SELECT progress_json FROM background_tasks WHERE reply_event=?",
                    (event.event_id,),
                ).fetchone()
                attachments = result_files(saved)
            previous = history.project_turn(
                event.topic,
                message_id,
                [
                    {
                        "role": "assistant",
                        "content": content,
                        "channel": "web",
                        **({"attachments": attachments} if attachments else {}),
                        "metadata": {
                            "proactive": True,
                            "web_at_ms": now,
                            "message_id": message_id,
                            "trigger_type": trigger_type,
                        },
                    }
                ],
            )
            # 会话文件已写入而 SQLite 尚未提交时，按首次可见时间补记。
            visible_ms = (previous or {}).get("web_at_ms", now)
            target = conn.execute(
                "SELECT * FROM delivery_target WHERE companion_id=? AND user_id=?",
                (companion_id, actor.id),
            ).fetchone()
            conn.execute(
                "UPDATE outbox SET web_at_ms=?,timezone=?,recipient=?,linked_at=?,im_status=? WHERE message_id=?",
                (
                    visible_ms,
                    timezone_name,
                    target["recipient"] if target else "",
                    target["linked_at"] if target else "",
                    "pending" if target else "none",
                    message_id,
                ),
            )
            if event.trigger_type == "agreement_due":
                self.scheduler.follow_ups.schedule(conn, event, visible_ms, timezone_name)
        return DeliveryResult(True, "web_only", message_id=message_id)


def get_companion_delivery_service() -> CompanionDeliveryService:
    return CompanionDeliveryService(get_scheduler())


def get_proactive_count_today(
    companion_id: str,
    *,
    actor=None,
    timezone_name: str | None = None,
    scheduler: CompanionRuntime | None = None,
) -> int:
    scheduler = scheduler or get_scheduler()
    info = scheduler.directory.get(companion_id)
    if not info or (actor and actor.id != info.user_id):
        raise PermissionError("Companion owner unavailable")
    tz = timezone_name or scheduler.timezone_for(scheduler.queue.get_settings(companion_id))
    return scheduler.store.query(
        _COUNT, (info.user_id, companion_id, *_day(scheduler.now_ms(), tz))
    )[0][0]


async def deliver_proactive_message(
    companion_id: str,
    content: str,
    *,
    expected_owner: str,
    actor=None,
    trigger_type: str,
    message_id: str,
    timezone_name: str | None = None,
    already_persisted: bool = False,
    event: QueuedEvent | None = None,
    scheduler: CompanionRuntime | None = None,
) -> DeliveryResult:
    service = CompanionDeliveryService(scheduler or get_scheduler())
    if actor is not None and actor.id != expected_owner:
        raise PermissionError("Companion owner mismatch")
    return service.publish(
        companion_id,
        content,
        expected_owner=expected_owner,
        trigger_type=trigger_type,
        message_id=message_id,
        timezone_name=timezone_name or "UTC",
        event=event,
    )
