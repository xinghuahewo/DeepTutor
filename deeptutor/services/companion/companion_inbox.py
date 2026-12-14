"""用户对话和主动消息在持久收件箱上的提交规则。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, replace
import hashlib
import json
import sqlite3
from typing import Any

from deeptutor.services.companion.agreements import agreement_id_for
from deeptutor.services.companion.attention import VALID_ATTENTION
from deeptutor.services.companion.channels import Channels
from deeptutor.services.companion.contracts import (
    COMPANION_SESSION_KEY,
    CompanionSettings,
    FollowUp,
    Trigger,
    delivery_message_id,
)
from deeptutor.services.companion.follow_ups import VALID_FOLLOW_UP, FollowUpService
from deeptutor.services.companion.queue import (
    LEASE_MS,
    EventQueue,
    QueuedEvent,
    Receipt,
    _row_to_event,
)
from deeptutor.services.companion.schedule import parse_hhmm, zone


def _message_key(*parts: str) -> str:
    key = json.dumps(parts, ensure_ascii=False)
    return "user:" + hashlib.sha256(key.encode()).hexdigest()


class CompanionInbox(EventQueue):
    # 和结果写入共用同一条 UPDATE，避免检查后用户刚好插话或暂停。
    _CURRENT = EventQueue._FRESH + (
        " AND (trigger_type NOT IN ('agreement_due','follow_up_due','heartbeat_due') OR (input_version=COALESCE((SELECT version FROM topic_versions"
        " WHERE user_id=events.user_id AND companion_id=events.companion_id AND topic=events.topic),0)"
        " AND NOT EXISTS (SELECT 1 FROM settings s WHERE s.companion_id=events.companion_id AND s.paused=1)))"
        " AND (trigger_type!='follow_up_due' OR " + VALID_FOLLOW_UP + ")"
        " AND (trigger_type!='task_completed' OR EXISTS (SELECT 1 FROM background_tasks b"
        " WHERE b.reply_event=events.event_id AND b.user_id=events.user_id"
        " AND b.companion_id=events.companion_id AND b.topic=events.topic"
        " AND b.revision=json_extract(events.payload_json,'$.revision')"
        " AND b.status IN ('completed','failed')))"
    )

    @property
    def _FRESH(self) -> str:
        # 由服务端时钟生成，和队列续租、提交使用同一时基。
        return (
            self._CURRENT
            + " AND (trigger_type!='heartbeat_due' OR "
            + VALID_ATTENTION.format(now=int(self._now_ms()))
            + ")"
        )

    @staticmethod
    def _public_row(row: dict[str, Any]) -> dict[str, Any]:
        # 兼容约定管理及历史查询使用的字段。通用事件没有约定编号。
        row["agreement_id"] = agreement_id_for(row["timer_id"])
        if row["trigger_type"] == "agreement_due" and row["agreement_id"]:
            row["agreement_version"] = row["timer_revision"]
            row["prompt"] = json.loads(row["payload_json"])["content"]
        return row

    def matches_agreement(self, trigger: Trigger, revision: int) -> bool:
        """按事件编号核对这次领取的来源和内容。周期日程可以继续往前走。"""
        event = self.get(trigger.event_id)
        return (
            event is not None
            and event["status"] == "running"
            and event["lease_until_ms"] > self._now_ms()
            and event["trigger_type"] == trigger.trigger_type == "agreement_due"
            and event["user_id"] == trigger.user_id
            and event["companion_id"] == trigger.companion_id
            and event["topic"] == trigger.topic
            and event["agreement_id"] == trigger.agreement_id
            and event["timer_revision"] == revision
            and event["scheduled_at_ms"] == round(trigger.scheduled_at.timestamp() * 1000)
            and event["prompt"] == trigger.prompt
            and event["is_late"] == trigger.is_late
        )

    def can_notify(self, conn: sqlite3.Connection, event_id: str, trigger_type: str) -> bool:
        """已发布的跟进沿用发布时的输入版本，重试通知前再次核对授权。"""
        current = (
            self._FRESH
            if trigger_type in {"heartbeat_due", "follow_up_due", "task_completed"}
            else self._TIMER_CURRENT
        )
        return bool(
            conn.execute("SELECT 1 FROM events WHERE event_id=?" + current, (event_id,)).fetchone()
        )

    def enqueue_user(
        self,
        *,
        user_id: str,
        companion_id: str,
        channel: str,
        session_key: str,
        submission_id: str,
        content: str,
        payload: dict[str, Any],
        topic: str = COMPANION_SESSION_KEY,
        reserved: bool = False,
        published_ids: Callable[[], set[str]] | None = None,
    ) -> Receipt:
        """同一来源的重发沿用原收件记录，输入版本只随新消息增长。"""
        if not submission_id.strip() or len(submission_id) > 256:
            raise ValueError("Invalid submission ID")
        scope = (user_id, companion_id, topic)
        scoped_id = _message_key(*scope, channel, session_key, submission_id)
        event_id = scoped_id
        if (
            channel != "web"
            and session_key.startswith("companion:")
            and payload.get("metadata", {}).get("message_id")
        ):
            # IM 消息在原私聊中已有编号。重投时引用变化也只能处理一次。
            event_id = _message_key(
                user_id, companion_id, channel, payload.get("chat_id", ""), submission_id
            )
        now = self._now_ms()
        with self._store.tx() as conn:
            if topic.startswith("companion:"):
                Channels(self._store, user_id, companion_id).require(topic, conn)
            # 旧版本的私聊按频道生成编号，重启后仍沿用已接收的事件。
            old = conn.execute(
                "SELECT event_id,topic,session_key,prompt,payload_json,input_version FROM events"
                " WHERE event_id IN (?,?)",
                (event_id, scoped_id),
            ).fetchone()
            if old:
                original = json.loads(old["payload_json"])
                if (
                    old["topic"] != topic
                    or old["session_key"] != session_key
                    or old["prompt"] != content
                    or original.get("metadata", {}).get("parent_id", "")
                    != payload.get("metadata", {}).get("parent_id", "")
                    or original.get("digest") != payload.get("digest")
                    or original.get("workspace_id") != payload.get("workspace_id")
                ):
                    raise ValueError("Submission ID already used for a different message")
                return Receipt(old["event_id"], old["input_version"], False)
            conn.execute(
                "INSERT INTO topic_versions VALUES (?,?,?,1)"
                " ON CONFLICT(user_id,companion_id,topic) DO UPDATE SET version=version+1",
                scope,
            )
            version = conn.execute(
                "SELECT version FROM topic_versions WHERE user_id=? AND companion_id=? AND topic=?",
                scope,
            ).fetchone()[0]
            # 重新领取会刷新输入版本。先撤下本频道尚未发布的草稿及其跟进提议，保留授权。
            drafts = conn.execute(
                "SELECT event_id FROM events"
                " WHERE user_id=? AND companion_id=? AND topic=?"
                " AND trigger_type IN ('agreement_due','follow_up_due','heartbeat_due')"
                " AND status IN ('running','turn_done') AND turn_content IS NOT NULL"
                " AND NOT EXISTS (SELECT 1 FROM outbox o WHERE o.event_id=events.event_id AND o.web_at_ms IS NOT NULL)",
                scope,
            ).fetchall()
            # 会话文件可能已写入，SQLite 回执还没提交。只有存在待核对的草稿时才读频道。
            visible = published_ids() if drafts and published_ids else set()
            stale = [row for row in drafts if delivery_message_id(row["event_id"]) not in visible]
            conn.executemany(
                "UPDATE events SET turn_content=NULL,detail='',"
                " status=CASE WHEN status='turn_done' THEN 'pending' ELSE status END"
                " WHERE event_id=?",
                stale,
            )
            conn.executemany("DELETE FROM outbox WHERE event_id=? AND web_at_ms IS NULL", stale)
            conn.executemany(
                "UPDATE follow_ups SET after_minutes=NULL,reason=NULL,source_turn_id=NULL"
                " WHERE source_event_id=?",
                stale,
            )
            conn.execute(
                "INSERT INTO events (event_id,user_id,companion_id,topic,lane_key,kind,trigger_type,priority,"
                " prompt,scheduled_at_ms,not_before_ms,created_at_ms,input_version,channel,session_key,payload_json,reserved_until_ms)"
                " VALUES (?,?,?,?,?,'user_message','user_message',?,?,?,?,?,?,?,?,?,?)",
                (
                    event_id,
                    *scope,
                    f"channel:{topic}",
                    0,
                    content,
                    now,
                    now,
                    now,
                    version,
                    channel,
                    session_key,
                    json.dumps(payload, ensure_ascii=False),
                    now + LEASE_MS if reserved else 0,
                ),
            )
            return Receipt(event_id, version, True)

    def submission_state(self, event_id: str) -> sqlite3.Row:
        """前台重连只查看执行状态。接手过期的执行时一并恢复它消费的子消息。"""
        row = self._store.query(
            "SELECT e.status, e.turn_content, e.detail,"
            " COALESCE(p.lease_until_ms,e.lease_until_ms) AS lease_until_ms"
            " FROM events e LEFT JOIN events p ON p.event_id=e.parent_id AND p.status='running'"
            " WHERE e.event_id=?",
            (event_id,),
        )[0]
        if row["status"] in {"running", "steering"} and row["lease_until_ms"] <= self._now_ms():
            self.requeue_running()
        return row

    def cancel_pending(self, event_ids: set[str]) -> None:
        """停止按钮只撤销该实时流已经接收、仍在等待的消息。"""
        with self._store.tx() as conn:
            now = self._now_ms()
            conn.executemany(
                "UPDATE events SET status='skipped',detail='stopped',finished_at_ms=?"
                " WHERE event_id=? AND kind='user_message' AND status='pending'",
                ((now, event_id) for event_id in event_ids),
            )

    def session_busy(self, user_id: str, companion_id: str, session_key: str) -> bool:
        return bool(
            self._store.query(
                "SELECT 1 FROM events WHERE user_id=? AND companion_id=? AND session_key=?"
                " AND kind='user_message' AND status IN ('pending','steering','running','turn_done') LIMIT 1",
                (user_id, companion_id, session_key),
            )
        )

    def read_inputs(self, event: QueuedEvent) -> list[QueuedEvent]:
        """在模型请求边界领取连续的同源文本。附件和其他会话仍按收件顺序另开一轮。"""
        with self._store.tx() as conn:
            if not conn.execute(
                "SELECT 1 FROM events WHERE " + self._OWNER, self._owns(event, self._now_ms())
            ).fetchone():
                raise RuntimeError("The companion turn lost its lease.")
            rows = conn.execute(
                "SELECT * FROM events WHERE user_id=? AND companion_id=? AND topic=?"
                " AND status='pending' AND kind='user_message' AND input_version>? ORDER BY input_version",
                (event.user_id, event.companion_id, event.topic, event.version),
            ).fetchall()
            inputs = []
            for row in rows:
                item = _row_to_event(row)
                if (
                    item.channel != event.channel
                    or item.session_key != event.session_key
                    or item.payload.get("workspace_id") != event.payload.get("workspace_id")
                    or item.payload.get("metadata", {}).get("parent_id", "")
                    != event.payload.get("metadata", {}).get("parent_id", "")
                    or item.payload.get("media")
                ):
                    break
                conn.execute(
                    "UPDATE events SET status='steering',parent_id=? WHERE event_id=?",
                    (event.event_id, item.event_id),
                )
                inputs.append(item)
            return inputs

    def reserve(self, event_id: str) -> None:
        with self._store.tx() as conn:
            conn.execute(
                "UPDATE events SET reserved_until_ms=? WHERE event_id=? AND status='pending'",
                (self._now_ms() + LEASE_MS, event_id),
            )

    def begin_tool(self, event: QueuedEvent, tool_name: str) -> bool:
        """在操作发生前登记风险。进程消失时只自动重放已知的只读操作。"""
        if tool_name in {"partner_read", "partner_search"}:
            return self.is_current(event)
        with self._store.tx() as conn:
            return bool(
                conn.execute(
                    "UPDATE events SET effects_started=1 WHERE " + self._OWNER,
                    self._owns(event, self._now_ms()),
                ).rowcount
            )

    def record_turn(
        self,
        event: QueuedEvent,
        content: str | None,
        learning_events: list[dict[str, Any]],
        *,
        projection: list[dict[str, Any]] | None = None,
        follow_up: FollowUp | None = None,
    ) -> bool:
        """保存结果，继续持有执行权直到本次投递返回。"""
        with self._store.tx() as conn:
            changed = bool(
                conn.execute(
                    "UPDATE events SET detail='turn_done',turn_content=?,learning_events_json=?,projection_json=? WHERE "
                    + self._OWNER
                    + self._FRESH,
                    (
                        content,
                        json.dumps(learning_events, ensure_ascii=False),
                        json.dumps(projection or [], ensure_ascii=False),
                        *self._owns(event, self._now_ms()),
                    ),
                ).rowcount
            )
            if (
                changed
                and event.trigger_type
                in {"agreement_due", "follow_up_due", "heartbeat_due", "task_completed"}
                and content
            ):
                if follow_up and event.trigger_type == "agreement_due":
                    FollowUpService.save(conn, event, follow_up)
                self.enqueue_delivery(conn, event)
            return changed

    @staticmethod
    def enqueue_delivery(conn: sqlite3.Connection, event: QueuedEvent) -> None:
        conn.execute(
            "INSERT OR IGNORE INTO outbox(message_id,event_id,user_id,companion_id) VALUES (?,?,?,?)",
            (
                delivery_message_id(event.event_id),
                event.event_id,
                event.user_id,
                event.companion_id,
            ),
        )

    @staticmethod
    def _recover(conn: sqlite3.Connection, now: int) -> int:
        published = conn.execute(
            "UPDATE events SET status='delivered',detail='',delivery_status='web_only',"
            " finished_at_ms=o.web_at_ms,message_id=o.message_id,lease_token='',lease_until_ms=0"
            " FROM outbox AS o WHERE events.event_id=o.event_id AND o.web_at_ms IS NOT NULL"
            " AND events.status='running' AND lease_until_ms<=?",
            (now,),
        ).rowcount
        from .tasks import recover_tasks

        recover_tasks(conn, now)
        return published + EventQueue._recover(conn, now)

    # ── settings ────────────────────────────────────────────────────

    def get_settings(self, companion_id: str) -> CompanionSettings:
        rows = self._store.query("SELECT * FROM settings WHERE companion_id = ?", (companion_id,))
        return self._settings_from_row(companion_id, rows[0] if rows else None)

    @staticmethod
    def _settings_from_row(companion_id: str, row: sqlite3.Row | None) -> CompanionSettings:
        if row is None:
            return CompanionSettings(companion_id=companion_id)
        return CompanionSettings(
            companion_id=companion_id,
            paused=bool(row["paused"]),
            quiet_start=row["quiet_start"],
            quiet_end=row["quiet_end"],
            timezone=row["timezone"],
            history_search=bool(row["history_search"]),
        )

    def save_settings(self, settings: CompanionSettings) -> CompanionSettings:
        return self.patch_settings(**asdict(settings))

    def patch_settings(self, companion_id: str, **changes: Any) -> CompanionSettings:
        """只合并本次提交的字段，避免另一页面保存免打扰设置时重新打开历史检索。"""
        with self._store.tx() as conn:
            row = conn.execute(
                "SELECT * FROM settings WHERE companion_id = ?", (companion_id,)
            ).fetchone()
            settings = replace(self._settings_from_row(companion_id, row), **changes)
            parse_hhmm(settings.quiet_start)
            parse_hhmm(settings.quiet_end)
            if settings.timezone:
                zone(settings.timezone)
            conn.execute(
                "INSERT INTO settings (companion_id, paused, quiet_start, quiet_end, timezone,"
                " history_search, updated_at_ms) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(companion_id) DO UPDATE"
                " SET paused = excluded.paused, quiet_start = excluded.quiet_start,"
                " quiet_end = excluded.quiet_end, timezone = excluded.timezone,"
                " history_search = excluded.history_search, updated_at_ms = excluded.updated_at_ms",
                (
                    settings.companion_id,
                    int(settings.paused),
                    settings.quiet_start,
                    settings.quiet_end,
                    settings.timezone,
                    int(settings.history_search),
                    self._now_ms(),
                ),
            )
        return settings
