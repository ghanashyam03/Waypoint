from typing import TYPE_CHECKING, Any

import redis.asyncio as redis

if TYPE_CHECKING:
    RedisClient = redis.Redis[Any]
else:
    RedisClient = redis.Redis

from personal_os.config import get_settings
from personal_os.core.exceptions import StorageError
from personal_os.core.logging import get_logger
from personal_os.db.models.working_memory import WorkingMemoryEntry

logger = get_logger(__name__)


class ShortTermStore:
    """Manages short-term working memory entries cached in Redis."""

    def __init__(self, redis_url: str | None = None, client: Any = None) -> None:
        """Initializes the Redis working memory store.

        Args:
            redis_url: Optional connection URL. Defaults to configuration.
            client: Optional pre-configured Redis client (e.g. fakeredis during testing).
        """
        settings = get_settings()
        self.redis_url = redis_url or settings.REDIS_URL
        self._client = client

    async def _get_client(self) -> RedisClient:
        """Retrieves or creates the async Redis client instance."""
        if self._client is None:
            try:
                self._client = redis.from_url(self.redis_url, decode_responses=True)
            except Exception as e:
                raise StorageError(f"Failed to connect to Redis URL: {str(e)}")
        return self._client  # type: ignore[no-any-return]

    async def set_entry(self, entry: WorkingMemoryEntry) -> None:
        """Saves a working memory entry to Redis, applying TTL constraints if configured."""
        client = await self._get_client()
        try:
            logger.debug("Writing working memory entry to Redis...", key=entry.key)
            serialized_data = entry.model_dump_json()
            if entry.ttl_seconds:
                await client.set(entry.key, serialized_data, ex=entry.ttl_seconds)
            else:
                await client.set(entry.key, serialized_data)
        except Exception as e:
            raise StorageError(f"Failed to set working memory entry in Redis: {str(e)}")

    async def get_entry(self, key: str) -> WorkingMemoryEntry | None:
        """Retrieves a working memory entry from Redis by its key."""
        client = await self._get_client()
        try:
            data = await client.get(key)
            if not data:
                return None
            return WorkingMemoryEntry.model_validate_json(data)
        except Exception as e:
            raise StorageError(
                f"Failed to get working memory entry from Redis: {str(e)}"
            )

    async def delete_entry(self, key: str) -> bool:
        """Deletes a working memory entry from Redis. Returns True if deleted, False otherwise."""
        client = await self._get_client()
        try:
            result = await client.delete(key)
            return bool(result)
        except Exception as e:
            raise StorageError(
                f"Failed to delete working memory entry from Redis: {str(e)}"
            )

    async def list_entries(self, prefix: str = "wm:") -> list[WorkingMemoryEntry]:
        """Lists all working memory entries matching the given key prefix pattern."""
        client = await self._get_client()
        try:
            keys = await client.keys(f"{prefix}*")
            if not keys:
                return []

            entries: list[WorkingMemoryEntry] = []
            for key in keys:
                entry = await self.get_entry(key)
                if entry:
                    entries.append(entry)
            return entries
        except Exception as e:
            raise StorageError(
                f"Failed to list working memory entries from Redis: {str(e)}"
            )

    async def close(self) -> None:
        """Closes the Redis client connection pool."""
        if self._client is not None:
            await self._client.close()
            self._client = None


ZOOM_OUT_TODO = """
# TODO(prompt-3): Implement short-term memory sliding window consolidation and LLM-driven working context summaries.
"""
