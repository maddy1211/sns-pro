# SENTINEL X — AI-Powered Cloud Failure Prediction, Silent Anomaly Detection & Safe Recovery Simulation

**SENTINEL X** is a hackathon prototype and cloud reliability command center that detects silent infrastructure drifts (like slow heap memory creep or database pool saturation) before hard outages occur, diagnoses root causes with **Google Gemini (`gemini-2.5-flash`)**, compares recovery options inside a **Digital-Twin Simulation Sandbox**, and enforces a **Human-in-the-Loop Approval Gate** prior to remediation.

> **Transparency Notice:** All server telemetry, fault injections, and recovery benchmarks are clearly marked `[SIMULATED]` so evaluators can distinguish simulated digital-twin metrics from live production clusters.

---

## Architecture

- **Frontend (`frontend/`)**: Vanilla HTML5, CSS3, ES6+ JavaScript, and Chart.js (CDN) rendered as a 7-view dark command-center SPA.
- **Backend (`app.py`, `backend/`)**: Python 3.11+ Flask REST API serving both `/api/*` endpoints and static frontend assets on a single port (`8080`).
- **Engines (`backend/engines/`)**:
  - `monitoring_engine.py`: Thread-safe `[SIMULATED]` telemetry generator with live fault-injection toggles (`memory_leak`, `db_latency_spike`, `cpu_saturation`, `cascade_failure`).
  - `detection_engine.py`: Rolling-baseline Z-score & slope drift detector for Silent Failure Detection.
  - `prediction_engine.py`: OLS linear regression + EWMA predictor outputting Risk Level (`LOW` / `MEDIUM` / `HIGH` / `CRITICAL`), Time-to-Failure, and forward trajectories.
  - `simulation_engine.py`: Digital-twin sandbox evaluating 4 recovery strategies (*Graceful Rolling Pod Restart*, *Horizontal Auto-Scale + Traffic Drain*, *Connection Pool Reset & Cache Flush*, *Adaptive Circuit Breaker & Shedding*) with a mandatory Human-in-the-Loop approval gate.
- **Services (`backend/services/`)**:
  - `gemini_service.py`: `google-genai` (`gemini-2.5-flash`) with Pydantic Structured JSON Outputs and strict telemetry grounding (with automatic deterministic fallback if `GEMINI_API_KEY` is absent).
  - `firestore_service.py`: `firebase-admin` Cloud Firestore persistence with automatic local JSON fallback (`data/sentinel_store.json`) for zero-friction startup.

---

## Quickstart (Local)

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure environment (optional):**
   ```bash
   cp .env.example .env
   # Optionally set GEMINI_API_KEY and FIREBASE_CREDENTIALS_PATH in .env
   ```

3. **Run SENTINEL X:**
   ```bash
   python app.py
   ```
   Open [http://localhost:8080](http://localhost:8080).

4. **Run automated tests:**
   ```bash
   pytest -v
   ```

---

## API Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/health` | Service status, storage mode (`firestore` / `local_json`), Gemini AI status |
| `GET` | `/api/telemetry` | Live `[SIMULATED]` telemetry snapshot, rolling history, anomalies, & prediction |
| `POST` | `/api/inject-fault` | Toggle demo faults (`memory_leak`, `db_latency_spike`, `cpu_saturation`, `cascade_failure`, `clear`) |
| `POST` | `/api/reset-demo` | Reset telemetry to clean 30-sample baseline |
| `GET` | `/api/predict` | Latest Z-score detection & EWMA/regression Time-to-Failure forecast |
| `POST` | `/api/analyze-rca` | Grounded `gemini-2.5-flash` structured Root Cause Analysis + memory matching |
| `POST` | `/api/simulate-recovery` | Digital-twin comparison of 4 recovery strategies |
| `POST` | `/api/approve-recovery` | **Human-in-the-Loop Gate**: requires `operator_confirmed: true` to execute simulated recovery |
| `GET` | `/api/memory` | Historical incident knowledge base & active pattern matches |
| `GET` | `/api/analytics` | Before-vs-after recovery charts, MTTR, error drop %, & downtime prevented |

---

## Deploy to Google Cloud Run

```bash
# 1. Set your GCP project & region
export PROJECT_ID="your-gcp-project-id"
export REGION="us-central1"
gcloud config set project "$PROJECT_ID"

# 2. Enable Cloud Run & Cloud Build APIs
gcloud services enable run.googleapis.com cloudbuild.googleapis.com

# 3. Deploy directly from source using Dockerfile
gcloud run deploy sentinel-x \
  --source . \
  --region "$REGION" \
  --platform managed \
  --allow-unauthenticated \
  --port 8080 \
  --memory 512Mi \
  --cpu 1 \
  --max-instances 1 \
  --set-env-vars "GEMINI_MODEL=gemini-2.5-flash" \
  --set-secrets "GEMINI_API_KEY=GEMINI_API_KEY:latest"
```

> **Note:** `--max-instances 1` keeps the in-memory digital-twin simulation state consistent across requests for single-session hackathon demos. For multi-instance production deployments, externalize active telemetry state to Redis/Memorystore or Firestore.
