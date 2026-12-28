# On-call helper

Watches LetsLive and tells its owner on Discord when something breaks and when it works again. It only reads and never changes anything. LetsLive doesn't depend on it.

Next step: an AI that looks for the cause. The design is in [`docs/superpowers/specs/2026-12-28-on-call-helper-design.md`](../../docs/superpowers/specs/2026-12-28-on-call-helper-design.md).

## What it notices

It looks once a minute.

| | Problem when |
|---|---|
| Health | a service fails its check in Consul, or is missing there, for 2 minutes |
| Pages | the website, the lists of videos and livestreams, or a public video on LetsLive's own addresses fail 3 times in a row, or take over 3 seconds 5 times in a row |
| Errors | a service or the gateway gives 5 or more 5xx answers in 5 minutes |
| Restarts | a service starts 3 or more times in 10 minutes |
| Itself | Consul or Loki doesn't answer 3 times in a row |

Everything that breaks while a problem is open joins the same incident. It is over after 5 good minutes. For 5 minutes after its own start it stays quiet, because a deploy restarts everything.

## Turn it on

1. In Discord: Server settings → Integrations → Webhooks → New webhook, and copy its address.
2. Set `ONCALL_DISCORD_WEBHOOK` to it: in `.env` on your computer, or as a GitHub secret for the server. The address is a secret, because anybody who has it can post to your channel.
3. Recommended: make a check on healthchecks.io with a period of 1 minute and 15 minutes of grace, and set `ONCALL_HEARTBEAT_URL`. If the whole server is down, the helper is too, and this is what warns you.

Set `ONCALL_IGNORE` to the names of services that are off on purpose, such as `finance,chat`. If you run `docker-compose.yaml` on your own computer, set `ONCALL_SITE_URL=http://host.docker.internal:5000`, because `localhost` means the helper itself in there. The other settings are in `oncall/config.py`.

## Private data

Emails, visitors' IP addresses, tokens and passwords are removed from messages (`oncall/redact.py`).

## Work on it

```sh
uv run pytest
uv run ruff check . && uv run ruff format .
```

| File | What |
|---|---|
| `sources.py` | reads Consul, Loki and the pages |
| `checks.py` | decides what is a problem |
| `incidents.py` | joins problems into incidents and remembers them (SQLite) |
| `discord.py`, `redact.py` | the messages |
| `__main__.py` | the loop |

## Known limits

- It can't see memory or CPU use. A service that runs out of memory shows up as "keeps crashing".
- The rules haven't been tuned on real traffic yet.
