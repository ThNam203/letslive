"""What the helper can see of LetsLive. It only reads."""

import time
from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from oncall.config import Settings

# Only lines of requests are JSON with a status. Without the first filter Loki
# refuses the whole query because of the lines that are not JSON.
SERVICE_ERRORS = """sum by (container) (count_over_time(
  {container=~"letslive-.+", container!="letslive-envoy"}
  |= "response#status" | json | __error__="" | response_status >= 500 [5m]))"""

# A service that is down logs nothing. The gateway answers in its place.
GATEWAY_ERRORS = """sum by (container) (count_over_time(
  {container="letslive-envoy"} |~ `^\\[[^\\]]+\\] "[^"]*" 5[0-9][0-9] ` [5m]))"""

STARTS = """sum by (container) (count_over_time(
  {container=~"letslive-.+"} |= "attempting to register service" [10m]))"""

LISTS = {"video list": "/popular-vods", "livestream list": "/popular-livestreams"}


class SourceDown(Exception):
    def __init__(self, source: str, reason: str):
        super().__init__(reason)
        self.source = source


@dataclass(frozen=True)
class Health:
    ok: bool
    detail: str = ""


@dataclass(frozen=True)
class Visit:
    ok: bool
    seconds: float
    detail: str = ""


class Sources:
    def __init__(self, settings: Settings, client: httpx.Client):
        self._settings = settings
        self._client = client

    def health(self) -> dict[str, Health]:
        """Each service in Consul. One working instance is enough: a service
        that crashed leaves its old entry behind."""
        found: dict[str, Health] = {}
        for check in self._ask("consul", self._settings.consul_url + "/v1/health/state/any"):
            name = check["ServiceName"]
            if not name or (name in found and found[name].ok):
                continue
            detail = check.get("Output", "").rpartition("Output: ")[2].strip()
            found[name] = Health(True) if check["Status"] == "passing" else Health(False, detail[:200])
        return found

    def server_errors(self) -> dict[str, int]:
        """Answers with a 5xx status in the last 5 minutes, by service."""
        return self._count(SERVICE_ERRORS) | self._count(GATEWAY_ERRORS)

    def starts(self) -> dict[str, int]:
        """How often each service started in the last 10 minutes."""
        return self._count(STARTS)

    def visit(self, page: str) -> Visit | None:
        """Opens a page like a visitor. None if there is nothing to open."""
        if page == "website":
            return self._open(self._settings.site_url)[0] if self._settings.site_url else None
        if page in LISTS:
            return self._open(self._settings.gateway_url + LISTS[page])[0]

        try:
            address = self._public_video()
        except (httpx.InvalidURL, ValueError):
            return Visit(False, 0, "its address is broken")
        if address is None:
            return None
        visit, answer = self._open(address, follow_redirects=False)
        if visit.ok and not answer.text.startswith("#EXTM3U"):
            return Visit(False, visit.seconds, "the answer is not a playlist")
        return visit

    def _public_video(self) -> str | None:
        """The first video that LetsLive serves itself. Its address is data, so
        it must not decide what the helper connects to in here."""
        visit, answer = self._open(self._settings.gateway_url + LISTS["video list"])
        if not visit.ok:
            return None  # the visit of the list reports this
        try:
            addresses = [v["playbackUrl"] for v in answer.json()["data"] or [] if v.get("playbackUrl")]
        except (ValueError, KeyError, TypeError, AttributeError):
            return None

        gateway = httpx.URL(self._settings.gateway_url)
        site = httpx.URL(self._settings.site_url).host.removeprefix("www.")
        for address in addresses:
            url = httpx.URL(urljoin(self._settings.gateway_url, address))
            # An address that starts with localhost means the helper itself in here.
            if url.host in ("localhost", "127.0.0.1", gateway.host):
                return str(url.copy_with(scheme=gateway.scheme, host=gateway.host, port=gateway.port))
            if site and (url.host == site or url.host.endswith("." + site)):
                return str(url)
        return None

    def _open(self, url: str, follow_redirects: bool = True) -> tuple[Visit, httpx.Response | None]:
        start = time.monotonic()
        try:
            answer = self._client.get(url, follow_redirects=follow_redirects)
        except httpx.HTTPError as e:
            return Visit(False, time.monotonic() - start, f"no answer ({type(e).__name__})"), None
        seconds = time.monotonic() - start
        if answer.status_code != 200:
            return Visit(False, seconds, f"HTTP {answer.status_code}"), answer
        return Visit(True, seconds), answer

    def _count(self, query: str) -> dict[str, int]:
        data = self._ask("loki", self._settings.loki_url + "/loki/api/v1/query", {"query": query})
        try:
            rows = {row["metric"]["container"]: int(row["value"][1]) for row in data["data"]["result"]}
        except (KeyError, TypeError, ValueError) as e:
            raise SourceDown("loki", "unexpected answer") from e
        return {name.removeprefix("letslive-").replace("envoy", "gateway"): n for name, n in rows.items()}

    def _ask(self, source: str, url: str, params: dict | None = None):
        try:
            answer = self._client.get(url, params=params)
        except httpx.HTTPError as e:
            raise SourceDown(source, f"no answer ({type(e).__name__})") from e
        if answer.status_code != 200:
            raise SourceDown(source, f"HTTP {answer.status_code}")
        try:
            return answer.json()
        except ValueError as e:
            raise SourceDown(source, "unexpected answer") from e
