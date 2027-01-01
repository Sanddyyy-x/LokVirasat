from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.rate_limit import rate_limit
from app.core.database import get_db
from app.core.security import get_optional_current_user
from app.modules.virasat.provider import GeminiAskProvider
from app.modules.virasat.schemas import (
    VirasatAskRequest,
    VirasatAskResponse,
    VirasatSourceCitation,
)

router = APIRouter(prefix="/virasat", tags=["virasat"])


@router.post(
    "/ask",
    response_model=VirasatAskResponse,
    dependencies=[Depends(rate_limit("virasat_ask", max_requests=10, window_seconds=60))],
)
async def ask_virasat(
    payload: VirasatAskRequest,
    _: dict[str, Any] | None = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
):
    conditions = [
        "c.visibility = 'public'",
        "c.moderation_status = 'published'",
    ]
    params: dict[str, Any] = {
        "q": payload.question.strip(),
        "limit": payload.limit_sources,
    }
    if payload.region_id is not None:
        conditions.append("c.region_id = :region_id")
        params["region_id"] = payload.region_id
    if payload.category_id is not None:
        conditions.append("c.category_id = :category_id")
        params["category_id"] = payload.category_id

    rows = (
        await db.execute(
            text(
                f"""
                SELECT
                    c.content_id,
                    c.content_type::text AS content_type,
                    c.title,
                    c.caption_or_summary,
                    c.verification_status::text AS verification_status,
                    r.name AS region_name,
                    hc.name AS category_name,
                    ts_rank_cd(c.search_vector, plainto_tsquery('english', :q)) AS rank
                FROM contents c
                LEFT JOIN regions r ON r.region_id = c.region_id
                LEFT JOIN heritage_categories hc ON hc.category_id = c.category_id
                WHERE {' AND '.join(conditions)}
                ORDER BY rank DESC, c.published_at DESC NULLS LAST
                LIMIT :limit
                """
            ),
            params,
        )
    ).mappings().all()

    sources = [dict(r) for r in rows]
    citations = [
        VirasatSourceCitation(
            content_id=s["content_id"],
            content_type=s["content_type"],
            title=s["title"],
            region_name=s["region_name"],
            category_name=s["category_name"],
            verification_status=s["verification_status"],
        )
        for s in sources
    ]

    api_key = getattr(settings, "gemini_api_key", None)
    model = getattr(settings, "gemini_model", "gemini-2.5-flash")
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AskVirasat AI provider is not configured on the server",
        )

    provider = GeminiAskProvider(api_key=api_key, model=model)
    try:
        answer = await provider.generate_answer(
            question=payload.question.strip(),
            history=[t.model_dump() for t in payload.history],
            sources=sources,
        )
    except RuntimeError as exc:
        code = str(exc)
        if code == "RATE_LIMIT":
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="AI provider rate limit reached")
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to generate grounded response")

    return VirasatAskResponse(
        answer=answer,
        provider=provider.provider_name,
        model=provider.model_name,
        grounded=len(citations) > 0,
        citations=citations,
    )
