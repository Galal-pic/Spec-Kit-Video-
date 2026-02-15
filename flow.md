# Basket Recommendation Pipeline — Flow

## High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        Entry Point                              │
│                                                                 │
│   FastAPI Server (basket_reco/app/server.py)                    │
│       POST /chat  ──▶  LangGraph StateGraph Pipeline            │
│       GET  /health                                              │
└─────────────────────────────────────────────────────────────────┘
```

The system exposes a **FastAPI server** (`basket_reco/app/server.py`) as its sole
entry point. The `/chat` endpoint accepts natural-language meal requests and delegates
to the LangGraph pipeline defined in `basket_reco/graph/build_graph.py`.

---

## Pipeline Overview (4 Nodes)

```
START
  │
  ▼
┌──────────────────┐     ┌────────────────────────┐     ┌──────────────────┐     ┌────────────────┐
│  parse_request   │────▶│  retrieve_candidates   │────▶│   solve_basket   │────▶│    explain      │
│     (Node 1)     │     │       (Node 2)         │     │     (Node 3)     │     │    (Node 4)    │
└──────────────────┘     └────────────────────────┘     └──────────────────┘     └────────────────┘
                                                                                        │
                                                                                        ▼
                                                                                       END
```

Every node reads from and writes to a shared **GraphState** dictionary that travels
through the entire pipeline.

---

## GraphState — the shared state object

Defined in `basket_reco/graph/state.py`:

| Field           | Type                                    | Description                                |
|-----------------|-----------------------------------------|--------------------------------------------|
| `user_text`     | `str`                                   | Raw natural-language input from the user   |
| `request`       | `GroupMealRequest \| None`              | Parsed structured request with constraints |
| `candidates`    | `list[Dish]`                            | Candidate dishes retrieved from the DB     |
| `solution`      | `BasketSolution \| InfeasibleResult`    | Solver output (feasible or failure info)   |
| `response_text` | `str`                                   | Final user-facing explanation text         |
| `debug`         | `dict[str, Any]`                        | Debug / telemetry data                     |
| `error`         | `str \| None`                           | Error message if something went wrong      |

---

## Node 1 — `parse_request_node`

**Purpose:** Convert free-form user text into a structured `GroupMealRequest`.

```
Input:  state["user_text"]   →  "4 people, 2 vegetarian, budget 400 EGP, prefer one restaurant"
Output: state["request"]     →  GroupMealRequest(...)
```

### How it works

| Step | Action |
|------|--------|
| 1 | Receives the raw `user_text` from the state. |
| 2 | Calls **OpenAI Responses API** (`basket_reco/llm/openai_client.py → parse_request()`) with a structured output schema so the LLM returns valid JSON matching `GroupMealRequest`. |
| 3 | The system prompt (`basket_reco/llm/prompts.py → PLANNER_SYSTEM`) instructs the model to extract: group size, per-person dietary constraints, allergens, budget, cuisine preferences, single-restaurant flag, and category plan (how many mains/sides/drinks/desserts). |
| 4 | If JSON parsing fails, `_retry_parse()` attempts auto-repair. |
| 5 | Validates the parsed request via `basket_reco/utils/validation.py → validate_request()`. |

### Offline fallback

When no `OPENAI_API_KEY` is set, the server uses a **heuristic regex parser**
(`_run_offline` in `server.py`) that extracts key fields (group size, budget,
vegetarian count, gluten allergy) without any LLM call, then feeds the parsed
request directly to `run_graph_offline()` — skipping this node entirely.

### Output example

```python
GroupMealRequest(
    group_size=4,
    people=[PersonConstraint(diet=VEGETARIAN), PersonConstraint(diet=VEGETARIAN),
            PersonConstraint(diet=OMNIVORE), PersonConstraint(diet=OMNIVORE)],
    total_budget=400,
    prefer_single_restaurant=True,
    category_plan=CategoryPlan(mains=4, sides=2, drinks=4, desserts=0),
    cuisine_preferences=["egyptian"],
)
```

---

## Node 2 — `retrieve_candidates_node`

**Purpose:** Query the SQLite menu database and return a ranked list of candidate dishes.

```
Input:  state["request"]     →  GroupMealRequest
Output: state["candidates"]  →  list[Dish]   (typically 100-200 dishes)
```

### How it works

| Step | Action |
|------|--------|
| 1 | Opens the SQLite database via `MenuStore` (`basket_reco/db/menu_store.py`). |
| 2 | **Ranks restaurants** using a scoring heuristic: `+50` for cuisine match, `−0.5 × delivery_fee`, `−10 × price_tier` if budget is tight. |
| 3 | Selects the **top K restaurants** (default K=10) by score. |
| 4 | Fetches **all dishes** belonging to those restaurants, ordered by popularity descending. |
| 5 | Optionally filters by allergen-known requirement. |
| 6 | Also fetches **restaurant metadata** (delivery fees, min order amounts) and stores it in `state["debug"]` for the solver. |

### Database schema (defined in `basket_reco/db/models.sql`)

- **`restaurants`** — `restaurant_id`, `name`, `cuisine`, `price_tier` (1-3), `min_order`, `delivery_fee`, `avg_delivery_mins`, `open_now`
- **`dishes`** — `dish_id`, `restaurant_id`, `name`, `category`, `price`, `vegetarian`, `vegan`, `gluten_free`, `allergens` (JSON), `spicy_level`, `calories`, `popularity`, `tags` (JSON)

---

## Node 3 — `solve_basket_node`

**Purpose:** Find the optimal combination of dishes that satisfies **all** constraints using OR-Tools CP-SAT mixed-integer solver.

```
Input:  state["request"], state["candidates"], restaurant metadata
Output: state["solution"]  →  BasketSolution  or  InfeasibleResult
```

### How it works

The solver (`basket_reco/solver/basket_solver.py → solve_basket()`) formulates the
problem as a **constraint-satisfaction + optimization** problem.

#### Decision variables

| Variable | Type | Meaning |
|----------|------|---------|
| `x[i]` | Binary (mains) / Integer (others) | Whether dish `i` is selected (and how many) |
| `r[j]` | Binary | Whether restaurant `j` is used |
| `a[p][mi]` | Binary | Whether person `p` is assigned main `mi` |

#### Constraints enforced

| # | Constraint | Description |
|---|-----------|-------------|
| 1 | **Category counts** | Exactly N mains, N sides, N drinks, N desserts as specified in `CategoryPlan` |
| 2 | **Restaurant linking** | A dish can only be selected if its restaurant is marked as "used" |
| 3 | **Single restaurant** | If `prefer_single_restaurant=True`, at most 1 restaurant is used |
| 4 | **Budget** | `food_cost + Σ delivery_fees ≤ total_budget` |
| 5 | **Minimum order** | Each used restaurant's selected items meet its `min_order` amount |
| 6 | **Person → main assignment** | Each person gets exactly one main dish; each main goes to at most one person |
| 7 | **Diet on mains** | Vegetarian people only get vegetarian/vegan mains; vegan people only get vegan mains |
| 8 | **Gluten-free mains** | Gluten-allergic people get mains that are `gluten_free=True` and have no gluten allergen |
| 9 | **Shared item safety** | Sides, drinks, and desserts must be safe for **all** group members' allergens |
| 10 | **Dietary on shared items** | Shared items respect the strictest dietary restriction in the group |

#### Objective function

```
Maximize:  Σ popularity[i] × x[i]
         + cuisine_preference_bonus
         − delivery_cost_penalty
