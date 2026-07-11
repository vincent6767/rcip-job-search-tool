from rcip.scoring.salary import extract_salary, score_salary


def test_extract_annual_range():
    salary, estimated = extract_salary("Salary: $50,000 - $60,000 per year")
    assert salary == 55000.0
    assert estimated is False


def test_extract_hourly_rate_converts_to_annual_and_flags_estimated():
    salary, estimated = extract_salary("Pay: $25/hour")
    assert salary == 25 * 2080
    assert estimated is True


def test_extract_hourly_range():
    salary, estimated = extract_salary("Wage: $18 - $22/hour")
    assert salary == 20 * 2080
    assert estimated is True


def test_extract_bare_annual_amount():
    salary, estimated = extract_salary("Compensation: $55,000")
    assert salary == 55000.0
    assert estimated is False


def test_extract_no_salary_info_returns_none():
    salary, estimated = extract_salary("A great opportunity to join our team!")
    assert salary is None
    assert estimated is False


def test_extract_none_text_returns_none():
    assert extract_salary(None) == (None, False)


def test_score_salary_meets_minimum():
    score, rationale = score_salary(60000, 50000)
    assert score == 100.0
    assert "meets or exceeds" in rationale


def test_score_salary_below_minimum_is_proportional():
    score, rationale = score_salary(25000, 50000)
    assert score == 50.0


def test_score_salary_unknown_is_neutral():
    score, rationale = score_salary(None, 50000)
    assert score == 50.0
    assert "no salary information" in rationale.lower()
