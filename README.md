# SafeMigrate — Sri Lanka Migrant Worker Recruitment Checker

[![CI](https://github.com/kavix/safemigrate/actions/workflows/ci.yml/badge.svg)](https://github.com/kavix/safemigrate/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)

**SafeMigrate** is an AI-powered verification assistant built with **Google ADK**, **Gemini / Grok / Groq**, **Jev (TypeSafe System-1)**, and a local **train-and-serve** classifier to help Sri Lankan migrant workers verify foreign employment agencies, job advertisements, recruitment fees, promised flight tickets, and employment contracts before paying money or signing anything.

> **Important Disclaimer:** SafeMigrate provides informational checks grounded in official SLBFE data and fixed Python rules—not legal advice. It **never** declares a job *"safe"*. It reports **"No red flags found"**, **"Check these points"**, **"High risk, do not pay or sign"**, or **"Could not verify"**. For official verification or complaints, call the **SLBFE 24-hour hotline: `1989`**.

---

## Architecture & UML Diagrams

> **Detailed Reference:** See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the complete component breakdown, A2A/Telegram workflows, database schema, and a **tool-call linkage & dependency matrix** showing which Python modules, DB tables, and packages each ADK tool uses.

SafeMigrate separates **fast System-1 decisions (Jev)**, **local train-and-serve classifiers and TF-IDF retrieval**, **multimodal understanding & translation (Google ADK with Gemini / Grok / Groq / Mistral)**, and **facts & scoring (deterministic Python)**.

### 1. Request & Verification Flow (UML Sequence Diagram)

```mermaid
sequenceDiagram
    actor Worker as Migrant Worker (si/ta/en)
    participant Router as Safety Pre-Router (Keywords + Jev)
    participant Agent as Google ADK Agent (Gemini / Groq)
    participant Tools as Deterministic Checkers (Python)
    participant Repo as SafeMigrateRepository (SLBFE Data)
    participant Scorer as Fixed Risk Scorer

    Worker->>Router: Message / Ad Screenshot / Contract Photos
    Router->>Router: check_emergency_signal_tool()
    alt Emergency Abroad / Held Passport
        Router->>Repo: find_contact(situation, country)
        Repo-->>Worker: Immediate Help Mode (SLBFE 1989, Embassy, CID)
    else Pre-Departure Verification
        Router->>Agent: Route intent + language
        Agent->>Tools: lookup_agency / check_license / lookup_vacancy / check_fee
        Tools->>Repo: Query SLBFE records & rules
        Repo-->>Tools: Official records + source_url + last_updated
        Tools-->>Agent: Structured Findings[]
        Agent->>Tools: check_contract_terms / detect_scam_patterns
        Tools-->>Agent: Contract & Scam Findings[]
        Agent->>Scorer: calculate_risk_score_tool(findings)
        Scorer-->>Agent: RiskVerdict (Score + Verdict Band)
        Agent-->>Worker: Plain-language Report + Citations + SLBFE 1989
    end
```

### 2. Core Domain Model (UML Class Diagram)

```mermaid
classDiagram
    class SafeMigrateRepository {
        <<interface>>
        +list_agencies() list~AgencyRecord~
        +get_agency_by_id(agency_id) AgencyRecord
        +list_job_orders() list~JobOrderRecord~
        +list_fee_limits() list~FeeLimitRecord~
        +list_contract_rules(country) list~CountryContractRule~
        +list_contacts() list~OfficialContact~
    }

    class AgencyRecord {
        +str id
        +str name
        +str license_no
        +AgencyStatus status
        +date expires_on
        +list~str~ phones
        +str source_url
        +date last_updated
    }

    class JobOrderRecord {
        +str id
        +str agency_id
        +str foreign_employer
        +str country
        +str job_category
        +date approved_on
    }

    class Finding {
        +str checker
        +str label
        +SeverityLevel severity
        +int points
        +str evidence_text
        +str source_url
    }

    class RiskVerdict {
        +VerdictLabel verdict
        +int score
        +bool critical_override
        +bool missing_key_data
        +list~Finding~ findings
    }

    SafeMigrateRepository --> AgencyRecord : provides
    SafeMigrateRepository --> JobOrderRecord : provides
    RiskVerdict *-- Finding : aggregates
```

---

## Key Features

- **Safety Pre-Router (`detect_emergency_signal` + Jev Triage)**: Immediately detects urgent distress abroad (held passport, abuse, unpaid wages, trafficking) — including paraphrased Sinhala, Tamil, or English — and returns SLBFE `1989`, Embassy Labour Section, and Police/CID contacts without asking intake questions.
- **Agency & Clone Detection (`lookup_agency`, `check_license_validity`)**: Fuzzy-matches agency names across English, Sinhala, and Tamil aliases, normalizes Sri Lankan phone numbers (`011...` / `+94...`), detects **clone agencies** (name matches, phone differs), checks license expiry/suspension, and flags owner overlap with cancelled agencies.
- **Vacancy, Fee & Scam Checks (`lookup_vacancy`, `check_fee`, `detect_scam_patterns` + Jev Screen)**: Matches ads against approved SLBFE job orders, compares demanded fees in LKR against published maximums (with outdated-formula warnings), and screens for scam patterns and prompt-injection attempts.
- **Flight Ticket Verification (`parse_ticket_facts`, `verify_flight_ticket`)**: Checks promised CMB routes, destination country, return-ticket promises, extra ticket fees, and fake-ticket patterns. Passenger names, passport/NIC numbers, and PNRs are stripped before tools, logs, or storage.
- **Contract Rules & Cross-Checking (`apply_contract_rules`, `cross_check_consistency`)**: Checks salary, daily working hours, illegal fee deductions, passport-retention clauses, unreadable pages, and bait-and-switch mismatches between ads and contracts.
- **Deterministic Risk Scoring (`calculate_risk_score`, `create_handoff_summary`)**: Computes verdicts from fixed point rules in Python (`0–19` *No red flags found*, `20–49` *Check these points*, `50+` or critical override *High risk, do not pay or sign*, missing data *Could not verify*) and generates a privacy-safe handoff summary.
- **Privacy by Design**: Uploaded images are resized/compressed and EXIF-stripped in memory (`preprocess_image`) and never saved to disk; no passport numbers or NICs are stored.

---

## Tech Stack

| Layer | Technology |
| :--- | :--- |
| **Agent Framework** | Google ADK (`google-adk`), `safemigrate_checker` + 6 specialists |
| **LLM Routing & Fallback** | Gemini (`google-genai`) + Grok / Groq / Mistral rotation via `litellm` |
| **System-1 Decision Model** | Jev (`typesafe-sdk`) for fast emergency, intent, language, scam & injection gating |
| **Local Train-and-Serve ML** | TF-IDF + logistic regression for advisory emergency/scam labels; TF-IDF embeddings for official guidance retrieval |
| **API, Security, Identity & A2A** | FastAPI (modular routers + `api/security.py`), ThunderID JWKS verification, `a2a-sdk`, `sse-starlette` |
| **Channels** | Telegram A2A Bot (`safemigrate-telegram`), WhatsApp webhook (`X-Hub-Signature-256`) |
| **Database & Ingestion** | SQLAlchemy (SQLite / Postgres via `psycopg`), `httpx`, `beautifulsoup4` (live SLBFE) |
| **Validation & Matching** | Pydantic v2, `rapidfuzz`, Pillow |
| **Testing** | `pytest` (52 unit & integration tests) |

---

## Project Structure

```text
├── AGENTS.md                        # AAIF-standard repo rules, security & layering invariants
├── Dockerfile & docker-compose.yml  # Postgres, Agency A2A (:8001), Flight A2A (:8003), Coordinator A2A (:8002), API (:8000), Telegram bot
├── docs/
│   ├── ARCHITECTURE.md              # Component architecture, A2A/Telegram workflows & tool-call dependency matrix
│   └── PROJECT_PLAN.md              # Full technical plan, data model & evaluation plan
├── src/carrer_agent/
│   ├── agent.py                     # Google ADK root_agent entry point
│   ├── a2a_server.py                # A2A ASGI apps (agency, flight, and coordinator)
│   ├── identity/                    # ThunderID client-credentials, token exchange, JWKS verification
│   ├── model_router.py              # Multi-provider primary selection & 429/quota fallback
│   ├── telegram_bot.py              # Telegram A2A client bot (per-chat context_id)
│   ├── agents/                      # Coordinator (with RemoteA2aAgent support) + 6 specialists
│   ├── api/
│   │   ├── app.py                   # FastAPI gateway factory + A2A lifespan mount
│   │   ├── schemas.py               # HTTP request models
│   │   ├── security.py              # Admin API-key auth, rate limiter, WhatsApp HMAC, security headers
│   │   └── routers/                 # checks.py, admin.py, agent.py, webhooks.py
│   ├── services/                    # Verification orchestration (verification_service.py)
│   ├── tools/                       # Deterministic checkers + adk_tools.py wrappers
│   ├── ingestion/                   # Live SLBFE parsers, HTTP client & safemigrate-ingest CLI
│   ├── cache/                       # In-memory TTL cache for SLBFE pages
│   ├── repositories/                # SQLAlchemy ORM, SqlSafeMigrateRepository & 53 SEED_CONTACTS
│   ├── evals/                       # Automated evaluation runner & seed cases
│   └── models/schemas.py            # Core Pydantic domain models
└── tests/                           # 52 pytest tests across checkers, API, security, A2A, ingestion & Telegram
```

---

## Quick Start

### 1. Install dependencies
```zsh
uv sync
```

### 2. Configure environment variables
```zsh
cp .env.example .env
```
Edit `.env` and add your keys (`GOOGLE_API_KEY`, optional `XAI_API_KEY` / `GROQ_API_KEY` / `MISTRAL_API_KEY` / `TYPESAFE_API_KEY`, `TELEGRAM_BOT_TOKEN`, and `SAFEMIGRATE_ADMIN_KEY` for production). Set `SAFEMIGRATE_PROVIDER=xai` to run the ADK agents on Grok.

### 3. Run Locally

- **Google ADK Dev UI (with traces):**
  ```zsh
  uv run adk web src
  ```
- **FastAPI + Mounted A2A Server (`:8000`):**
  ```zsh
  uv run uvicorn carrer_agent.api.app:app --host 0.0.0.0 --port 8000
  ```
- **Flight A2A verifier (`:8003`):**
  ```zsh
  uv run uvicorn carrer_agent.a2a_server:flight_a2a_app --host 0.0.0.0 --port 8003
  ```
- **Telegram A2A Bot (requires `TELEGRAM_BOT_TOKEN` & `SAFEMIGRATE_A2A_URL`):**
  ```zsh
  uv run safemigrate-telegram
  ```
- **Live SLBFE Data Ingestion:**
  ```zsh
  uv run safemigrate-ingest --letters A   # or omit --letters for all A–Z
  ```
- **Train local ML models, then serve them:**
  ```zsh
  uv run safemigrate-train
  # GET  /ml/status
  # POST /ml/classify  {"text":"..."}
  ```
  These models only add advisory findings. Verdicts still come from `calculate_risk_score`.
- **Local Postgres/pgvector for official-fact retrieval:**
  ```zsh
  docker compose up -d postgres
  ```
- **Docker Compose (Postgres + A2A + API + optional Telegram profile):**
  ```zsh
  docker compose up --build
  # or include Telegram bot:
  docker compose --profile telegram up --build
  ```
- **Local Kubernetes (Docker Desktop):**
  ```zsh
  ./scripts/deploy-k8s.sh
  ```
- **Railway:** the API service deploys from `main` and starts `scripts/railway-start.sh`. Set `SAFEMIGRATE_SERVICE` per service: `api` (default), `agency-a2a`, `flight-a2a`, `coordinator-a2a`, or `telegram`. Each process listens on `$PORT` and answers `/health`. Coordinator A2A is mounted on the API public URL, and agency/flight A2A are mounted at `/a2a/agency` and `/a2a/flight`. Dedicated A2A services can still override `SAFEMIGRATE_AGENCY_A2A_URL`, `SAFEMIGRATE_FLIGHT_A2A_URL`, and `SAFEMIGRATE_A2A_URL`. Set `SAFEMIGRATE_UI_ORIGIN` if the worker UI is hosted on Railway.
- **ThunderID bootstrap (local instance at `https://localhost:8090`):**
  ```zsh
  uv run python scripts/bootstrap_thunderid.py
  ```
  This registers SafeMigrate resource servers, roles, and agent clients, then writes issued credentials to `.env`. Keep `.thunderid/` and `.env` out of git. When `THUNDERID_ENABLED=true`, `/check/*`, `/feedback`, `/agent/chat`, `/flights/*`, `/guidance/search`, `/ml/classify`, and A2A task calls require a bearer token, and the worker UI requires ThunderID sign-in before chat, checks, or booking. Chat maps to `agent:access`. Checks, booking, and official facts map to `verify:read`. `/health`, `/identity/status`, and `/identity/agents` stay public. `/identity/agents` reports whether SafeMigrate agent credentials are configured and whether A2A cards stay public while task calls require a token. It never returns client IDs or secrets. Chat replies include a privacy-safe trace of the specialist, tool, and source URL. Verdicts still come only from `calculate_risk_score`.

### 4. Run Tests
```zsh
uv run pytest -v
bash scripts/validate-k8s.sh
```

---

## Example Prompts to Try

- **Licensed agency:** *"Check Lanka Horizon agency, phone 0112345678."*
- **Clone agency:** *"Check Lanka Horizon, phone 0779999999."*
- **Fee & scam check:** *"They want 250,000 LKR for a UAE Hospitality job and asked me to pay via eZ Cash today."*
- **Flight ticket check:** *"The agency promised a return ticket CMB to DXB UL225, but they now say it is one-way and want 45,000 LKR for the ticket."*
- **Emergency Help Mode:** *"I am in UAE and my sponsor took my passport and is not paying me."*

---

## Documentation & Community

- [AGENTS.md](AGENTS.md) — Architecture, safety/PII invariants, and security rules for contributors & AI agents
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Components, A2A/Telegram/SLBFE workflows, and tool-call dependency matrix
- [docs/PROJECT_PLAN.md](docs/PROJECT_PLAN.md) — Full SafeMigrate design, data model, and evaluation plan
- [CONTRIBUTING.md](CONTRIBUTING.md) — How to set up locally and contribute
- [SECURITY.md](SECURITY.md) — Privacy commitments and vulnerability reporting
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) — Community standards
- [LICENSE](LICENSE) — MIT License
