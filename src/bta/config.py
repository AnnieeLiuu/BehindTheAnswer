"""題庫與共用常數。題目放在 YAML，改題目不用改程式。"""

from collections import Counter
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, TypeAdapter

PLATFORMS: tuple[str, ...] = ("chatgpt", "gemini", "google_ai_overview", "google_ai_mode")

DEFAULT_QUESTIONS_PATH = Path(__file__).resolve().parents[2] / "data" / "questions.yaml"


class Question(BaseModel):
    id: str
    category: Literal["skincare", "tech"]
    text: str


def load_questions(path: Path = DEFAULT_QUESTIONS_PATH) -> list[Question]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or []
    questions = TypeAdapter(list[Question]).validate_python(raw)
    dupes = [qid for qid, n in Counter(q.id for q in questions).items() if n > 1]
    if dupes:
        raise ValueError(f"duplicate question ids: {dupes}")
    return questions
