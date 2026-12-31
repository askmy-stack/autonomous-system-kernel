from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from backend.calendar_approval import CalendarApprovalStore
from backend.integrations.calendar.base import CalendarEvent, CalendarEventInput


def test_today_schedule_format(monkeypatch):
    from backend.tools import calendar_apple

    class FakeProvider:
        def get_events(self, start, end):
            return [
                CalendarEvent(
                    start=datetime.now(ZoneInfo("America/New_York")).replace(
                        hour=10, minute=0, second=0, microsecond=0
                    ),
                    end=datetime.now(ZoneInfo("America/New_York")).replace(
                        hour=11, minute=0, second=0, microsecond=0
                    ),
                    title="Standup",
                )
            ]

        def create_event(self, event: CalendarEventInput) -> str:
            return "evt-1"

        def update_event(self, event_id: str, event: CalendarEventInput) -> bool:
            return True

    monkeypatch.setattr(calendar_apple, "_provider", lambda: FakeProvider())
    out = calendar_apple.get_today_schedule.invoke({})
    assert "Today's schedule" in out
    assert "Standup" in out


def test_next_event_empty(monkeypatch):
    from backend.tools import calendar_apple

    class EmptyProvider:
        def get_events(self, start, end):
            return []

        def create_event(self, event: CalendarEventInput) -> str:
            return "evt-1"

        def update_event(self, event_id: str, event: CalendarEventInput) -> bool:
            return True

    monkeypatch.setattr(calendar_apple, "_provider", lambda: EmptyProvider())
    out = calendar_apple.get_next_event.invoke({})
    assert "No upcoming events" in out


def test_create_event_requires_approval(monkeypatch):
    from backend.tools import calendar_apple

    class FakeProvider:
        def get_events(self, start, end):
            return []

        def create_event(self, event: CalendarEventInput) -> str:
            return "evt-99"

        def update_event(self, event_id: str, event: CalendarEventInput) -> bool:
            return True

    monkeypatch.setattr(calendar_apple, "_provider", lambda: FakeProvider())
    out = calendar_apple.create_calendar_event.invoke(
        {
            "title": "Focus",
            "start_iso": "2026-07-08T10:00:00",
            "end_iso": "2026-07-08T11:00:00",
        }
    )
    assert "approval" in out.lower()


def test_create_event_with_approval_token(monkeypatch):
    from backend.tools import calendar_apple

    store = CalendarApprovalStore()
    event_payload = {
        "title": "Focus",
        "start_iso": "2026-07-08T10:00:00-04:00",
        "end_iso": "2026-07-08T11:00:00-04:00",
        "calendar": "Calendar",
    }
    grant = store.request_approval("create_event", event_payload)
    monkeypatch.setattr(calendar_apple, "approval_store", store)

    class FakeProvider:
        def get_events(self, start, end):
            return []

        def create_event(self, event: CalendarEventInput) -> str:
            return "evt-99"

        def update_event(self, event_id: str, event: CalendarEventInput) -> bool:
            return True

    monkeypatch.setattr(calendar_apple, "_provider", lambda: FakeProvider())
    out = calendar_apple.create_calendar_event.invoke(
        {
            "title": "Focus",
            "start_iso": "2026-07-08T10:00:00-04:00",
            "end_iso": "2026-07-08T11:00:00-04:00",
            "approval_token": grant.token,
        }
    )
    assert "Created event" in out


def test_create_event_rejects_mismatched_payload(monkeypatch):
    from backend.tools import calendar_apple

    store = CalendarApprovalStore()
    grant = store.request_approval(
        "create_event",
        {
            "title": "Focus",
            "start_iso": "2026-07-08T10:00:00",
            "end_iso": "2026-07-08T11:00:00",
            "calendar": "Calendar",
        },
    )
    monkeypatch.setattr(calendar_apple, "approval_store", store)

    class FakeProvider:
        def get_events(self, start, end):
            return []

        def create_event(self, event: CalendarEventInput) -> str:
            return "evt-99"

        def update_event(self, event_id: str, event: CalendarEventInput) -> bool:
            return True

    monkeypatch.setattr(calendar_apple, "_provider", lambda: FakeProvider())
    out = calendar_apple.create_calendar_event.invoke(
        {
            "title": "Different",
            "start_iso": "2026-07-08T10:00:00",
            "end_iso": "2026-07-08T11:00:00",
            "approval_token": grant.token,
        }
    )
    assert "mismatched" in out.lower() or "invalid" in out.lower()


