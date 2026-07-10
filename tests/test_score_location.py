from rcip.scoring.location import score_location


def test_exact_regional_match_scores_100():
    score, rationale = score_location("Service Advisor", "In-person role in Nelson, BC.", "west_kootenay")
    assert score == 100.0
    assert "west_kootenay" in rationale


def test_remote_mention_lowers_score():
    score, rationale = score_location("Service Advisor", "This is a fully remote position.", "west_kootenay")
    assert score == 50.0
    assert "remote" in rationale.lower()


def test_hybrid_mention_lowers_score():
    score, _ = score_location("Administrator", "Hybrid work arrangement available.", "west_kootenay")
    assert score == 50.0


def test_no_region_scores_zero():
    score, rationale = score_location("Service Advisor", "some description", None)
    assert score == 0.0
    assert "not associated" in rationale.lower()


def test_missing_description_does_not_crash():
    score, _ = score_location("Service Advisor", None, "west_kootenay")
    assert score == 100.0