```

The solver runs with a **10-second timeout**.

#### On infeasibility

If no solution satisfies all constraints, the solver returns an `InfeasibleResult`
containing:

- **Reason codes** — e.g. `NOT_ENOUGH_VEGETARIAN_MAINS`, `BUDGET_TOO_LOW`, `NO_CANDIDATES`
- **Relaxation suggestions** — e.g. "Increase budget by 50 EGP" or "Allow multiple restaurants"

---

## Node 4 — `explain_node`

**Purpose:** Generate a friendly, human-readable explanation of the recommendation (or failure).

```
Input:  state["solution"], state["request"]
Output: state["response_text"]  →  Markdown-formatted explanation
```

### How it works

| Step | Action |
|------|--------|
| 1 | Reads the solution from state. |
| 2 | Builds a prompt (`basket_reco/llm/prompts.py`) containing the solution details, per-person assignments, cost breakdown, and constraint checklist. |
| 3 | Calls **OpenAI** (`generate_explanation()`) to produce a friendly markdown response. |
| 4 | If the LLM call fails, falls back to a **procedural text generator** that formats the same data without any LLM. |

### Output includes

- Selected dishes with prices
- Per-person main assignments (respecting diets)
- Total cost breakdown (food + delivery)
- Restaurant name(s)
- Constraint checklist (budget OK, dietary OK, allergens OK, etc.)
- If infeasible: explanation of why + suggestions to relax constraints

---

## Data Flow Diagram (End-to-End)

```
Client (HTTP)
  │
  │  POST /chat  {"text": "4 people, 2 vegetarian, budget 400 EGP"}
  ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│  FastAPI Server                                                             │
