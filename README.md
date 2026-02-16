# Constraint-Based Restaurant Basket Recommender

A smart meal ordering system that recommends food baskets for groups with dietary constraints, budget limits, and restaurant preferences. Uses an LLM planner for natural-language parsing, OR-Tools CP-SAT solver for deterministic constraint satisfaction, and LangGraph for workflow orchestration.

## Architecture

```
User Request (natural language)
        │
        ▼
┌─────────────────┐
│  LLM Planner    │  ← OpenAI Responses API (structured output)
│  (parse intent) │
└────────┬────────┘
         ▼
┌─────────────────┐
│  Candidate      │  ← SQLite menu database
│  Retrieval      │
└────────┬────────┘
         ▼
┌─────────────────┐
│  OR-Tools       │  ← CP-SAT solver (deterministic)
│  Basket Solver  │
└────────┬────────┘
         ▼
┌─────────────────┐
│  LLM Explainer  │  ← Friendly response + constraint checklist
└────────┬────────┘
         ▼
    Final Response
```

## Setup

```bash
# Create virtual environment
python -m venv .venv

# Activate (Linux/Mac)
source .venv/bin/activate
# Activate (Windows)
.venv\Scripts\activate

# Install the package in dev mode
pip install -e ".[dev]"

# Copy env template and set your OpenAI API key
cp .env.example .env
# Edit .env and set OPENAI_API_KEY=sk-...
```

## Generate Synthetic Data

```bash
python -m basket_reco.data.generate_synth_data --seed 42 --output ./menu.db
```

Options:
- `--seed`: Random seed for deterministic generation (default: 42)
- `--restaurants`: Number of restaurants (default: 25)
- `--dishes-per-restaurant`: Dishes per restaurant (default: 18)
- `--output`: SQLite database path (default: ./menu.db)

## Run the API Server

```bash
python -m basket_reco.app.server
# Server starts at http://localhost:8000
```

The database is auto-generated on startup if it doesn't exist.

### Endpoints

- `POST /chat` — `{"text": "...", "session_id": "..."}` → `{"response": "...", "debug": {...}}`
- `GET /health` — Health check

### Example request

```bash
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"text": "4 people, 2 vegetarian, 1 gluten allergy, budget 400 EGP, prefer one restaurant"}'
```

**Offline mode**: If `OPENAI_API_KEY` is not set, the server falls back to a heuristic parser and deterministic explanations — no LLM calls needed.

## Run Tests

```bash
# All offline tests (no API key needed)
pytest -q

# Run only solver tests
pytest tests/test_solver_constraints.py -v

# Run integration tests (requires OPENAI_API_KEY)
pytest tests/test_integration_openai_optional.py -v

# Run with coverage
pytest --tb=short -q
```

## Example Inputs

Try these via the `/chat` endpoint:

1. **Basic group order**:
   ```
   I need food for 4 people: 2 vegetarian, 1 gluten allergy, total budget 400 EGP, prefer one restaurant
   ```

2. **Simple solo order**:
   ```
   Just me, budget 200 EGP, something healthy
   ```

3. **Large group, relaxed**:
   ```
   8 people, 3 vegetarian, budget 1000 EGP, any restaurant is fine, include desserts
   ```

4. **Tight budget (will be infeasible)**:
   ```
   4 people, budget 50 EGP
   ```

## Model Configuration

Set these in `.env` to control costs:

| Variable | Default | Description |
|---|---|---|
| `OPENAI_MODEL_PLANNER` | `gpt-4o-mini` | Model for parsing requests |
| `OPENAI_MODEL_EXPLAINER` | `gpt-4o-mini` | Model for generating responses |
| `OPENAI_API_KEY` | (required for LLM) | Your OpenAI API key |
| `DB_PATH` | `./menu.db` | Default database path |

**Cost notes**: `gpt-4o-mini` costs ~$0.15/1M input tokens. A typical request makes 2 API calls (planner + explainer), each using ~500-1500 tokens. Expected cost: **< $0.001 per request**.

## Project Structure

```
.
├── pyproject.toml
├── README.md
├── .env.example
├── basket_reco/
│   ├── __init__.py
│   ├── config.py              # Settings from env vars
│   ├── schemas.py             # All Pydantic models
│   ├── data/
│   │   └── generate_synth_data.py  # Synthetic data generator
│   ├── db/
│   │   ├── models.sql         # SQLite schema
│   │   └── menu_store.py      # Database queries
│   ├── solver/
│   │   └── basket_solver.py   # OR-Tools CP-SAT solver
│   ├── llm/
│   │   ├── openai_client.py   # OpenAI Responses API wrapper
│   │   └── prompts.py         # Prompt templates
│   ├── graph/
│   │   ├── state.py           # LangGraph state definition
│   │   └── build_graph.py     # LangGraph workflow
│   ├── app/
│   │   └── server.py          # FastAPI server
│   └── utils/
│       ├── logging.py         # Logging setup
│       └── validation.py      # Validation helpers
└── tests/
    ├── conftest.py
    ├── test_data_generation.py
    ├── test_solver_constraints.py
    ├── test_graph_offline_mock.py
    ├── test_e2e_offline.py
    └── test_integration_openai_optional.py
```

