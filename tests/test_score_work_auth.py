from rcip.scoring.work_authorization import classify_work_authorization


def test_lmia_friendly_language_scores_100():
    classification, score, rationale = classify_work_authorization(
        "This position is eligible for LMIA support under the RCIP program."
    )
    assert classification == "lmia_friendly"
    assert score == 100.0


def test_excludes_sponsorship_scores_0():
    classification, score, rationale = classify_work_authorization(
        "Applicants must be legally entitled to work in Canada; no sponsorship is available."
    )
    assert classification == "excludes_sponsorship"
    assert score == 0.0


def test_no_mention_scores_50():
    classification, score, rationale = classify_work_authorization(
        "We are looking for a reliable Service Advisor to join our team."
    )
    assert classification == "not_mentioned"
    assert score == 50.0


def test_none_text_scores_50():
    classification, score, rationale = classify_work_authorization(None)
    assert classification == "not_mentioned"
    assert score == 50.0


def test_exclusion_takes_priority_over_lmia_language():
    classification, score, _ = classify_work_authorization(
        "This LMIA-designated employer notes: canadian citizens and permanent residents only."
    )
    assert classification == "excludes_sponsorship"
    assert score == 0.0
