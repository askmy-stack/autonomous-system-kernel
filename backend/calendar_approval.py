"""Approval guardrails for calendar mutations.

Tokens are bound to an explicit event payload hash so a blank
``POST /calendar/approve`` (or a token issued for a different event)
cannot authorize an arbitrary create/update.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


def hash_event_payload(event_payload: Mapping[str, Any]) -> str:
    """Return a stable SHA-256 digest for the approved event payload.

    Empty payloads are rejected. Keys are sorted so equivalent events hash
    identically regardless of insertion order.
    """
    if not event_payload:
        raise ValueError("event payload is required for calendar approval")
    canonical = json.dumps(event_payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass
class ApprovalGrant:
    token: str
    action: str
    event_hash: str
    expires_at: float


class CalendarApprovalStore:
    """In-memory approval tokens for calendar write operations."""

    def __init__(self, ttl_seconds: int = 300) -> None:
        self.ttl_seconds = ttl_seconds
        self._grants: dict[str, ApprovalGrant] = {}

    def request_approval(self, action: str, event_payload: Mapping[str, Any]) -> ApprovalGrant:
        self._purge_expired()
        event_hash = hash_event_payload(event_payload)
        token = secrets.token_urlsafe(16)
        grant = ApprovalGrant(
            token=token,
            action=action,
            event_hash=event_hash,
            expires_at=time.time() + self.ttl_seconds,
        )
        self._grants[token] = grant
        return grant

    def consume(self, token: str, action: str, event_payload: Mapping[str, Any]) -> bool:
        self._purge_expired()
        grant = self._grants.get(token)
        if not grant or grant.action != action:
            return False
        if grant.expires_at < time.time():
            self._grants.pop(token, None)
            return False
        try:
            incoming_hash = hash_event_payload(event_payload)
        except ValueError:
            return False
        if not secrets.compare_digest(grant.event_hash, incoming_hash):
            return False
        self._grants.pop(token, None)
        return True

    def is_valid(self, token: str, action: str, event_payload: Mapping[str, Any]) -> bool:
        self._purge_expired()
        grant = self._grants.get(token)
        if not (grant and grant.action == action and grant.expires_at >= time.time()):
            return False
        try:
            incoming_hash = hash_event_payload(event_payload)
        except ValueError:
            return False
        return secrets.compare_digest(grant.event_hash, incoming_hash)

    def _purge_expired(self) -> None:
        now = time.time()
        expired = [k for k, g in self._grants.items() if g.expires_at < now]
        for key in expired:
            self._grants.pop(key, None)


approval_store = CalendarApprovalStore()