## Key Design Decisions

- **Solver is the source of truth**: The LLM never invents dish data. All dish attributes come from the database. The solver guarantees constraint satisfaction.
- **Safety first**: Allergy constraints are strict. If a dish's allergen info is unknown, it's excluded by default.
- **Deterministic**: Data generator uses a seed; the solver is deterministic. Same inputs → same outputs.
- **Offline-capable**: Works fully without OpenAI when using the heuristic parser and fallback explanations.

---

## SpecKit — Specification-Driven Development

This project uses **SpecKit**, a specification-driven development framework built on top of Claude Code. SpecKit provides governance, structured workflows, and automated task generation to ensure features are well-defined before any code is written.

### What is SpecKit?

SpecKit is a multi-layer system that:

- **Establishes Constitutional Governance** — Defines non-negotiable development principles (code quality, testing standards, UX consistency, performance) that all work must satisfy.
- **Structures Feature Specifications** — Standardizes how features are described with user stories, functional requirements, and success criteria.
- **Plans Implementation** — Generates detailed technical plans with research notes, data model changes, and complexity analysis.
- **Generates Actionable Tasks** — Breaks plans into dependency-ordered, parallelizable tasks organized by user story.
- **Validates Consistency** — Cross-checks spec, plan, and tasks for alignment before implementation begins.

### SpecKit Workflow

SpecKit defines a structured feature development lifecycle:

```
Feature Request (natural language)
        │
        ▼
┌─────────────────────┐
│  /speckit.specify    │  → spec.md (user stories, requirements, success criteria)
└────────┬────────────┘
         ▼
┌─────────────────────┐
│  /speckit.clarify    │  → Identify gaps, ask questions, refine spec
└────────┬────────────┘
         ▼
┌─────────────────────┐
│  /speckit.plan       │  → plan.md + research.md + data-model.md
└────────┬────────────┘
         ▼
┌─────────────────────┐
│  /speckit.tasks      │  → tasks.md (prioritized, dependency-ordered)
└────────┬────────────┘
         ▼
┌─────────────────────┐
│  /speckit.analyze    │  → Cross-artifact consistency check
└────────┬────────────┘
         ▼
┌─────────────────────┐
│  /speckit.implement  │  → Execute tasks from tasks.md
└────────┬────────────┘
         ▼
    PR with Constitution
    Compliance Checklist
```

### SpecKit Commands

| Command | Description |
|---------|-------------|
| `/speckit.constitution` | Create or update the project constitution (core principles & quality gates) |
| `/speckit.specify` | Generate a feature spec from a natural language description |
| `/speckit.clarify` | Ask up to 5 targeted clarification questions and encode answers into the spec |
| `/speckit.plan` | Generate implementation plan with research and data model artifacts |
| `/speckit.tasks` | Generate dependency-ordered tasks organized by user story |
| `/speckit.analyze` | Cross-artifact consistency and quality analysis |
| `/speckit.checklist` | Generate a custom validation checklist for the feature |
| `/speckit.implement` | Execute all tasks defined in tasks.md |
| `/speckit.taskstoissues` | Convert tasks into GitHub issues |

### Project Constitution

The project constitution (`.specify/memory/constitution.md`) defines four core principles:

1. **Code Quality** — Type hints mandatory, linting with `ruff`, naming conventions enforced, function decomposition rules.
2. **Testing Standards** — 75% baseline coverage, offline-first tests, deterministic fixtures, regression tests for every bug fix.
3. **UX Consistency** — Both LLM and offline modes supported, structured infeasibility diagnostics, actionable error messages.
4. **Performance** — Solver timeout 10s, API response <15s (LLM) / <5s (offline), bounded candidate sets.

### SpecKit File Structure

```
.specify/
├── memory/
│   └── constitution.md          # Project governance (v1.0.1)
├── templates/
│   ├── spec-template.md         # Feature specification template
│   ├── plan-template.md         # Implementation plan template
│   ├── tasks-template.md        # Task generation template
│   ├── checklist-template.md    # Validation checklist template
│   └── constitution-template.md # Constitution template for new projects
└── scripts/
    └── powershell/              # Automation scripts (Windows)

specs/
└── 001-fix-retrieval-node/      # Example feature (fully specified)
    ├── spec.md                  # User stories & requirements
    ├── plan.md                  # Technical plan
    ├── research.md              # Research notes
    ├── data-model.md            # Data model changes
    ├── tasks.md                 # Implementation tasks
    └── review/                  # Review artifacts
```

### Example: Feature Lifecycle

The `001-fix-retrieval-node` feature demonstrates the full SpecKit workflow:

1. **Specify** — 4 user stories identified (dietary retrieval accuracy, config integration, efficiency, test coverage)
2. **Plan** — Only 2 source files need modification, constitution compliance verified
3. **Tasks** — 22 tasks generated across 4 phases, organized by user story priority (P1 → P4)
4. **Implement** — Each user story implemented and validated independently
5. **Review** — PR includes constitution compliance checklist
