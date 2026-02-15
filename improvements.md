# Basket Reco - AI & Intelligence Improvements Roadmap

> Current state: 4-node LangGraph pipeline (parse → retrieve → solve → explain)
> with static heuristics, hardcoded rankings, and no learning loop.

---

## 1. Semantic Dish Retrieval via Embeddings

**Current Problem:**
`retrieve_candidates_node()` ranks restaurants with hardcoded weights (`+50` cuisine match, `-0.5` delivery fee, `-10` price tier). It has zero understanding of what the user *actually* wants beyond keyword cuisine match. Asking for "something light and fresh" returns the same results as "heavy comfort food."

**Improvement:**
- Embed every dish using `text-embedding-3-small` (OpenAI) or a local model like `all-MiniLM-L6-v2` (sentence-transformers).
- Embedding input = `f"{dish.name} {dish.tags} {dish.category} {restaurant.cuisine}"`.
- At query time, embed the user's free-text request and retrieve top-K dishes by **cosine similarity** instead of static SQL ranking.
- Store embeddings in a vector column in SQLite (via `sqlite-vss`) or use ChromaDB / Qdrant.

**Effect on App:**
| Metric | Before | After |
|--------|--------|-------|
| Retrieval relevance | Cuisine-keyword only | Semantic intent matching |
| "healthy food" query | Returns all cuisines equally | Prioritizes salads, grilled, low-cal |
| Cold-start quality | Same for all users | Adapts to phrasing |

**Where it plugs in:** Replace `_rank_restaurants()` and the SQL `ORDER BY popularity` in `menu_store.py` with vector similarity search. New node or sub-step inside `retrieve_candidates_node()`.

**Estimated complexity:** Medium (2-3 days). Requires embedding pipeline + vector store integration.

---

## 2. Multi-Turn Conversational Memory (RAG on Chat History)

**Current Problem:**
`_sessions` in `server.py` stores raw chat history in a plain `list[dict]` that is never used for reasoning. Every request is one-shot. The user cannot say "same order but make it vegan" or "add desserts this time."

**Improvement:**
- Add a **LangGraph MemorySaver** or **checkpointer** to persist graph state per session.
- Embed past conversation turns and retrieve relevant context via RAG when parsing new requests.
- Implement a `refine_request_node()` that merges the new user message with the previous `GroupMealRequest`, applying diffs instead of re-parsing from scratch.
- Use LangGraph's built-in `thread_id` support for session continuity.

**Effect on App:**
| Metric | Before | After |
|--------|--------|-------|
| Multi-turn support | None | Full refinement loop |
| "Make it cheaper" | Fails / re-parses from scratch | Adjusts budget on prior request |
| Session continuity | Lost on restart | Persisted via checkpointer |

**Where it plugs in:** Wrap the existing graph with `MemorySaver`. Add conditional edge from `parse_request` back to `retrieve_candidates` for refinement vs. fresh requests.

**Estimated complexity:** Medium (2-3 days). LangGraph has native checkpointer support.

---

## 3. Intelligent Constraint Relaxation via LLM Agent Loop

**Current Problem:**
When the solver returns `InfeasibleResult`, the pipeline ends. The user gets a static list of `suggested_relaxations` and must manually rephrase. There is no automatic retry or negotiation.

**Improvement:**
- Add a **conditional edge** from `solve_basket` back to `parse_request` (or a new `relax_constraints` node).
- When infeasible, an LLM agent analyzes the `reason_codes` and `suggested_relaxations`, picks the least-impactful relaxation, applies it to the `GroupMealRequest`, and re-runs the solver.
- Use LangGraph's **conditional routing**: `solve_basket → (feasible? → explain) | (infeasible? → relax → solve_basket)`.
- Cap retries at 3 to avoid infinite loops.
- Present the user with: "I couldn't find a solution with your exact constraints, but here's one where I relaxed X."

