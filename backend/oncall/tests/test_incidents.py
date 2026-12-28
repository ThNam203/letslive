import pytest

from oncall.checks import Symptom
from oncall.incidents import Incidents

VOD = Symptom("health:vod", "vod", "vod fails its health check")
CHAT = Symptom("health:chat", "chat", "chat fails its health check")


@pytest.fixture
def path(tmp_path):
    return str(tmp_path / "oncall.db")


def drain(incidents, now=0):
    """The waiting events as (kind, parts), marked as sent."""
    events = incidents.pending()
    for event in events:
        incidents.sent(event.id, now)
    return [(e.kind, [s.part for s in e.symptoms]) for e in events]


def test_many_symptoms_are_one_incident(path):
    incidents = Incidents(path)
    seven = [Symptom(f"health:{i}", str(i), "broken") for i in range(7)]
    incidents.update(seven, 0)
    incidents.update(seven, 60)
    assert drain(incidents) == [("opened", list("0123456"))]


def test_a_new_symptom_joins(path):
    incidents = Incidents(path)
    incidents.update([VOD], 0)
    incidents.update([VOD, CHAT], 60)
    incidents.update([CHAT], 120)
    incidents.update([VOD, CHAT], 180)
    assert drain(incidents) == [("opened", ["vod"]), ("grew", ["chat"])]


def test_it_closes_after_five_good_minutes(path):
    incidents = Incidents(path)
    incidents.update([VOD], 0)
    incidents.update([VOD, CHAT], 60)
    drain(incidents)
    for now in range(600, 900, 60):
        incidents.update([], now)
        assert drain(incidents) == []
    incidents.update([], 900)
    [event] = incidents.pending()
    assert (event.kind, event.started, event.ended) == ("closed", 0, 600)
    assert [s.part for s in event.symptoms] == ["vod", "chat"]


def test_a_relapse_starts_the_five_minutes_again(path):
    incidents = Incidents(path)
    incidents.update([VOD], 0)
    incidents.update([], 60)
    incidents.update([VOD], 300)
    incidents.update([], 360)
    incidents.update([], 600)
    assert drain(incidents) == [("opened", ["vod"])]
    incidents.update([], 660)
    assert drain(incidents) == [("closed", ["vod"])]


def test_the_next_problem_is_a_new_incident(path):
    incidents = Incidents(path)
    incidents.update([VOD], 0)
    incidents.update([], 60)
    incidents.update([], 360)
    incidents.update([VOD], 420)
    assert drain(incidents) == [("opened", ["vod"]), ("closed", ["vod"]), ("opened", ["vod"])]


def test_a_restart_keeps_the_incident(path):
    before = Incidents(path)
    before.update([VOD], 0)
    drain(before)
    after = Incidents(path)
    after.update([VOD], 600)
    assert drain(after) == []
    after.update([], 660)
    after.update([], 960)
    assert drain(after) == [("closed", ["vod"])]


def test_an_event_waits_until_it_is_sent(path):
    incidents = Incidents(path)
    incidents.update([VOD], 0)
    [event] = incidents.pending()
    assert Incidents(path).pending() == [event]
    incidents.sent(event.id, 60)
    assert incidents.pending() == []


def test_known_services_are_remembered(path):
    Incidents(path).remember({"vod", "chat"})
    incidents = Incidents(path)
    incidents.remember({"vod", "user"})
    assert incidents.known() == {"vod", "chat", "user"}


def test_a_restart_starts_the_five_good_minutes_again(path):
    """Nobody watched in between, so it may have failed again."""
    before = Incidents(path)
    before.update([VOD], 0)
    before.update([], 60)
    after = Incidents(path)
    after.update([], 400)
    assert drain(after) == [("opened", ["vod"])]
    after.update([], 700)
    assert drain(after) == [("closed", ["vod"])]
