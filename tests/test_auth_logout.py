from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.cookies import SimpleCookie

import pytest
from fastapi import FastAPI, Response
from httpx import ASGITransport, AsyncClient

from app.modules.auth.router import _set_refresh_cookie, router, settings


@pytest.mark.parametrize(
    ("app_env", "scheme", "secure", "samesite"),
    [
        ("development", "http", False, "lax"),
        ("production", "https", True, "none"),
    ],
)
async def test_logout_clears_refresh_cookie(monkeypatch, app_env, scheme, secure, samesite):
    monkeypatch.setattr(settings, "app_env", app_env)
    app = FastAPI()
    app.include_router(router)

    @app.post("/auth/test-issue-cookie")
    async def issue_cookie():
        response = Response(status_code=204)
        _set_refresh_cookie(response, "test-refresh-token")
        return response

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url=f"{scheme}://api.example.test"
    ) as client:
        issued = await client.post("/auth/test-issue-cookie")
        assert issued.status_code == 204
        assert client.cookies.get("refresh_token") == "test-refresh-token"

        logout = await client.post("/auth/logout")

        assert logout.status_code == 204
        assert logout.content == b""
        sent_cookies = SimpleCookie(logout.request.headers.get("cookie", ""))
        assert sent_cookies["refresh_token"].value == "test-refresh-token"

        deletion_headers = logout.headers.get_list("set-cookie")
        assert len(deletion_headers) == 1
        deleted_cookie = SimpleCookie(deletion_headers[0])["refresh_token"]
        assert deleted_cookie.value == ""
        assert deleted_cookie["max-age"] == "0"
        assert parsedate_to_datetime(deleted_cookie["expires"]) <= datetime.now(timezone.utc)
        assert deleted_cookie["path"] == "/auth"
        assert deleted_cookie["domain"] == ""
        assert deleted_cookie["httponly"]
        assert bool(deleted_cookie["secure"]) is secure
        assert deleted_cookie["samesite"].lower() == samesite
        assert "refresh_token" not in client.cookies