│  ┌────────────────────────────────────────────────────────────────────────┐  │
│  │                         LangGraph Pipeline                            │  │
│  │                                                                        │  │
│  │  ┌─────────────────┐   ┌─────────────────────┐   ┌─────────────────┐  │  │
│  │  │  parse_request   │   │ retrieve_candidates  │   │   solve_basket  │  │  │
│  │  │                 │   │                     │   │                 │  │  │
│  │  │ NL text         │   │ GroupMealRequest     │   │ candidates +   │  │  │
│  │  │  ──▶ LLM ──▶   │   │  ──▶ SQLite ──▶    │   │ request        │  │  │
│  │  │ GroupMealRequest│   │ list[Dish]          │   │  ──▶ OR-Tools  │  │  │
│  │  └───────┬─────────┘   └──────────┬──────────┘   │  ──▶ Solution │  │  │
│  │          │                        │               └───────┬───────┘  │  │
│  │          ▼                        ▼                       ▼          │  │
│  │  ┌────────────────────────────────────────────────────────────────┐  │  │
│  │  │                      explain (Node 4)                          │  │  │
│  │  │  solution + request  ──▶  LLM  ──▶  friendly markdown         │  │  │
│  │  └────────────────────────────────────────────────────────────────┘  │  │
│  └────────────────────────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────────────────────┘
  │
  ▼
Client receives JSON: {"response": "Here's your meal basket...", "debug": {...}}
```

---

## Execution Modes

| Mode | Trigger | Parsing | Explanation |
|------|---------|---------|-------------|
| **Online** | `OPENAI_API_KEY` is set | OpenAI structured output (full 4-node pipeline) | OpenAI free-form generation |
| **Offline** | No API key | Heuristic regex in `server.py → _run_offline()` | Procedural text formatting via `_fallback_explanation()` |

Both modes share the **same** retrieval and solver logic — only parsing and explanation differ.

---

## Module Responsibility Map

```
basket_reco/
├── schemas.py              # Pydantic models (GroupMealRequest, Dish, BasketSolution, ...)
├── config.py               # Environment-based settings (API key, DB path, models, budget)
│
├── graph/
│   ├── state.py            # GraphState TypedDict — the shared pipeline state
│   └── build_graph.py      # 4 node functions + LangGraph compilation + run helpers
│
├── llm/
│   ├── openai_client.py    # OpenAI wrapper: parse_request(), generate_explanation()
│   └── prompts.py          # System/user prompt templates for planner & explainer
│
├── db/
│   ├── models.sql          # SQLite schema (restaurants + dishes tables)
│   └── menu_store.py       # MenuStore: restaurant ranking, candidate retrieval
│
├── solver/
│   └── basket_solver.py    # OR-Tools CP-SAT solver with all constraints + infeasibility diagnostics
│
├── data/
│   ├── generate_synth_data.py   # Deterministic synthetic data generator (8 cuisines, N restaurants)
│   └── snapshots/               # JSONL exports for debugging
│
├── app/
│   └── server.py           # FastAPI server: POST /chat, GET /health, offline fallback
│
└── utils/
    ├── logging.py          # Logger setup
    └── validation.py       # Request validation + dish safety checks
```

---

## Key External Dependencies

| Library | Role |
|---------|------|
| **LangGraph** | StateGraph pipeline orchestration |
| **OpenAI SDK** | LLM calls (parsing + explanation) |
| **OR-Tools** | CP-SAT constraint solver for basket optimization |
| **Pydantic** | Data validation and schema definitions |
| **FastAPI + Uvicorn** | HTTP server |
| **SQLite** | Lightweight menu database |
