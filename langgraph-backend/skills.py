"""Load the team's research guidance progressively, one chapter at a time."""
import os
from pathlib import Path
from typing import NamedTuple


class ChapterSkill(NamedTuple):
    id: str
    title: str
    filename: str


CHAPTERS = (
    ChapterSkill("company", "公司质地与竞争格局", "ch1-公司质地.md"),
    ChapterSkill("thesis", "投资逻辑、增长驱动与预期差", "ch2-投资逻辑.md"),
    ChapterSkill("financials", "财务验证与估值定位", "ch3-财务估值.md"),
    ChapterSkill("risks", "风险因素", "ch4-风险因素.md"),
    ChapterSkill("conclusion", "核心结论", "ch5-核心结论.md"),
)


def skill_root() -> Path:
    configured = os.environ.get("RESEARCH_SKILL_DIR")
    return Path(configured) if configured else Path(__file__).resolve().parents[1] / "skills" / "research" / "references"


def list_chapters() -> list[dict[str, str]]:
    """Cheap chapter catalog, suitable for planning without reading all guides."""
    return [{"id": chapter.id, "title": chapter.title} for chapter in CHAPTERS]


def load_chapter_skill(chapter_id: str) -> dict[str, str]:
    """Load only the selected chapter and shared citation rules at writing time."""
    chapter = next((item for item in CHAPTERS if item.id == chapter_id), None)
    if chapter is None:
        raise ValueError(f"未知章节: {chapter_id}")
    root = skill_root()
    return {"id": chapter.id, "title": chapter.title,
            "chapter_guidance": (root / chapter.filename).read_text(encoding="utf-8"),
            "citation_guidance": (root / "溯源与交叉验证手册.md").read_text(encoding="utf-8")}
