# AI Administrative Agent — Architecture Blueprint

## Overview

Open-source, self-hosted AI administrative agent platform for executive scheduling, travel logistics, meeting briefing preparation, and correspondence triage.

This repository implements the production-hardened full-stack platform: JWT/RBAC operator authentication, async SQLAlchemy + Alembic migrations (`0001`–`0002`), hybrid dense-vector & lexical retrieval (`pgvector`-ready), Redis-backed sliding-window rate limiting with graceful fallback, periodic background automation sweeps, pluggable external adapters (Calendar/Email/Travel + HMAC-SHA256 webhooks), Prometheus & OpenTelemetry observability, a SHA-256 hash-chained audit ledger, and a unified React + TypeScript workspace.

## Implemented Backend Modules (`backend/app/`)

- `auth/` — Scrypt password hashing, HS256 JWT signing/verification (`security.py`), `get_current_user` & `require_roles` RBAC guards (`dependencies.py`), and `/api/v1/auth/*` endpoints (`router.py`).
- `core/` — Typed Pydantic `Settings` with fail-fast production validation (`config.py`), `structlog` JSON logging (`logging.py`), UTC/IANA timezone utilities (`time_utils.py`), Redis + fallback `RateLimitMiddleware` & `SecurityHeadersMiddleware` (`middleware.py`), and `ObservabilityMiddleware` + `/api/v1/metrics` (`observability.py`).
- `db/` — `UTCDateTime` column decorator (`base.py`), 11 SQLAlchemy 2.0 ORM models including `UserAccount` and `BackgroundJobRun` (`models.py`), `DatabaseManager` (`session.py`), idempotent demo seeding (`seed.py`, disabled in production), and Alembic migrations `0001_initial_schema` & `0002_auth_embeddings_jobs`.
- `llm/` — Coordinated `PiiRedactor` (`pii.py`) scrubbing SSNs, cards, emails, phone numbers, and passport/DOB tokens before cloud calls; `LLMRouter` (`router.py`) supporting deterministic `mock`, local `ollama`, and guarded cloud `gemini` fallback.
- `approvals/` — Human-in-the-loop approval queue (`ApprovalRequest`) gated to `executive`/`chief_of_staff`/`admin` roles with verified JWT reviewer attribution, executing external adapter dispatches on approval and logging canonical SHA-256 hash-chained `AuditEvent`s (`GET /api/v1/audit/verify`).
- `scheduling/` — Executive profile, recurring protected focus-block enforcement (`409 Conflict` unless overridden), pairwise overlap/buffer/intrusion conflict detector, and multi-party IANA timezone slot solver (`solver.py`).
- `travel/` — Corporate travel policy evaluation, airfare quote comparator (`/api/v1/travel/compare-fares`), disruption alert ingestion with AI contingency synthesis, and HITL booking approval gating.
- `briefings/` — Dense vector embeddings (`embeddings.py`), hybrid vector + lexical citation retriever (`synthesizer.py`), `ACTION:`/`TODO:`/`[ ]` extraction, dossier synthesis, and HITL share approval gating.
- `triage/` — Inbound priority/category classification (`p0_critical`–`p3_low`), dynamic SLA breach computation, guarded AI reply drafting (never auto-sends), and HITL send approval.
- `jobs/` — Periodic and manual automation sweeps (`sla_escalation_sweep`, `auto_premeeting_briefings`, `travel_disruption_poll`) persisted to `background_job_runs` (`tasks.py`, `scheduler.py`, `router.py`).
- `integrations/` — Pluggable `CalendarAdapter` (Mock/Google/Microsoft Graph), `EmailAdapter` (Mock/SMTP/Gmail), and `TravelAdapter` (Mock/Signed Webhook), plus HMAC-SHA256 verified `/api/v1/integrations/webhooks/travel-disruption`.

## Security & Operational Invariants

1. **Fail-Fast Production Validation:** `validate_production_security()` refuses startup in `APP_ENV=production` if `AUTH_SECRET_KEY`, `CORS_ORIGINS`, `AUTH_REQUIRED=true`, or `TRAVEL_WEBHOOK_SECRET` (when `TRAVEL_PROVIDER=webhook`) fail validation.
2. **Verified RBAC & Audit Attribution:** Protected routes require JWT bearer tokens; HITL approval decisions, policy updates, and job triggers enforce `executive`/`chief_of_staff`/`admin` roles and record verified JWT identity on `AuditEvent`s.
3. **Cloud PII Redaction:** `GeminiLLMProvider` and `EmbeddingService` scrub PII via `PiiRedactor` before outbound cloud calls when `LLM_REDACT_PII_FOR_CLOUD=true`.
4. **Tamper-Evident Audit Chain:** Every state transition appends a canonical SHA-256 hash-chained `AuditEvent` linking `previous_hash` -> `event_hash`, verifiable via `GET /api/v1/audit/verify`.
5. **Non-Root Containers:** Both the FastAPI API image and Nginx frontend image run as non-root users with `/api/v1/health/live`, `/api/v1/health/ready`, and `/api/v1/metrics` probes.
