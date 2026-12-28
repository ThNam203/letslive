import httpx

from oncall.checks import Symptom
from oncall.discord import Discord, render
from oncall.incidents import Event

VOD = Symptom("health:vod", "vod", "vod fails its health check")
SITE = Symptom("visit:website", "website", "The website doesn't open: HTTP 502")
SLOW = Symptom("slow:a video", "vod", "A video is slow: 4.2 seconds")


def event(kind, *symptoms, started=0, ended=None):
    return Event(id=1, kind=kind, at=60, started=started, ended=ended, symptoms=symptoms)


def text(message):
    [embed] = message["embeds"]
    return embed["title"] + "\n" + embed["description"]


def test_a_new_incident_names_each_part_once_and_lists_everything():
    message = render(event("opened", VOD, SITE, SLOW))
    assert message["embeds"][0]["title"] == "🔴 Problem: vod, website"
    for symptom in (VOD, SITE, SLOW):
        assert symptom.text in text(message)


def test_a_growing_incident():
    assert render(event("grew", SITE))["embeds"][0]["title"] == "🟠 Also broken now: website"


def test_a_closed_incident_says_how_long_it_took():
    assert (
        render(event("closed", VOD, ended=14 * 60))["embeds"][0]["title"]
        == "🟢 Working again after 14 min: vod"
    )
    assert "What was wrong:" in text(render(event("closed", VOD, ended=14 * 60)))
    long = render(event("closed", VOD, ended=125 * 60))
    assert long["embeds"][0]["title"] == "🟢 Working again after 2 h 5 min: vod"


def test_private_data_and_mentions():
    message = render(event("opened", Symptom("health:auth", "auth", "@everyone mail to a@b.co failed")))
    assert "a@b.co" not in text(message)
    assert message["allowed_mentions"] == {"parse": []}


def test_very_long_incidents_fit():
    many = [Symptom(f"health:{i}", f"service-number-{i}", "x" * 300) for i in range(60)]
    [embed] = render(event("opened", *many))["embeds"]
    assert len(embed["title"]) <= 256 and len(embed["description"]) <= 4096


def send(answer):
    def respond(request):
        if answer is None:
            raise httpx.ConnectError("no network")
        return httpx.Response(answer)

    client = httpx.Client(transport=httpx.MockTransport(respond))
    return Discord("https://discord.test/hook", client).send({"embeds": []})


def test_what_counts_as_sent():
    assert send(204)
    for later in (429, 500, 404, None):
        assert not send(later)
    # Discord will never take this message, and it must not hold up the next ones
    assert send(400)


def test_private_data_in_the_title():
    odd = Symptom("health:an@example.com", "an@example.com", "gone")
    assert "an@example.com" not in text(render(event("opened", odd)))
