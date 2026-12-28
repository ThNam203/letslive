"""Turns symptoms into incidents, and remembers them across restarts."""

import json
import sqlite3
from dataclasses import asdict, dataclass

from oncall.checks import Symptom

TABLES = """
CREATE TABLE IF NOT EXISTS services (name TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS incidents (id INTEGER PRIMARY KEY, started REAL NOT NULL, good_since REAL, closed REAL);
CREATE TABLE IF NOT EXISTS symptoms (
    incident INTEGER NOT NULL REFERENCES incidents, key TEXT NOT NULL, part TEXT NOT NULL, text TEXT NOT NULL,
    PRIMARY KEY (incident, key)
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, incident INTEGER NOT NULL REFERENCES incidents, kind TEXT NOT NULL, at REAL NOT NULL,
    symptoms TEXT NOT NULL, sent REAL
);
"""


@dataclass(frozen=True)
class Event:
    id: int
    kind: str  # opened, grew or closed
    at: float
    started: float  # of the incident
    ended: float | None  # when everything was good again
    symptoms: tuple[Symptom, ...]  # the new ones, or all of them when it closed


class Incidents:
    def __init__(self, path: str, close_after: float = 300):
        self._close_after = close_after
        self._db = sqlite3.connect(path)
        self._db.executescript(TABLES)
        # Nobody watched while the helper was off, so "good since" starts again.
        with self._db:
            self._db.execute("UPDATE incidents SET good_since = NULL WHERE closed IS NULL")

    def update(self, symptoms: list[Symptom], now: float) -> None:
        """Takes in what is wrong right now. At most one incident is open, and
        everything that goes wrong meanwhile belongs to it."""
        with self._db:
            row = self._db.execute("SELECT id, good_since FROM incidents WHERE closed IS NULL").fetchone()
            if symptoms:
                self._bad(row[0] if row else None, symptoms, now)
            elif row:
                self._good(*row, now)

    def _bad(self, incident: int | None, symptoms: list[Symptom], now: float) -> None:
        kind = "grew"
        if incident is None:
            kind = "opened"
            incident = self._db.execute("INSERT INTO incidents (started) VALUES (?)", (now,)).lastrowid
        self._db.execute("UPDATE incidents SET good_since = NULL WHERE id = ?", (incident,))
        known = {
            key for (key,) in self._db.execute("SELECT key FROM symptoms WHERE incident = ?", (incident,))
        }
        if new := [s for s in symptoms if s.key not in known]:
            self._db.executemany(
                "INSERT INTO symptoms VALUES (?, ?, ?, ?)", [(incident, s.key, s.part, s.text) for s in new]
            )
            self._add_event(incident, kind, now, new)

    def _good(self, incident: int, since: float | None, now: float) -> None:
        if since is None:
            self._db.execute("UPDATE incidents SET good_since = ? WHERE id = ?", (now, incident))
        elif now - since >= self._close_after:
            self._db.execute("UPDATE incidents SET closed = ? WHERE id = ?", (now, incident))
            rows = self._db.execute(
                "SELECT key, part, text FROM symptoms WHERE incident = ? ORDER BY rowid", (incident,)
            )
            self._add_event(incident, "closed", now, [Symptom(*row) for row in rows])

    def _add_event(self, incident: int, kind: str, now: float, symptoms: list[Symptom]) -> None:
        self._db.execute(
            "INSERT INTO events (incident, kind, at, symptoms) VALUES (?, ?, ?, ?)",
            (incident, kind, now, json.dumps([asdict(s) for s in symptoms])),
        )

    def pending(self) -> list[Event]:
        """Events nobody has been told about yet, oldest first."""
        rows = self._db.execute(
            """SELECT e.id, e.kind, e.at, i.started, i.good_since, e.symptoms
               FROM events e JOIN incidents i ON i.id = e.incident WHERE e.sent IS NULL ORDER BY e.id"""
        )
        return [
            Event(
                id=id,
                kind=kind,
                at=at,
                started=started,
                ended=ended if kind == "closed" else None,
                symptoms=tuple(Symptom(**s) for s in json.loads(symptoms)),
            )
            for id, kind, at, started, ended, symptoms in rows
        ]

    def sent(self, event_id: int, now: float) -> None:
        with self._db:
            self._db.execute("UPDATE events SET sent = ? WHERE id = ?", (now, event_id))

    def known(self) -> set[str]:
        """Every service ever seen."""
        return {name for (name,) in self._db.execute("SELECT name FROM services")}

    def remember(self, services: set[str]) -> None:
        with self._db:
            self._db.executemany("INSERT OR IGNORE INTO services VALUES (?)", [(name,) for name in services])
