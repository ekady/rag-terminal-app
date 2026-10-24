"""Pydantic schemas shared by retrieval, LLM calls, and the LangGraph state."""

from typing import Literal

from pydantic import BaseModel, Field


class Evidence(BaseModel):
    source: Literal["doc", "note", "past_ticket"]
    ref: str = Field(description='"Runbook.md §Deployment" | "note#12" | "ticket#881"')
    why_relevant: str


class TicketAnalysis(BaseModel):
    summary: str
    category: str
    suggested_priority: Literal["low", "medium", "high", "critical"]
    probable_cause: str
    confidence: Literal["high", "medium", "low"]
    suggested_steps: list[str]
    evidence: list[Evidence]
    missing_info: list[str]
    draft_reply: str | None = None


class ExtractedFacts(BaseModel):
    symptoms: list[str] = Field(default_factory=list)
    error_codes: list[str] = Field(default_factory=list)
    component: str | None = None
    environment: str | None = None
    customer_impact: str | None = None
    queries: list[str] = Field(
        default_factory=list,
        description="2-3 short, targeted knowledge-base search queries built from the facts above",
    )


class RouteChoice(BaseModel):
    route: Literal["analyze", "ask"]


class ProposedNote(BaseModel):
    content: str = Field(
        description="One atomic, self-contained fact with context and today's date"
    )
    tags: list[str] = Field(default_factory=list)


class RetrievedHit(BaseModel):
    source: Literal["doc", "note", "past_ticket"]
    ref: str
    content: str
    score: float
    section: str | None = None
    kind: str | None = None
    parent_content: str | None = None
    row_id: int | None = None
    created_at: str | None = None
    status: str | None = None
    supersedes_id: int | None = None


class Conflict(BaseModel):
    id: int
    content: str
    similarity: float
    status: str = "active"
