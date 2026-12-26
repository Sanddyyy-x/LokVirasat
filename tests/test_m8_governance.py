import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.database import AsyncSessionLocal
from app.main import app


@pytest.mark.asyncio
async def test_researcher_verification_heritage_review_and_moderation_fifo():
    suffix = uuid.uuid4().hex[:8]
    applicant_user = f"scholar_{suffix}"
    admin_user = f"gov_admin_{suffix}"
    creator_user = f"gov_creator_{suffix}"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Register applicant, creator, and admin
        app_reg = await client.post(
            "/auth/register",
            json={
                "username": applicant_user,
                "email": f"{applicant_user}@lokvirasat.dev",
                "password": "StrongPassword123",
                "full_name": "Historian Applicant",
            },
        )
        assert app_reg.status_code == 201
        app_headers = {"Authorization": f"Bearer {app_reg.json()['access_token']}"}

        creator_reg = await client.post(
            "/auth/register",
            json={
                "username": creator_user,
                "email": f"{creator_user}@lokvirasat.dev",
                "password": "StrongPassword123",
                "full_name": "Archive Creator",
                "is_creator": True,
            },
        )
        assert creator_reg.status_code == 201
        creator_headers = {"Authorization": f"Bearer {creator_reg.json()['access_token']}"}

        admin_reg = await client.post(
            "/auth/register",
            json={
                "username": admin_user,
                "email": f"{admin_user}@lokvirasat.dev",
                "password": "StrongPassword123",
                "full_name": "Platform Admin",
            },
        )
        assert admin_reg.status_code == 201
        admin_id = admin_reg.json()["user"]["user_id"]
        admin_headers = {"Authorization": f"Bearer {admin_reg.json()['access_token']}"}

        # Promote admin_user in DB for test verification
        async with AsyncSessionLocal() as session:
            await session.execute(
                text(
                    """
                    INSERT INTO user_roles (user_id, role_id)
                    SELECT :uid, role_id FROM roles WHERE role_key IN ('administrator', 'moderator')
                    ON CONFLICT DO NOTHING
                    """
                ),
                {"uid": admin_id},
            )
            await session.commit()

        # Re-login admin so JWT carries elevated roles
        admin_login = await client.post(
            "/auth/login",
            json={"email_or_username": admin_user, "password": "StrongPassword123"},
        )
        assert admin_login.status_code == 200
        admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

        # Stage A: Submit & approve researcher application
        submit_res = await client.post(
            "/researchers/applications",
            headers=app_headers,
            json={
                "institution": "ASI Heritage Wing",
                "specialization": "Rajasthani Architecture",
                "credential_doc_key": "private/credentials/sample.pdf",
            },
        )
        assert submit_res.status_code == 201
        application_id = submit_res.json()["application_id"]

        # Duplicate pending application is rejected with 409
        dup_res = await client.post(
            "/researchers/applications",
            headers=app_headers,
            json={
                "institution": "ASI Heritage Wing",
                "specialization": "Rajasthani Architecture",
                "credential_doc_key": "private/credentials/sample2.pdf",
            },
        )
        assert dup_res.status_code == 409

        approve_res = await client.patch(
            f"/admin/researchers/{application_id}",
            headers=admin_headers,
            json={"decision": "approved", "review_notes": "Verified credentials"},
        )
        assert approve_res.status_code == 200
        assert approve_res.json()["status"] == "approved"

        # Stage B: Publish content and submit heritage review (triggers verification_status sync)
        content_res = await client.post(
            "/contents",
            headers=creator_headers,
            json={
                "content_type": "post",
                "caption_or_summary": "Stepwell inscription notes",
                "visibility": "public",
            },
        )
        assert content_res.status_code == 201
        content_id = content_res.json()["content_id"]

        review_res = await client.post(
            f"/contents/{content_id}/reviews",
            headers=app_headers,
            json={
                "verdict": "verified",
                "review_notes": "Matches epigraphic survey.",
                "sources_json": [{"title": "Epigraphia Indica", "year": 1954}],
            },
        )
        assert review_res.status_code == 201
        assert review_res.json()["content_verification_status"] == "verified"

        # Moderation report + FIFO resolution
        report_res = await client.post(
            "/reports",
            headers=app_headers,
            json={
                "target_type": "content",
                "target_id": content_id,
                "reason_category": "other",
                "details": "Test FIFO report",
            },
        )
        assert report_res.status_code == 201
        report_id = report_res.json()["report_id"]

        queue_res = await client.get("/moderation/reports?status=open", headers=admin_headers)
        assert queue_res.status_code == 200
        assert any(r["report_id"] == report_id for r in queue_res.json())

        resolve_res = await client.patch(
            f"/moderation/reports/{report_id}",
            headers=admin_headers,
            json={"status": "resolved_dismissed", "resolution_notes": "Verified accurate"},
        )
        assert resolve_res.status_code == 200
        assert resolve_res.json()["status"] == "resolved_dismissed"

    async with AsyncSessionLocal() as session:
        user_ids_cte = """
            WITH target_users AS (
                SELECT user_id FROM users WHERE username IN (:u1, :u2, :u3)
            )
        """
        await session.execute(
            text(
                f"""
                {user_ids_cte}
                DELETE FROM heritage_reviews
                WHERE reviewer_id IN (SELECT user_id FROM target_users)
                   OR content_id IN (SELECT content_id FROM contents WHERE author_id IN (SELECT user_id FROM target_users))
                """
            ),
            {"u1": applicant_user, "u2": creator_user, "u3": admin_user},
        )
        await session.execute(
            text(
                f"""
                {user_ids_cte}
                DELETE FROM moderation_reports
                WHERE reporter_id IN (SELECT user_id FROM target_users)
                   OR assigned_moderator_id IN (SELECT user_id FROM target_users)
                """
            ),
            {"u1": applicant_user, "u2": creator_user, "u3": admin_user},
        )
        await session.execute(
            text(
                f"""
                {user_ids_cte}
                DELETE FROM researcher_applications
                WHERE user_id IN (SELECT user_id FROM target_users)
                   OR reviewed_by IN (SELECT user_id FROM target_users)
                """
            ),
            {"u1": applicant_user, "u2": creator_user, "u3": admin_user},
        )
        await session.execute(
            text(
                f"""
                {user_ids_cte}
                DELETE FROM contents
                WHERE author_id IN (SELECT user_id FROM target_users)
                """
            ),
            {"u1": applicant_user, "u2": creator_user, "u3": admin_user},
        )
        await session.execute(
            text("DELETE FROM users WHERE username IN (:u1, :u2, :u3)"),
            {"u1": applicant_user, "u2": creator_user, "u3": admin_user},
        )
        await session.commit()