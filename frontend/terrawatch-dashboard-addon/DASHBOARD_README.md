# TerraWatch dashboard — V3.0

A responsive local frontend for the existing Landslide V2 backend. No additional Python packages, Node.js, npm, external chart libraries or API keys are required.

## Install into an existing V2 setup (recommended)

1. Stop Uvicorn with Ctrl+C.
2. Extract the dashboard add-on ZIP directly into your existing `backend` directory (the same folder that contains `main.py`, `.env` and `.venv`). You should have `backend/dashboard/index.html`, `backend/dashboard/style.css`, `backend/dashboard/app.js`, and `backend/install_dashboard.py`.
3. In the same PowerShell terminal, with your existing environment activated, run:

```powershell
python install_dashboard.py
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

4. Open http://127.0.0.1:8000/dashboard/ in a browser. Swagger remains at http://127.0.0.1:8000/docs.

The installer appends one static-files mount to `main.py` and backs up that file. It does not replace your `.env`, database, model, captures, or dependencies. The complete V3 repository already has the mount installed; it can be used instead for a fresh setup (follow the main README). Do not overwrite your existing folder with the complete ZIP if you want to retain local settings and database.

## Demo replay

Keep your existing replay settings, or set these in `.env` while the server is stopped:

```dotenv
SIMULATE_HARDWARE=True
REPLAY_FILE=captures/test/DEMO_test_failure_ramp_01.txt
REPLAY_SPEED=5
ENABLE_DEMO_MODEL=True
```

Restart Uvicorn to begin a new run. Open the dashboard soon after startup to watch risk evolution. The replay is one-shot; after it ends, the dashboard marks the retained measurements historical and does not imply live data. To return to steady simulation, clear `REPLAY_FILE` and restart.

## Interface behavior

- Polls `/api/status`, `/api/risk/current`, `/api/risk/history?limit=1000` and `/api/alerts/` every two seconds, without overlapping poll cycles. Uses the same-origin FastAPI service. History is filtered by the current run ID and shows at most the latest 1,000 stored samples. Time ranges use elapsed sample time, not wall-clock replay speed.
- Displays ML and rule scores independently. Risk is an unvalidated indicator. Soil and rain values are wetness proxies; gyro residual is not earthquake identification. No fake measurements are used if the API is unavailable.
- Alerts are unacknowledged stored events from all runs, because the current API does not return an alert run ID. Confirming acknowledgment removes the stored alert from this list; it does not reset the active alarm gate.
- Generate analysis calls `POST /api/ai/explain` on demand and shows specialist findings, local retrieval references, and optional external LLM text if returned. The explanation is a snapshot, not a continuously updated claim. Current RAG knowledge is internal prototype documentation and synthetic scenarios.
- Network failures retain last-known values with a stale/offline label. Refresh retries the API. If a new run is detected, the old run's measurements and explanation are cleared.

## Validation performed for this release

The actual FastAPI backend was run against a temporary SQLite database with the supplied failure-ramp replay. It returned `replay_complete`, a severe score of 94.4771, active alarm, 600 risk assessments, and four retrieved source chunks. The HTML/CSS/JS static endpoints returned HTTP 200. The real API acknowledgment removed the stored alert without resetting the gate. Node syntax check passed. Chromium in the test environment blocks direct URL navigation; the UI was therefore exercised offline with the actual captured HTTP responses, including charts, range controls, movement selection, agent analysis, acknowledgment UI, offline status, and mobile layout (390px, no horizontal page overflow). No JavaScript page errors were observed. Direct browser-to-localhost integration remains to be verified on the user's Windows machine. External LLM and physical hardware remain unvalidated.

The existing SQLite shutdown ResourceWarning was intentionally left unchanged. This release does not alter training, risk logic, database schema, RAG or agents. The system is an engineering prototype, not a validated public warning service. Keep the backend on 127.0.0.1 for local development; it has no authentication.
