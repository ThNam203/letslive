---
ticket: EVENTS
status: waiting for approval
---

# Event stream, steps 0 and 1: design

Date: 2026-12-28 · Branch: `feat/event-stream`, from `main`

## Why

`backend/shared/pkg/eventbus` can send and read events through NATS JetStream,
but no service uses it (C10 in `docs/ISSUES.md`). Services call each other over
HTTP, so work is lost when the other side is down. The owner wants to use the
stream where it makes sense, starting with its safety and one feature:
followers are told when someone goes live. Today nothing tells them.

## The whole plan

An event belongs in the stream only if something already happened, another
service must react, and nobody is waiting for the answer.

| Step | Events | Result |
|---|---|---|
| **0** | none | The stream is safe to use |
| **1** | `livestream.started` | Followers are told that someone is live |
| 2 | `livestream.ended`, `transcode.finished` | A finished stream always becomes a video |
| 3 | `vod.ready`, `vod.transcode_failed`, `vod.deleted`, `notification.requested`, `user.updated` | Owner is told, files are removed, comment notifications survive an outage, DMs show new names |
| 4 | `finance.payment_completed`, `finance.purchase_paid` | Top-up notification, purchases that hand over or refund |

This document covers steps 0 and 1. Each later step gets its own design.

## Goals

- Followers get a notification, and a push if they are offline, within seconds.
- If the user service is down, it catches up when it returns.
- A failing event is retried a few times, then set aside with its error.
- NATS being down never stops anyone from streaming.

## Not in this version

- Steps 2 to 4.
- Turning go-live notifications off per channel. No notification has a setting
  today. Likely the first thing users will ask for.
- Translated texts. All stored notifications are English today.
- Replaying set-aside events with a command. A late "X is live" is useless, so
  this comes with step 3, where replaying matters.
- A Discord alert for set-aside events. It needs a new check in the on-call
  helper, which is on another branch. Until then it is an error line in the log.

## It fails if

- a follower gets the same notification twice, or one for an old stream,
- a streamer with a bad connection spams all followers,
- going live gets slower or stops working because of events.

## Step 0: make the stream safe

All in `backend/shared/pkg/eventbus`.

| Problem today | Change |
|---|---|
| A failing event is retried at once, forever | 5 tries, waiting 5 s, 30 s, 2 min and 10 min in between |
| After that there is nowhere to go | It is saved to the dead letter queue `letslive.dlq` |
| Unreadable events are logged and thrown away | Straight to the dead letter queue, original bytes included |
| A new reader starts with all of history | It starts with new events. After that it keeps its place, also while it is down |
| Events are kept forever | 7 days. Dead letter queue: 30 days |
| Work longer than 30 s is delivered a second time | The reader reports "still working", and takes one event at a time |
| A panic in a handler stops the service | It counts as a failed try |
| If a reader can't start, it logs one line and never reads | It keeps trying |
| Events can't be followed in logs and traces | Trace ID and request ID travel with the event |

**Dead letter queue.** One stream for all topics. Each entry holds the event,
its topic, the service that failed, the error, the number of tries and the
time. The original is marked as done only after the entry is saved. A handler
can also say "retrying won't help", which skips the remaining tries.

**Cleaning up.** Nine event definitions that nothing needs are deleted:
`livestream.updated`, `user.created`, `user.unfollowed`, `vod.created`,
`finance.payment_failed`, `finance.donation_sent` and the three `transcode.*`
events. One of those carries the secret stream key. Only the streams in use are
created: `letslive.livestream` and `letslive.dlq`.

## Step 1: tell followers

```
 streamer connects
        │
 ┌──────▼───────┐  livestream.started   ┌──────────────┐
 │ livestream   │ ────────────────────► │ user service │
 │ saves stream │     (kept 7 days)     └──────┬───────┘
 └──────────────┘                              │ one database statement
                                               ▼
                                   a notification per follower
                                      │                  │
                                 open browsers     push, if offline
```