**New Graph Flow:**
```
parse_request → retrieve → solve_basket
                              ↓ feasible → explain → END
                              ↓ infeasible → relax_constraints → solve_basket (retry)
                                              ↓ max_retries → explain_failure → END
```

**Effect on App:**
| Metric | Before | After |
|--------|--------|-------|
| Infeasible handling | Dead end | Auto-negotiation |
| User friction | Must rephrase manually | Gets best-effort solution |
| Success rate | ~70% (estimate) | ~90%+ with relaxations |

**Where it plugs in:** New `relax_constraints_node()` in `build_graph.py`. Conditional edges in graph builder.

**Estimated complexity:** Medium (2-3 days). Core logic already exists in `InfeasibleResult.suggested_relaxations`.

---

## 4. Dish & Restaurant Embedding-Based Diversity Scoring

**Current Problem:**
The solver objective is `maximize Σ(popularity × quantity)`. This leads to repetitive baskets - e.g., ordering 4 of the most popular pasta dish. There's no diversity incentive.

**Improvement:**
- Pre-compute dish embeddings (same as improvement #1).
- In the solver objective, add a **diversity penalty**: if two selected dishes have cosine similarity > 0.85, subtract a penalty.
- Since OR-Tools CP-SAT doesn't support float embeddings natively, approximate via:
  - Pre-cluster dishes into groups (K-means on embeddings).
  - Add constraint: `max 2 dishes from same cluster` or add objective bonus for covering more clusters.
- Alternatively, post-process: after solver returns, use embedding distance to swap similar items for diverse alternatives.

**Effect on App:**
| Metric | Before | After |
|--------|--------|-------|
| Basket variety | Often repetitive | Diverse categories & flavors |
| User satisfaction | "Why 3 pasta dishes?" | Balanced, interesting baskets |
| Discovery | Only popular items | Mix of popular + hidden gems |

**Where it plugs in:** New cluster constraint in `basket_solver.py` or post-processing step after `solve_basket_node()`.

**Estimated complexity:** Medium (2-3 days). Requires embedding pipeline + clustering.

---

## 5. Learning-to-Rank Restaurant Selection

**Current Problem:**
`_rank_restaurants()` uses hand-tuned weights: `+50` cuisine, `-0.5` delivery, `-10` price tier. These are static guesses that never adapt.

**Improvement:**
- Collect implicit feedback: which restaurants/dishes appear in accepted baskets vs. rejected ones.
- Train a **Learning-to-Rank (LTR)** model (LightGBM ranker or a small neural ranker) on features:
  - Cuisine match, delivery fee, price tier, avg rating, order history, time of day, user location.
- Replace `_rank_restaurants()` with `model.predict(features)`.
- Start simple: log features + outcomes, train offline, deploy as a scoring function.

**Effect on App:**
| Metric | Before | After |
|--------|--------|-------|
| Ranking quality | Static heuristic | Data-driven, adapts over time |
| New restaurant discovery | Only if top-10 by heuristic | Model learns user preferences |
| A/B testability | None | Can compare heuristic vs. model |

**Where it plugs in:** Replace scoring logic in `_rank_restaurants()` inside `build_graph.py`.

**Estimated complexity:** High (5-7 days). Requires feedback collection, feature engineering, model training pipeline.

---

## 6. Fine-Tuned Constraint Parser (Replace Generic LLM)

**Current Problem:**
`parse_request()` sends user text to `gpt-4o-mini` with a long system prompt and hopes it returns valid JSON. This is fragile: edge cases (ambiguous allergies, implicit constraints) often fail. The `_retry_parse()` fallback is a band-aid.

**Improvement:**
- Collect 500+ (input_text, GroupMealRequest_json) pairs from production logs.
- Fine-tune `gpt-4o-mini` (or use `gpt-3.5-turbo` fine-tuned) specifically for this extraction task.
- Alternatively, use a smaller local model (Phi-3, Llama 3.1 8B) fine-tuned with LoRA for structured extraction.
- Add **confidence scores** per extracted field: if confidence < 0.7, ask user for clarification before proceeding.

**Effect on App:**
| Metric | Before | After |
|--------|--------|-------|
| Parse accuracy | ~85% (generic prompt) | ~95%+ (task-specific) |
| Latency | ~800ms (gpt-4o-mini) | ~200ms (fine-tuned small model) |
| Cost per parse | ~$0.0005 | ~$0.0001 (fine-tuned) or $0 (local) |
| Edge case handling | Fails silently | Asks for clarification |

**Where it plugs in:** Replace `openai_client.parse_request()` with fine-tuned model call. Add clarification node to graph.

**Estimated complexity:** High (5-7 days). Requires data collection, fine-tuning pipeline, evaluation.

---

## 7. User Preference Profiling via Embedding Space

**Current Problem:**
No user model exists. Every request is treated independently. A user who always orders vegetarian must specify it every time.

**Improvement:**
- Create a `UserProfile` embedding by averaging embeddings of past ordered dishes.
- Store per-user: diet tendencies, price range, cuisine preferences, allergen history.
- On new request, merge implicit profile with explicit constraints:
  - "Order food for 4" + profile(always_vegetarian) → auto-add vegetarian constraint.
  - Show as: "I noticed you usually prefer vegetarian - I've included that. Let me know if you want to change it."
- Store profiles in a simple key-value store (Redis, SQLite JSON column).

**Effect on App:**
| Metric | Before | After |
|--------|--------|-------|
| Repeat user experience | Same as first-time | Personalized defaults |
| Input required | Full spec every time | Minimal ("order for 4") |
| Accuracy of preferences | None | Improves with usage |

**Where it plugs in:** New `load_profile` step before `parse_request_node()`. Profile merger in parsing logic.

**Estimated complexity:** Medium-High (3-5 days). Requires user identity, storage, embedding aggregation.

---

## 8. Real-Time Menu Intelligence (Embedding-Based Menu Understanding)

**Current Problem:**
Dish metadata (allergens, vegetarian flags, tags) is manually hardcoded in `generate_synth_data.py` templates. For real-world menus, this data is often missing, wrong, or inconsistent.

**Improvement:**
- Use an LLM to **auto-tag dishes** from their names and descriptions:
  - Input: "Margherita Pizza - fresh mozzarella, tomato sauce, basil on thin crust"
  - Output: `{vegetarian: true, allergens: ["gluten", "dairy"], spicy_level: 0, calories_est: 800}`
- Embed dish descriptions to create a **menu knowledge graph**: similar dishes linked, substitutions discoverable.
- Run this as an **offline enrichment pipeline** whenever new menu data is ingested.
- Use embedding similarity to infer missing allergen info from similar known dishes.

**Effect on App:**
| Metric | Before | After |
|--------|--------|-------|
| Menu data quality | Manual, brittle | Auto-enriched, consistent |
| Allergen coverage | Only template dishes | Any dish, inferred |
| Scaling to real menus | Requires manual tagging | Automatic ingestion |

**Where it plugs in:** New `menu_enrichment` pipeline in `data/`. Updates `menu_store.py` with enriched fields.

**Estimated complexity:** Medium (3-4 days). LLM tagging + embedding similarity for inference.

---

## 9. Explanation Personalization & Tone Adaptation

**Current Problem:**
`explain_node()` uses the same `EXPLAINER_SYSTEM` prompt for everyone. The tone is generic. Some users want brief lists, others want detailed reasoning. No feedback loop.

**Improvement:**
- Add user tone preference to `UserProfile`: `{tone: "brief" | "detailed" | "fun"}`.
- Embed past explanations the user liked (thumbs up/down) to learn preferred style.
- Dynamically adjust the explainer system prompt based on profile.
- Add **structured explanation templates** for common patterns (all-vegan group, budget-tight, etc.) to reduce LLM hallucination risk.
- Implement **streaming responses** via LangGraph's async streaming support for better UX.

**Effect on App:**
| Metric | Before | After |
|--------|--------|-------|
| Explanation relevance | Generic for all | Adapted to user style |
| Response time (perceived) | Wait for full response | Streaming, feels instant |
| User satisfaction | One-size-fits-all | Personalized communication |

**Where it plugs in:** Modified `explain_node()` in `build_graph.py`. Streaming via FastAPI `StreamingResponse`.

**Estimated complexity:** Low-Medium (2-3 days).

---

## 10. Agentic Tool-Use Architecture (LangGraph ReAct Agent)

**Current Problem:**
The pipeline is strictly linear: parse → retrieve → solve → explain. The LLM has no ability to take actions, ask clarifying questions, search for alternatives, or reason about tradeoffs.

**Improvement:**
- Convert the pipeline to a **ReAct agent** using LangGraph's agent framework:
  - Give the LLM access to **tools**: `search_dishes`, `check_budget`, `solve_basket`, `get_restaurant_info`, `ask_user_clarification`.
  - The agent decides when to search, when to solve, and when to ask for more info.
  - Example flow: User says "order food" → Agent asks "How many people?" → User says "4" → Agent asks "Any dietary needs?" → Agent searches → Agent solves → Agent explains.
- Add **human-in-the-loop** via LangGraph's `interrupt_before` on the solve node: "Here's what I'm about to order - should I proceed?"

**New Graph (Agent Loop):**
```
START → agent_reasoning
          ↓ tool_call(search_dishes) → retrieve → return to agent
          ↓ tool_call(solve_basket)  → solve   → return to agent
          ↓ tool_call(ask_user)      → interrupt → user responds → return to agent
          ↓ tool_call(explain)       → format  → END
```

**Effect on App:**
| Metric | Before | After |
|--------|--------|-------|
| User interaction | Single-shot | Conversational agent |
| Ambiguity handling | Guess & fail | Ask & clarify |
| Flexibility | Fixed 4-step pipeline | Dynamic tool selection |
| Intelligence feel | "Form filler" | "Smart assistant" |

**Where it plugs in:** Major refactor of `build_graph.py`. Each current node becomes a tool. New agent reasoning loop wraps everything.

**Estimated complexity:** High (5-7 days). Architectural shift from pipeline to agent.

---

## 11. Feedback-Driven Objective Tuning

**Current Problem:**
The solver objective weights are hardcoded: `popularity × quantity + 20 × cuisine_match + spicy_bonus - 2 × delivery_cost`. These were guessed, not learned.

**Improvement:**
- Log every basket solution + user feedback (accept/reject/modify).
- Use **Bayesian optimization** or simple gradient-free search to tune objective weights:
  - `w_popularity`, `w_cuisine`, `w_spicy`, `w_delivery`, `w_diversity`.
- Run periodic offline tuning jobs to update weights.
- A/B test weight configurations.

**Effect on App:**
| Metric | Before | After |
|--------|--------|-------|
| Objective alignment | Developer's guess | User-validated |
| Basket quality | Static, never improves | Continuously improves |
| Business metrics | Unmeasured | Tracked & optimized |

**Where it plugs in:** Weight extraction from `basket_solver.py` into config. Offline tuning pipeline.

**Estimated complexity:** Medium-High (4-5 days). Requires feedback collection + optimization loop.

---

## 12. Guardrails & Output Validation Layer

**Current Problem:**
LLM outputs are trusted after basic JSON validation. No semantic checks on parsed constraints (e.g., "budget: -500" or "group_size: 0" would pass parsing). Explanations are not verified against actual solution data.

**Improvement:**
- Add a **guardrail node** after `parse_request` that validates semantic consistency:
  - `group_size > 0`, `budget > 0`, `len(people) == group_size`.
  - Allergens are from known enum, not hallucinated.
  - Category plan counts are reasonable (not 50 mains for 4 people).
- Add an **explanation verifier** after `explain_node`:
  - Cross-check that mentioned dishes, prices, and assignments match the actual `BasketSolution`.
  - Flag hallucinated items or wrong totals.
- Use `pydantic` validators more aggressively in `schemas.py`.

**Effect on App:**
| Metric | Before | After |
|--------|--------|-------|
| Parse error rate | Silent failures | Caught & corrected |
| Explanation accuracy | LLM may hallucinate | Verified against ground truth |
| User trust | Occasional wrong info | Consistent accuracy |

**Where it plugs in:** New validation edges in the graph. Enhanced Pydantic validators.

**Estimated complexity:** Low (1-2 days). Mostly validation logic.

---

## Summary: Priority Matrix

| # | Improvement | Impact | Effort | Priority |
|---|------------|--------|--------|----------|
| 3 | Intelligent Constraint Relaxation Loop | Very High | Medium | **P0 - Do First** |
| 2 | Multi-Turn Conversational Memory | Very High | Medium | **P0 - Do First** |
| 12 | Guardrails & Output Validation | High | Low | **P0 - Do First** |
| 1 | Semantic Dish Retrieval (Embeddings) | High | Medium | **P1 - Do Next** |
| 4 | Embedding-Based Diversity Scoring | High | Medium | **P1 - Do Next** |
| 9 | Explanation Personalization + Streaming | Medium | Low | **P1 - Do Next** |
| 8 | Real-Time Menu Intelligence | High | Medium | **P2 - Plan** |
| 10 | Agentic Tool-Use (ReAct) | Very High | High | **P2 - Plan** |
| 7 | User Preference Profiling | Medium | Medium | **P2 - Plan** |
| 5 | Learning-to-Rank Restaurants | Medium | High | **P3 - Later** |
| 6 | Fine-Tuned Constraint Parser | Medium | High | **P3 - Later** |
| 11 | Feedback-Driven Objective Tuning | Medium | High | **P3 - Later** |

---

## Recommended Implementation Order

### Phase 1: Core Intelligence (Week 1-2)
1. **#12 Guardrails** - Quick win, prevents errors now
2. **#3 Constraint Relaxation Loop** - Biggest UX improvement, uses existing infeasibility data
3. **#2 Multi-Turn Memory** - LangGraph checkpointer is nearly plug-and-play

### Phase 2: Embedding Layer (Week 3-4)
4. **#1 Semantic Retrieval** - Foundation for all embedding-based features
5. **#4 Diversity Scoring** - Builds on #1's embedding pipeline
6. **#9 Streaming + Tone** - Quick UX polish

### Phase 3: Intelligence Layer (Week 5-8)
7. **#8 Menu Auto-Tagging** - Required before scaling to real menus
8. **#10 Agentic Architecture** - Major upgrade, makes app feel truly intelligent
9. **#7 User Profiles** - Requires user identity system

### Phase 4: Learning Loop (Week 9+)
10. **#5 LTR Restaurants** - Needs data from phases 1-3
11. **#6 Fine-Tuned Parser** - Needs production logs
12. **#11 Objective Tuning** - Needs feedback data

---

## Tech Stack Additions Needed

| Component | Current | Recommended Addition |
|-----------|---------|---------------------|
| Embeddings | None | `openai text-embedding-3-small` or `sentence-transformers` |
| Vector Store | None | `chromadb` (dev) or `qdrant` (prod) |
| Checkpointer | None | `langgraph.checkpoint.sqlite` |
| Streaming | None | FastAPI `StreamingResponse` + LangGraph async |
| Feedback Store | None | SQLite table or Redis |
| Model Training | None | `scikit-learn` / `lightgbm` for LTR |
| Guardrails | Basic Pydantic | Enhanced validators + cross-check node |
