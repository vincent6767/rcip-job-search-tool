import pytest

from rcip import cli
from rcip.stages import stage1_regions, stage2_employers, stage3_jobs, stage4_scoring


@pytest.fixture
def call_log(monkeypatch):
    calls = []

    def recorder(name):
        def _record(args):
            calls.append(name)

        return _record

    monkeypatch.setattr(stage1_regions, "run", recorder("1"))
    monkeypatch.setattr(stage2_employers, "run", recorder("2"))
    monkeypatch.setattr(stage3_jobs, "run", recorder("3"))
    monkeypatch.setattr(stage4_scoring, "run", recorder("legacy_run"))
    monkeypatch.setattr(stage4_scoring, "prepare", recorder("prepare"))
    monkeypatch.setattr(stage4_scoring, "finalize", recorder("finalize"))
    return calls


def test_stage4_without_results_dispatches_prepare(call_log):
    assert cli.main(["--stage", "4"]) == 0
    assert call_log == ["prepare"]


def test_stage4_with_results_dispatches_finalize(call_log):
    assert (
        cli.main(
            ["--stage", "4", "--user", "vincent", "--skills-fit-results", "data/results.json"]
        )
        == 0
    )
    assert call_log == ["finalize"]


def test_stage_all_runs_stages_then_prepare_and_never_scores(call_log):
    assert cli.main(["--stage", "all"]) == 0
    assert call_log == ["1", "2", "3", "prepare"]


def test_skills_fit_results_requires_user(call_log):
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["--stage", "4", "--skills-fit-results", "data/results.json"])
    assert excinfo.value.code == 2
    assert call_log == []


def test_skills_fit_results_requires_stage_4(call_log):
    for stage in ("2", "all", "export"):
        with pytest.raises(SystemExit) as excinfo:
            cli.main(
                ["--stage", stage, "--user", "vincent", "--skills-fit-results", "data/r.json"]
            )
        assert excinfo.value.code == 2
    assert call_log == []
