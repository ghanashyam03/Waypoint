import asyncio
import json
import re
from typing import Any

from personal_os.agents.base import BaseAgent
from personal_os.config import Settings, get_settings
from personal_os.llm.base import LLMProvider, Message
from personal_os.memory.context_builder import ContextSnapshot
from personal_os.reasoning.decision_engine import calculate_deterministic_priority
from personal_os.reasoning.models import PriorityItem, ReasoningFactor
from personal_os.reasoning.prompts.loader import load_prompt_template


class PrioritizationAgent(BaseAgent):
    """Prioritization Agent: ranks tasks and commitments using deterministic scoring and LLM refinement."""

    def __init__(
        self, llm_provider: LLMProvider | None = None, settings: Settings | None = None
    ) -> None:
        self.settings = settings or get_settings()
        self.llm_provider = llm_provider

    async def run(self, snapshot: ContextSnapshot, **kwargs: Any) -> list[PriorityItem]:
        """Calculates item priorities and resolves qualitative details using the LLM."""
        # 1. Compute deterministic scores
        items = calculate_deterministic_priority(snapshot, self.settings)
        if not items:
            return []

        # 2. Format variables for the prompt template
        goals_data = (
            "\n".join(
                f"- [{g.priority.upper()}] {g.title} (ID: {g.id}): {g.description or 'No description'}"
                for g in snapshot.active_goals
            )
            or "No active goals."
        )

        items_data_list = []
        for item in items:
            due_str = "No deadline"
            # Attempt to find due date
            task = next(
                (t for t in snapshot.active_tasks if str(t.id) == item.item_id), None
            )
            comm = next(
                (c for c in snapshot.active_commitments if str(c.id) == item.item_id),
                None,
            )
            deadline = task.due_date if task else (comm.deadline if comm else None)
            if deadline:
                due_str = deadline.strftime("%Y-%m-%d %H:%M")

            desc = task.description if task else (comm.description if comm else None)

            items_data_list.append(
                f"Item ID: {item.item_id}\n"
                f"Type: {item.item_type}\n"
                f"Title: {item.title}\n"
                f"Description: {desc or 'No description'}\n"
                f"Deadline: {due_str}\n"
                f"Deterministic Score: {item.deterministic_score:.3f}\n"
                "Reasoning Factors:\n"
                + "\n".join(
                    f"  * {f.name}: raw={f.value:.2f}, contr={f.contribution:.3f} ({f.description})"
                    for f in item.reasoning_factors
                )
                + "\n"
            )
        items_data = "\n".join(items_data_list)

        memories_data_list = []
        for goal_id, memories in snapshot.relevant_long_term_memories.items():
            goal_title = next(
                (g.title for g in snapshot.active_goals if str(g.id) == goal_id),
                goal_id,
            )
            memories_data_list.append(f"Context for goal '{goal_title}':")
            for m in memories:
                memories_data_list.append(
                    f"  - [{m.memory_type}] {m.content} (Similarity: {m.similarity_score:.2f})"
                )
        memories_data = "\n".join(memories_data_list) or "No relevant memories found."

        # 3. Load prompt template
        prompt_content = load_prompt_template("prioritization", "1")
        prompt = prompt_content.format(
            goals_data=goals_data,
            items_data=items_data,
            memories_data=memories_data,
        )

        # 4. Invoke LLM chat
        llm_response = ""
        try:
            if self.llm_provider is None:
                raise RuntimeError("LLM provider unavailable.")
            msg = Message(role="user", content=prompt)
            response = await asyncio.wait_for(self.llm_provider.chat([msg]), timeout=12.0)
            llm_response = response.text
        except Exception:
            # Degrade gracefully: proceed with 0.0 adjustments if LLM call fails
            # Note: The coordinator will log the trace; we fallback here.
            llm_response = "{}"

        # 5. Parse LLM JSON adjustments
        adjustments_map = {}
        try:
            # Strip markdown json block wrappers if present
            cleaned_json = llm_response.strip()
            if cleaned_json.startswith("```"):
                # Extract content between code block tags
                match = re.search(
                    r"```(?:json)?\s*(.*?)\s*```", cleaned_json, re.DOTALL
                )
                if match:
                    cleaned_json = match.group(1)

            parsed = json.loads(cleaned_json)
            if "adjustments" in parsed:
                for adj in parsed["adjustments"]:
                    item_id = adj.get("item_id")
                    val = float(adj.get("qualitative_adjustment", 0.0))
                    rationale = adj.get("rationale", "No explanation provided.")

                    # Clamp adjustment to [-0.15, 0.15]
                    val = max(-0.15, min(0.15, val))
                    adjustments_map[item_id] = (val, rationale)
        except Exception:
            # Graceful recovery: log warning and proceed with empty adjustments
            pass

        # 6. Apply adjustments and enforce safety constraints
        critical_items: list[PriorityItem] = []
        standard_items: list[PriorityItem] = []

        for item in items:
            adj_val, rationale = adjustments_map.get(
                item.item_id, (0.0, "Deterministic prioritization defaults applied.")
            )
            item.qualitative_adjustment = adj_val
            item.final_score = item.deterministic_score + adj_val
            item.rationale = rationale

            # Add qualitative adjustment factor
            item.reasoning_factors.append(
                ReasoningFactor(
                    name="Qualitative Adjustment",
                    value=adj_val,
                    contribution=adj_val,
                    description=f"Refined by LLM: {rationale}",
                )
            )

            # Determine if item is critical
            # Safety rule: items overdue, due in <= 48 hours, or with urgency >= 0.8
            is_critical = False
            urgency_factor = next(
                (f for f in item.reasoning_factors if f.name == "Urgency"), None
            )
            if urgency_factor:
                # If overdue (urgency = 1.0) or due within 48h (urgency >= exp(-0.05 * 48) approx 0.09)
                # Let's check: raw value of urgency is >= 0.09 (due in 48h) or starts with overdue description
                if urgency_factor.value >= 0.09:
                    is_critical = True

            if is_critical:
                critical_items.append(item)
            else:
                standard_items.append(item)

        # Sort both lists by final score descending
        critical_items.sort(key=lambda x: x.final_score, reverse=True)
        standard_items.sort(key=lambda x: x.final_score, reverse=True)

        # Guarantee that critical items remain at the top of the final output list
        return critical_items + standard_items
