from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


class ResearcherApplicationCreateRequest(BaseModel):
    institution: str = Field(min_length=2, max_length=160)
    specialization: str = Field(min_length=2, max_length=160)
    academic_profile_url: str | None = Field(default=None, max_length=500)
    credential_doc_key: str = Field(min_length=1, max_length=500)


class ResearcherApplicationOut(BaseModel):
    application_id: UUID
    user_id: UUID
    username: str | None = None
    full_name: str | None = None
    institution: str
    specialization: str
    academic_profile_url: str | None
    credential_doc_key: str
    status: str
    reviewed_by: UUID | None
    review_notes: str | None
    submitted_at: datetime
    reviewed_at: datetime | None


class ResearcherApplicationReviewRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    review_notes: str | None = Field(default=None, max_length=2000)


class HeritageReviewCreateRequest(BaseModel):
    verdict: Literal["verified", "needs_citation", "disputed"]
    review_notes: str = Field(min_length=1, max_length=4000)
    sources_json: list[dict[str, Any]] = Field(default_factory=list)


class HeritageReviewOut(BaseModel):
    review_id: UUID
    content_id: UUID
    reviewer_id: UUID
    reviewer_username: str
    reviewer_full_name: str
    reviewer_verified_badge: bool
    verdict: str
    review_notes: str
    sources_json: list[dict[str, Any]]
    reviewed_at: datetime
    content_verification_status: str


class ModerationReportCreateRequest(BaseModel):
    target_type: Literal["content", "comment", "user", "community"]
    target_id: UUID
    reason_category: Literal[
        "misinformation",
        "hate_speech",
        "off_topic",
        "copyright",
        "spam",
        "other",
    ]
    details: str | None = Field(default=None, max_length=2000)


class ModerationReportOut(BaseModel):
    report_id: UUID
    reporter_id: UUID
    target_type: str
    target_id: UUID
    reason_category: str
    details: str | None
    status: str
    assigned_moderator_id: UUID | None
    resolution_notes: str | None
    created_at: datetime
    resolved_at: datetime | None


class ModerationReportResolveRequest(BaseModel):
    status: Literal["in_review", "resolved_removed", "resolved_dismissed"]
    resolution_notes: str | None = Field(default=None, max_length=2000)