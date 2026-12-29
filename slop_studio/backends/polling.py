"""Wait policy shared by single-backend and mixed check_next_job calls."""

import asyncio
from collections.abc import Callable, Coroutine
from time import monotonic
from typing import Any

DEFAULT_POLL_INTERVAL = 3  # seconds between polls (FR16)
MAX_POLL_DURATION = 45  # maximum total polling time in seconds (FR16)

Poll = Callable[[], Coroutine[Any, Any, dict]]


def build_batch_result(completed: list[dict], failed: list[dict], remaining: list[str]) -> dict:
    """Build the response dict for check_next_job."""
    return {
        "status": "completed",
        "completed": completed,
        "failed": failed,
        "remaining": list(remaining),
    }


async def poll_until_ready(poll: Poll, wait: int) -> dict:
    """Take one snapshot per cycle. Stop as soon as any job settles or a backend errors."""
    deadline = monotonic() + min(wait, MAX_POLL_DURATION)
    while True:
        result = await poll()
        if wait <= 0 or result["status"] == "error" or result["completed"] or result["failed"]:
            return result
        remaining = deadline - monotonic()
        if remaining <= 0:
            return {**result, "status": "waiting"}
        await asyncio.sleep(min(DEFAULT_POLL_INTERVAL, remaining))
