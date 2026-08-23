from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


EvidenceTier = Literal[
    "official_structured",
    "official_document",
    "official_notice",
    "student_review",
]


class EvidenceItem(BaseModel):
    evidence_id: str
    source_tier: EvidenceTier
    source_type: str
    title: str
    record_id: str | None = None
    source_url: str | None = None
    source_updated_at: datetime | None = None
    retrieved_score: float | None = Field(default=None, ge=0, le=1)
    fields: list[str] = Field(default_factory=list)
    snippet: str


class ConfidenceBreakdown(BaseModel):
    score: float = Field(ge=0, le=1)
    level: Literal["high", "medium", "low", "insufficient"]
    answer_status: Literal["answered", "partial", "abstained"]
    retrieval_score: float
    source_authority: float
    freshness_score: float
    evidence_consistency: float
    field_completeness: float
    reasons: list[str] = Field(default_factory=list)
