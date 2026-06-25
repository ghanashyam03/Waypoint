import datetime
import math
import re

from personal_os.config import Settings
from personal_os.memory.context_builder import ContextSnapshot
from personal_os.reasoning.models import PriorityItem, ReasoningFactor


def parse_effort_hours(title: str, description: str | None) -> float:
    """Parses effort estimate in hours from title or description.

    Looks for patterns like [2h], (3 hours), effort: 90m, etc.
    Defaults to 1.0 hour if not found.
    """
    text = f"{title} {description or ''}".lower()

    # Match hours: e.g. "2h", "1.5h", "2 hr", "2 hours", "(2.5 hours)"
    match_hours = re.search(
        r"\[?\(?(\d+(?:\.\d+)?)\s*(?:h|hr|hrs|hour|hours)\]?\)?", text
    )
    if match_hours:
        return float(match_hours.group(1))

    # Match minutes: e.g. "30m", "90 mins", "45 minutes"
    match_mins = re.search(r"\[?\(?(\d+)\s*(?:m|min|mins|minute|minutes)\]?\)?", text)
    if match_mins:
        return float(match_mins.group(1)) / 60.0

    return 1.0  # Default to 1 hour


def calculate_urgency_score(
    deadline: datetime.datetime | None, now: datetime.datetime
) -> tuple[float, str]:
    """Calculates the urgency score of a deadline.

    Formula:
        Overdue: 1.0
        Within 48 hours: exp(-0.05 * hours_remaining)
        Beyond 48 hours: 0.09 * exp(-0.005 * (hours_remaining - 48))
        No deadline: 0.0
    """
    if not deadline:
        return 0.0, "No deadline specified."

    # Normalize tz info
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=datetime.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=datetime.timezone.utc)

    delta = deadline - now
    hours = delta.total_seconds() / 3600.0

    if hours <= 0:
        return 1.0, f"Overdue by {-hours:.1f} hours."
    elif hours <= 48:
        score = math.exp(-0.05 * hours)
        return score, f"Deadline is in {hours:.1f} hours (within critical 48h window)."
    else:
        score = 0.09 * math.exp(-0.005 * (hours - 48))
        return score, f"Deadline is in {hours/24.0:.1f} days."


def calculate_importance_score(
    priority: str, is_commitment: bool = False
) -> tuple[float, str]:
    """Maps priority text value to a raw score in range [0, 1]."""
    if is_commitment:
        return 0.5, "Commitment default importance value."

    priority_lower = priority.lower()
    if priority_lower == "critical":
        return 1.2, "Explicit critical priority flag."
    elif priority_lower == "high":
        return 1.0, "Explicit high priority flag."
    elif priority_lower == "medium":
        return 0.5, "Explicit medium priority flag."
    elif priority_lower == "low":
        return 0.2, "Explicit low priority flag."
    return 0.5, f"Fallback default priority score for '{priority}'."



def calculate_effort_score(effort_hours: float) -> tuple[float, str]:
    """Calculates effort score representing quick wins.

    Formula: 1.0 / (1.0 + effort_hours)
    """
    score = 1.0 / (1.0 + effort_hours)
    return score, f"Effort estimate of {effort_hours:.1f} hours (Quick Win factor)."


def calculate_neglect_score(
    updated_at: datetime.datetime | None,
    created_at: datetime.datetime | None,
    now: datetime.datetime,
    tau_days: int,
) -> tuple[float, str]:
    """Calculates neglect score using exponential growth.

    Formula: 1.0 - exp(-days_elapsed / tau)
    """
    ref_time = updated_at or created_at
    if not ref_time:
        return 0.0, "No reference creation/update time."

    if ref_time.tzinfo is None:
        ref_time = ref_time.replace(tzinfo=datetime.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=datetime.timezone.utc)

    delta = now - ref_time
    days = max(0.0, delta.total_seconds() / 86400.0)

    score = 1.0 - math.exp(-days / float(tau_days))
    return score, f"Untouched for {days:.1f} days (neglect growth)."


def calculate_goal_alignment_score(
    title: str, description: str | None, snapshot: ContextSnapshot
) -> tuple[float, str]:
    """Determines goal alignment by checking if item text references active goals."""
    text = f"{title} {description or ''}".lower()
    matched_goals = []

    for goal in snapshot.active_goals:
        if goal.title.lower() in text:
            matched_goals.append(goal.title)

    if matched_goals:
        return 1.0, f"Explicitly aligns with active goal(s): {', '.join(matched_goals)}"
    return 0.0, "No explicit linkage to active goals detected."


def calculate_free_block_fit_score(
    effort_hours: float, snapshot: ContextSnapshot
) -> tuple[float, str]:
    """Calculates whether the item's effort fits within the largest available free block."""
    if not snapshot.detected_free_blocks:
        return 0.0, "No free focus blocks available today."

    largest_block_mins = max(b.duration_minutes for b in snapshot.detected_free_blocks)
    effort_mins = effort_hours * 60.0

    if effort_mins <= largest_block_mins:
        return (
            1.0,
            f"Fits within the largest free block of {largest_block_mins} minutes.",
        )
    return (
        0.0,
        f"Item requires {effort_mins:.1f} mins, but largest block is only {largest_block_mins} mins.",
    )


