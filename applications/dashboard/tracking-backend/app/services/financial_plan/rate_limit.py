"""Per-user Redis rate limiting for the compute-heavy plan endpoints.

Counter key ``fp:rl:{bucket}:{user_id}``: ``INCR`` then ``EXPIRE 60`` on the
first hit of a window. Redis being unreachable is NOT tolerated (fail CLOSED
-> 503), matching the auth blacklist stance. Over the limit -> 429 with a
``Retry-After`` header. Only ids/counters are logged.
"""

from __future__ import annotations

import redis.asyncio as aioredis

from app.core.logging import get_logger
from app.database import redis as redis_module

from .errors import FpError

_log = get_logger("fp.rate_limit")

WINDOW_SECONDS = 60

# Atomic INCR + EXPIRE in one server-side step. A key that somehow has no TTL
# (TTL == -1, e.g. from an older non-atomic writer) is re-armed, so a crash can
# never leave a permanent 429.
_INCR_WITH_TTL = """
local c = redis.call('INCR', KEYS[1])
if c == 1 or redis.call('TTL', KEYS[1]) < 0 then
  redis.call('EXPIRE', KEYS[1], ARGV[1])
end
return c
"""
KEY_PREFIX = "fp:rl:"


async def enforce_rate_limit(user_id: str, bucket: str, limit: int) -> None:
    key = f"{KEY_PREFIX}{bucket}:{user_id}"
    try:
        client = await redis_module.get_redis()
        count = int(await client.eval(_INCR_WITH_TTL, 1, key, WINDOW_SECONDS))
    except aioredis.RedisError as exc:
        _log.error("Redis unavailable during fp rate-limit check", bucket=bucket, error=type(exc).__name__)
        raise FpError(503, "Rate limiting service temporarily unavailable") from exc

    if count > limit:
        _log.warning("fp rate limit exceeded", bucket=bucket, limit=limit)
        raise FpError(
            429,
            "Too many requests - please retry shortly",
            headers={"Retry-After": str(WINDOW_SECONDS)},
        )
