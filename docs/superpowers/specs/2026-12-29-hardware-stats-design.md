---
status: waiting for approval
---

# Hardware stats: design

Date: 2026-12-29 · Branch: `feat/hardware-stats`, from `main`

## Why

The server collects logs and traces, but no numbers about itself. Nobody can
see that the disk is filling up, that a service is close to its memory limit,
or how much CPU a livestream costs. The on-call helper has the same gap: a
service that runs out of memory shows up only as "keeps crashing".

## Goals

- See CPU, memory, disk, network and temperature of the server, now and over
  the last 15 days.
- See CPU and memory per service, next to its memory limit.
- Have a list of "this is going wrong" rules that the on-call helper can read.
- Everything lives in git and is deployed by Argo CD like the rest.

## Not in this version

- Numbers from inside our services, such as requests per second or how many
  people watch.
- Messages to Discord. The rules are ready for the on-call helper, which first
  has to learn to run on Kubernetes (it still asks Consul).
- Local development with Docker Compose, and staging.
- Disk health (SMART).

## How it works

```
 node-exporter        the server: CPU, memory, disk, network, temperature ─┐
 kubelet (built in)   CPU and memory per service                          ─┼─► Prometheus ─► Grafana
 kube-state-metrics   restarts, killed for memory, limits, ready or not   ─┘    (rules)  ─► on-call helper, later
```

Prometheus asks all three every 30 seconds.

| Part | Runs as | May read | Memory limit |
|---|---|---|---|
| Prometheus | 1 pod, 8 GB volume | kubelet stats, and which pods exist | 768 MB |
| node-exporter | 1 pod on the server's own network | the server's files, read-only | 64 MB |
| kube-state-metrics | 1 pod | the state of pods, deployments, volumes and nodes; not Secrets or ConfigMaps | 128 MB |

Prometheus keeps 15 days or 6 GB, whichever comes first. At this size I expect
about 1 GB. Real use gets checked after the first day, and the limits adjusted.

**Only in production.** Staging runs on the same server, so a second copy would
measure the same machine and fight over node-exporter's port. The files go in
`deploy/server-stats/`, which only `overlays/prod` includes. The prod overlay
also adds Prometheus and the dashboards to the existing Grafana.

**Not on the internet.** Nothing gets a public address or a NodePort. The one
exception to "inside the cluster only" is node-exporter: network numbers need
the server's own network, so other devices on the home network can read port
9100. It shows usage numbers, no data.

**The volume** gets the same "never delete" mark as the other production
volumes.

### Dashboards

Two small ones of our own, instead of a downloaded one with hundreds of charts:

- **Server:** CPU, memory, disk space left and disk speed, network, temperature.
- **Services:** CPU and memory per service, memory as a share of its limit,
  restarts, and what was killed for memory.

### Rules

| Rule | When |
|---|---|
| Disk filling up | over 80% full for 15 minutes |
| Server low on memory | under 10% available for 5 minutes |
| CPU busy | over 90% for 15 minutes |
| Service near its memory limit | over 90% of the limit for 10 minutes |
| Service killed for memory | in the last 15 minutes |
| Service keeps restarting | 3 or more times in 15 minutes |
| Service down | no working pod for 2 minutes |
| Blind | Prometheus can't reach one of its three sources for 5 minutes |

Until the on-call helper reads them, they show in Grafana. The helper then
needs only one new question to Prometheus: "which rules are firing?". The last
three service rules can also replace what it asked Consul, which production no
longer has.

## Approaches

- **A. Prometheus with plain manifests (chosen).** Fits how the repo already
  deploys, every part can be explained, and it is what most teams use.
- **B. The ready-made `kube-prometheus-stack` chart.** Quicker to start, but it
  brings Helm, a second Grafana, Alertmanager and many extra object types for
  one server.
- **C. Let Alloy collect the numbers too.** One program less, but the log
  collector would then need access to the whole server. Prometheus is still
  needed for storage.
- **D. Grafana Cloud.** Uses no memory here and still works when the server is
  down, but the data leaves the server and the free plan has limits.

A has one weak spot: if the server dies, Prometheus dies with it. The on-call
helper's outside heartbeat is what covers that.

## Testing

- `deploy-check` runs Prometheus' own checker on the config, and tests each rule
  with made-up numbers: one case that must fire, one that must not.
- Before merging: start everything in a throwaway k3s in Docker, check that all
  three sources answer, that both dashboards show numbers, and that a pod killed
  for memory on purpose fires its rule.
- After merging: read the real numbers on the server for a day.

## Then: a number worth having

With this in place, send 1, 2 and 3 livestreams at once and write down CPU and
memory for each. That tells how many streams the server can carry. Only
measured numbers go in the README.

## Calls made by Claude, to confirm

- Every number above: 30 seconds, 15 days, 6 GB, the limits and the rules.
- Port 9100 readable on the home network.
- Our own two dashboards instead of a ready-made one.
- Temperature is a chart only, without a rule, because it isn't known yet
  whether this server reports it.

## For the builder

- Take the newest stable versions when building, and pin them.
- Per-service numbers come from the kubelet's `/metrics/cadvisor` (port 10250),
  with a ClusterRole for `nodes/metrics` and not the broader `nodes/proxy`.
  Don't scrape the other k3s endpoints: k3s repeats the same numbers on each
  (https://docs.k3s.io/reference/metrics).
- Check the kubelet's certificate, don't skip it; try this first in the
  throwaway k3s.
- Drop per-container series no chart or rule uses, to keep memory low.
