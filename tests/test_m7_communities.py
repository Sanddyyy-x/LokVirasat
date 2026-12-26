import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.database import AsyncSessionLocal
from app.main import app


@pytest.mark.asyncio
async def test_communities_lifecycle_and_private_feed_gating():
    suffix = uuid.uuid4().hex[:8]
    admin_user = f"comm_admin_{suffix}"
    member_user = f"comm_member_{suffix}"
    slug = f"thar-guild-{suffix}"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        admin_reg = await client.post(
            "/auth/register",
            json={
                "username": admin_user,
                "email": f"{admin_user}@lokvirasat.dev",
                "password": "StrongPassword123",
                "full_name": "Guild Admin",
                "is_creator": True,
            },
        )
        assert admin_reg.status_code == 201
        admin_headers = {"Authorization": f"Bearer {admin_reg.json()['access_token']}"}

        member_reg = await client.post(
            "/auth/register",
            json={
                "username": member_user,
                "email": f"{member_user}@lokvirasat.dev",
                "password": "StrongPassword123",
                "full_name": "Guild Member",
                "is_creator": False,
            },
        )
        assert member_reg.status_code == 201
        member_id = member_reg.json()["user"]["user_id"]
        member_headers = {"Authorization": f"Bearer {member_reg.json()['access_token']}"}

        create_res = await client.post(
            "/communities",
            headers=admin_headers,
            json={
                "slug": slug,
                "name": "Thar Craft Guild",
                "description": "Private archival group",
                "privacy_type": "private",
            },
        )
        assert create_res.status_code == 201
        community_id = create_res.json()["community_id"]
        assert create_res.json()["member_count"] == 1

        # Private feed blocks non-members
        blocked_feed = await client.get(f"/communities/{slug}/contents", headers=member_headers)
        assert blocked_feed.status_code == 403

        # Join request on private community stays pending
        join_res = await client.post(f"/communities/{slug}/join", headers=member_headers)
        assert join_res.status_code == 200
        assert join_res.json()["status"] == "pending"
        assert join_res.json()["member_count"] == 1

        # Admin approves pending member
        approve_res = await client.patch(
            f"/communities/{slug}/members/{member_id}",
            headers=admin_headers,
            json={"status": "active", "member_role": "community_mod"},
        )
        assert approve_res.status_code == 200
        assert approve_res.json()["status"] == "active"
        assert approve_res.json()["member_role"] == "community_mod"

        # Member can now read private community feed
        allowed_feed = await client.get(f"/communities/{slug}/contents", headers=member_headers)
        assert allowed_feed.status_code == 200
        assert allowed_feed.json()["community_id"] == community_id

        # Sole admin cannot leave
        sole_leave = await client.delete(f"/communities/{slug}/leave", headers=admin_headers)
        assert sole_leave.status_code == 400

        # Member can leave
        member_leave = await client.delete(f"/communities/{slug}/leave", headers=member_headers)
        assert member_leave.status_code == 200
        assert member_leave.json()["status"] == "left"

    async with AsyncSessionLocal() as session:
        await session.execute(text("DELETE FROM communities WHERE slug = :slug"), {"slug": slug})
        await session.execute(
            text("DELETE FROM users WHERE username IN (:u1, :u2)"),
            {"u1": admin_user, "u2": member_user},
        )
        await session.commit()