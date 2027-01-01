from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_optional_current_user
from app.modules.contents.schemas import ContentFeedResponse
from app.modules.recommendations.service import build_for_you_feed

router = APIRouter(prefix="/recommendations", tags=["recommendations"])


@router.get("/for-you", response_model=ContentFeedResponse)
async def get_for_you_feed(
    content_type: Literal["post", "reel", "article"] | None = Query(default=None),
    region_id: int | None = Query(default=None),
    category_id: int | None = Query(default=None),
    session_id: str | None = Query(default=None, min_length=4, max_length=80),
    feed_source: Literal["home", "reels", "explore", "search", "community", "creator_profile"] = Query(default="home"),
    exploration_rate: float = Query(default=0.05, ge=0.0, le=0.5),
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    current_user: dict[str, Any] | None = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
):
    viewer_id: UUID | None = current_user["user_id"] if current_user else None
    return await build_for_you_feed(
        db,
        viewer_id=viewer_id,
        session_id=session_id,
        content_type=content_type,
        region_id=region_id,
        category_id=category_id,
        limit=limit,
        offset=offset,
        exploration_rate=exploration_rate,
        feed_source=feed_source,
    )
