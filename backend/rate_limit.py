"""Rate limiting helpers for expensive ASK chat endpoints."""

from __future__ import annotations

import os

from slowapi import Limiter
from slowapi.util import get_remote_address


def _limit(env_name: str, default: str) -> str:
    return os.environ.get(env_name, default).strip() or default


def chat_stream_rate_limit(*_args, **_kwargs) -> str:
    return _limit("ASK_RATE_LIMIT_CHAT_STREAM", "30/minute")


def voice_chat_rate_limit(*_args, **_kwargs) -> str:
    return _limit("ASK_RATE_LIMIT_VOICE_CHAT", "20/minute")


limiter = Limiter(key_func=get_remote_address, headers_enabled=True)