def test_calendar_approve_endpoint():
    from fastapi.testclient import TestClient

    from backend.main import app

    with TestClient(app) as client:
        resp = client.post(
            "/calendar/approve",
            json={
                "action": "create_event",
                "event": {
                    "title": "Focus",
                    "start_iso": "2026-07-08T10:00:00",
                    "end_iso": "2026-07-08T11:00:00",
                },
            },
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["action"] == "create_event"
    assert data["approval_token"]
    assert data["event_hash"]


def test_calendar_approve_rejects_blank_event():
    from fastapi.testclient import TestClient

    from backend.main import app

    with TestClient(app) as client:
        resp = client.post("/calendar/approve", json={"action": "create_event", "event": {}})
    assert resp.status_code == 422


@pytest.mark.parametrize(
    ("start_iso", "end_iso"),
    [
        ("2026-12-31T09:00:00+00:00", "2026-12-31T10:00:00+00:00"),
        ("2026-12-31T09:00:00-05:00", "2026-12-31T10:00:00-05:00"),
        ("2026-12-31T09:00:00Z", "2026-12-31T10:00:00Z"),
        ("2026-12-31T09:00:00z", "2026-12-31T10:00:00z"),
    ],
)
def test_create_and_update_accept_tz_aware_iso(monkeypatch, start_iso: str, end_iso: str):
    from backend.tools import calendar_apple

    store = CalendarApprovalStore()
    monkeypatch.setattr(calendar_apple, "approval_store", store)
    captured: list[CalendarEventInput] = []

    class FakeProvider:
        def create_event(self, event: CalendarEventInput) -> str:
            captured.append(event)
            return "evt-42"

        def update_event(self, event_id: str, event: CalendarEventInput) -> bool:
            captured.append(event)
            return True

    monkeypatch.setattr(calendar_apple, "_provider", lambda: FakeProvider())

    create_payload = {
        "title": "Sync",
        "start_iso": start_iso,
        "end_iso": end_iso,
        "calendar": "Calendar",
    }
    create_grant = store.request_approval("create_event", create_payload)
    out_create = calendar_apple.create_calendar_event.invoke(
        {**create_payload, "approval_token": create_grant.token}
    )
    assert "Created event 'Sync'" in out_create

    update_payload = {
        "event_id": "evt-42",
        "title": "Sync updated",
        "start_iso": start_iso,
        "end_iso": end_iso,
    }
    update_grant = store.request_approval("update_event", update_payload)
    out_update = calendar_apple.update_calendar_event.invoke(
        {**update_payload, "approval_token": update_grant.token}
    )
    assert "Updated event evt-42" in out_update
    assert len(captured) == 2
    for ev in captured:
        assert ev.start.tzinfo is not None and ev.start.utcoffset() is not None
        assert ev.end.tzinfo is not None and ev.end.utcoffset() is not None


@pytest.mark.parametrize(
    ("bad_start", "bad_end", "expected_fragment"),
    [
        ("2026-12-31T09:00:00", "2026-12-31T10:00:00Z", "timezone"),
        ("2026-12-31T09:00:00Z", "2026-12-31T10:00:00", "timezone"),
        ("2026-12-31", "2026-12-31T10:00:00Z", "timezone"),
        ("not-a-date", "2026-12-31T10:00:00Z", "invalid start_iso"),
        ("2026-12-31T09:00:00Z", "not-a-date", "invalid end_iso"),
        ("Z", "2026-12-31T10:00:00Z", "invalid start_iso"),
    ],
)
def test_create_and_update_reject_naive_or_malformed_iso(
    monkeypatch, bad_start: str, bad_end: str, expected_fragment: str
):
    from backend.tools import calendar_apple

    store = CalendarApprovalStore()
    monkeypatch.setattr(calendar_apple, "approval_store", store)
    called = False

    class FakeProvider:
        def create_event(self, event: CalendarEventInput) -> str:
            nonlocal called
            called = True
            return "evt-should-not-create"

        def update_event(self, event_id: str, event: CalendarEventInput) -> bool:
            nonlocal called
            called = True
            return True

    monkeypatch.setattr(calendar_apple, "_provider", lambda: FakeProvider())

    create_payload = {
        "title": "Sync",
        "start_iso": bad_start,
        "end_iso": bad_end,
        "calendar": "Calendar",
    }
    create_grant = store.request_approval("create_event", create_payload)
    out_create = calendar_apple.create_calendar_event.invoke(
        {**create_payload, "approval_token": create_grant.token}
    )
    assert expected_fragment in out_create.lower()

    update_payload = {
        "event_id": "evt-42",
        "title": "Sync updated",
        "start_iso": bad_start,
        "end_iso": bad_end,
    }
    update_grant = store.request_approval("update_event", update_payload)
    out_update = calendar_apple.update_calendar_event.invoke(
        {**update_payload, "approval_token": update_grant.token}
    )
    assert expected_fragment in out_update.lower()
    assert not called
