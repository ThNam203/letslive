from oncall.checks import Checks
from oncall.config import Settings
from oncall.sources import Health, SourceDown, Visit

GOOD, BAD = Health(True), Health(False, "database unavailable")
FAST, SLOW, BROKEN = Visit(True, 0.2), Visit(True, 3.1), Visit(False, 0.1, "HTTP 502")


class FakeSources:
    """LetsLive in good health. Tests change what they need."""

    def __init__(self):
        self.services = {"vod": GOOD, "user": GOOD}
        self.errors, self.started, self.pages = {}, {}, {}
        self.down = set()

    def _answer(self, source, value):
        if source in self.down:
            raise SourceDown(source, "connection refused")
        return dict(value)

    def health(self):
        return self._answer("consul", self.services)

    def server_errors(self):
        return self._answer("loki", self.errors)

    def starts(self):
        return self._answer("loki", self.started)

    def visit(self, page):
        return self.pages.get(page, FAST)


def rounds(checks, count, start=0, every=60):
    """What the last of count rounds found, one round a minute."""
    for i in range(count):
        found = checks.run(start + i * every)
    return [s.key for s in found]


def setup(known=(), **settings):
    sources = FakeSources()
    return sources, Checks(Settings(**settings), sources, set(known))


def test_nothing_wrong():
    _, checks = setup()
    assert rounds(checks, 10) == []


def test_a_service_must_fail_for_two_minutes():
    sources, checks = setup()
    sources.services["vod"] = BAD
    assert rounds(checks, 2) == []
    [symptom] = checks.run(120)
    assert (symptom.key, symptom.part) == ("health:vod", "vod")
    assert "database unavailable" in symptom.text


def test_a_short_failure_starts_the_two_minutes_again():
    sources, checks = setup()
    sources.services["vod"] = BAD
    rounds(checks, 2)
    sources.services["vod"] = GOOD
    checks.run(120)
    sources.services["vod"] = BAD
    assert rounds(checks, 2, start=180) == []


def test_a_service_that_disappeared():
    sources, checks = setup(known={"chat"})
    assert rounds(checks, 3) == ["health:chat"]
    del sources.services["user"]
    assert rounds(checks, 3, start=180) == ["health:chat", "health:user"]
    assert checks.known == {"vod", "user", "chat"}


def test_a_service_never_seen_is_not_missing():
    sources, checks = setup()
    sources.services = {}
    assert rounds(checks, 5) == []


def test_ignored_services_are_silent_everywhere():
    sources, checks = setup(known={"finance"}, ignore=frozenset({"finance"}))
    sources.errors = {"finance": 50}
    sources.started = {"finance": 50}
    assert rounds(checks, 5) == []


def test_five_server_errors():
    sources, checks = setup()
    sources.errors = {"vod": 4}
    assert rounds(checks, 1) == []
    sources.errors = {"vod": 5}
    assert rounds(checks, 1) == ["errors:vod"]


def test_three_starts():
    sources, checks = setup()
    sources.started = {"vod": 2}
    assert rounds(checks, 1) == []
    sources.started = {"vod": 3}
    assert rounds(checks, 1) == ["restarts:vod"]


def test_three_failed_visits_in_a_row():
    sources, checks = setup()
    sources.pages["website"] = BROKEN
    assert rounds(checks, 2) == []
    sources.pages["website"] = FAST
    checks.run(120)
    sources.pages["website"] = BROKEN
    assert rounds(checks, 2, start=180) == []
    [symptom] = checks.run(300)
    assert (symptom.key, symptom.part) == ("visit:website", "website")
    assert "HTTP 502" in symptom.text


def test_five_slow_visits_in_a_row():
    sources, checks = setup()
    sources.pages["video list"] = SLOW
    assert rounds(checks, 4) == []
    assert rounds(checks, 1, start=240) == ["slow:video list"]


def test_exactly_three_seconds_is_not_slow():
    sources, checks = setup()
    sources.pages["video list"] = Visit(True, 3.0)
    assert rounds(checks, 9) == []


def test_without_a_public_video_that_visit_is_skipped():
    sources, checks = setup()
    sources.pages["a video"] = None
    assert rounds(checks, 9) == []


def test_a_silent_source_is_a_problem_of_its_own():
    sources, checks = setup()
    sources.down = {"loki"}
    assert rounds(checks, 2) == []
    [symptom] = checks.run(120)
    assert symptom.key == "blind:loki"
    assert "connection refused" in symptom.text


def test_a_silent_source_does_not_look_like_a_repair():
    sources, checks = setup()
    sources.services["vod"] = BAD
    assert rounds(checks, 3) == ["health:vod"]
    sources.down = {"consul"}
    assert rounds(checks, 1, start=180) == ["health:vod"]
    assert rounds(checks, 2, start=240) == ["health:vod", "blind:consul"]


def test_pages_of_ignored_services_are_silent():
    sources, checks = setup(ignore=frozenset({"vod"}))
    sources.pages = {"a video": BROKEN, "video list": BROKEN, "website": BROKEN}
    assert rounds(checks, 3) == ["visit:website"]
