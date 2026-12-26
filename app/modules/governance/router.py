import json
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.modules.governance.schemas import (
    HeritageReviewCreateRequest,
    HeritageReviewOut,
    ModerationReportCreateRequest,
    ModerationReportOut,
    ModerationReportResolveRequest,
    ResearcherApplicationCreateRequest,
    ResearcherApplicationOut,
    ResearcherApplicationReviewRequest,
)

router = APIRouter(tags=["governance"])


@router.post(
    "/researchers/applications",
    response_model=ResearcherApplicationOut,
    status_code=status.HTTP_201_CREATED,
)
async def submit_researcher_application(
    payload: ResearcherApplicationCreateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        row = (
            await db.execute(
                text(
                    """
                    INSERT INTO researcher_applications (
                        user_id, institution, specialization, academic_profile_url, credential_doc_key
                    )
                    VALUES (
                        :user_id, :institution, :specialization, :academic_profile_url, :credential_doc_key
                    )
                    RETURNING *
                    """
                ),
                {
                    "user_id": current_user["user_id"],
                    "institution": payload.institution.strip(),
                    "specialization": payload.specialization.strip(),
                    "academic_profile_url": payload.academic_profile_url.strip()
                    if payload.academic_profile_url
                    else None,
                    "credential_doc_key": payload.credential_doc_key.strip(),
                },
            )
        ).mappings().first()
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You already have a pending researcher application",
        )

    data = dict(row)
    data["username"] = current_user["username"]
    data["full_name"] = current_user["full_name"]
    return ResearcherApplicationOut(**data)


@router.get("/researchers/applications/me", response_model=list[ResearcherApplicationOut])
async def list_my_researcher_applications(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            text(
                """
                SELECT ra.*, u.username, u.full_name
                FROM researcher_applications ra
                JOIN users u ON u.user_id = ra.user_id
                WHERE ra.user_id = :user_id
                ORDER BY ra.submitted_at DESC
                """
            ),
            {"user_id": current_user["user_id"]},
        )
    ).mappings().all()
    return [ResearcherApplicationOut(**dict(r)) for r in rows]


@router.get(
    "/admin/researchers",
    response_model=list[ResearcherApplicationOut],
    dependencies=[Depends(require_roles("administrator"))],
)
async def list_researcher_applications_admin(
    status_filter: Literal["pending", "approved", "rejected"] | None = Query(default="pending", alias="status"),
    db: AsyncSession = Depends(get_db),
):
    where_sql = "WHERE ra.status = :status" if status_filter else ""
    params = {"status": status_filter} if status_filter else {}
    rows = (
        await db.execute(
            text(
                f"""
                SELECT ra.*, u.username, u.full_name
                FROM researcher_applications ra
                JOIN users u ON u.user_id = ra.user_id
                {where_sql}
                ORDER BY ra.submitted_at ASC
                """
            ),
            params,
        )
    ).mappings().all()
    return [ResearcherApplicationOut(**dict(r)) for r in rows]


@router.patch(
    "/admin/researchers/{application_id}",
    response_model=ResearcherApplicationOut,
)
async def review_researcher_application(
    application_id: UUID,
    payload: ResearcherApplicationReviewRequest,
    current_user: dict[str, Any] = Depends(require_roles("administrator")),
    db: AsyncSession = Depends(get_db),
):
    app_row = (
        await db.execute(
            text("SELECT * FROM researcher_applications WHERE application_id = :id"),
            {"id": application_id},
        )
    ).mappings().first()
    if not app_row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Application not found")
    if app_row["status"] != "pending":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Application has already been reviewed")

    updated = (
        await db.execute(
            text(
                """
                UPDATE researcher_applications
                   SET status = :status,
                       reviewed_by = :reviewed_by,
                       review_notes = :review_notes,
                       reviewed_at = NOW()
                 WHERE application_id = :id
                RETURNING *
                """
            ),
            {
                "id": application_id,
                "status": payload.decision,
                "reviewed_by": current_user["user_id"],
                "review_notes": payload.review_notes,
            },
        )
    ).mappings().first()

    if payload.decision == "approved":
        await db.execute(
            text(
                """
                INSERT INTO user_roles (user_id, role_id, assigned_by)
                SELECT :user_id, role_id, :assigned_by
                FROM roles
                WHERE role_key = 'researcher_historian'
                ON CONFLICT DO NOTHING
                """
            ),
            {"user_id": app_row["user_id"], "assigned_by": current_user["user_id"]},
        )
        await db.execute(
            text("UPDATE users SET is_verified_badge = TRUE WHERE user_id = :user_id"),
            {"user_id": app_row["user_id"]},
        )

    await db.commit()

    user_row = (
        await db.execute(
            text("SELECT username, full_name FROM users WHERE user_id = :user_id"),
            {"user_id": app_row["user_id"]},
        )
    ).mappings().first()

    data = dict(updated)
    data["username"] = user_row["username"] if user_row else None
    data["full_name"] = user_row["full_name"] if user_row else None
    return ResearcherApplicationOut(**data)


