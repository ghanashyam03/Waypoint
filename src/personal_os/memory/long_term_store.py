import datetime
import math
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from personal_os.core.exceptions import StorageError
from personal_os.core.logging import get_logger
from personal_os.db.models.memory_record import MemoryRecord, MemoryType

logger = get_logger(__name__)


class ScoredMemoryRecord(BaseModel):
    """Pydantic model representing a memory record paired with explainable scores."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    record: MemoryRecord
    similarity_score: float
    recency_score: float
    blended_score: float


class LongTermStore:
    """Manages long-term memories in PostgreSQL utilizing pgvector for similarity searches."""

    def __init__(self, embedding_provider: Any = None) -> None:
        """Initializes the LongTermStore.

        Args:
            embedding_provider: Optional pre-configured embedding provider. Defaults to configuration.
        """
        self._embedding_provider = embedding_provider

    def _get_embedding_provider(self) -> Any:
        """Retrieves or creates the embedding provider instance."""
        if self._embedding_provider is None:
            from personal_os.llm import get_embedding_provider

            self._embedding_provider = get_embedding_provider()
        return self._embedding_provider

    async def add_memory(
        self,
        session: AsyncSession,
        content: str,
        memory_type: MemoryType,
        source: str,
        embedding: list[float] | None = None,
        importance_score: float | None = None,
    ) -> MemoryRecord:
        """Persists a new long-term memory record in the database."""
        try:
            logger.info(
                "Persisting new long-term memory record...",
                source=source,
                type=memory_type.value,
            )

            record = MemoryRecord(
                content=content,
                embedding=embedding,
                memory_type=memory_type,
                source=source,
                importance_score=importance_score,
            )
            session.add(record)
            await session.commit()
            await session.refresh(record)
            return record
        except Exception as e:
            await session.rollback()
            raise StorageError(f"Failed to write memory record to DB: {str(e)}")

    async def write_memory(
        self,
        session: AsyncSession,
        content: str,
        memory_type: MemoryType,
        source: str,
        metadata: dict[str, Any] | None = None,
        importance_score: float | None = None,
        similarity_threshold: float = 0.9,
    ) -> MemoryRecord:
        """Embeds and persists content as a MemoryRecord.

        Implements semantic idempotency: if a semantically near-duplicate memory record
        already exists (cosine similarity >= similarity_threshold) within the same memory_type,
        updates its last_accessed_at timestamp instead of creating a new row.
        """
        try:
            # 1. Generate embedding vector
            provider = self._get_embedding_provider()
            embeddings = await provider.embed([content])
            embedding = embeddings[0]

            # 2. Check for near-duplicate memory within same memory_type
            distance_expr = MemoryRecord.embedding.cosine_distance(embedding)
            stmt = (
                select(MemoryRecord, distance_expr.label("distance"))
                .where(MemoryRecord.memory_type == memory_type)
                .order_by(distance_expr.asc())
                .limit(1)
            )
            result = await session.execute(stmt)
            row = result.first()

            if row:
                most_similar_record: MemoryRecord = row[0]
                distance = row[1]
                similarity = 1.0 - float(distance) if distance is not None else 0.0

                if similarity >= similarity_threshold:
                    logger.info(
                        "Found semantically near-duplicate memory record. Updating access time.",
                        record_id=str(most_similar_record.id),
                        similarity=similarity,
                    )
                    most_similar_record.last_accessed_at = datetime.datetime.now(
                        datetime.timezone.utc
                    )
                    await session.commit()
                    await session.refresh(most_similar_record)
                    return most_similar_record

            # 3. No near-duplicate found, write new record
            record = MemoryRecord(
                content=content,
                embedding=embedding,
                memory_type=memory_type,
                source=source,
                importance_score=importance_score,
                metadata_dict=metadata,
            )
            session.add(record)
            await session.commit()
            await session.refresh(record)
            return record

        except Exception as e:
            await session.rollback()
            raise StorageError(f"Failed to write embedded memory: {str(e)}")

    async def get_memory(
        self, session: AsyncSession, memory_id: uuid.UUID
    ) -> MemoryRecord | None:
        """Retrieves a single memory record by its primary key ID."""
        try:
            result = await session.execute(
                select(MemoryRecord).where(MemoryRecord.id == memory_id)
            )
            return result.scalar_one_or_none()
        except Exception as e:
            raise StorageError(
                f"Failed to get memory record (id {memory_id}) from DB: {str(e)}"
            )

    async def delete_memory(self, session: AsyncSession, memory_id: uuid.UUID) -> bool:
        """Removes a memory record from the database. Returns True on success, False if not found."""
        try:
            record = await self.get_memory(session, memory_id)
            if not record:
                return False
            await session.delete(record)
            await session.commit()
            return True
        except Exception as e:
            await session.rollback()
            raise StorageError(
                f"Failed to delete memory record (id {memory_id}) from DB: {str(e)}"
            )

    async def retrieve_relevant(
        self,
        session: AsyncSession,
        query: str,
        memory_types: list[MemoryType] | None = None,
        top_k: int = 5,
        recency_weight: float = 0.3,
    ) -> list[ScoredMemoryRecord]:
        """Retrieves and ranks relevant long-term memories using pgvector cosine distance and recency decay.

        Formula for scoring:
            Blended_Score = (1 - recency_weight) * Similarity_Score + recency_weight * Recency_Score

            Where:
                - Similarity_Score = max(0.0, 1.0 - cosine_distance)
                - Recency_Score = exp(-0.005 * Age_in_Hours)
                - Age_in_Hours = (Current_Time - Memory_Created_Time) / 3600

        This blended formula ensures that older memories decay in ranking unless they show high semantic similarity,
        while maintaining traceability.
        """
        try:
            # 1. Generate query embedding
            provider = self._get_embedding_provider()
            embeddings = await provider.embed([query])
            query_embedding = embeddings[0]

            # 2. Fetch nearest candidates from DB based on distance
            distance_expr = MemoryRecord.embedding.cosine_distance(query_embedding)
            stmt = select(MemoryRecord, distance_expr.label("distance"))

            if memory_types:
                stmt = stmt.where(MemoryRecord.memory_type.in_(memory_types))

            # Retrieve top_k * 5 candidates to re-rank in memory
            stmt = stmt.order_by(distance_expr.asc()).limit(top_k * 5)
            result = await session.execute(stmt)
            rows = result.all()

            now = datetime.datetime.now(datetime.timezone.utc)
            candidates: list[ScoredMemoryRecord] = []

            for record, distance in rows:
                dist_val = float(distance) if distance is not None else 1.0
                similarity_score = max(0.0, 1.0 - dist_val)

                # Calculate age in hours
                created_at = record.created_at
                if created_at.tzinfo is None:
                    created_at = created_at.replace(tzinfo=datetime.timezone.utc)
                age_delta = now - created_at
                age_hours = max(0.0, age_delta.total_seconds() / 3600.0)

                # Exponential decay constant: 0.005
                recency_score = math.exp(-0.005 * age_hours)

                # Weighted blended score
                blended_score = (
                    1.0 - recency_weight
                ) * similarity_score + recency_weight * recency_score

                candidates.append(
                    ScoredMemoryRecord(
                        record=record,
                        similarity_score=similarity_score,
                        recency_score=recency_score,
                        blended_score=blended_score,
                    )
                )

            # Sort by blended score descending
            candidates.sort(key=lambda x: x.blended_score, reverse=True)
            return candidates[:top_k]

        except Exception as e:
            raise StorageError(f"Failed to retrieve relevant memories: {str(e)}")

    async def search_similar_memories(
        self,
        session: AsyncSession,
        query_embedding: list[float],
        limit: int = 5,
        min_similarity: float = 0.7,
    ) -> list[MemoryRecord]:
        """Query semantically similar memories directly by vector embedding.

        # TODO(prompt-3): Update this to leverage retrieve_relevant.
        """
        try:
            distance_expr = MemoryRecord.embedding.cosine_distance(query_embedding)
            stmt = (
                select(MemoryRecord)
                .where(1.0 - distance_expr >= min_similarity)
                .order_by(distance_expr.asc())
                .limit(limit)
            )
            result = await session.execute(stmt)
            return list(result.scalars().all())
        except Exception as e:
            raise StorageError(f"Failed to search similar memories: {str(e)}")


ZOOM_OUT_TODO = """
# TODO(prompt-3): Embed LLM summarization pipeline here to build memory reflections.
"""
