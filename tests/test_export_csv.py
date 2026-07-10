import csv
import json

from rcip.export_csv import FIELDNAMES, export_user_csv

SAMPLE_ROWS = [
    {
        "title": "Technical Program Manager",
        "company": "Acme Co",
        "city": "Nelson",
        "remote": False,
        "region": "west_kootenay",
        "job_url": "https://example.com/jobs/1",
        "score": 82.75,
        "score_breakdown": {
            "location": 100.0,
            "title": 100.0,
            "skills_fit": 85.0,
            "work_authorization": 50.0,
            "salary": 100.0,
        },
        "salary": 60000,
        "salary_estimated": False,
        "work_authorization": "not_mentioned",
        "rationale": "Strong overlap in program management experience.\nSalary meets the minimum.",
        "source": "careers_page",
    },
    {
        "title": "Line Cook",
        "company": "Acme Co",
        "city": "Nelson",
        "remote": False,
        "region": "west_kootenay",
        "job_url": "https://example.com/jobs/2",
        "score": 65.24,
        "score_breakdown": {
            "location": 100.0,
            "title": 30.0,
            "skills_fit": 55.0,
            "work_authorization": 50.0,
            "salary": 74.88,
        },
        "salary": 37440,
        "salary_estimated": True,
        "work_authorization": "not_mentioned",
        "rationale": "Some transferable skills.",
        "source": "job_bank",
    },
]


def test_csv_header_matches_spec_field_list_exactly(tmp_path):
    input_path = tmp_path / "stage4_scored_vincent.json"
    output_path = tmp_path / "out.csv"
    input_path.write_text(json.dumps(SAMPLE_ROWS))

    export_user_csv("vincent", str(input_path), str(output_path))

    with open(output_path, newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
    assert header == FIELDNAMES


def test_row_count_matches_source_json(tmp_path):
    input_path = tmp_path / "stage4_scored_vincent.json"
    output_path = tmp_path / "out.csv"
    input_path.write_text(json.dumps(SAMPLE_ROWS))

    row_count = export_user_csv("vincent", str(input_path), str(output_path))
    assert row_count == 2

    with open(output_path, newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 2


def test_multiline_rationale_round_trips_correctly(tmp_path):
    input_path = tmp_path / "stage4_scored_vincent.json"
    output_path = tmp_path / "out.csv"
    input_path.write_text(json.dumps(SAMPLE_ROWS))

    export_user_csv("vincent", str(input_path), str(output_path))

    with open(output_path, newline="") as f:
        rows = list(csv.DictReader(f))
    assert rows[0]["rationale"] == (
        "Strong overlap in program management experience.\nSalary meets the minimum."
    )


def test_score_breakdown_is_valid_json_in_its_cell(tmp_path):
    input_path = tmp_path / "stage4_scored_vincent.json"
    output_path = tmp_path / "out.csv"
    input_path.write_text(json.dumps(SAMPLE_ROWS))

    export_user_csv("vincent", str(input_path), str(output_path))

    with open(output_path, newline="") as f:
        rows = list(csv.DictReader(f))
    breakdown = json.loads(rows[1]["score_breakdown"])
    assert breakdown["skills_fit"] == 55.0


def test_empty_input_produces_header_only_csv(tmp_path):
    input_path = tmp_path / "stage4_scored_vincent.json"
    output_path = tmp_path / "out.csv"
    input_path.write_text(json.dumps([]))

    row_count = export_user_csv("vincent", str(input_path), str(output_path))
    assert row_count == 0

    with open(output_path, newline="") as f:
        rows = list(csv.DictReader(f))
    assert rows == []
