"""Shared domain state for the proposed research workflow; not persisted by itself."""
from typing import Any, Literal, TypedDict


class Source(TypedDict, total=False):
    source_id: str
    kind: str
    title: str
    publisher: str | None
    published: str | None
    retrieved_at: str
    url: str | None
    locator: str | None
    excerpt: str | None


class Evidence(TypedDict, total=False):
    field: str
    value: Any
    unit: str | None
    period: str | None
    basis: str | None
    source_id: str
    locator: str
    excerpt: str
    status: Literal["unverified", "verified", "conflict"]


class ResearchState(TypedDict, total=False):
    task_id: str
    ticker: str
    company_name: str
    as_of: str
    chapters: list[dict[str, str]]
    candidate_sources: list[Source]
    selected_source_ids: list[str]
    evidence: list[Evidence]
    missing: list[str]
    conflicts: list[dict[str, Any]]
    chapter_drafts: dict[str, Any]
    review_findings: list[dict[str, Any]]
    final_draft: list[dict[str, Any]]
    stage: str
    errors: list[dict[str, str]]
