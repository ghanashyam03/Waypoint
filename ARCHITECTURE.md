# Architectural Specification - Personal OS

This document outlines the package layout, abstraction decisions, and future integration seams for the Personal OS infrastructure.

---

## 1. System Layout Topology

```mermaid
graph TD
    Client[HTTP Client / CLI]
    MainApp[FastAPI application: main.py]
    HealthAPI[Health Check Endpoint: api/health.py]
    
    subgraph Core Module
        Logging[Structured Logger: logging.py]
        Exceptions[Domain Exceptions: exceptions.py]
    end

    subgraph LLM Layer
        Factory[LLM Factory: factory.py]
        LLMBase[LLMProvider ABC: base.py]
        OpenRouter[OpenRouterProvider]
        Ollama[OllamaProvider]
        LocalModel[LocalModelProvider]
    end

    subgraph Integrations
        GCal[Google Calendar Integration: auth.py / client.py]
    end

    subgraph Storage & Memory
        ShortTerm[Short-Term Store Redis: memory/short_term_store.py]
        LongTerm[Long-Term Store Postgres: memory/long_term_store.py]
        DBModels[SQLAlchemy Models: db/models/]
    end

    subgraph Agents & Orchestration
        ContextAgent[ContextAgent]
        PrioritizationAgent[PrioritizationAgent]
        RiskAgent[RiskAgent]
        ScheduleAgent[ScheduleAgent]
        ReflectionAgent[ReflectionAgent]
        Coordinator[Coordinator]
    end

    subgraph Reasoning Layer
        DecisionEngine[Decision Engine: decision_engine.py]
        QueryRouter[Query Router: query_router.py]
        Models[Pydantic Models: models.py]
    end

    Client --> MainApp
    MainApp --> HealthAPI
    HealthAPI --> ShortTerm
    HealthAPI --> LongTerm
    
    Factory --> LLMBase
    LLMBase --> OpenRouter
    LLMBase --> Ollama
    LLMBase --> LocalModel
    
    LongTerm --> DBModels
    ShortTerm --> DBModels

    %% Reasoning pipeline connections
    ShortTerm & LongTerm --> Coordinator
    Coordinator --> ContextAgent
    Coordinator --> PrioritizationAgent
    Coordinator --> RiskAgent
    Coordinator --> ScheduleAgent
    Coordinator --> ReflectionAgent

    PrioritizationAgent --> DecisionEngine
    QueryRouter --> Coordinator
    Coordinator --> Models
```

---

## 2. LLM Provider Abstraction

### Design Rationale
The `LLMProvider` abstract base class decouples Personal OS business logic from upstream LLM APIs (OpenRouter, Ollama, local weights). This guarantees provider-agnostic execution: switching the active model or provider is a zero-code change, controlled purely by modifying the `LLM_PROVIDER` environment variable.

### Adding a Fourth Provider
To introduce a new provider (e.g. `AnthropicProvider` or `AzureOpenAIProvider`):
1. **Create Adapter**: Add a new module under `src/personal_os/llm/` (e.g. `anthropic_provider.py`).
2. **Implement Interface**: Inherit from `LLMProvider` and implement the `complete` and `chat` methods. Catch provider-specific errors and raise `LLMProviderError`.
3. **Register in Factory**: Add a branch in `src/personal_os/llm/factory.py` mapping a new string value (e.g. `anthropic`) to instantiate the new adapter.
4. **Update Configuration**: Update `Settings` in `src/personal_os/config/settings.py` to support any new API keys or parameters.

---

## 3. Empty Seams & Future Modules (TODOs)
 
This codebase represents core prioritization logic and multi-agent workflows. The following boundary locations are reserved for implementation in future prompts:
 
### Web API & UI Exposing
- **Location**: `src/personal_os/api/` (for HTTP endpoints) and web application layers.
- **Hook**: Prompt 4 owns exposing the query router entry points (e.g. `focus_today`, `forgotten_commitments`) via clean FastAPI REST endpoints and building the user interface that presents the recommendations to the end user.
 
---

## 4. Memory & Context Layer

This layer compiles user state (calendar events, tasks, goals, commitments, conflicts, free time, and relevant historical memories) into a unified context snapshot.

### Write Path (Long-Term Store)
- **Method**: `LongTermStore.write_memory(...)`
- **Idempotency (Semantic Deduplication)**: When writing a new memory, the system queries existing memories of the same type. If a near-duplicate is found with a cosine similarity above a configurable threshold (default `0.7`), the database record is updated (`last_accessed_at` set to current time) instead of creating a duplicate row.

### Retrieval & Blended Scoring Formula
To fetch relevant memories, the long-term store compares query embeddings against record embeddings using pgvector cosine distance, and then applies an exponential recency decay.

The final blended score is computed as:

\[ \text{Blended Score} = (1 - w_{\text{recency}}) \cdot \text{Similarity Score} + w_{\text{recency}} \cdot \text{Recency Score} \]

Where:
- **Similarity Score**: Calculated from cosine distance:
  \[ \text{Similarity Score} = \max(0.0, 1.0 - \text{cosine\_distance}) \]
- **Recency Score**: Formulated using exponential time decay to rank recent memories higher:
  \[ \text{Recency Score} = e^{-0.005 \cdot t_{\text{hours}}} \]
  where \(t_{\text{hours}}\) is the age of the memory in hours:
  \[ t_{\text{hours}} = \frac{t_{\text{current}} - t_{\text{created}}}{3600} \]
- **\(w_{\text{recency}}\)**: The recency weight parameter (default `0.3`), which controls the trade-off between semantic relevance and age decay.

This scoring ensures that extremely old memories decay unless their semantic relevance is exceptionally high, which provides a natural focus on current/relevant context.

### Caching Strategy (Short-Term Store)
- **Method**: `build_context_snapshot(...)`
- **Caching**: The generated `ContextSnapshot` is serialized and cached in Redis under the key `wm:context:<user_id>` with a default TTL of 15 minutes (`900` seconds).
- **Cache Bypass**: Calling the function with `bypass_cache=True` forces a full query rebuild across PostgreSQL and the Google Calendar client, refreshing the Redis cache.

### Consumable for Prompt 4 (HTTP API & UI)
Prompt 3's multi-agent reasoning engine consumes the `ContextSnapshot` object to compute recommendations. At the next seam:
1. **Prompt 4** will consume the Pydantic `Recommendation` schema (produced by the `Coordinator` and exposed via the `query_router` entry points).
2. Prompt 4 will serialize this schema and expose it via JSON API endpoints and a web application interface, enabling the user to view their scheduled blocks, prioritized lists, and explainable trace rationales.
