# AI-Powered Business Intelligence Analyst

A full-stack SaaS-style application that turns raw CSV/Excel business data into
actionable insight: upload a dataset, explore it, ask natural-language questions,
get AI-explained answers with charts, run forecasts, generate business insights,
and export professional PDF reports — all behind JWT-secured accounts.

## Features

- **Auth**: registration, login (OAuth2 password flow + JWT), Argon2 password
  hashing, token expiry, owner-only data access.
- **Datasets**: CSV/XLSX upload with validation, size limits, automatic
  profiling (dtypes, missing values, duplicates, inferred column roles).
- **Analytics engine**: column-name-agnostic KPI detection (revenue, profit,
  quantity, region, product…) — no fixed schema assumptions.
- **AI Analyst**: natural-language Q&A routed to validated, safe analytics
  tools. All numbers are computed in Python; the LLM only selects tools and
  phrases answers. Works without an API key via a rule-based router.
- **LLM providers**: OpenAI or Gemini via LangChain; graceful fallback when
  no key is configured.
- **Predictive analytics**: scikit-learn linear-trend forecasting with
  historical vs predicted values, plus IQR anomaly detection.
- **Insights**: auto-generated findings (top/under performers, regional gaps,
  profitability, concentration risk, data quality) with recommendations.
- **PDF reports**: ReportLab-generated reports with KPIs, stats, insights.
- **Database**: PostgreSQL via SQLAlchemy + Alembic migrations (SQLite works
  for quick local dev).

## Architecture

```
bi-analyst/
├── backend/                  FastAPI REST API
│   ├── app/
│   │   ├── main.py           App entrypoint, CORS, routers
│   │   ├── config.py         Env-based settings (pydantic-settings)
│   │   ├── database.py       Engine/session/Base
│   │   ├── models.py         User, Dataset, AnalysisHistory, Report
│   │   ├── schemas.py        Pydantic DTOs
│   │   ├── security.py       Argon2 hashing + JWT
│   │   ├── deps.py           Auth dependencies + ownership checks
│   │   ├── routes/           auth, datasets, analytics, ai, reports
│   │   ├── services/         dataset, analytics engine, insights,
│   │   │                     forecasting, llm, report (PDF)
│   │   └── utils/            column role inference
│   └── alembic/              DB migrations
├── frontend/                 Streamlit UI (custom CSS + Plotly)
├── sample_data/              Sample CSV generator
├── data/                     Uploaded files & generated PDFs (gitignored)
├── docker-compose.yml        Postgres + backend + frontend
└── Dockerfile                Multi-stage build for both services
```

## Quick start (local)

```bash
# 1. Python env
python -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt
pip install -r frontend/requirements.txt

# 2. Config
cp .env.example .env          # edit SECRET_KEY at minimum
# For zero-setup dev, use SQLite:
#   DATABASE_URL=sqlite:///./bi_dev.db

# 3. Database (Postgres via docker, or use SQLite URL above)
docker compose up -d db
cd backend && alembic upgrade head   # or rely on auto-create on startup

# 4. Run
cd backend && uvicorn app.main:app --reload --port 8000
cd frontend && streamlit run app.py
```

Open http://localhost:8501 — register an account, upload
`sample_data/sales_sample.csv` (generate with
`python sample_data/generate_sample.py`), and start asking questions.

## Docker (everything)

```bash
docker compose up --build
# frontend → http://localhost:8501   backend API → http://localhost:8000/docs
```

## API endpoints

| Method | Path | Description |
|---|---|---|
| POST | `/auth/register` | Create account |
| POST | `/auth/login` or `/auth/token` | OAuth2 password login → JWT |
| GET  | `/auth/me` | Current user |
| POST | `/datasets/upload` | Upload CSV/XLSX |
| GET  | `/datasets` | List my datasets |
| GET  | `/datasets/{id}` / `/preview` | Metadata / data preview |
| DELETE | `/datasets/{id}` | Delete dataset |
| GET  | `/analytics/overview/{id}` | KPIs + profile |
| GET  | `/analytics/summary/{id}` | Statistical summary |
| POST | `/analytics/analyze` | Run a named analytics tool |
| POST | `/ai/ask` | Natural-language question → answer + chart |
| GET  | `/ai/history` | Past analyses |
| POST | `/reports/generate` | Generate PDF report |
| GET  | `/reports` / `/{id}/download` | List / download reports |

Interactive docs: `http://localhost:8000/docs` (use the Bearer token from login).

## LLM configuration

Set in `.env`:

```env
LLM_PROVIDER=openai        # or gemini
OPENAI_API_KEY=sk-...
# or GEMINI_API_KEY=...
```

Without a key the app still works fully — the rule-based router picks the right
analytics tool and produces accurate answers from real computed data (it just
won't have LLM-written prose).

## Security notes

- Passwords hashed with Argon2; never stored or logged in plain text.
- All private endpoints require a valid, unexpired JWT.
- Every dataset/report/analysis is scoped to its owner (`user_id` checks).
- The AI layer can only invoke predefined, validated analytics functions —
  no arbitrary Python/SQL execution.
- Secrets live in `.env` (gitignored); see `.env.example`.
