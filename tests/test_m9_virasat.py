import importlib
import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.main import app


@pytest.mark.asyncio
async def test_virasat_ask_returns_503_when_unconfigured(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", None, raising=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post("/virasat/ask", json={"question": "Tell me about Bikaner havelis"})
        assert res.status_code == 503


@pytest.mark.asyncio
async def test_virasat_ask_grounded_with_mocked_provider(monkeypatch):
    router_mod = importlib.import_module("app.modules.virasat.router")

    class FakeProvider:
        provider_name = "gemini"
        model_name = "gemini-3.5-flash-lite"

        async def generate_answer(self, question, history, sources):
            return "Rampuria Havelis use red Dulmera sandstone [1]."

    monkeypatch.setattr(settings, "gemini_api_key", "test-key", raising=False)
    monkeypatch.setattr(router_mod, "GeminiAskProvider", lambda api_key, model: FakeProvider())

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/virasat/ask",
            json={
                "question": "What stone is used in Bikaner havelis?",
                "history": [{"role": "user", "content": "Hi"}],
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["provider"] == "gemini"
        assert "citations" in body