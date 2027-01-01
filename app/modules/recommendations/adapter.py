from __future__ import annotations

from typing import Any, Protocol
from uuid import UUID


class RecommendationAdapter(Protocol):
    """Contract for Shravan's hybrid + MMR ranking engine."""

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
        """Return ordered content_ids after hybrid scoring, MMR diversity, and exploration."""
