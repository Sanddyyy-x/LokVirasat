from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.recommendations.adapter import RecommendationAdapter


class BaselineFallbackAdapter:
    """Default cold-start / zero-history ranker using engagement + recency."""

    async def rank_candidates(
        self,
        *,
        user_id: UUID | None,
        session_id: str | None,
        candidates: list[dict[str, Any]],
        interactions: list[dict[str, Any]],
        search_queries: list[dict[str, Any]],
        limit: int,
        offset: int,
        exploration_rate: float = 0.05,
        feed_source: str = "home",
    ) -> list[UUID]:
        # Candidates arrive pre-ordered by time-decayed engagement score.
        sliced = candidates[offset : offset + limit]
        return [row["content_id"] for row in sliced]


async def fetch_candidate_contents(
    db: AsyncSession,
    *,
    content_type: str | None = None,
    region_id: int | None = None,
    category_id: int | None = None,
    max_candidates: int = 200,
) -> list[dict[str, Any]]:
    conditions = [
        "c.visibility = 'public'",
        "c.moderation_status = 'published'",
    ]
    params: dict[str, Any] = {"max_candidates": max_candidates}

    if content_type:
        conditions.append("c.content_type::text = :content_type")
        params["content_type"] = content_type
    if region_id is not None:
        conditions.append("c.region_id = :region_id")
        params["region_id"] = region_id
    if category_id is not None:
        conditions.append("c.category_id = :category_id")
        params["category_id"] = category_id

    rows = (
        await db.execute(
            text(
                f"""
                SELECT
                    c.content_id,
                    c.author_id,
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
                    u.username AS author_username,
                    u.full_name AS author_full_name,
                    u.is_verified_badge AS author_verified_badge,
                    (
                        (
                            c.like_count * 3.0
                            + c.save_count * 5.0
                            + c.comment_count * 4.0
                            + c.view_count * 0.2
                        )
                        / POWER(
                            GREATEST(
                                EXTRACT(EPOCH FROM (NOW() - COALESCE(c.published_at, c.created_at))) / 3600.0,
                                0.0
                            ) + 2.0,
                            1.2
                        )
                    ) AS baseline_score
                FROM contents c
                JOIN users u ON u.user_id = c.author_id
                LEFT JOIN regions r ON r.region_id = c.region_id
                LEFT JOIN heritage_categories hc ON hc.category_id = c.category_id
                WHERE {' AND '.join(conditions)}
                ORDER BY baseline_score DESC, c.published_at DESC NULLS LAST
                LIMIT :max_candidates
                """
            ),
            params,
        )
    ).mappings().all()
    return [dict(r) for r in rows]


