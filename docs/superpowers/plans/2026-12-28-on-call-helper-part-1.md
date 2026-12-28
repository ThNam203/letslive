# On-call helper, part 1: usable logs and plain alerts

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let's Live tells its owner on Discord when something breaks, and its logs are complete enough for the AI in part 2.

**Architecture:** Three fixes in Let's Live (logger, log collection, storage), then a small Python service in `backend/oncall` that checks Let's Live every minute, turns problems into incidents and sends messages. No AI in this part.

**Tech Stack:** Go 1.26 and zap (fixes); Python 3.11+, httpx, SQLite, pytest, ruff, uv (service); Docker Compose.

**Spec:** `docs/superpowers/specs/2026-12-28-on-call-helper-design.md`

Part 2 (recordings, the AI investigation, measured results) gets its own plan once part 1 runs.

## Global Constraints

- The helper only reads: GET requests to Consul, Loki and the site. No Docker socket, no database passwords.
- Emails, IP addresses, tokens and passwords are removed before anything leaves the server.
- Let's Live never depends on the helper. Without a Discord webhook the helper stays off.
- Rules, all of them settings: health 2 minutes; own visits 3 failures in a row, or 5 in a row slower than 3 seconds; 5 or more 5xx in 5 minutes; 3 or more starts in 10 minutes; close after 5 good minutes; 5 quiet minutes after starting.
- Answers below 500 are never a problem by themselves.
- Nothing is pushed or deployed without the owner's yes.

## Review Focus

- Loki or Consul doesn't answer: one "I can't see" incident, no crash, no false "all fixed".
- Discord is down or limits messages: the alert is sent on a later round, not lost.
- The helper restarts during an incident: no second alert for it, and it still closes.
- There is no public video: the video check is skipped, not failed.
- A service was removed on purpose: `ONCALL_IGNORE` silences it.

---

### Task 1: Log lines carry the request ID and trace ID

**Files:** modify `backend/shared/pkg/logger/logger.go`, `backend/shared/middlewares/logging.go`, `backend/transcode/webserver/logging.go`, `backend/auth/gateway/utils.go`, `backend/transcode/gateway/utils.go`; test `backend/shared/pkg/logger/logger_test.go`, `backend/shared/middlewares/logging_test.go`, `backend/{auth,transcode}/gateway/utils_test.go`.

**Produces:** every log line made during a request has the JSON fields `requestId` and `traceId`, once each.

- [x] Tests: the ID is on `Errorw` and `Errorf` lines; `Errorf` text gets no extra words; a line without a request has neither field; a `nil` context doesn't crash; the access log has one `requestId` and takes `traceId` from the gateway's `traceparent`; `SetRequestIDHeader` forwards the ID it was given.
- [x] Run them, see them fail.
- [x] Replace `appendAdditionalFieldsFromCtx` with `fromContext(ctx) *zap.SugaredLogger`, which uses `Logger.With(...)`. Adding to the arguments would break the `...f` functions, where they fill in the text. Drop `isOddContext`: it never reached a log and would now be on most lines.
- [x] The access log reads the trace from the request headers, because the span starts further inside.
- [x] All nine Go suites pass. Commit.

### Task 2: Collect all logs and keep them

**Files:** modify `configs/promtail.yaml`, `docker-compose.yaml`, `docker-compose-dev.yaml`.

- [x] Promtail follows only the named `letslive-*` containers, chosen with a Docker filter. A relabel rule isn't enough: Promtail sends the lines of dropped containers anyway, without a name. Loki, Promtail, Tempo, Grafana and the trace collector stay out.
- [x] Pin Tempo, Loki, Promtail and the collector. `tempo:latest` (2.10.3 here) refuses `configs/tempo.yaml` and stops at start; 2.8.1 works.
- [x] Volumes on folders the images own, or they can't write: `loki_data` on `/loki`, `tempo_data` on `/var/tempo`. `restart: always` for Loki, Tempo, the collector and Grafana. Traces are kept 48 hours, like logs.
- [x] Check with real containers under a separate project name: write a line, remove and recreate Loki, find the line again. Both images must be able to write to their new volume. Commit.

### Task 3: The checks

**Files:** create `backend/oncall/pyproject.toml`, `oncall/config.py`, `oncall/sources.py`, `oncall/checks.py`, `tests/test_checks.py`.

**Produces:**
- `Settings` (from `ONCALL_*` variables)
- `Sources` with `health() -> dict[str, Health(ok, detail)]`, `server_errors() -> dict[str, int]`, `starts() -> dict[str, int]`, `visit(name) -> Visit(ok, seconds, detail)`, or `None` when there is nothing to open; each raises `SourceDown` when it can't answer
- `Checks(settings, sources, known).run(now) -> list[Symptom]`, `Symptom(key, part, text)`; `key` is stable while the same problem lasts

- [x] Tests, one for each rule in Global Constraints, just below and at the limit; 404s never count; a missing service counts only if it was seen before; `SourceDown` gives the symptom `blind:<source>`.
- [x] Implement, pass, commit.

### Task 4: Incidents

**Files:** create `oncall/incidents.py`, `tests/test_incidents.py`.

**Produces:** `Incidents(path)` with `update(symptoms, now)`, `pending() -> list[Event]` and `sent(event.id, now)`. An event is `opened`, `grew` or `closed` and stays pending until it is marked as sent.

- [x] Tests: seven symptoms make one incident; a new symptom joins it; it closes after five good minutes and not while a source is blind; a restart keeps it; an event that wasn't sent comes back.
- [x] Implement with SQLite, pass, commit.

### Task 5: Messages and the loop

**Files:** create `oncall/redact.py`, `oncall/discord.py`, `oncall/__main__.py`, `tests/test_redact.py`, `tests/test_messages.py`, `tests/test_loop.py`.

**Produces:** `redact(text) -> str`; `render(event) -> dict`; `run_once(now)`.

- [x] Tests: emails, IPv4 and IPv6, bearer tokens, JWTs and `password=` values are removed, while times, versions and IDs stay; Discord mentions can't fire; a failed send is retried; nothing is raised in the first five minutes; healthchecks.io is pinged on every round, including rounds with problems.
- [x] Implement, pass, commit.

### Task 6: Run it with Let's Live

**Files:** create `backend/oncall/Dockerfile`, `backend/oncall/README.md`; modify both compose files, `example.env`, `.github/workflows/{build-and-publish-images,deploy,test}.yml`, `.github/scripts/changed-services.sh`.

- [x] Real Loki, Promtail and Consul, with a stand-in for Discord: stop a service and see one alert, start it and see it close.
- [x] `changed-services.sh` prints `oncall` when only that folder changes, and still nothing else.
- [x] README: what it does, settings, how to try it. Commit.
