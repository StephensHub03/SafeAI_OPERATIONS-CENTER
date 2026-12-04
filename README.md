# SafeAI Operations Intelligence Dashboard

A compact, local operations dashboard for the supplied October 2026 service usage data. It uses React, TypeScript, Vite, Tailwind CSS, Recharts, FastAPI and the original JSON file. No external data service or credentials are required.

## Run locally

Requirements: Python 3.10+ and Node.js/npm.

```bash
./run.sh
```

Open the Vite URL printed in the terminal (normally http://127.0.0.1:5173). The script creates a local `.venv`, installs the Python and frontend dependencies on first run, starts FastAPI on port 8000 and Vite on port 5173. Ctrl+C stops the processes. The API is also available at `http://127.0.0.1:8000/docs`.

## Architecture

- `backend/main.py`: dataset validation, reusable normalization/filter/aggregation functions, quality checks, insights and `/api/*` routes.
- `service-usage.json`: source of truth; never edited by the application.
- `frontend/src`: responsive dashboard, charts, service table, filters and data-quality detail panel.
- `tests/test_api.py`: API, filtering and data quality tests.
- `frontend/src/App.test.tsx`: dashboard loading test.

The API accepts `service`, partial service-name `search`, and `start`/`end` query parameters (ISO dates) on usage, summary and services endpoints. The UI passes the service, partial service-name search and date filters to all dashboard endpoints, so summary metrics, charts, service rows, insights and scoped data-quality findings follow the same selection. Data quality is returned within `/api/summary` and `/api/usage`; there is no separate data-quality endpoint.

In production, API calls use `VITE_API_URL` as the backend origin and append `/api`. The deployed backend origin is the production fallback. For another deployment, set `VITE_API_URL` on the frontend build environment to the backend origin (for example, `https://api.example.com`, without a route suffix). Locally, the API base remains `/api` and Vite proxies it to FastAPI on port 8000.

## Data handling and operational rules

- Service names are trimmed and lowercased for grouping and filtering. Original names remain in `/api/usage`.
- An exact duplicate is a repeated record matching date, normalized service, region and all metric values. Operational totals and aggregates include one copy; raw usage and quality reports preserve and count every source row.
- Missing `p95_ms` values are excluded from latency averages, never treated as zero.
- Negative cost values are included in the raw net cost and flagged in the quality panel.
- Missing daily records are checked for each observed date × each normalized service. The dataset's date window is October 1–30, 2026.
- A suspicious-volume record is flagged when its request count exceeds five times the median of other observed daily records for that service. The record is retained.
- Worsening-performance insights compare the first and second halves of the selected observations. Error rate or average p95 latency is flagged at a relative increase of 25% or more. A daily failure alert is raised when errors are at least 1% of requests. These are explicit review heuristics, not SLOs.
- Health status uses visible, fixed classifications: Critical at error rate ≥1%; Degraded at error rate ≥0.5% or p95 latency >700ms; otherwise Healthy.

## Tests and build

```bash
python -m pytest
cd frontend && npm test && npm run build
```

The source data window is static. The “updated” labels describe the dashboard request, not a live telemetry stream. No prior-period comparison percentages are shown because the supplied dataset contains no prior-period baseline. All displayed operational totals use the documented exact-duplicate rule.
