# Kubernetes deployment

Kustomize manifests for running letslive on Kubernetes (k3s on a single node).
Production has run from `overlays/prod` since the cutover on 2026-12-18
([report](reports/cutover-2026-12-18.md)), deployed by Argo CD. Docker Compose
(`docker-compose.yaml`, `docker-compose-dev.yaml`) is for local development only.

```
deploy/
  base/                    the whole stack, environment-neutral
    apps/<service>/        Deployment, Service (port "http"), config.yaml → ConfigMap
    gateway/envoy/         Envoy with the same routes as compose (generated, see below)
    web/                   Next.js frontend
    data/                  StatefulSets: postgres, mongo, minio, nats
    observability/         otel-collector, tempo, loki, grafana, alloy (pod logs → loki)
    tools/api-docs/        Swagger UI
  argocd/                  Argo CD install + the Applications it syncs (itself, letslive-prod)
  overlays/
    staging/               namespace letslive-staging, own data, API on NodePort 31800, no web
    prod/                  namespace letslive, API on NodePort 30800, web on 30500, RTMP on host :1935
  scripts/
    generate.sh            refresh the files shared with compose (--check for CI)
    create-secret.sh       build the letslive-secrets Secret from an env file
    pin-images.sh          pin image tags in an overlay (CI uses it after publishing)
    check-cors.sh          check which sites the gateway lets call the API (CI runs it)
  reports/                 staging end-to-end test, production cutover
```

## How a change reaches production

1. A commit lands on `main`.
2. `build-and-publish-images` builds the services it touched and pushes
   `sen1or/letslive-<svc>:<sha>` (and `:latest`) to Docker Hub.
3. Its `pin-prod-images` job runs `scripts/pin-images.sh` to set those tags in
   `overlays/prod/kustomization.yaml` and commits that to `main`.
4. Argo CD polls `main` every minute and rolls production to the new tags.
   It also reverts manual changes (self-heal) and removes objects deleted from
   git (prune), except the namespace and volumes, which carry `Prune=false`.

`deploy-check` gates pull requests: generated files must be current, every
overlay must render and the gateway must refuse other websites. Secrets are not
in git: `letslive-secrets` is created on the host with
`scripts/create-secret.sh` and Argo CD leaves it alone.

Argo CD's UI: `kubectl -n argocd port-forward svc/argocd-server 8080:443`, then
https://localhost:8080 as `admin`; the first password is in the
`argocd-initial-admin-secret` Secret.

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
  DNS resolvers and `.service.consul` suffixes removed and the allowed sites
  replaced (`scripts/envoy_k8s.py`); `gateway/envoy/render.sh` fills in the web
  address when Envoy starts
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

Production is not applied by hand: Argo CD owns it (see above). Staging still
is, with images built on the host under the `k8s-dev` tag.

## Not yet

- Postgres backups, NetworkPolicies, autoscaling transcode workers
- secrets in git (Sealed Secrets or SOPS) instead of creating them by hand
- staging under Argo CD (it is applied by hand and scaled to zero)
