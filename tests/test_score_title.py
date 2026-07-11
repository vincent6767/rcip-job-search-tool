from rcip.scoring.title import score_title


def test_exact_match_scores_high():
    score, rationale = score_title("Technical Program Manager", ["Technical Program Manager", "Product Manager", "TPM"])
    assert score >= 95
    assert "Technical Program Manager" in rationale


def test_unrelated_title_scores_low():
    score, _ = score_title("Line Cook", ["Technical Program Manager", "Product Manager", "TPM"])
    assert score < 50


def test_partial_match_scores_moderate_to_high():
    score, _ = score_title("Senior Technical Program Manager", ["Technical Program Manager"])
    assert score >= 70


def test_no_target_titles_scores_zero():
    score, rationale = score_title("Line Cook", [])
    assert score == 0.0
    assert "no target titles" in rationale.lower()


def test_picks_best_matching_target_title():
    score, rationale = score_title("Line Cook", ["Administrator", "Assistant", "Line Cook"])
    assert score >= 95
    assert "Line Cook" in rationale
