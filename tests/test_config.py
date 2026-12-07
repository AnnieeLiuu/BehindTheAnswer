import pytest

from bta.config import PLATFORMS, Question, load_questions


def test_load_questions_parses_yaml(tmp_path):
    p = tmp_path / "q.yaml"
    p.write_text("- {id: skincare-01, category: skincare, text: 敏感肌防曬推薦？}\n", encoding="utf-8")
    qs = load_questions(p)
    assert qs == [Question(id="skincare-01", category="skincare", text="敏感肌防曬推薦？")]


def test_duplicate_ids_rejected(tmp_path):
    p = tmp_path / "q.yaml"
    p.write_text("- {id: a, category: tech, text: x}\n- {id: a, category: tech, text: y}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        load_questions(p)


def test_unknown_category_rejected(tmp_path):
    p = tmp_path / "q.yaml"
    p.write_text("- {id: a, category: food, text: x}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_questions(p)


def test_repo_question_bank_is_valid():
    qs = load_questions()
    assert sum(q.category == "skincare" for q in qs) == 15
    assert sum(q.category == "tech" for q in qs) == 15


def test_platforms_are_fixed():
    assert PLATFORMS == ("chatgpt", "gemini", "google_ai_overview", "google_ai_mode")
