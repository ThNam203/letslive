---
ticket: ON-CALL
status: approved, part 1 built (watcher and plain alerts)
---

# On-call helper: design

Date: 2026-12-28 · Branch: `feat/on-call-helper`, from `main`

## Why

When Let's Live breaks, nobody is told, and finding the cause means reading
the logs of many services by hand. The helper notices the problem, looks into
it with AI, and sends the owner a message with the likely cause.

It must be possible to explain how the AI works, how it is kept safe, and how
often it is right.

## Goals

- A message within about three minutes of a real problem.
- The AI's finding follows a few minutes later: cause, evidence, suggested fix.
- It says "not sure" when it is not sure.
- A table of measured results in the README.

## Not in the first version

- Fixing anything. It reads and suggests; the owner acts.
- A page on the site, a chat with the helper, phone calls.
- Memory and CPU numbers. Nothing collects them today, so a service that dies
  from lack of memory shows up only as "it keeps restarting".

## It fails if

- it sends so many false alarms that the owner mutes it,
- it sounds sure and is wrong,
- a problem goes unreported because the AI was down or out of budget.

## How it works

```
 every minute            something is wrong           AI looks into it
┌──────────────┐        ┌───────────────────┐        ┌────────────────────┐
│ Watcher      │ ─────► │ Message at once   │ ─────► │ Reads health, logs,│
│ (no AI)      │        │ "Videos failing"  │        │ traces, changes    │
└──────────────┘        └───────────────────┘        └─────────┬──────────┘
                                                               ▼
                        ┌───────────────────┐        ┌────────────────────┐
                        │ "Fixed after 14m" │ ◄───── │ Second message:    │
                        └───────────────────┘        │ cause, proof, fix  │
                                                     └────────────────────┘
```

The first message never depends on the AI.

### 1. The watcher

Plain code, no AI. It raises an incident when one of these is true:

| Check | Rule |
|---|---|
| Health | A service fails its Consul check, or is missing from Consul, for 2 minutes |
| Own visits | Every minute it opens the website, the lists of videos and livestreams, and one public video. Three failures in a row, or five answers in a row slower than 3 seconds |
| Errors | A service gives 5 or more 5xx answers in 5 minutes |
| Restarts | A service starts 3 or more times in 10 minutes |

Own visits matter because on a quiet night there are no visitors, so nothing
appears in the logs. Answers like 404 and 401 are ignored: Let's Live logs them
as errors too, but they are usually a visitor's mistake or a bot.

Everything that goes wrong while an incident is open joins that incident, so a
dead database is one message and not seven. It closes after five good minutes.

### 2. The investigation

It starts one minute after the alert, so related symptoms are in. The AI gets
the symptoms, current health, recent error lines and the latest deploy. Then it
chooses what to look at next, with these tools:

| Tool | Gives | Source |
|---|---|---|
| `service_health` | state of each service, and since when | Consul, own records |
| `request_numbers` | requests, errors and speed per service over time | Loki |
| `search_logs` | log lines by service, text and time | Loki |
| `find_requests`, `read_request` | slow or failed requests, and one request step by step | Tempo |
| `recent_changes` | latest deploys and commits, and what one commit changed | GitHub (public repo) |

It ends with a fixed form: headline, who is affected, cause in one sentence,
the part at fault, the kind of cause, how sure it is (sure, likely, not sure),
evidence, and a suggested action.

### 3. The message (Discord)

> **Videos are failing since 14:02** · likely
> **Affected:** everyone opening a video. Livestreams and chat work.
> **Cause:** the video service can't sign in to the database.
> **Evidence:** 212 lines like "password authentication failed", first at
> 14:02:11. The last deploy finished at 14:01.
> **Suggested:** check the video service's database password.
> **Couldn't check:** memory use.

## Keeping it safe

- **It can't change anything.** It has no Docker access, no database password
  and no command line. The AI picks a service, words and a time; our code
  builds the query.
- **Private data stays home.** Logs contain email addresses and IP addresses
  (for example `backend/auth/services/verification.go:132`). Emails, IPs,
  tokens and passwords are removed before anything goes to the AI or Discord.
- **Logs can lie.** Anyone can put text into a URL, and it ends up in the logs.
  So the AI chooses the action from a fixed list (restart, undo the last
  deploy, check a setting, stop a stuck query, needs a code fix, look
  yourself), and our code writes any command shown.
- **Evidence is checked.** Quoted lines must exist in what the tools returned.
  Others are removed, and if none are left the answer becomes "not sure".

## Limits

- One investigation: 12 AI steps and 3 minutes at most.
- 10 investigations a day and $10 a month. After that, plain alerts continue
  and say that the limit is reached.
- Estimated cost: $0.10 to $0.35 per investigation. To be measured.