@router.post(
    "/contents/{content_id}/reviews",
    response_model=HeritageReviewOut,
    status_code=status.HTTP_201_CREATED,
)
async def upsert_heritage_review(
    content_id: UUID,
    payload: HeritageReviewCreateRequest,
    current_user: dict[str, Any] = Depends(require_roles("researcher_historian", "administrator")),
    db: AsyncSession = Depends(get_db),
):
    content_exists = await db.scalar(
        text("SELECT 1 FROM contents WHERE content_id = :content_id"),
        {"content_id": content_id},
    )
    if not content_exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Content not found")

    # trg_sync_heritage_review updates contents.verification_status automatically on INSERT/UPDATE
    review_row = (
        await db.execute(
            text(
                """
                INSERT INTO heritage_reviews (content_id, reviewer_id, verdict, review_notes, sources_json)
                VALUES (:content_id, :reviewer_id, :verdict, :review_notes, CAST(:sources_json AS JSONB))
                ON CONFLICT (content_id, reviewer_id) DO UPDATE
                   SET verdict = EXCLUDED.verdict,
                       review_notes = EXCLUDED.review_notes,
                       sources_json = EXCLUDED.sources_json,
                       reviewed_at = NOW()
                RETURNING *
                """
            ),
            {
                "content_id": content_id,
                "reviewer_id": current_user["user_id"],
                "verdict": payload.verdict,
                "review_notes": payload.review_notes.strip(),
                "sources_json": json.dumps(payload.sources_json),
            },
        )
    ).mappings().first()
    await db.commit()

    verification_status = await db.scalar(
        text("SELECT verification_status::text FROM contents WHERE content_id = :content_id"),
        {"content_id": content_id},
    )

    return HeritageReviewOut(
        review_id=review_row["review_id"],
        content_id=review_row["content_id"],
        reviewer_id=review_row["reviewer_id"],
        reviewer_username=current_user["username"],
        reviewer_full_name=current_user["full_name"],
        reviewer_verified_badge=bool(current_user["is_verified_badge"]),
        verdict=review_row["verdict"],
        review_notes=review_row["review_notes"],
        sources_json=list(review_row["sources_json"] or []),
        reviewed_at=review_row["reviewed_at"],
        content_verification_status=verification_status,
    )


@router.get("/contents/{content_id}/reviews", response_model=list[HeritageReviewOut])
async def list_heritage_reviews(content_id: UUID, db: AsyncSession = Depends(get_db)):
    content_status = await db.scalar(
        text("SELECT verification_status::text FROM contents WHERE content_id = :content_id"),
        {"content_id": content_id},
    )
    if content_status is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Content not found")

    rows = (
        await db.execute(
            text(
                """
                SELECT hr.*, u.username AS reviewer_username, u.full_name AS reviewer_full_name,
                       u.is_verified_badge AS reviewer_verified_badge
                FROM heritage_reviews hr
                JOIN users u ON u.user_id = hr.reviewer_id
                WHERE hr.content_id = :content_id
                ORDER BY hr.reviewed_at DESC
                """
            ),
            {"content_id": content_id},
        )
    ).mappings().all()

    return [
        HeritageReviewOut(
            review_id=r["review_id"],
            content_id=r["content_id"],
            reviewer_id=r["reviewer_id"],
            reviewer_username=r["reviewer_username"],
            reviewer_full_name=r["reviewer_full_name"],
            reviewer_verified_badge=bool(r["reviewer_verified_badge"]),
            verdict=r["verdict"],
            review_notes=r["review_notes"],
            sources_json=list(r["sources_json"] or []),
            reviewed_at=r["reviewed_at"],
            content_verification_status=content_status,
        )
        for r in rows
    ]


