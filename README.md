# AI Administrative Agent

> Open-source, self-hosted AI administrative agent platform for executive scheduling, travel logistics, meeting briefing preparation, and correspondence triage.

**Roadmap Stage:** Phase 2 — Administrative, Quality & Specialized Additions · **Status:** Full-Stack MVP

## Core Capabilities

- **Executive Scheduling (`/api/v1/scheduling/*`):** Time-zone aware multi-party slot solver across global IANA timezones, conflict/buffer detection, recurring focus-block protection, and HITL gating for external calendar invites.
- **Travel Logistics (`/api/v1/travel/*`):** Corporate policy compliance checks, airfare quote comparator with savings calculations, live disruption alerts + AI contingency plans, and HITL booking approval.
- **Meeting Briefings (`/api/v1/briefings/*`):** Pre-meeting dossiers synthesized from indexed memos, attendee bios, and action trackers with source citations, extracted open action items, and risk callouts.
- **Correspondence Triage (`/api/v1/triage/*`):** Automated priority/category classification (`P0`–`P3`), dynamic SLA breach alerts, and guarded AI draft replies that never send without human approval.
- **HITL Approvals & Immutable Audit (`/api/v1/approvals/*`, `/api/v1/audit/*`):** Centralized human review queue paired with a SHA-256 hash-chained audit ledger and cryptographic integrity verification (`/api/v1/audit/verify`).

## Architecture & Engineering Standards

- **Backend (`backend/`):** Python 3.12+, FastAPI, SQLAlchemy 2.0 (async) + Alembic migrations (`backend/alembic/`), Pydantic v2, typed settings with production fail-fast validation, pure ASGI security-header and rate-limit middleware, and `/api/v1/health` (`/live`, `/ready`) + `/api/v1/overview` probes.
- **Frontend (`frontend/`):** React 18, TypeScript (strict), Vite, Tailwind CSS, and Vitest + Testing Library workspace covering `Overview`, `Scheduling`, `Travel`, `Briefings`, `Triage`, and `Approvals & Audit`, served behind unprivileged Nginx in production.
- **Privacy & AI Guardrails:** Offline deterministic `mock` mode for CI/dev, local-first open-weights Ollama support, and cloud Gemini fallback with automatic `LLM_REDACT_PII_FOR_CLOUD` scrubbing enabled by default.
- **Containers & CI (`.github/workflows/ci.yml`):** Multi-stage Dockerfiles, PostgreSQL (`pgvector`) + Redis Compose topology, Ruff + Mypy + Pytest checks, TypeScript + Vitest + Vite build, `npm audit`, and Trivy filesystem scanning.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the module architecture and security invariants.

## Quickstart

### Backend (Local Dev & Tests)

```bash
cd backend
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Verify lint, types, and tests:

```bash
ruff check app tests
mypy app
pytest -v
```

### Frontend (Local Dev & Tests)

```bash
cd frontend
npm ci
npm run dev
```

Verify typecheck, unit tests, and production bundle:

```bash
npx tsc --noEmit
npm run test
npm run build
```

### Docker Compose

```bash
docker compose up --build
```

- Frontend UI: `http://localhost:3000`
- Backend API & OpenAPI Docs: `http://localhost:8000/docs`

---

## License

Licensed under the [MIT License](LICENSE).
