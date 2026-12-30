from __future__ import annotations

from typing import Any, Protocol
import httpx


class AskProvider(Protocol):
    provider_name: str
    model_name: str

    async def generate_answer(
        self,
        question: str,
        history: list[dict[str, str]],
        sources: list[dict[str, Any]],
    ) -> str: ...


class GeminiAskProvider:
    provider_name = "gemini"

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash", timeout_s: float = 20.0) -> None:
        self.api_key = api_key
        self.model_name = model
        self.timeout_s = timeout_s

    async def generate_answer(
        self,
        question: str,
        history: list[dict[str, str]],
        sources: list[dict[str, Any]],
    ) -> str:
        context_lines = []
        for idx, s in enumerate(sources, start=1):
            context_lines.append(
                f"[{idx}] ({s['content_type']}, {s.get('verification_status')}) "
                f"{s.get('title') or 'Untitled'} | Region: {s.get('region_name') or 'N/A'} | "
                f"Category: {s.get('category_name') or 'N/A'} | Summary: {s.get('caption_or_summary') or ''}"
            )
        context_block = "\n".join(context_lines) if context_lines else "No matching archive records found."

        contents: list[dict[str, Any]] = []
        for turn in history[-6:]:
            role = "model" if turn["role"] == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": turn["content"]}]})

        contents.append(
            {
                "role": "user",
                "parts": [
                    {
                        "text": (
                            "Answer using ONLY the LokVirasat archive context below when making factual claims. "
                            "If something is not in the context, state that clearly instead of inventing facts.\n\n"
                            f"Context:\n{context_block}\n\n"
                            f"Question: {question}"
                        )
                    }
                ],
            }
        )

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model_name}:generateContent?key={self.api_key}"
        )
        payload = {
            "systemInstruction": {
                "parts": [
                    {
                        "text": (
                            "You are AskVirasat, a grounded Indian cultural heritage assistant. "
                            "Be concise, accurate, and cite source numbers like [1] when referencing records."
                        )
                    }
                ]
            },
            "contents": contents,
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 700},
        }

        async with httpx.AsyncClient(timeout=self.timeout_s) as client:
            resp = await client.post(url, json=payload)
            if resp.status_code == 429:
                raise RuntimeError("RATE_LIMIT")
            if resp.status_code >= 400:
                raise RuntimeError(f"UPSTREAM_{resp.status_code}")
            data = resp.json()

        candidates = data.get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        text_out = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
        if not text_out:
            raise RuntimeError("EMPTY_RESPONSE")
        return text_out
