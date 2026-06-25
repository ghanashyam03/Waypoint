# Prioritization & Multi-Agent Reasoning Layer

This document describes the multi-agent architecture, prioritization mathematics, and execution orchestration used to answer the question: **"What should I focus on right now?"**

---

## 1. Multi-Agent Orchestration Pattern

We implement a **Coordinator/Orchestrator** pattern that sequences specialist agents. Each agent represents a distinct, independently testable component designed around specific schemas.

```mermaid
graph TD
    Snapshot[ContextSnapshot] --> ContextAgent[Context Agent]
    ContextAgent --> NormalizedSnapshot[Normalized ContextSnapshot]
    
    NormalizedSnapshot --> PrioritizationAgent[Prioritization Agent]
    PrioritizationAgent --> RankedItems[Ranked PriorityItems]
    
    NormalizedSnapshot --> RiskAgent[Risk Agent]
    RiskAgent --> RiskItems[RiskItems]
    
    NormalizedSnapshot & RankedItems --> ScheduleAgent[Schedule Agent]
    ScheduleAgent --> ScheduleBlocks[ScheduleBlocks] & Unscheduled[Unscheduled Items]
    
    NormalizedSnapshot & RankedItems --> ReflectionAgent[Reflection Agent]
    ReflectionAgent --> ReflectionRecord[Reflection Memory Record]
    
    subgraph Orchestration
        Coordinator[Coordinator]
    end
    
    ContextAgent -.-> Coordinator
    PrioritizationAgent -.-> Coordinator
    RiskAgent -.-> Coordinator
    ScheduleAgent -.-> Coordinator
    ReflectionAgent -.-> Coordinator
```

### Specialist Roles
1. **Context Agent**: Consumes raw `ContextSnapshot`, cleans inputs, strips strings, and normalizes timezones to UTC.
2. **Prioritization Agent**: Operates the deterministic decision engine, invokes LLM refinement chat prompts for qualitative adjustments, and enforces safety bounds on critical tasks.
3. **Risk Agent**: Evaluates commitments untouched past thresholds, deadlines that have insufficient free time today to complete, and goals lacking task activity.
4. **Schedule Agent**: Packs ranked tasks into calendar free blocks by duration and tracks unscheduled high-priority items.
5. **Reflection Agent**: Summarizes final priority decisions via the reflection LLM prompt and writes the reflection back to long-term memory using the Prompt 2 write path.

---

## 2. Decision Engine Priority Scoring Formula

The Prioritization Agent evaluates candidates (Tasks and Commitments) using a weighted combination of deterministic factors, which is then refined qualitatively by the LLM:

\[ S_{\text{final}} = S_{\text{deterministic}} + S_{\text{qualitative}} + S_{\text{switching}} \]

### Deterministic Score
\[ S_{\text{deterministic}} = w_{\text{urgency}} \cdot U_i + w_{\text{importance}} \cdot I_i + w_{\text{effort}} \cdot E_i + w_{\text{neglect}} \cdot N_i + w_{\text{goal}} \cdot G_i \]

Where:
- **Urgency (\(U_i\))**: Calculates deadline proximity (hours remaining \(h\)):
  - \(h \le 0\) (overdue): \(U_i = 1.0\)
  - \(0 < h \le 48\) (inside critical window): \(U_i = e^{-0.05 \cdot h}\)
  - \(h > 48\): \(U_i = 0.09 \cdot e^{-0.005 \cdot (h - 48)}\)
- **Importance (\(I_i\))**: Maps priority ratings:
  - High = \(1.0\)
  - Medium / Commitment Default = \(0.5\)
  - Low = \(0.2\)
- **Effort / Quick Win (\(E_i\))**: Prioritizes smaller tasks:
  - \(E_i = \frac{1.0}{1.0 + \text{effort\_hours}}\)
  - Effort is parsed from text titles/descriptions (e.g. `(2h)`), defaulting to \(1.0\) hour.
- **Neglect Boost (\(N_i\))**: Multiplies a boost for older/postponed items based on days elapsed \(d\) since last update:
  - \(N_i = 1.0 - e^{-\frac{d}{\tau}}\) (where \(\tau\) is `NEGLECT_DAYS_THRESHOLD`, default \(7\) days).
- **Goal Alignment (\(G_i\))**: Matches goal keyword references:
  - \(1.0\) if the item title or description references an active goal, \(0.0\) otherwise.