async def fetch_user_telemetry(
    db: AsyncSession,
    *,
    user_id: UUID | None,
    session_id: str | None,
    interaction_limit: int = 250,
    search_limit: int = 50,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if user_id is None and not session_id:
        return [], []

    owner_clause = "user_id = :user_id" if user_id is not None else "session_id = :session_id"
    params: dict[str, Any] = {
        "user_id": user_id,
        "session_id": session_id,
        "interaction_limit": interaction_limit,
        "search_limit": search_limit,
    }

    interactions = (
        await db.execute(
            text(
                f"""
                SELECT
                    interaction_id,
                    user_id,
                    session_id,
                    content_id,
                    event_type,
                    feed_source,
                    dwell_ms,
                    watch_ms,
                    completion_pct,
                    position_index,
                    context_json,
                    occurred_at
                FROM user_interactions
                WHERE {owner_clause}
                ORDER BY occurred_at DESC
                LIMIT :interaction_limit
                """
            ),
            params,
        )
    ).mappings().all()

    searches = (
        await db.execute(
            text(
                f"""
                SELECT
                    search_id,
                    user_id,
                    session_id,
                    query_text,
                    region_id,
                    category_id,
                    content_type::text AS content_type,
                    result_count,
                    searched_at
                FROM search_queries
                WHERE {owner_clause}
                ORDER BY searched_at DESC
                LIMIT :search_limit
                """
            ),
            params,
        )
    ).mappings().all()

    return [dict(r) for r in interactions], [dict(r) for r in searches]


async def hydrate_viewer_flags(
    db: AsyncSession,
    *,
    viewer_id: UUID | None,
    content_ids: list[UUID],
) -> tuple[set[UUID], set[UUID]]:
    if viewer_id is None or not content_ids:
        return set(), set()

    liked_rows = (
        await db.execute(
            text(
                """
                SELECT content_id
                FROM content_likes
                WHERE user_id = :viewer_id AND content_id = ANY(:content_ids)
                """
            ),
            {"viewer_id": viewer_id, "content_ids": content_ids},
        )
    ).scalars().all()

    saved_rows = (
        await db.execute(
            text(
                """
                SELECT content_id
                FROM saved_items
                WHERE user_id = :viewer_id AND content_id = ANY(:content_ids)
                """
            ),
            {"viewer_id": viewer_id, "content_ids": content_ids},
        )
    ).scalars().all()

    return set(liked_rows), set(saved_rows)


async def build_for_you_feed(
    db: AsyncSession,
    *,
    viewer_id: UUID | None,
    session_id: str | None,
    content_type: str | None,
    region_id: int | None,
    category_id: int | None,
    limit: int,
    offset: int,
    exploration_rate: float = 0.05,
    feed_source: str = "home",
    adapter: RecommendationAdapter | None = None,
) -> dict[str, Any]:
    candidates = await fetch_candidate_contents(
        db,
        content_type=content_type,
        region_id=region_id,
        category_id=category_id,
    )
    if not candidates:
        return {"items": [], "limit": limit, "offset": offset, "has_more": False}

    interactions, searches = await fetch_user_telemetry(
        db,
        user_id=viewer_id,
        session_id=session_id,
    )

    active_adapter = adapter or BaselineFallbackAdapter()
    has_history = bool(interactions or searches)
    if not has_history and adapter is None:
        ordered_ids = await BaselineFallbackAdapter().rank_candidates(
            user_id=viewer_id,
            session_id=session_id,
            candidates=candidates,
            interactions=interactions,
            search_queries=searches,
            limit=limit + 1,
            offset=offset,
            exploration_rate=exploration_rate,
            feed_source=feed_source,
        )
    else:
        ordered_ids = await active_adapter.rank_candidates(
            user_id=viewer_id,
            session_id=session_id,
            candidates=candidates,
            interactions=interactions,
            search_queries=searches,
            limit=limit + 1,
            offset=offset,
            exploration_rate=exploration_rate,
            feed_source=feed_source,
        )

    by_id = {row["content_id"]: row for row in candidates}
    ordered_rows = [by_id[cid] for cid in ordered_ids if cid in by_id]

    # Append any remaining candidate items if an adapter returned a partial list
    seen_ids = {row["content_id"] for row in ordered_rows}
    if len(ordered_rows) < offset + limit + 1:
        for row in candidates:
            if row["content_id"] not in seen_ids:
                ordered_rows.append(row)
                seen_ids.add(row["content_id"])
            if len(ordered_rows) >= offset + limit + 1:
                break

    window = ordered_rows[offset : offset + limit + 1]
    has_more = len(window) > limit
    page = window[:limit]

    liked_ids, saved_ids = await hydrate_viewer_flags(
        db,
        viewer_id=viewer_id,
        content_ids=[row["content_id"] for row in page],
    )

    items = [
        {
            "content_id": row["content_id"],
            "content_type": row["content_type"],
            "title": row["title"],
            "caption_or_summary": row["caption_or_summary"],
            "language_code": row["language_code"],
            "region_id": row["region_id"],
            "region_name": row["region_name"],
            "category_id": row["category_id"],
            "category_name": row["category_name"],
            "community_id": row["community_id"],
            "historical_era": row["historical_era"],
            "tags": list(row["tags"] or []),
            "visibility": row["visibility"],
            "moderation_status": row["moderation_status"],
            "verification_status": row["verification_status"],
            "like_count": row["like_count"],
            "comment_count": row["comment_count"],
            "save_count": row["save_count"],
            "view_count": row["view_count"],
            "is_liked": row["content_id"] in liked_ids,
            "is_saved": row["content_id"] in saved_ids,
            "published_at": row["published_at"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "author": {
                "user_id": row["author_id"],
                "username": row["author_username"],
                "full_name": row["author_full_name"],
                "is_verified_badge": row["author_verified_badge"],
            },
            "reel_details": None,
            "article_details": None,
            "media_assets": [],
        }
        for row in page
    ]

    return {
        "items": items,
        "limit": limit,
        "offset": offset,
        "has_more": has_more,
    }
