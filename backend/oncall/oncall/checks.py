"""Decides what counts as a problem. No AI here."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from oncall.config import Settings
from oncall.sources import SourceDown, Sources

# page: (the part of LetsLive behind it, its name in a message)
PAGES = {
    "website": ("website", "The website"),
    "video list": ("vod", "The list of videos"),
    "livestream list": ("livestream", "The list of livestreams"),
    "a video": ("vod", "A video"),
}
BLIND = {
    "consul": "Consul doesn't answer, so I can't see which services work",
    "loki": "Loki doesn't answer, so I can't see errors and restarts",
}


@dataclass(frozen=True)
class Symptom:
    key: str  # stays the same while the same thing is wrong
    part: str  # the part of LetsLive it belongs to
    text: str


class Checks:
    def __init__(self, settings: Settings, sources: Sources, known: set[str]):
        self._settings = settings
        self._sources = sources
        self.known = known  # every service ever seen, so a missing one is noticed
        self._bad_since: dict[str, float] = {}
        self._failed: Counter[str] = Counter()  # visits in a row
        self._slow: Counter[str] = Counter()
        self._silent: Counter[str] = Counter()  # rounds in a row without an answer
        self._last: dict[str, list[Symptom]] = {}

    def run(self, now: float) -> list[Symptom]:
        """Everything that is wrong right now. Call it once a round."""
        return [
            *self._ask("consul", lambda: self._health(now)),
            *self._ask("loki", self._logs),
            *self._visits(),
        ]

    def _ask(self, source: str, check: Callable[[], list[Symptom]]) -> list[Symptom]:
        """While a source is silent its last symptoms stay, or silence would
        look like a repair."""
        try:
            self._last[source] = check()
        except SourceDown as e:
            self._silent[source] += 1
            found = self._last.get(source, [])
            if self._silent[source] >= self._settings.blind_rounds:
                found = [*found, Symptom(f"blind:{source}", source, f"{BLIND[source]}: {e}")]
            return found
        self._silent[source] = 0
        return self._last[source]

    def _health(self, now: float) -> list[Symptom]:
        health = self._sources.health()
        self.known |= health.keys()
        found = []
        for name in sorted(self.known - self._settings.ignore):
            state = health.get(name)
            if state and state.ok:
                self._bad_since.pop(name, None)
                continue
            if now - self._bad_since.setdefault(name, now) < self._settings.unhealthy_for:
                continue
            if state is None:
                text = f"{name} is gone: it stopped or never came back"
            else:
                text = f"{name} fails its health check" + (f": {state.detail}" if state.detail else "")
            found.append(Symptom(f"health:{name}", name, text))
        return found

    def _logs(self) -> list[Symptom]:
        errors, starts, ignore = self._sources.server_errors(), self._sources.starts(), self._settings.ignore
        return [
            Symptom(f"errors:{name}", name, f"{name} answered {n} requests with a server error in 5 minutes")
            for name, n in sorted(errors.items())
            if n >= self._settings.server_errors and name not in ignore
        ] + [
            Symptom(
                f"restarts:{name}",
                name,
                f"{name} started {n} times in 10 minutes, so it probably keeps crashing",
            )
            for name, n in sorted(starts.items())
            if n >= self._settings.starts and name not in ignore
        ]

    def _visits(self) -> list[Symptom]:
        found = []
        for page, (part, title) in PAGES.items():
            if part in self._settings.ignore:
                continue
            visit = self._sources.visit(page)
            failed = visit is not None and not visit.ok
            slow = visit is not None and visit.ok and visit.seconds > self._settings.slow_after
            self._failed[page] = self._failed[page] + 1 if failed else 0
            self._slow[page] = self._slow[page] + 1 if slow else 0
            if self._failed[page] >= self._settings.failed_visits:
                found.append(Symptom(f"visit:{page}", part, f"{title} doesn't open: {visit.detail}"))
            if self._slow[page] >= self._settings.slow_visits:
                found.append(Symptom(f"slow:{page}", part, f"{title} is slow: {visit.seconds:.1f} seconds"))
        return found
