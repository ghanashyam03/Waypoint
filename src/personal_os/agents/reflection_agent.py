import asyncio
from typing import Any

from personal_os.agents.base import BaseAgent
from personal_os.config import Settings, get_settings
from personal_os.db.models.memory_record import MemoryType
from personal_os.llm.base import LLMProvider, Message
from personal_os.memory.context_builder import ContextSnapshot
from personal_os.memory.long_term_store import LongTermStore
from personal_os.reasoning.models import PriorityItem
from personal_os.reasoning.prompts.loader import load_prompt_template
from sqlalchemy.ext.asyncio import AsyncSession


class ReflectionAgent(BaseAgent):
    """Reflection Agent: summarizes recommendation rationale and writes reflections back to memory."""

    def __init__(
        self, llm_provider: LLMProvider | None = None, settings: Settings | None = None
    ) -> None:
        self.settings = settings or get_settings()
        self.llm_provider = llm_provider

    async def run(
        self,
        snapshot: ContextSnapshot,
        prioritized_items: list[PriorityItem] | None = None,
        db_session: AsyncSession | None = None,
        long_term_store: LongTermStore | None = None,
        **kwargs: Any,
    ) -> str | None:
        """Generates a reflection record and writes it to long-term memory."""
        if not prioritized_items:
            return None

        # 1. Format the prioritized recommendations list
        recommendations_data = "\n".join(
            f"- [{item.item_type.upper()}] '{item.title}' (Final Score: {item.final_score:.2f}) - Reason: {item.rationale}"
            for item in prioritized_items[:5]  # limit to top 5 for reflection
        )

        # 2. Load prompt template
        prompt_content = load_prompt_template("reflection", "1")
        prompt = prompt_content.format(recommendations_data=recommendations_data)

        # 3. Generate reflection via LLM
        reflection_text = ""
        try:
            if self.llm_provider is None:
                raise RuntimeError("LLM provider unavailable.")
            msg = Message(role="user", content=prompt)
            response = await asyncio.wait_for(self.llm_provider.chat([msg]), timeout=8.0)
            reflection_text = response.text.strip()
        except Exception:
            # Fallback reflection summary if LLM call fails
            reflection_text = f"Prioritized {len(prioritized_items)} items based on deterministic scoring criteria."

        # 4. Write back to long-term memory if DB session is available
        if db_session is not None:
            if long_term_store is None:
                long_term_store = LongTermStore()

            try:
                await long_term_store.write_memory(
                    session=db_session,
                    content=reflection_text,
                    memory_type=MemoryType.reflection,
                    source="reflection_agent",
                )
            except Exception:
                # Silently catch and proceed if writing memory fails (coordinator degraded mode handles it)
                pass

        return reflection_text
