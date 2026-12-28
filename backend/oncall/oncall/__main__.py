"""python -m oncall"""

import logging
import signal
import threading
import time

import httpx

from oncall.checks import Checks
from oncall.config import Settings
from oncall.discord import Discord, render
from oncall.incidents import Incidents
from oncall.sources import Sources

log = logging.getLogger("oncall")


class Helper:
    def __init__(self, settings: Settings, client: httpx.Client, started: float):
        self.settings = settings
        self.client = client
        self.started = started
        self.incidents = Incidents(settings.database, settings.close_after)
        self.checks = Checks(settings, Sources(settings, client), self.incidents.known())
        self.discord = Discord(settings.discord_webhook, client)

    def run_once(self, now: float) -> None:
        symptoms = self.checks.run(now)
        self.incidents.remember(self.checks.known)
        # After a deploy everything starts at once and fails for a moment.
        if now - self.started >= self.settings.quiet_start:
            self.incidents.update(symptoms, now)
        for event in self.incidents.pending():
            if not self.discord.send(render(event)):
                break
            self.incidents.sent(event.id, now)
        self._heartbeat()

    def _heartbeat(self) -> None:
        """Last, so it also stops when the helper itself is broken."""
        if not self.settings.heartbeat_url:
            return
        try:
            self.client.get(self.settings.heartbeat_url)
        except httpx.HTTPError as e:
            log.warning("the heartbeat didn't get through (%s)", type(e).__name__)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # It logs every address, and the one of the webhook is a secret.
    logging.getLogger("httpx").setLevel(logging.WARNING)

    stop = threading.Event()
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: stop.set())

    settings = Settings()
    if not settings.discord_webhook:
        # Exiting would make Docker start it again and again.
        log.info("ONCALL_DISCORD_WEBHOOK is empty, so the on-call helper stays off")
        stop.wait()
        return

    log.info("watching LetsLive every %.0f seconds", settings.every)
    with httpx.Client(timeout=10, headers={"User-Agent": "letslive-oncall"}) as client:
        helper = Helper(settings, client, time.time())
        while not stop.is_set():
            begin = time.monotonic()
            try:
                helper.run_once(time.time())
            except Exception:
                log.exception("this round failed")
            stop.wait(max(1, settings.every - (time.monotonic() - begin)))


if __name__ == "__main__":
    main()
