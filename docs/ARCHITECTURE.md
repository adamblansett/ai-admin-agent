# AI Administrative Agent — Architecture Blueprint

## Overview

Open-source, self-hosted AI administrative agent platform for executive scheduling, travel logistics, meeting briefing preparation, and correspondence triage.

This repository implements the full-stack MVP: async SQLAlchemy persistence + Alembic migrations, local-first LLM routing with outbound cloud PII redaction, human-in-the-loop (HITL) approval gating, a SHA-256 hash-chained immutable audit ledger, all four domain engines, and a unified React + TypeScript executive operations workspace.

## Implemented Backend Modules (`backend/app/`)

- `core/` — Typed Pydantic `Settings` with fail-fast production validation (`config.py`), `structlog` JSON logging (`logging.py`), UTC/IANA timezone utilities (`time_utils.py`), and pure ASGI `SecurityHeadersMiddleware` + `RateLimitMiddleware` (`middleware.py`).
- `db/` — `UTCDateTime` column decorator and `Base`/`TimestampMixin` (`base.py`), 9 SQLAlchemy 2.0 ORM models (`models.py`), lazy-initialized `DatabaseManager` (`session.py`), and idempotent demo seeding (`seed.py`) mirrored by Alembic migration `alembic/versions/0001_initial_schema.py`.
- `llm/` — Coordinated `PiiRedactor` (`pii.py`) scrubbing SSNs, cards, emails, phone numbers, and passport/DOB tokens before cloud calls; `LLMRouter` (`router.py`) supporting deterministic `mock`, local `ollama`, and guarded cloud `gemini` fallback.
- `approvals/` — Human-in-the-loop approval queue (`ApprovalRequest`) and append-only SHA-256 hash-chained audit ledger (`AuditEvent`) with tamper verification (`GET /api/v1/audit/verify`).
- `scheduling/` — Executive profile, recurring protected focus-block enforcement (`409 Conflict` unless overridden), pairwise overlap/buffer/intrusion conflict detector, and multi-party IANA timezone slot solver (`solver.py`).
- `travel/` — Corporate travel policy evaluation (`max_flight_usd`, `max_hotel_nightly_usd`, allowed cabins, advance notice), airfare quote comparator (`/api/v1/travel/compare-fares`), disruption alert ingestion with contingency synthesis, and HITL booking approval gating.
- `briefings/` — Context document indexing (`POST /api/v1/briefings/documents`), lexical/attendee citation retriever, `ACTION:`/`TODO:`/`[ ]` extraction, dossier synthesis (`synthesizer.py`), and HITL share approval gating.
- `triage/` — Inbound priority/category classification (`p0_critical`–`p3_low`), dynamic SLA breach computation, guarded AI reply drafting (never auto-sends), and HITL send approval (`POST /api/v1/triage/messages/{id}/request-send`).
- `api/v1/` — Versioned `/api/v1/health` (`/live`, `/ready`), aggregated `/api/v1/overview`, and mounted domain routers.

## Security & Operational Invariants

1. **Fail-Fast Production Validation:** `validate_production_security()` refuses startup in `APP_ENV=production` if default dev secrets or wildcard CORS origins remain active.
2. **Cloud PII Redaction:** `GeminiLLMProvider` executes `PiiRedactor.redact_many()` across both system and user prompts before outbound HTTPS requests whenever `LLM_REDACT_PII_FOR_CLOUD=true`.
3. **Human-in-the-Loop Approvals:** High-impact external writes (calendar invite dispatch, travel bookings, briefing distribution, outbound email replies) remain queued in `approval_requests` until explicitly approved via `POST /api/v1/approvals/{id}/decision`.
4. **Tamper-Evident Audit Chain:** Every state transition appends a canonical SHA-256 hash-chained `AuditEvent` linking `previous_hash` -> `event_hash`, verifiable via `GET /api/v1/audit/verify`.
5. **Non-Root Containers:** Both the FastAPI API image and Nginx frontend image run as non-root users with `/api/v1/health/live` and `/api/v1/health/ready` probes.
