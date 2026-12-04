"""Atomic Redis sliding-window rate limiter using Lua and Sorted Sets."""

import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from redis.asyncio import Redis

SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now_ms = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])
local max_requests = tonumber(ARGV[3])
local member = ARGV[4]
local window_start = now_ms - window_ms

redis.call('ZREMRANGEBYSCORE', key, '-inf', window_start)
local current_count = redis.call('ZCARD', key)

if current_count < max_requests then
    redis.call('ZADD', key, now_ms, member)
    redis.call('PEXPIRE', key, window_ms)
    local remaining = max_requests - current_count - 1
    return {1, remaining, 0}
end

local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
local retry_after_ms = window_ms
if oldest[2] ~= nil then
    retry_after_ms = tonumber(oldest[2]) + window_ms - now_ms
    if retry_after_ms < 0 then
        retry_after_ms = 0
    end
end
local retry_after_sec = math.ceil(retry_after_ms / 1000)
if retry_after_sec < 1 then
    retry_after_sec = 1
end
return {0, 0, retry_after_sec}
"""


@dataclass(frozen=True)
class RateLimitRule:
    """Configured maximum requests allowed within a sliding window."""

    max_requests: int
    window_seconds: int


@dataclass(frozen=True)
class RateLimitResult:
    """Outcome of a single rate-limit evaluation."""

    allowed: bool
    limit: int
    remaining: int
    retry_after: int = 0

    def to_headers(self) -> dict[str, str]:
        """Build standard rate-limit HTTP response headers."""
        headers = {
            "X-RateLimit-Limit": str(self.limit),
            "X-RateLimit-Remaining": str(self.remaining),
        }
        if not self.allowed:
            headers["Retry-After"] = str(self.retry_after)
        return headers


class SlidingWindowRateLimiter:
    """Distributed sliding-window rate limiter backed by Redis Sorted Sets and Lua."""

    def __init__(
        self,
        redis_client: Redis,
        default_rule: RateLimitRule,
        route_rules: Mapping[str, RateLimitRule] | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.redis = redis_client
        self.default_rule = default_rule
        self.route_rules = dict(route_rules or {})
        self._clock = clock or time.time
        self._script = self.redis.register_script(SLIDING_WINDOW_LUA)

    def resolve_rule(self, route: str) -> tuple[str, RateLimitRule]:
        """Match the most specific configured route rule or fall back to default."""
        if route in self.route_rules:
            return route, self.route_rules[route]

        best_prefix = ""
        for prefix in self.route_rules:
            if route.startswith(prefix) and len(prefix) > len(best_prefix):
                best_prefix = prefix

        if best_prefix:
            return best_prefix, self.route_rules[best_prefix]
        return "default", self.default_rule

    async def check(self, client_id: str, route: str) -> RateLimitResult:
        """Atomically evaluate and record a request against the sliding window."""
        route_key, rule = self.resolve_rule(route)
        redis_key = f"ratelimit:{client_id}:{route_key}"

        now_ms = int(self._clock() * 1000)
        window_ms = rule.window_seconds * 1000
        member = f"{now_ms}:{uuid.uuid4().hex}"

        allowed_flag, remaining, retry_after = await self._script(
            keys=[redis_key],
            args=[now_ms, window_ms, rule.max_requests, member],
        )

        return RateLimitResult(
            allowed=bool(int(allowed_flag)),
            limit=rule.max_requests,
            remaining=int(remaining),
            retry_after=int(retry_after),
        )