@router.post("/reports", response_model=ModerationReportOut, status_code=status.HTTP_201_CREATED)
async def create_moderation_report(
    payload: ModerationReportCreateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row = (
        await db.execute(
            text(
                """
                INSERT INTO moderation_reports (
                    reporter_id, target_type, target_id, reason_category, details
                )
                VALUES (
                    :reporter_id, :target_type, :target_id, :reason_category, :details
                )
                RETURNING *
                """
            ),
            {
                "reporter_id": current_user["user_id"],
                "target_type": payload.target_type,
                "target_id": payload.target_id,
                "reason_category": payload.reason_category,
                "details": payload.details,
            },
        )
    ).mappings().first()
    await db.commit()
    return ModerationReportOut(**dict(row))


@router.get(
    "/moderation/reports",
    response_model=list[ModerationReportOut],
    dependencies=[Depends(require_roles("moderator", "administrator"))],
)
async def list_moderation_reports_fifo(
    status_filter: Literal["open", "in_review", "resolved_removed", "resolved_dismissed"] | None = Query(
        default="open", alias="status"
    ),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    where_sql = "WHERE status = CAST(:status AS report_status_enum)" if status_filter else ""
    params: dict[str, Any] = {"limit": limit, "offset": offset}
    if status_filter:
        params["status"] = status_filter

    rows = (
        await db.execute(
            text(
                f"""
                SELECT *
                FROM moderation_reports
                {where_sql}
                ORDER BY created_at ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            params,
        )
    ).mappings().all()
    return [ModerationReportOut(**dict(r)) for r in rows]


@router.patch("/moderation/reports/{report_id}", response_model=ModerationReportOut)
async def resolve_moderation_report(
    report_id: UUID,
    payload: ModerationReportResolveRequest,
    current_user: dict[str, Any] = Depends(require_roles("moderator", "administrator")),
    db: AsyncSession = Depends(get_db),
):
    existing = (
        await db.execute(
            text("SELECT * FROM moderation_reports WHERE report_id = :report_id"),
            {"report_id": report_id},
        )
    ).mappings().first()
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")

    is_resolved = payload.status in ("resolved_removed", "resolved_dismissed")
    updated = (
        await db.execute(
            text(
                """
                UPDATE moderation_reports
                   SET status = CAST(:status AS report_status_enum),
                       assigned_moderator_id = :moderator_id,
                       resolution_notes = COALESCE(:resolution_notes, resolution_notes),
                       resolved_at = CASE WHEN :is_resolved THEN NOW() ELSE resolved_at END
                 WHERE report_id = :report_id
                RETURNING *
                """
            ),
            {
                "report_id": report_id,
                "status": payload.status,
                "moderator_id": current_user["user_id"],
                "resolution_notes": payload.resolution_notes,
                "is_resolved": is_resolved,
            },
        )
    ).mappings().first()

    if payload.status == "resolved_removed":
        if existing["target_type"] == "content":
            await db.execute(
                text(
                    """
                    UPDATE contents
                       SET moderation_status = 'removed'
                     WHERE content_id = :target_id
                    """
                ),
                {"target_id": existing["target_id"]},
            )
        elif existing["target_type"] == "comment":
            await db.execute(
                text(
                    """
                    UPDATE comments
                       SET moderation_status = 'removed'
                     WHERE comment_id = :target_id
                    """
                ),
                {"target_id": existing["target_id"]},
            )

    await db.commit()
    return ModerationReportOut(**dict(updated))