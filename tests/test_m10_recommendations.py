import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest.mark.asyncio
async def test_for_you_cold_start_matches_content_feed_contract():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/recommendations/for-you", params={"limit": 5, "offset": 0})
        assert res.status_code == 200
        body = res.json()
        assert set(["items", "limit", "offset", "has_more"]).issubset(body.keys())
        assert body["limit"] == 5
        assert body["offset"] == 0
        for item in body["items"]:
            assert "is_liked" in item
            assert "is_saved" in item
            assert "author" in item
