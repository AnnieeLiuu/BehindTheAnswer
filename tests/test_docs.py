from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CLAUDE_MD_MAX_LINES = 80


def test_claude_md_within_limit():
    lines = (REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8").splitlines()
    assert len(lines) <= CLAUDE_MD_MAX_LINES, (
        f"CLAUDE.md 有 {len(lines)} 行，上限 {CLAUDE_MD_MAX_LINES}；細節請移到 docs/"
    )
