import responses

from rcip import http_client


def setup_function():
    http_client.reset_state()


@responses.activate
def test_min_delay_enforced_between_requests(monkeypatch):
    responses.add(responses.GET, "https://example.com/a", body="a", status=200)
    responses.add(responses.GET, "https://example.com/b", body="b", status=200)

    monkeypatch.setenv("RCIP_RATE_LIMIT_SECONDS", "2")

    fake_clock = {"t": 0.0}
    sleep_calls = []

    def fake_monotonic():
        return fake_clock["t"]

    def fake_sleep(seconds):
        sleep_calls.append(seconds)
        fake_clock["t"] += seconds

    monkeypatch.setattr(http_client.time, "monotonic", fake_monotonic)
    monkeypatch.setattr(http_client.time, "sleep", fake_sleep)

    http_client.get("https://example.com/a")
    fake_clock["t"] += 0.5  # simulate only 0.5s elapsed before the second request
    http_client.get("https://example.com/b")

    assert sleep_calls == [1.5]  # had to wait the remaining 1.5s to reach the 2s minimum


@responses.activate
def test_no_sleep_when_enough_time_has_passed(monkeypatch):
    responses.add(responses.GET, "https://example.com/a", body="a", status=200)
    responses.add(responses.GET, "https://example.com/b", body="b", status=200)
    monkeypatch.setenv("RCIP_RATE_LIMIT_SECONDS", "2")

    fake_clock = {"t": 0.0}
    sleep_calls = []
    monkeypatch.setattr(http_client.time, "monotonic", lambda: fake_clock["t"])
    monkeypatch.setattr(http_client.time, "sleep", lambda s: sleep_calls.append(s))

    http_client.get("https://example.com/a")
    fake_clock["t"] += 5  # plenty of time has passed
    http_client.get("https://example.com/b")

    assert sleep_calls == []


@responses.activate
def test_robots_disallowed_path_raises_and_skips_fetch():
    responses.add(
        responses.GET,
        "https://example.com/robots.txt",
        body="User-agent: *\nDisallow: /private/\n",
        status=200,
    )
    # No response registered for /private/page -- if http_client.get() tried to fetch it
    # anyway, `responses` would raise ConnectionError, proving the fetch was skipped.
    try:
        http_client.get("https://example.com/private/page")
        raised = False
    except http_client.RobotsDisallowed:
        raised = True
    assert raised


@responses.activate
def test_robots_missing_defaults_to_permissive():
    responses.add(responses.GET, "https://example.com/robots.txt", status=404)
    responses.add(responses.GET, "https://example.com/anything", body="ok", status=200)

    response = http_client.get("https://example.com/anything")
    assert response.text == "ok"


@responses.activate
def test_descriptive_user_agent_sent():
    responses.add(responses.GET, "https://example.com/robots.txt", status=404)
    responses.add(responses.GET, "https://example.com/page", body="ok", status=200)

    http_client.get("https://example.com/page")
    sent_ua = responses.calls[-1].request.headers["User-Agent"]
    assert "RCIPJobSearchBot" in sent_ua
