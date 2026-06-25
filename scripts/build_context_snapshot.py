#!/usr/bin/env python
# ==============================================================================
# CLI Demonstration script for Personal OS Context Snapshot consolidation
# ==============================================================================

import argparse
import asyncio
import sys

from personal_os.db.base import AsyncSessionLocal
from personal_os.memory.context_builder import build_context_snapshot


async def run_cli(range_val: str) -> None:
    lookahead = 1 if range_val == "today" else 7
    print(
        f"Building Context Snapshot for range: '{range_val}' (lookahead {lookahead} days)..."
    )

    try:
        async with AsyncSessionLocal() as session:
            snapshot = await build_context_snapshot(
                user_id="default_user",
                lookahead_days=lookahead,
                bypass_cache=True,  # Bypass cache to force computation for the demo run
                db_session=session,
            )
    except Exception as e:
        print(
            f"ERROR: Failed to run context builder pipeline: {str(e)}", file=sys.stderr
        )
        sys.exit(1)

    print("\n" + "=" * 80)
    print(
        f"PERSONAL OS CONTEXT SNAPSHOT (As of: {snapshot.as_of_timestamp.strftime('%Y-%m-%d %H:%M:%S')} UTC)"
    )
    print("=" * 80)

    # 1. Calendar Events Section
    print("\n--- CALENDAR EVENTS ---")
    print("-" * 40)
    if not snapshot.calendar_events:
        print("No upcoming events found.")
    else:
        for event in snapshot.calendar_events:
            all_day_tag = " [ALL DAY]" if event.is_all_day else ""
            time_str = (
                event.start.strftime("%Y-%m-%d")
                if event.is_all_day
                else f"{event.start.strftime('%m-%d %H:%M')} - {event.end.strftime('%H:%M')}"
            )
            print(f"- [{time_str}]{all_day_tag} {event.title} (Status: {event.status})")

    # 2. Detected Conflicts
    print("\n--- DETECTED CALENDAR CONFLICTS ---")
    print("-" * 40)
    if not snapshot.detected_calendar_conflicts:
        print("No conflicts detected.")
    else:
        for conflict in snapshot.detected_calendar_conflicts:
            print(
                f"- Conflict: '{conflict.event_a.title}' overlaps with '{conflict.event_b.title}' "
                f"({conflict.event_a.start.strftime('%H:%M')} - {conflict.event_a.end.strftime('%H:%M')})"
            )

    # 3. Candidate Free Blocks
    print("\n--- CANDIDATE FREE BLOCKS (Focus Time) ---")
    print("-" * 40)
    if not snapshot.detected_free_blocks:
        print("No free blocks detected (fully booked or out of work hours).")
    else:
        for block in snapshot.detected_free_blocks:
            print(
                f"- Free time: {block.start.strftime('%m-%d %H:%M')} to {block.end.strftime('%H:%M')} "
                f"({block.duration_minutes} minutes)"
            )

    # 4. Active Tasks
    print("\n--- ACTIVE TASKS ---")
    print("-" * 40)
    if not snapshot.active_tasks:
        print("No active tasks found in database.")
    else:
        for task in snapshot.active_tasks:
            due_str = (
                f"Due: {task.due_date.strftime('%Y-%m-%d')}"
                if task.due_date
                else "No deadline"
            )
            print(
                f"- [{task.priority.upper()}] {task.title} (Status: {task.status}) - {due_str}"
            )

    # 5. Active Goals
    print("\n--- ACTIVE GOALS ---")
    print("-" * 40)
    if not snapshot.active_goals:
        print("No active goals found in database.")
    else:
        for goal in snapshot.active_goals:
            target_str = (
                f"Target: {goal.target_date.strftime('%Y-%m-%d')}"
                if goal.target_date
                else "No target date"
            )
            print(
                f"- [{goal.priority.upper()}] {goal.title} (Status: {goal.status}) - {target_str}"
            )

    # 6. Relevant Memories
    print("\n--- RELEVANT HISTORICAL MEMORIES (Semantic Search) ---")
    print("-" * 40)
    has_memories = False
    for goal_id, memories in snapshot.relevant_long_term_memories.items():
        if memories:
            has_memories = True
            goal_title = next(
                (g.title for g in snapshot.active_goals if g.id == goal_id), goal_id
            )
            print(f"Goal context: '{goal_title}':")
            for memory in memories:
                print(
                    f"  - [{memory.memory_type.upper()}] {memory.content} "
                    f"(Blended score: {memory.blended_score:.2f} | Sim: {memory.similarity_score:.2f}, "
                    f"Recency: {memory.recency_score:.2f})"
                )

    if not has_memories:
        print("No relevant long-term memories retrieved.")

    print("\n" + "=" * 80)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Builds and prints a ContextSnapshot consolidation for Personal OS."
    )
    parser.add_argument(
        "--range",
        choices=["today", "week"],
        default="week",
        help="Specify lookahead window (today = 1 day, week = 7 days)",
    )
    args = parser.parse_args()
    asyncio.run(run_cli(args.range))


if __name__ == "__main__":
    main()
