import httpx2
import pytest

from disband import APIError, AuthenticationError, Disband, NetworkError
from disband._sync import _io
from tests.fake import Fake, answer, origin, problem, separation


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr(_io, "sleep", sleep)
    return slept


def client(fake: Fake, max_retries: int = 3) -> Disband:
    return Disband(
        token="disband_key",
        base_url=origin,
        max_retries=max_retries,
        http_client=httpx2.Client(transport=fake.transport),
    )


def test_a_read_is_tried_again_after_server_and_network_errors_backing_off(sleeps: list[float]):
    fake = Fake(problem("internal", 500), httpx2.ConnectError("refused"), answer(separation("queued")))
    assert (client(fake).separations.get("sep_test")).status == "queued"
    assert sleeps == [1.0, 2.0]
    assert fake.requests[0].headers["authorization"] == "Bearer disband_key"
    assert fake.requests[0].headers["user-agent"].startswith("disband-python/")


def test_the_last_retry_raises(sleeps: list[float]):
    fake = Fake(problem("internal", 500), problem("internal", 500))
    with pytest.raises(APIError):
        client(fake, max_retries=1).separations.get("sep_test")
    assert sleeps == [1.0]


def test_a_dropped_connection_raises_the_sdks_error_with_httpxs_as_its_cause():
    fake = Fake(httpx2.ConnectError("refused"))
    with pytest.raises(NetworkError) as raised:
        client(fake, max_retries=0).separations.get("sep_test")
    assert isinstance(raised.value.__cause__, httpx2.ConnectError)


def test_a_request_timeout_is_a_timeout_error():
    fake = Fake(httpx2.ReadTimeout("slow"))
    with pytest.raises(TimeoutError):
        client(fake, max_retries=0).separations.get("sep_test")


def tokenless(fake: Fake, *, token: str | None = None, api_key: str | None = None) -> Disband:
    return Disband(token=token, api_key=api_key, base_url=origin, http_client=httpx2.Client(transport=fake.transport))


def test_without_a_token_requests_go_out_unauthenticated_and_need_one_answer_401(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("DISBAND_KEY", raising=False)
    fake = Fake(answer({"stems": []}), problem("unauthenticated", 401))
    disband = tokenless(fake)
    disband.catalog()
    with pytest.raises(AuthenticationError):
        disband.usage()
    assert [request.headers.get("authorization") for request in fake.requests] == [None, None]


def test_a_token_given_to_the_client_wins_over_disband_key(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DISBAND_KEY", "disband_environment")
    fake = Fake(answer({"stems": []}), answer({"stems": []}))
    tokenless(fake, token="disband_given").catalog()
    tokenless(fake).catalog()
    assert [request.headers["authorization"] for request in fake.requests] == [
        "Bearer disband_given",
        "Bearer disband_environment",
    ]


def test_the_deprecated_api_key_warns_and_still_authenticates():
    fake = Fake(answer({"stems": []}))
    with pytest.warns(DeprecationWarning, match="use token"):
        disband = tokenless(fake, api_key="disband_old")
    disband.catalog()
    assert fake.requests[0].headers["authorization"] == "Bearer disband_old"


def test_an_estimate_takes_one_stem_alone_like_a_create():
    fake = Fake(answer({"charge": 18, "extra": {}}))
    client(fake).estimate(stems="vocals", duration=222.4)
    assert fake.requests[0].url.query == b"duration=222.4&stems=vocals"


def test_a_redirect_is_not_followed():
    fake = Fake(httpx2.Response(302, headers={"location": "https://elsewhere.example/"}))
    with pytest.raises(APIError) as raised:
        client(fake).separations.get("sep_test")
    assert raised.value.status_code == 302
    assert len(fake.requests) == 1
