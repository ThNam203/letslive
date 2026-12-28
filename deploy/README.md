# Kubernetes deployment

Kustomize manifests for running letslive on Kubernetes (k3s on a single node).
Production has run from `overlays/prod` since the cutover on 2026-12-18
([report](reports/cutover-2026-12-18.md)). Docker Compose (`docker-compose.yaml`)
is stopped but kept, with its volumes, for rollback and local development.

```
deploy/
  base/                    the whole stack, environment-neutral
    apps/<service>/        Deployment, Service (port "http"), config.yaml → ConfigMap
    gateway/envoy/         Envoy with the same routes as compose (generated, see below)
    web/                   Next.js frontend
    data/                  StatefulSets: postgres, mongo, minio, nats
    observability/         otel-collector, tempo, loki, grafana, alloy (pod logs → loki)
    tools/api-docs/        Swagger UI
  overlays/
    staging/               namespace letslive-staging, own data, API on NodePort 31800, no web
    prod/                  namespace letslive, API on NodePort 30800, web on 30500, RTMP on host :1935
  scripts/
    generate.sh            refresh the files shared with compose (--check for CI)
    create-secret.sh       build the letslive-secrets Secret from an env file
```

## How it differs from compose

| | compose | Kubernetes |
|---|---|---|
| Service discovery | Consul: services register; Envoy and service-to-service calls resolve `<svc>.service.consul` | Cluster DNS. `REGISTRY_TYPE=kubernetes` looks up the SRV record of each Service's `http` port; Envoy resolves the Service name |
| Config | config server reads `letslive-configs` from git | `CONFIG_FILE` points at a mounted ConfigMap (`apps/<svc>/config.yaml`); `${PUBLIC_API_URL}`-style placeholders come from the overlay's `public-urls` ConfigMap |
| Secrets | `.env` written by the deploy job | Secret `letslive-secrets`, same keys, created out of band (never committed) |
| Logs | Promtail reads Docker's log files | Alloy reads pod logs through the Kubernetes API (namespace-scoped Role) |
| Health | compose healthchecks on a few containers | readiness, liveness and startup probes on every workload (`/v1/health` for the Go services) |

A config change rolls the affected pods: every generated ConfigMap name carries
a content hash.

## Generated files

These files under `base/` are copies of what compose uses, so each keeps a
single source:

- `gateway/envoy/envoy.yaml`: from `configs/envoy/envoy.yaml`, with the Consul
  DNS resolvers and `.service.consul` suffixes removed (`scripts/envoy_k8s.py`)
- `data/postgres/initdb/`: from `docker-entrypoint-initdb.d/`
- `observability/{otel-collector,tempo,loki}/*.yaml`: from `configs/`
- `tools/api-docs/specs/`: from `backend/*/docs/openapi.yaml`

After changing a source, run `deploy/scripts/generate.sh`;
`generate.sh --check` fails when a copy is stale.

## Use

```sh
# render
kubectl kustomize deploy/overlays/staging

# on the cluster host: secrets first (values stay on the host), then the stack
deploy/scripts/create-secret.sh letslive-staging /path/to/.env
kubectl apply -k deploy/overlays/staging
kubectl -n letslive-staging get pods
```

The Go services need images built from code with `REGISTRY_TYPE`/`CONFIG_FILE`
support. Until CI publishes them, they are built on the host: staging uses the
`k8s-dev` tag, prod the commit SHA pinned in `overlays/prod`.

## Not yet

- GitOps: CI pins commit SHAs in `overlays/prod`, Argo CD syncs
- Postgres backups, NetworkPolicies, autoscaling transcode workers
- the deploy workflow (`.github/workflows/deploy.yml`) still targets Compose; its
  self-hosted runner is stopped until GitOps replaces it
