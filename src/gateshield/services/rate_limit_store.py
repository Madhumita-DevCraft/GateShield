"""Persistent rate-limit policy configuration store."""

import json
from pathlib import Path

from pydantic import BaseModel, Field

from gateshield.services.rate_limiter import RateLimitRule


class RateLimitRuleSchema(BaseModel):
    """Serializable rate-limit rule schema."""

    max_requests: int = Field(ge=1)
    window_seconds: int = Field(ge=1)

    def to_rule(self) -> RateLimitRule:
        """Convert schema to domain RateLimitRule."""
        return RateLimitRule(
            max_requests=self.max_requests,
            window_seconds=self.window_seconds,
        )


class RateLimitPolicyConfig(BaseModel):
    """Full persisted rate-limit configuration."""

    default_rule: RateLimitRuleSchema
    routes: dict[str, RateLimitRuleSchema] = Field(default_factory=dict)


class RateLimitPolicyStore:
    """Loads, updates, and persists rate-limit rules to a JSON config file."""

    def __init__(
        self,
        default_rule: RateLimitRule,
        route_rules: dict[str, RateLimitRule] | None = None,
        config_path: str | Path | None = None,
    ) -> None:
        self._path = Path(config_path) if config_path else None
        self._config = RateLimitPolicyConfig(
            default_rule=RateLimitRuleSchema(
                max_requests=default_rule.max_requests,
                window_seconds=default_rule.window_seconds,
            ),
            routes={
                route: RateLimitRuleSchema(
                    max_requests=rule.max_requests,
                    window_seconds=rule.window_seconds,
                )
                for route, rule in (route_rules or {}).items()
            },
        )
        if self._path is not None and self._path.exists():
            self.load()

    def load(self) -> None:
        """Load persisted policies from disk if the file exists."""
        if self._path is None or not self._path.exists():
            return
        raw = self._path.read_text(encoding="utf-8")
        self._config = RateLimitPolicyConfig.model_validate_json(raw)

    def save(self) -> None:
        """Persist current policies to disk when a config path is configured."""
        if self._path is None:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps(self._config.model_dump(), indent=2),
            encoding="utf-8",
        )

    def get_default_rule(self) -> RateLimitRule:
        """Return the current default rate-limit rule."""
        return self._config.default_rule.to_rule()

    def get_route_rules(self) -> dict[str, RateLimitRule]:
        """Return all route-specific rate-limit rules."""
        return {route: schema.to_rule() for route, schema in self._config.routes.items()}

    def set_route_rule(self, route: str, max_requests: int, window_seconds: int) -> None:
        """Add or update a route-specific rule and persist it."""
        self._config.routes[route] = RateLimitRuleSchema(
            max_requests=max_requests,
            window_seconds=window_seconds,
        )
        self.save()
