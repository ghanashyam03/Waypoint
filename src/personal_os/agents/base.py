import time
from abc import ABC, abstractmethod
from typing import Any

from personal_os.core.logging import get_logger
from personal_os.memory.context_builder import ContextSnapshot

logger = get_logger(__name__)


class BaseAgent(ABC):
    """Abstract Base Class for all specialist reasoning agents in Personal OS."""

    @property
    def name(self) -> str:
        """Returns the class name of the agent."""
        return self.__class__.__name__

    @abstractmethod
    async def run(self, snapshot: ContextSnapshot, **kwargs: Any) -> Any:
        """Executes the agent's reasoning logic against the context snapshot.

        Must return a structured Pydantic object or domain model.
        """
        pass

    async def execute(self, snapshot: ContextSnapshot, **kwargs: Any) -> Any:
        """Wrapper method that wraps execution in latency measurements and telemetry logging."""
        start_time = time.perf_counter()
        logger.info(
            "Agent execution starting",
            agent=self.name,
            input_summary={
                "tasks_count": len(snapshot.active_tasks),
                "goals_count": len(snapshot.active_goals),
                "commitments_count": len(snapshot.active_commitments),
                "free_blocks_count": len(snapshot.detected_free_blocks),
            },
        )

        try:
            result = await self.run(snapshot, **kwargs)
            latency_ms = (time.perf_counter() - start_time) * 1000.0
            logger.info(
                "Agent execution completed successfully",
                agent=self.name,
                latency_ms=round(latency_ms, 2),
            )
            return result
        except Exception as e:
            latency_ms = (time.perf_counter() - start_time) * 1000.0
            logger.error(
                "Agent execution failed",
                agent=self.name,
                latency_ms=round(latency_ms, 2),
                error=str(e),
            )
            raise e