def calculate_deterministic_priority(
    snapshot: ContextSnapshot, settings: Settings
) -> list[PriorityItem]:
    """Consolidates tasks and commitments and computes deterministic priority scores."""
    now = snapshot.as_of_timestamp or datetime.datetime.now(datetime.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=datetime.timezone.utc)

    candidates: list[
        tuple[
            str,
            str,
            str,
            str | None,
            str,
            datetime.datetime | None,
            datetime.datetime | None,
            datetime.datetime | None,
            bool,
        ]
    ] = []

    # Format: (item_id, item_type, title, description, priority, deadline, created_at, updated_at, is_commitment)
    for task in snapshot.active_tasks:
        candidates.append(
            (
                task.id,
                "task",
                task.title,
                task.description,
                task.priority,
                task.due_date,
                task.created_at,
                task.updated_at,
                False,
            )
        )

    for commitment in snapshot.active_commitments:
        candidates.append(
            (
                commitment.id,
                "commitment",
                commitment.title,
                commitment.description,
                "medium",  # default
                commitment.deadline,
                commitment.created_at,
                commitment.updated_at,
                True,
            )
        )

    # Note: Goals are not directly prioritized alongside tasks, as goals are the outcomes
    # we link tasks to. Only tasks and commitments are prioritizable focal items.

    prioritized: list[PriorityItem] = []

    for (
        item_id,
        item_type,
        title,
        description,
        priority,
        deadline,
        created_at,
        updated_at,
        is_comm,
    ) in candidates:
        effort_hours = parse_effort_hours(title, description)

        # 1. Compute individual score components
        u_val, u_desc = calculate_urgency_score(deadline, now)
        i_val, i_desc = calculate_importance_score(priority, is_comm)
        e_val, e_desc = calculate_effort_score(effort_hours)
        n_val, n_desc = calculate_neglect_score(
            updated_at, created_at, now, settings.NEGLECT_DAYS_THRESHOLD
        )
        g_val, g_desc = calculate_goal_alignment_score(title, description, snapshot)
        fit_val, fit_desc = calculate_free_block_fit_score(effort_hours, snapshot)

        # 2. Formulate contributions
        factors = [
            ReasoningFactor(
                name="Urgency",
                value=u_val,
                contribution=u_val * settings.PRIORITY_WEIGHT_URGENCY,
                description=u_desc,
            ),
            ReasoningFactor(
                name="Importance",
                value=i_val,
                contribution=i_val * settings.PRIORITY_WEIGHT_IMPORTANCE,
                description=i_desc,
            ),
            ReasoningFactor(
                name="Effort",
                value=e_val,
                contribution=e_val * settings.PRIORITY_WEIGHT_EFFORT,
                description=e_desc,
            ),
            ReasoningFactor(
                name="Neglect Boost",
                value=n_val,
                contribution=n_val * settings.PRIORITY_WEIGHT_NEGLECT,
                description=n_desc,
            ),
            ReasoningFactor(
                name="Goal Alignment",
                value=g_val,
                contribution=g_val * settings.PRIORITY_WEIGHT_GOAL,
                description=g_desc,
            ),
        ]

        # Calculate final deterministic score sum
        det_score = sum(f.contribution for f in factors)

        # Append free block fit as reasoning factor but do not add to base priority sum
        factors.append(
            ReasoningFactor(
                name="Time Fit",
                value=fit_val,
                contribution=0.0,
                description=fit_desc,
            )
        )

        prioritized.append(
            PriorityItem(
                item_id=item_id,
                item_type=item_type,
                title=title,
                deterministic_score=det_score,
                qualitative_adjustment=0.0,
                final_score=det_score,
                reasoning_factors=factors,
                rationale="Scored deterministically.",
            )
        )

    # 3. Apply Context-Switching / Thematic Grouping Boost
    # Identify the highest scoring item to establish the primary theme (if linked to a goal)
    if prioritized:
        # Sort candidates temporarily
        prioritized.sort(key=lambda x: x.deterministic_score, reverse=True)
        primary_item = prioritized[0]

        # Find primary goal/theme
        primary_goal_id = None
        # Match goal title inside primary item title/desc
        for goal in snapshot.active_goals:
            if (
                goal.title.lower()
                in f"{primary_item.title} {primary_item.rationale}".lower()
            ):
                primary_goal_id = goal.id
                break

        if primary_goal_id:
            # Boost other items sharing the same theme (goal) to penalize context switching
            for item in prioritized[1:]:
                # Check if item matches the primary goal
                shares_theme = False
                for goal in snapshot.active_goals:
                    if (
                        goal.id == primary_goal_id
                        and goal.title.lower() in item.title.lower()
                    ):
                        shares_theme = True
                        break

                if shares_theme:
                    boost_val = 0.05
                    item.deterministic_score += boost_val
                    item.final_score += boost_val
                    item.reasoning_factors.append(
                        ReasoningFactor(
                            name="Thematic Grouping",
                            value=1.0,
                            contribution=boost_val,
                            description=f"Grouped under active goal '{goal.title}' theme to minimize switching costs.",
                        )
                    )

    # Sort final output
    prioritized.sort(key=lambda x: x.final_score, reverse=True)
    return prioritized