### Thematic Grouping Boost (Switching Penalty Mitigation)
To prevent frequent context-switching, the highest-ranking item establishes the primary "theme" (goal linkage). Any other item that matches this theme receives a thematic grouping boost of \(+0.05\).

---

## 3. Worked Numerical Example

Suppose a task has the following parameters:
- **Title**: "Finalize architecture spec (4h)"
- **Priority**: "high" (\(I_i = 1.0\))
- **Deadline**: in 24 hours (\(h = 24\))
- **Last Touch**: 14 days ago (\(d = 14\))
- **Goal Linkage**: Linked to an active goal (\(G_i = 1.0\))
- **Configured Weights**: \(w_{\text{urg}} = 0.35\), \(w_{\text{imp}} = 0.30\), \(w_{\text{eff}} = 0.15\), \(w_{\text{neg}} = 0.10\), \(w_{\text{goal}} = 0.10\), \(\tau = 7\).

### Step-by-Step Scoring

1. **Urgency (\(U_i\))**:
   \[ U_i = e^{-0.05 \cdot 24} = e^{-1.2} \approx 0.301 \]
2. **Importance (\(I_i\))**:
   \[ I_i = 1.0 \]
3. **Effort (\(E_i\))**:
   Parsed effort = 4.0 hours:
   \[ E_i = \frac{1.0}{1.0 + 4.0} = 0.200 \]
4. **Neglect Boost (\(N_i\))**:
   \[ N_i = 1.0 - e^{-\frac{14}{7}} = 1.0 - e^{-2} \approx 0.865 \]
5. **Goal Alignment (\(G_i\))**:
   \[ G_i = 1.0 \]

### Deterministic Score Sum
\[ S_{\text{deterministic}} = (0.35 \cdot 0.301) + (0.30 \cdot 1.0) + (0.15 \cdot 0.200) + (0.10 \cdot 0.865) + (0.10 \cdot 1.0) \]
\[ S_{\text{deterministic}} = 0.105 + 0.300 + 0.030 + 0.087 + 0.100 = 0.622 \]

### Adjustments
- **Qualitative Adjustment**: LLM adds \(+0.08\) for goal linkage.
- **Thematic Boost**: Shares the anchor goal theme, adding \(+0.05\).

**Final Score**:
\[ S_{\text{final}} = 0.622 + 0.080 + 0.050 = 0.752 \]

---

## 4. Query Types and Sub-Agent Routing

To optimize performance and avoid unnecessary LLM overhead, the seven query router entry points compose specific subsets of the agent pipeline:

| Query Function | Sub-Agents Executed | Output Model |
| :--- | :--- | :--- |
| `focus_today` | Context \(\rightarrow\) Prioritization \(\rightarrow\) Risk \(\rightarrow\) Schedule \(\rightarrow\) Reflection | `Recommendation` |
| `focus_this_week` | Context \(\rightarrow\) Prioritization \(\rightarrow\) Risk \(\rightarrow\) Schedule \(\rightarrow\) Reflection | `Recommendation` |
| `what_am_i_neglecting` | Context \(\rightarrow\) Risk | `list[RiskItem]` |
| `at_risk_deadlines` | Context \(\rightarrow\) Risk | `list[RiskItem]` |
| `what_should_i_do_next` | Context \(\rightarrow\) Prioritization \(\rightarrow\) Schedule | `ScheduleBlock \| PriorityItem` |
| `whats_blocking_progress`| Context \(\rightarrow\) Risk | `list[RiskItem]` |
| `forgotten_commitments` | Context \(\rightarrow\) Risk | `list[RiskItem]` |

---

## 5. Memory Loop Reflection Writes

The Reflection Agent closes the system's learning loop by writing a summary of the finalized recommendations back into long-term memory:
1. When a recommendation is compiled, the agent formats the top priority items.
2. The agent calls the reflection LLM prompt to generate a descriptive summary, explaining the trade-offs (e.g. why certain tasks were chosen over others).
3. The generated text is written to the PostgreSQL `memory_records` table using the idempotent `write_memory` path under `memory_type=reflection` and `source=reflection_agent`.
4. In future query runs, the Context Snapshot retrieves these historical reflections during vector semantic searches. The Prioritization Agent includes these reflections in the prompt context, letting the model align decisions with past rationale.