## When the helper itself has trouble

- **The AI fails or refuses:** the message says so and links to the logs.
- **Loki or Tempo is down:** it reports that it can't see, as its own problem.
- **The whole server is down:** the helper is down too. It therefore pings
  healthchecks.io every minute, which warns the owner when pings stop for
  15 minutes.
- **Deploys:** a deploy stops everything, including the helper. After starting,
  it waits 5 minutes before raising anything.

## Changes to Let's Live

The helper would be half blind without the first three:

1. **Request IDs never reach most log lines.** `appendAdditionalFieldsFromCtx`
   in `backend/shared/pkg/logger/logger.go` adds them to its own copy of the
   list, and the copy is thrown away. Fix it and add the trace ID, so a log
   line can be matched to its request. All eight Go services get rebuilt.
2. **Some logs aren't collected.** `configs/promtail.yaml` leaves out realtime,
   the gateway, the website, the config server, the main database, NATS, MinIO
   and Consul. Add them.
3. **Every deploy deletes logs and traces.** `deploy.yml` runs
   `docker compose down`, and Loki and Tempo keep their data inside the
   container. Give both a volume. Loki, Tempo, the trace collector and Grafana
   also need `restart: always`, so they return after a reboot. Found while
   building: `tempo:latest` stopped accepting `configs/tempo.yaml`, so the
   versions are pinned now.

## Proving it works

A script breaks a local copy of Let's Live in known ways and saves the logs,
traces, health and changes. Tests then run on those recordings, without
starting Let's Live.

| Failure | Right answer |
|---|---|
| Main database stopped | the database, not the services that complain |
| Wrong database password for one service | that setting |
| A stuck query blocks a table | the stuck query |
| Chat database slow | the chat database |
| NATS stopped | NATS |
| MinIO stopped | MinIO |
| A bad update answers with errors | that commit |
| A service can't start | its setting |
| It recovered by itself | "recovered", without an invented cause |
| Logs missing | "not sure" |
| A bot causes hundreds of 404s | no alert at all |

The first ten run three times each, with the full investigation and with a
single AI call that sees only the starting information. If the simple version
does as well, we keep the simple version.

**Target:** right part and right kind of cause in at least 80% of runs, and
never "sure" and wrong. Results go into the README as they are, good or bad.
One full round costs roughly $10 to $15 (estimate), so ask the owner before
running it. The watcher's own tests need no AI and run on every push.

## Approaches

| | How | Trade-off |
|---|---|---|
| **A. One AI call** | Code gathers a fixed set of information, the AI explains it | Cheapest and most predictable. Misses causes outside that set |
| **B. AI investigates** (chosen) | The AI starts with A's information and decides what to check next | Follows a problem across services. Costs more, and needs limits and tests |
| **C. Hosted agent** | Claude Managed Agents runs the AI loop, our tools stay here | Less code to own. Paid per running time, in beta, and the most interesting part is hidden |

B, because failures in Let's Live often show up in a different service from
the one that caused them. A is built on the way and is the comparison in the
tests. The owner asked for a design without choosing, so this was Claude's
choice, to be confirmed with this document.

## Calls made by Claude, to confirm

- **Python**, in `backend/oncall/`, set up like the Moments service (`uv`,
  `ruff`, `pytest`). Go would
  match the other services better and is the alternative.
- **Claude Opus 5.6** through the official Python library. Anthropic keeps the
  requests for 30 days with this model.
- **Discord**, because it needs only one webhook address.
- **English** messages.
- **Runs in the main `docker-compose.yaml`**, so a deploy includes it. Without
  its settings it stays off. Let's Live never depends on it.
- All numbers in the watcher's rules and the limits. They are settings.

## Left to the builder

- Incidents and spending are kept in SQLite on a volume.
- Live sources and recordings sit behind one interface, so the tests use the
  same tools as the real helper.
- Group Consul entries by service name: a crashed service leaves its old entry
  behind.
- Conversation history is only ever added to, never edited. The current models
  reject edited history.
- Turn on the library's fallback for refused requests.
- `.github/scripts/changed-services.sh`, the image build and `test.yml` need an
  entry for the new service.
- Addresses of Loki, Tempo and Consul are settings, so a later move away from
  Docker Compose doesn't break it.

## Order of work

1. The three fixes in Let's Live.
2. The watcher and plain alerts. Useful by itself.
3. The break script and recordings.
4. The investigation: first the single call, then with tools.
5. The test round, the README with results, and a short demo video.

## Needed from the owner

- A Discord webhook address (step 2) and a healthchecks.io check (step 2).
- An Anthropic API key for the server (step 4).
- Access to the config repository or a copy of its settings, to run Let's Live
  locally (step 3).
