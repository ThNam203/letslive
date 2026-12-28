import httpx

from oncall.__main__ import Helper
from oncall.checks import Symptom
from oncall.config import Settings

VOD = Symptom("health:vod", "vod", "vod fails its health check")


class FakeChecks:
    def __init__(self):
        self.known, self.symptoms = {"vod"}, []

    def run(self, now):
        return self.symptoms


class World:
    """The helper with stand-ins for its checks, Discord and the heartbeat."""

    def __init__(self, tmp_path, started=0):
        self.sent, self.beats, self.discord = [], 0, 204
        self.settings = Settings(
            discord_webhook="https://discord.test/hook",
            heartbeat_url="https://beat.test/ping",
            database=str(tmp_path / "oncall.db"),
        )
        self.helper = Helper(self.settings, httpx.Client(transport=httpx.MockTransport(self.answer)), started)
        self.checks = self.helper.checks = FakeChecks()

    def answer(self, request):
        if request.url.host == "beat.test":
            self.beats += 1
            return httpx.Response(200)
        if self.discord == 204:
            self.sent.append(request.content.decode())
        return httpx.Response(self.discord)


def test_it_reports_a_problem_once_and_its_end(tmp_path):
    world = World(tmp_path)
    world.checks.symptoms = [VOD]
    for now in (300, 360, 420):
        world.helper.run_once(now)
    assert len(world.sent) == 1
    world.checks.symptoms = []
    for now in range(480, 841, 60):
        world.helper.run_once(now)
    assert len(world.sent) == 2 and "Working again" in world.sent[1]


def test_it_is_quiet_for_five_minutes_after_starting(tmp_path):
    world = World(tmp_path, started=1000)
    world.checks.symptoms = [VOD]
    world.helper.run_once(1299)
    assert world.sent == []
    world.helper.run_once(1300)
    assert len(world.sent) == 1


def test_an_alert_waits_for_discord(tmp_path):
    world = World(tmp_path)
    world.checks.symptoms, world.discord = [VOD], 500
    world.helper.run_once(300)
    world.discord = 204
    world.helper.run_once(360)
    world.helper.run_once(420)
    assert len(world.sent) == 1


def test_the_heartbeat_comes_after_every_round(tmp_path):
    world = World(tmp_path)
    world.helper.run_once(0)
    world.checks.symptoms, world.discord = [VOD], 500
    world.helper.run_once(300)
    assert world.beats == 2


def test_known_services_survive_a_restart(tmp_path):
    World(tmp_path).helper.run_once(0)
    again = World(tmp_path)
    assert again.helper.incidents.known() == {"vod"}
