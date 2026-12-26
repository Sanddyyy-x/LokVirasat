from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.contents.schemas import ContentFeedResponse


class CreateCommunityRequest(BaseModel):
    slug: str = Field(min_length=3, max_length=90, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    name: str = Field(min_length=3, max_length=140)
    description: str | None = Field(default=None, max_length=2000)
    banner_key: str | None = Field(default=None, max_length=500)
    region_id: int | None = None
    category_id: int | None = None
    privacy_type: Literal["public", "private"] = "public"


class CommunityOut(BaseModel):
    community_id: UUID
    slug: str
    name: str
    description: str | None
    banner_key: str | None
    region_id: int | None
    category_id: int | None
    created_by: UUID
    privacy_type: str
    member_count: int
    is_member: bool = False
    member_role: str | None = None
    membership_status: str | None = None
    created_at: datetime
    updated_at: datetime


class MembershipActionOut(BaseModel):
    community_id: UUID
    user_id: UUID
    member_role: str | None = None
    status: str
    member_count: int


class CommunityMemberOut(BaseModel):
    user_id: UUID
    username: str
    full_name: str
    is_verified_badge: bool
    member_role: str
    status: str
    joined_at: datetime


class UpdateMemberRequest(BaseModel):
    status: Literal["active", "banned"] | None = None
    member_role: Literal["member", "community_mod", "admin"] | None = None


class CommunityFeedResponse(ContentFeedResponse):
    community_id: UUID
    slug: str