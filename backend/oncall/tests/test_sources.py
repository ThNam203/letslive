import httpx
import pytest

from oncall.config import Settings
from oncall.sources import SourceDown, Sources

SETTINGS = Settings(
    site_url="https://site.test",
    gateway_url="http://gateway:8000",
    consul_url="http://consul:8500",
    loki_url="http://loki:3100",
)


def sources(answer):
    """Sources whose requests are answered by answer(request)."""
    return Sources(SETTINGS, httpx.Client(transport=httpx.MockTransport(answer)))


def loki(*counts):
    result = [{"metric": {"container": name}, "value": [1, str(n)]} for name, n in counts]
    return httpx.Response(200, json={"status": "success", "data": {"result": result}})


def test_health_by_service():
    checks = [
        {"ServiceName": "", "Status": "critical"},  # the machine itself
        {"ServiceName": "user", "Status": "passing"},
        {"ServiceName": "chat", "Status": "critical", "Output": "old entry"},
        {"ServiceName": "chat", "Status": "passing"},
        {
            "ServiceName": "vod",
            "Status": "critical",
            "Output": 'HTTP GET http://vod:7781/v1/health: 503 Service Unavailable Output: {"database":"unavailable"}',
        },
    ]
    health = sources(lambda r: httpx.Response(200, json=checks)).health()
    assert {name: h.ok for name, h in health.items()} == {"user": True, "chat": True, "vod": False}
    assert health["vod"].detail == '{"database":"unavailable"}'


def test_server_errors_of_services_and_gateway():
    def answer(request):
        gateway = '{container="letslive-envoy"}' in request.url.params["query"]
        return loki(("letslive-envoy", 9)) if gateway else loki(("letslive-vod", 7), ("letslive-user", 1))

    assert sources(answer).server_errors() == {"vod": 7, "user": 1, "gateway": 9}


def test_starts():
    assert sources(lambda r: loki(("letslive-transcode", 3))).starts() == {"transcode": 3}


@pytest.mark.parametrize("answer", [httpx.Response(500), httpx.Response(200, text="<html>"), None])
def test_sources_that_do_not_answer(answer):
    def respond(request):
        if answer is None:
            raise httpx.ConnectError("connection refused")
        return answer

    broken = sources(respond)
    for ask, name in ((broken.health, "consul"), (broken.server_errors, "loki"), (broken.starts, "loki")):
        with pytest.raises(SourceDown) as e:
            ask()
        assert e.value.source == name


def site(playback="https://media.test/v/index.m3u8", playlist="#EXTM3U\n", status=200):
    def answer(request):
        if request.url.path == "/popular-vods":
            data = [{"id": "1", "playbackUrl": playback}] if playback else []
            return httpx.Response(200, json={"success": True, "data": data})
        if request.url.path.endswith(".m3u8"):
            answer.asked = str(request.url)
            return httpx.Response(status, text=playlist)
        return httpx.Response(status)

    return answer


def test_visits():
    working = sources(site())
    assert all(working.visit(page).ok for page in ("website", "video list", "livestream list", "a video"))
    failing = sources(site(status=502)).visit("website")
    assert (failing.ok, failing.detail) == (False, "HTTP 502")


def test_a_page_that_cannot_be_reached():
    def respond(request):
        raise httpx.ConnectTimeout("timed out")

    visit = sources(respond).visit("website")
    assert (visit.ok, visit.detail) == (False, "no answer (ConnectTimeout)")


def test_a_video_must_be_a_playlist():
    assert not sources(site(playlist="<html>")).visit("a video").ok


def test_no_public_video():
    assert sources(site(playback=None)).visit("a video") is None


def test_local_video_addresses_go_through_the_gateway():
    answer = site(playback="http://localhost:8000/vods/1/index.m3u8")
    assert sources(answer).visit("a video").ok
    assert answer.asked == "http://gateway:8000/vods/1/index.m3u8"


def test_the_website_is_skipped_without_its_address():
    client = httpx.Client(transport=httpx.MockTransport(site()))
    assert Sources(Settings(site_url=""), client).visit("website") is None