**Sending.** After the stream is saved, the livestream service sends the event
in the background and gives up after 10 seconds. A failure is logged and the
stream goes on. The service also starts without NATS, or without `nats.url`.
The event gets one new field: `visibility`.

**Reading.** The user service:

1. ignores the event if the stream isn't public, or started over 30 minutes ago,
2. adds a notification for every follower with an active account, in one
   statement, leaving out followers who got one for this streamer in the last
   30 minutes,
3. sends the new notifications to open browsers and as pushes.

The 30-minute rule in step 2 covers three cases at once: the same event arriving
twice, a retry after a crash, and a streamer who reconnects (each connection
creates a new livestream). To make it possible, `reference_id` holds the
streamer's ID. No new table is needed.

**The notification**

> **jane is live**
> Ranked games until I win
> → opens `/users/<id>`

Type `livestream_started`. The website and the mobile app already open that
address, so neither needs a change.

**Pushes get their own queue.** The current one holds 256 and drops the rest.
A streamer with 1,000 offline followers would lose most pushes, and other
people's DM pushes with them. The new queue waits when it is full. Pushes stay
best effort: a restart in the middle loses the remaining ones, but the
notification itself is saved.

## Approaches

| | How | Trade-off |
|---|---|---|
| **A. One event, the user service finds the followers** (chosen) | As above | The service that owns followers does the work. All followers succeed or fail together, which one statement makes safe |
| **B. Direct HTTP call** | Livestream calls the user service, like comments do today | Least code. Lost whenever the user service is down or restarting |
| **C. One event per follower** | Livestream sends a `notification.requested` for each | Each follower is retried separately. 10,000 followers mean 10,000 events, and livestream must know who follows whom |

**Saving the event together with the stream** in one database transaction would
close the last gap: a crash in the moment between the two loses the event. It
costs a table and a sender in the background. Not worth it for a go-live
message. Step 2 needs it and will add it.

## Proving it works

Against a real NATS and a real Postgres. Like the existing tests, they are
skipped when none is running.

- A handler that always fails: 5 tries, then one dead letter with the error.
- An unreadable event ends up in the dead letter queue, and the next one is read.
- The dead letter queue can't be written: the event isn't lost.
- Work longer than 30 seconds is done once.
- The user service is stopped, someone goes live, it starts: followers are told.
- The same event twice, and a reconnect after 5 minutes: one notification.
- A private stream and a stream from an hour ago: none.
- NATS is stopped: going live works and isn't slower.
- 1,000 offline followers: 1,000 pushes to a stand-in for Firebase, and a DM
  push sent meanwhile arrives too.

## Going live with it

1. Add `nats.url` to `deploy/base/apps/livestream/config.yaml` for production
   and staging, and to `livestream_service-dev.yml` in the `letslive-configs`
   repository for local development. Without it the service runs but sends
   nothing.
2. Deploy the user service first, so its reader exists before the first event.
3. `docker-compose.yaml` stays as it is: livestream must not wait for NATS.

Other open branches change some of the same files: `feat/on-call-helper`
(the logger) and `feat/live-hardening-k3s` (`livestream/cmd/main.go`). Trace IDs
appear in log lines only once the on-call branch is merged.

## Documents to correct

- `docs/SYSTEM_DESIGN_QA.md`, answers 3, 4, 13 and 15 describe events that don't
  exist. They get what is true after step 1.
- `docs/NATS_SETUP.md`: retries, dead letter queue, which events exist.
- `docs/ISSUES.md`: C10 is solved. New entry: if the VOD service is down when a
  stream ends, its recording never becomes a video (fixed by step 2).

## Calls made by Claude, to confirm

- All numbers: 5 tries and their waits, 7 and 30 days, 30 minutes.
- At most one notification per streamer in 30 minutes, also for two real streams.
  A streamer who reconnects two hours into a stream does notify followers again.
- Failed go-live events also go to the dead letter queue, only so the error can
  be looked at. They are never replayed.
- Online followers get no push, as with every other notification.
