from rcip.adapters import Employer, fetch_employers_for_region, register
from rcip.config import RegionConfig


def make_region(region_id="fake_region"):
    return RegionConfig(id=region_id, name="Fake", province="BC", phase=1, url="https://example.com")


def test_missing_adapter_returns_not_implemented():
    employers, status = fetch_employers_for_region(make_region("no_such_adapter_registered"))
    assert employers == []
    assert status == "not_implemented"


def test_registered_adapter_returns_ok():
    @register("test_region_ok")
    def fake_adapter(region_config):
        return [Employer(employer_name="Acme Co", sector="Retail")]

    employers, status = fetch_employers_for_region(make_region("test_region_ok"))
    assert status == "ok"
    assert employers == [Employer(employer_name="Acme Co", sector="Retail")]


def test_adapter_exception_returns_failed_not_raised():
    @register("test_region_failing")
    def failing_adapter(region_config):
        raise RuntimeError("simulated parse failure")

    employers, status = fetch_employers_for_region(make_region("test_region_failing"))
    assert employers == []
    assert status == "failed"
