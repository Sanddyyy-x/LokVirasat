from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_user, get_optional_current_user
from app.modules.communities.schemas import (
    CommunityFeedResponse,
    CommunityMemberOut,
    CommunityOut,
    CreateCommunityRequest,
    MembershipActionOut,
    UpdateMemberRequest,
)
from app.modules.contents.router import _fetch_viewer_content_states
from app.modules.contents.schemas import AuthorSummaryOut, ContentOut

router = APIRouter(prefix="/communities", tags=["communities"])


async def _get_community_or_404(db: AsyncSession, slug: str) -> dict[str, Any]:
    row = (
        await db.execute(
            text("SELECT * FROM communities WHERE slug = :slug"),
            {"slug": slug.strip().lower()},
        )
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Community not found")
    return dict(row)


async def _get_membership(
    db: AsyncSession,
    community_id: UUID,
    user_id: UUID | None,
) -> dict[str, Any] | None:
    if not user_id:
        return None
    row = (
        await db.execute(
            text(
                """
                SELECT member_role, status, joined_at
                FROM community_members
                WHERE community_id = :community_id AND user_id = :user_id
                """
            ),
            {"community_id": community_id, "user_id": user_id},
        )
    ).mappings().first()
    return dict(row) if row else None


@router.post("", response_model=CommunityOut, status_code=status.HTTP_201_CREATED)
async def create_community(
    payload: CreateCommunityRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    slug = payload.slug.strip().lower()
    try:
        row = (
            await db.execute(
                text(
                    """
                    INSERT INTO communities (
                        slug, name, description, banner_key, region_id,
                        category_id, created_by, privacy_type, member_count
                    )
                    VALUES (
                        :slug, :name, :description, :banner_key, :region_id,
                        :category_id, :created_by, :privacy_type, 1
                    )
                    RETURNING *
                    """
                ),
                {
                    "slug": slug,
                    "name": payload.name.strip(),
                    "description": payload.description,
                    "banner_key": payload.banner_key,
                    "region_id": payload.region_id,
                    "category_id": payload.category_id,
                    "created_by": current_user["user_id"],
                    "privacy_type": payload.privacy_type,
                },
            )
        ).mappings().first()

        await db.execute(
            text(
                """
                INSERT INTO community_members (community_id, user_id, member_role, status)
                VALUES (:community_id, :user_id, 'admin', 'active')
                """
            ),
            {"community_id": row["community_id"], "user_id": current_user["user_id"]},
        )
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Community slug already exists")

    data = dict(row)
    data["is_member"] = True
    data["member_role"] = "admin"
    data["membership_status"] = "active"
    return CommunityOut(**data)


@router.get("", response_model=list[CommunityOut])
async def list_communities(
    q: str | None = Query(default=None, min_length=1, max_length=120),
    region_id: int | None = Query(default=None),
    category_id: int | None = Query(default=None),
    privacy_type: Literal["public", "private"] | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    current_user: dict[str, Any] | None = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
):
    conditions = ["1=1"]
    params: dict[str, Any] = {
        "limit": limit,
        "offset": offset,
        "viewer_id": current_user["user_id"] if current_user else None,
    }
    if q:
        conditions.append("(LOWER(c.name) LIKE :q OR LOWER(COALESCE(c.description, '')) LIKE :q)")
        params["q"] = f"%{q.strip().lower()}%"
    if region_id is not None:
        conditions.append("c.region_id = :region_id")
        params["region_id"] = region_id
    if category_id is not None:
        conditions.append("c.category_id = :category_id")
        params["category_id"] = category_id
    if privacy_type:
        conditions.append("c.privacy_type = :privacy_type")
        params["privacy_type"] = privacy_type

    rows = (
        await db.execute(
            text(
                f"""
                SELECT c.*,
                       (cm.user_id IS NOT NULL AND cm.status = 'active') AS is_member,
                       cm.member_role,
                       cm.status AS membership_status
                FROM communities c
                LEFT JOIN community_members cm
                  ON cm.community_id = c.community_id AND cm.user_id = :viewer_id
                WHERE {' AND '.join(conditions)}
                ORDER BY c.member_count DESC, c.created_at DESC
                LIMIT :limit OFFSET :offset
                """
            ),
            params,
        )
    ).mappings().all()

    return [CommunityOut(**dict(r)) for r in rows]


@router.get("/{slug}", response_model=CommunityOut)
async def get_community(
    slug: str,
    current_user: dict[str, Any] | None = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
):
    community = await _get_community_or_404(db, slug)
    viewer_id = current_user["user_id"] if current_user else None
    membership = await _get_membership(db, community["community_id"], viewer_id)

    community["is_member"] = bool(membership and membership["status"] == "active")
    community["member_role"] = membership["member_role"] if membership else None
    community["membership_status"] = membership["status"] if membership else None
    return CommunityOut(**community)


@router.post("/{slug}/join", response_model=MembershipActionOut)
async def join_community(
    slug: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    community = await _get_community_or_404(db, slug)
    community_id = community["community_id"]
    user_id = current_user["user_id"]

    existing = await _get_membership(db, community_id, user_id)
    if existing:
        if existing["status"] == "banned":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Banned from this community")
        return MembershipActionOut(
            community_id=community_id,
            user_id=user_id,
            member_role=existing["member_role"],
            status=existing["status"],
            member_count=community["member_count"],
        )

    target_status = "active" if community["privacy_type"] == "public" else "pending"
    await db.execute(
        text(
            """
            INSERT INTO community_members (community_id, user_id, member_role, status)
            VALUES (:community_id, :user_id, 'member', :status)
            """
        ),
        {"community_id": community_id, "user_id": user_id, "status": target_status},
    )

    if target_status == "active":
        member_count = await db.scalar(
            text(
                """
                UPDATE communities
                   SET member_count = member_count + 1
                 WHERE community_id = :community_id
                RETURNING member_count
                """
            ),
            {"community_id": community_id},
        )
    else:
        member_count = community["member_count"]

    await db.commit()
    return MembershipActionOut(
        community_id=community_id,
        user_id=user_id,
        member_role="member",
        status=target_status,
        member_count=int(member_count),
    )


@router.delete("/{slug}/leave", response_model=MembershipActionOut)
async def leave_community(
    slug: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    community = await _get_community_or_404(db, slug)
    community_id = community["community_id"]
    user_id = current_user["user_id"]

    existing = await _get_membership(db, community_id, user_id)
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not a member of this community")

    if existing["member_role"] == "admin" and existing["status"] == "active":
        other_admins = await db.scalar(
            text(
                """
                SELECT COUNT(*)
                FROM community_members
                WHERE community_id = :community_id
                  AND member_role = 'admin'
                  AND status = 'active'
                  AND user_id <> :user_id
                """
            ),
            {"community_id": community_id, "user_id": user_id},
        )
        if not other_admins:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot leave while you are the only active admin",
            )

    await db.execute(
        text("DELETE FROM community_members WHERE community_id = :community_id AND user_id = :user_id"),
        {"community_id": community_id, "user_id": user_id},
    )

    if existing["status"] == "active":
        member_count = await db.scalar(
            text(
                """
                UPDATE communities
                   SET member_count = GREATEST(member_count - 1, 0)
                 WHERE community_id = :community_id
                RETURNING member_count
                """
            ),
            {"community_id": community_id},
        )
    else:
        member_count = community["member_count"]

    await db.commit()
    return MembershipActionOut(
        community_id=community_id,
        user_id=user_id,
        member_role=None,
        status="left",
        member_count=int(member_count),
    )


@router.get("/{slug}/members", response_model=list[CommunityMemberOut])
async def list_community_members(
    slug: str,
    status_filter: Literal["active", "pending", "banned"] = Query(default="active", alias="status"),
    current_user: dict[str, Any] | None = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
):
    community = await _get_community_or_404(db, slug)
    community_id = community["community_id"]
    viewer_id = current_user["user_id"] if current_user else None
    viewer_roles = set((current_user or {}).get("roles") or [])
    is_platform_staff = bool(viewer_roles.intersection({"moderator", "administrator"}))

    membership = await _get_membership(db, community_id, viewer_id)
    is_community_staff = bool(
        membership and membership["status"] == "active" and membership["member_role"] in ("admin", "community_mod")
    )

    if status_filter != "active" and not (is_community_staff or is_platform_staff):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only community moderators/admins or staff can view pending or banned members",
        )

    rows = (
        await db.execute(
            text(
                """
                SELECT
                    u.user_id,
                    u.username,
                    u.full_name,
                    u.is_verified_badge,
                    cm.member_role,
                    cm.status,
                    cm.joined_at
                FROM community_members cm
                JOIN users u ON u.user_id = cm.user_id
                WHERE cm.community_id = :community_id AND cm.status = :status
                ORDER BY
                    CASE cm.member_role WHEN 'admin' THEN 1 WHEN 'community_mod' THEN 2 ELSE 3 END,
                    cm.joined_at ASC
                """
            ),
            {"community_id": community_id, "status": status_filter},
        )
    ).mappings().all()

    return [CommunityMemberOut(**dict(r)) for r in rows]


@router.patch("/{slug}/members/{target_user_id}", response_model=CommunityMemberOut)
async def update_community_member(
    slug: str,
    target_user_id: UUID,
    payload: UpdateMemberRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    community = await _get_community_or_404(db, slug)
    community_id = community["community_id"]
    viewer_roles = set(current_user.get("roles") or [])
    is_platform_admin = "administrator" in viewer_roles

    actor_membership = await _get_membership(db, community_id, current_user["user_id"])
    is_community_admin = bool(
        actor_membership and actor_membership["status"] == "active" and actor_membership["member_role"] == "admin"
    )
    if not (is_community_admin or is_platform_admin):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Community admin access required")

    target_membership = await _get_membership(db, community_id, target_user_id)
    if not target_membership:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member record not found")

    next_status = payload.status if payload.status is not None else target_membership["status"]
    next_role = payload.member_role if payload.member_role is not None else target_membership["member_role"]

    await db.execute(
        text(
            """
            UPDATE community_members
               SET status = :status, member_role = :member_role
             WHERE community_id = :community_id AND user_id = :user_id
            """
        ),
        {
            "community_id": community_id,
            "user_id": target_user_id,
            "status": next_status,
            "member_role": next_role,
        },
    )

    was_active = target_membership["status"] == "active"
    is_now_active = next_status == "active"
    if not was_active and is_now_active:
        await db.execute(
            text("UPDATE communities SET member_count = member_count + 1 WHERE community_id = :community_id"),
            {"community_id": community_id},
        )
    elif was_active and not is_now_active:
        await db.execute(
            text("UPDATE communities SET member_count = GREATEST(member_count - 1, 0) WHERE community_id = :community_id"),
            {"community_id": community_id},
        )

    await db.commit()

    row = (
        await db.execute(
            text(
                """
                SELECT
                    u.user_id,
                    u.username,
                    u.full_name,
                    u.is_verified_badge,
                    cm.member_role,
                    cm.status,
                    cm.joined_at
                FROM community_members cm
                JOIN users u ON u.user_id = cm.user_id
                WHERE cm.community_id = :community_id AND cm.user_id = :user_id
                """
            ),
            {"community_id": community_id, "user_id": target_user_id},
        )
    ).mappings().first()
    return CommunityMemberOut(**dict(row))


@router.get("/{slug}/contents", response_model=CommunityFeedResponse)
async def list_community_contents(
    slug: str,
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    current_user: dict[str, Any] | None = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
):
    community = await _get_community_or_404(db, slug)
    community_id = community["community_id"]
    viewer_id = current_user["user_id"] if current_user else None
    viewer_roles = set((current_user or {}).get("roles") or [])
    is_staff = bool(viewer_roles.intersection({"moderator", "administrator"}))

    membership = await _get_membership(db, community_id, viewer_id)
    is_active_member = bool(membership and membership["status"] == "active")

    if community["privacy_type"] == "private" and not (is_active_member or is_staff):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active membership required to view this private community feed",
        )

    visibility_clause = (
        "c.visibility IN ('public', 'community_only')"
        if (is_active_member or is_staff)
        else "c.visibility = 'public'"
    )

    rows = (
        await db.execute(
            text(
                f"""
                SELECT
                    c.content_id,
                    c.content_type::text AS content_type,
                    c.title,
                    c.caption_or_summary,
                    c.language_code,
                    c.region_id,
                    r.name AS region_name,
                    c.category_id,
                    hc.name AS category_name,
                    c.community_id,
                    c.historical_era,
                    c.tags,
                    c.visibility::text AS visibility,
                    c.moderation_status::text AS moderation_status,
                    c.verification_status::text AS verification_status,
                    c.like_count,
                    c.comment_count,
                    c.save_count,
                    c.view_count,
                    c.published_at,
                    c.created_at,
                    c.updated_at,
                    u.user_id AS author_user_id,
                    u.username AS author_username,
                    u.full_name AS author_full_name,
                    u.is_verified_badge AS author_is_verified_badge
                FROM contents c
                JOIN users u ON u.user_id = c.author_id
                LEFT JOIN regions r ON r.region_id = c.region_id
                LEFT JOIN heritage_categories hc ON hc.category_id = c.category_id
                WHERE c.community_id = :community_id
                  AND c.moderation_status = 'published'
                  AND {visibility_clause}
                ORDER BY c.published_at DESC NULLS LAST, c.created_at DESC
                LIMIT :fetch_limit OFFSET :offset
                """
            ),
            {"community_id": community_id, "fetch_limit": limit + 1, "offset": offset},
        )
    ).mappings().all()

    has_more = len(rows) > limit
    page_rows = rows[:limit]
    content_ids = [row["content_id"] for row in page_rows]
    liked_ids, saved_ids = await _fetch_viewer_content_states(db, viewer_id, content_ids)

    items = [
        ContentOut(
            content_id=row["content_id"],
            content_type=row["content_type"],
            title=row["title"],
            caption_or_summary=row["caption_or_summary"],
            language_code=row["language_code"],
            region_id=row["region_id"],
            region_name=row["region_name"],
            category_id=row["category_id"],
            category_name=row["category_name"],
            community_id=row["community_id"],
            historical_era=row["historical_era"],
            tags=list(row["tags"] or []),
            visibility=row["visibility"],
            moderation_status=row["moderation_status"],
            verification_status=row["verification_status"],
            like_count=row["like_count"],
            comment_count=row["comment_count"],
            save_count=row["save_count"],
            view_count=row["view_count"],
            is_liked=row["content_id"] in liked_ids,
            is_saved=row["content_id"] in saved_ids,
            published_at=row["published_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            author=AuthorSummaryOut(
                user_id=row["author_user_id"],
                username=row["author_username"],
                full_name=row["author_full_name"],
                is_verified_badge=row["author_is_verified_badge"],
            ),
        )
        for row in page_rows
    ]

    return CommunityFeedResponse(
        community_id=community_id,
        slug=community["slug"],
        items=items,
        limit=limit,
        offset=offset,
        has_more=has_more,
    )