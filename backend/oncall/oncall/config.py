"""Settings, read once from the environment."""

import os
from dataclasses import dataclass, field


def _env(name: str, default: str):
    return field(default_factory=lambda: os.environ.get(name, default))


def _number(name: str, default: float):
    return field(default_factory=lambda: float(os.environ.get(name) or default))


def _names(name: str):
    return field(default_factory=lambda: frozenset(os.environ.get(name, "").replace(",", " ").split()))


@dataclass(frozen=True)
class Settings:
    # Without a webhook the helper stays off.
    discord_webhook: str = _env("ONCALL_DISCORD_WEBHOOK", "")
    # Called after every round. The service behind it warns when the calls stop.
    heartbeat_url: str = _env("ONCALL_HEARTBEAT_URL", "")
    database: str = _env("ONCALL_DATABASE", "oncall.db")

    # The address visitors use, so problems in front of the server count too.
    site_url: str = _env("ONCALL_SITE_URL", "")
    gateway_url: str = _env("ONCALL_GATEWAY_URL", "http://envoy:8000")
    consul_url: str = _env("ONCALL_CONSUL_URL", "http://consul:8500")
    loki_url: str = _env("ONCALL_LOKI_URL", "http://loki:3100")

    # Services that are down on purpose.
    ignore: frozenset[str] = _names("ONCALL_IGNORE")

    # Times are in seconds.
    every: float = _number("ONCALL_EVERY", 60)
    quiet_start: float = _number("ONCALL_QUIET_START", 300)
    unhealthy_for: float = _number("ONCALL_UNHEALTHY_FOR", 120)
    failed_visits: float = _number("ONCALL_FAILED_VISITS", 3)
    slow_after: float = _number("ONCALL_SLOW_AFTER", 3)
    slow_visits: float = _number("ONCALL_SLOW_VISITS", 5)
    server_errors: float = _number("ONCALL_SERVER_ERRORS", 5)
    starts: float = _number("ONCALL_STARTS", 3)
    # Rounds without an answer from Consul or Loki.
    blind_rounds: float = _number("ONCALL_BLIND_ROUNDS", 3)
    close_after: float = _number("ONCALL_CLOSE_AFTER", 300)
