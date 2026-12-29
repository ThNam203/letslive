# LETS LIVE

## ABOUT

This is a project about livestreaming techonologies and solutions related to livestreaming.
The project aims to create a functioning livestreaming website from a to z like Twitch.

## HOW IT WORKS

- Ingestion: The RTMP is used to get the content of the livestream through OBS
- Transcode: From the RTMP, use FFMpeg to generate the HLS files which also has adaptive bitrate streaming (ABS) for 360p, 720p and 1080p
- When files are generated, segments are stored:
  - Directly serving files, easy but will put a burden on transcode server.
  - Push files into a remote storage, which we are using MinIO.
  - Using a IPFS private network, I have implemented it but only for "using IPFS" demo purpose, otherwise there are no real usecases for using IPFS in livestreaming system, maybe except VOD

## TECHNOLOGIES AND TOOLS

- Golang, PostgresQL.
- FFMpeg for transcoding from RTMP to HLS.
- Consul for service discovery and Envoy for API Gateway.
- Storage: MinIO (IPFS not supported anymore).
- Kubernetes (k3s) in production, deployed with Kustomize and Argo CD; Docker Compose for local development.
- NextJS, ReactJS and TailwindCSS for UI.
- Grafana Loki + Tempo for logging and tracing.

## ARCHITECTURE

### WITH MINIO

![ARCHITECTURE](docs/architecture.png)

### WITH IPFS (no longer support cause usability)

![IPFS ARCHITECTURE](docs/ipfs_architecture.png)

## PORTS

- 8000: The main API endpoints/Gateway port.
- 1935: The RTMP default port (for stream ingestion)
- 8889: The web server port (use to get the index.m3u8 and stream.m3u8 files)
- 8888: The port to get .ts files (This port uses nginx as a reverse proxy to get file from the IPFS network).
- 5000: Web Client.
- 4001: IPFS bootstrap node port (allows other nodes outside the network to connect in)
- 12345: Grafana for logging and tracing.

## INSTALLATION (LOCAL)

1. Clone the repo
2. Fill in the example.env file with your
3. Change the jwt_secrets.secret as same as your access token secret
4. Uncomment the "web" service in docker compose if I comment it out
5. Run "docker compose up"
6. Access web client at localhost:5000

## DEPLOYMENT

Production runs on Kubernetes (k3s, single node) and is deployed by GitOps: CI
publishes images and pins their commit SHA in `deploy/overlays/prod`, and
Argo CD applies whatever `main` says. See [`deploy/README.md`](./deploy/README.md).

Before you deploy:

1. **Access token key** — Access tokens are signed with ES256. Generate a key once (`openssl ecparam -name prime256v1 -genkey -noout | openssl pkcs8 -topk8 -nocrypt | base64 | tr -d '\n'`) and store it as `ACCESS_TOKEN_PRIVATE_KEY` in the `letslive-secrets` Secret (see `deploy/scripts/create-secret.sh`). Nothing else needs the key: the gateway and the other services fetch the public half from auth's JWKS endpoint (`JWKS_URL`, default `http://auth:7777/v1/.well-known/jwks.json`). Logins signed with a previous key stop working, so users sign in again.
2. **Allowed sites** — Only the deployment's own web address may call the API with the visitor's cookies. The gateway takes it from `PUBLIC_WEB_URL` and `PUBLIC_WEB_HOST` in the overlay's `public-urls` (`deploy/overlays/*/kustomization.yaml`). Docker Compose allows `localhost`, `127.0.0.1` and `192.168.*.*` instead ([`configs/envoy/envoy.yaml`](./configs/envoy/envoy.yaml)). The web app and the API must share a site (such as `letslive.work` and `api.letslive.work`), because the login cookies are `SameSite=Lax`. `deploy/scripts/check-cors.sh` tests the gateway's part.

The gateway config is validated with `docker run --rm -v "$PWD/configs/envoy/envoy.yaml:/etc/envoy/envoy.yaml:ro" envoyproxy/envoy:v1.36-latest --mode validate -c /etc/envoy/envoy.yaml`. Envoy's admin interface listens on port 9901 inside its pod only; reach it with `kubectl -n letslive port-forward deploy/envoy 9901`.

## Web client — mock API (optional)

To work on the **Next.js** UI without Docker or the Go API, use the mock flow: from the [`web`](./web) directory run `npm install` and then `npm run dev:mock`. That loads `.env.mock` and serves the app with [MSW](https://mswjs.io/) intercepting backend calls in the browser. More detail is in [`web/README.md`](./web/README.md). The mobile app does not use this setup yet.

Last edited: 04/05/2026  
**[Editor: Nam Huynh](https://github.com/ThNam203)**
