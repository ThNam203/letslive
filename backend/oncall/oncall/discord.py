"""Messages to the owner."""

import logging
from datetime import UTC, datetime

import httpx

from oncall.incidents import Event
from oncall.redact import redact

log = logging.getLogger(__name__)

TITLES = {
    "opened": (0xE53935, "🔴 Problem: {parts}"),
    "grew": (0xFB8C00, "🟠 Also broken now: {parts}"),
    "closed": (0x43A047, "🟢 Working again after {time}: {parts}"),
}


def render(event: Event) -> dict:
    color, title = TITLES[event.kind]
    title = title.format(
        parts=", ".join(dict.fromkeys(s.part for s in event.symptoms)),
        time=_duration((event.ended or event.at) - event.started),
    )
    lines = "\n".join(f"• {redact(s.text)}" for s in event.symptoms)
    if event.kind == "closed":
        lines = "What was wrong:\n" + lines
    return {
        "embeds": [
            {
                "title": _short(redact(title), 256),
                "description": _short(lines, 4096),
                "color": color,
                "timestamp": datetime.fromtimestamp(event.at, UTC).isoformat(),
            }
        ],
        "allowed_mentions": {"parse": []},
    }


def _duration(seconds: float) -> str:
    hours, minutes = divmod(max(1, round(seconds / 60)), 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"


def _short(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


class Discord:
    def __init__(self, webhook: str, client: httpx.Client):
        self._webhook = webhook
        self._client = client

    def send(self, message: dict) -> bool:
        """False if it should be tried again on a later round. The address is
        a secret, so it never goes into the log."""
        try:
            status = self._client.post(self._webhook, json=message).status_code
        except httpx.HTTPError as e:
            log.warning("Discord can't be reached (%s), trying again later", type(e).__name__)
            return False
        if status == 400:
            log.error("Discord refused a message for good, skipping it: %s", message["embeds"])
            return True
        if status >= 300:
            log.warning("Discord answered %s, trying again later", status)
            return False
        return True
