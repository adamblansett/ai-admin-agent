# AI Administrative Agent

> Open-source, self-hosted AI administrative agent platform for executive scheduling, travel logistics, meeting briefing preparation, and correspondence triage.

**Roadmap Stage:** Phase 2 — Administrative, Quality & Specialized Additions · **Status:** Production-Ready Release Candidate

## Core Capabilities

- **Authentication & RBAC (`/api/v1/auth/*`):** Scrypt-hashed credentials, HS256 JWT bearer sessions, role-based access control (`executive`, `chief_of_staff`, `assistant`, `admin`), and verified reviewer attribution on HITL decisions.
- **Executive Scheduling (`/api/v1/scheduling/*`):** Time-zone aware multi-party slot solver across global IANA timezones, conflict/buffer detection, recurring focus-block protection, and HITL gating for external calendar invites.
- **Travel Logistics (`/api/v1/travel/*`):** Corporate policy compliance checks, airfare quote comparator with savings calculations, live disruption alerts + AI contingency plans, and HITL booking approval.
- **Meeting Briefings (`/api/v1/briefings/*`):** Hybrid vector + lexical context retrieval (`pgvector`-ready), pre-meeting dossiers with source citations, extracted open action items, and risk callouts.
- **Correspondence Triage (`/api/v1/triage/*`):** Automated priority/category classification (`P0`–`P3`), dynamic SLA breach alerts, and guarded AI draft replies that never send without human approval.
- **Automation Sweeps & External Adapters (`/api/v1/jobs/*`, `/api/v1/integrations/*`):** Scheduled/manual sweeps (`sla_escalation_sweep`, `auto_premeeting_briefings`, `travel_disruption_poll`), pluggable Google/MS Graph Calendar, SMTP/Gmail Email, and HMAC-SHA256 signed Travel TMC webhooks.
- **HITL Approvals, Immutable Audit & Telemetry (`/api/v1/approvals/*`, `/api/v1/audit/*`, `/api/v1/metrics`):** Centralized human review queue, SHA-256 hash-chained audit ledger, Redis-backed rate limiting with fallback, and Prometheus/OpenTelemetry instrumentation.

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
- Prometheus Metrics: `http://localhost:8000/api/v1/metrics`

---

## License

Licensed under the [MIT License](LICENSE).

---

## Production Deployment & Custom Engineering

Need this platform deployed privately in your VPC, integrated with internal systems, or reviewed for production readiness?

- **Architecture Case Study:** [https://adamblansett.com/portfolio/ai-admin-agent/](https://adamblansett.com/portfolio/ai-admin-agent/)
- **Related Solution / Service:** [Private Self-Hosted AI Solutions](https://adamblansett.com/solutions/)
- **Next Steps:** [Book a free 30-minute call](https://adamblansett.com/book/) or start with a fixed-scope [48-Hour Codebase Audit ($2,500)](https://adamblansett.com/services/#codebase-audit). Size your private GPU stack with the [LLM GPU & VRAM Calculator](https://adamblansett.com/tools/llm-gpu-calculator/).
