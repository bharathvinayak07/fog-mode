# Fog Mode  — Multi-Station Connection Intelligence Platform

Fog Mode is a station-independent Indian railway two-leg connection monitoring, crowd intelligence, and recovery platform built with FastAPI and a dynamic vanilla-JS passenger dashboard.

> **Data Integrity Notice:** All bundled timetables and station graphs (`MAS`, `BZA`) are explicitly labelled `SIMULATED` demonstration fixtures. Registered stations without a layout (`VZM`) enter an explicit `UNKNOWN` state using a conservative fallback estimate. **No live railway feed, Google Maps platform crowd feed, or ticket booking authority is connected.**

---
## Product Preview

### Disruption detection and recovery

![Fog Mode recovery assessment](assets/fog-mode-recovery.png)

### Normal journey monitoring

![Fog Mode normal assessment](assets/fog-mode-normal.png)

### Dashboard

![Fog Mode dashboard](assets/dashboard.png)

### Data Integrity Contract

![Fog Mode data integrity](assets/fog-mode-data-integrity.png)
## System Architecture

Fog Mode v2 follows a layered software architecture that separates passenger interaction, API handling, application services, journey intelligence, and data access.

The central `JourneyWorkflow` orchestrates the journey assessment by coordinating station information, timetable data, observations, prediction, transfer estimation, connection risk, journey state, alerts, and recovery recommendations.

![Fog Mode v2 Software System Architecture](assets/fog-mode-architecture.png)

### End-to-End Processing Flow

1. **Passenger Input:** The passenger configures a two-leg journey through the web dashboard.
2. **API Processing:** FastAPI routers validate and handle journey, station, and crowd-report requests.
3. **Workflow Orchestration:** `JourneyWorkflow` resolves the required station, timetable, and observation information.
4. **Prediction and Transfer:** The engines estimate train arrival/departure times and station transfer duration.
5. **Connection Risk:** Monte Carlo simulation estimates the probability of missing the connecting train. Assessment confidence is reported separately.
6. **Journey State:** The system determines whether the journey remains under monitoring or becomes `AT_RISK`.
7. **Recovery:** When the journey becomes `AT_RISK`, the recovery engine evaluates onward alternatives.
8. **Dashboard Response:** The passenger receives the assessment, warnings, confidence, and recovery suggestions.

### Implemented Technology Stack

| Layer | Technology |
|---|---|
| Frontend | HTML, CSS, Vanilla JavaScript |
| Backend | Python, FastAPI |
| API | HTTP REST |
| Prediction | Python, probabilistic estimation |
| Risk assessment | Monte Carlo simulation |
| Station data | JSON-based providers |
| Crowd reports | In-memory repository (default) or AWS DynamoDB (`FogModeCrowdReports`) |
| Testing | Python unittest |
| API Gateway | Amazon API Gateway HTTP API |
| Compute | AWS Lambda, Python 3.13, Mangum |
| Deployment | Amazon S3 |
| Permissions | AWS IAM |
### Current Architecture Status

Fog Mode supports both local development and AWS deployment:

- **AWS Deployment**: Amazon API Gateway HTTP API (`FogModeHTTP`) routes requests to AWS Lambda (`FogModeBackend`, Python 3.13, FastAPI + Mangum), which serves the API, passenger dashboard, and static assets. Amazon DynamoDB (`FogModeCrowdReports`) provides persistent crowd-report storage when `FOG_MODE_STORAGE_BACKEND=dynamodb`.
- **Local Development**: Continues to support local Uvicorn execution with in-memory crowd-report storage (`FOG_MODE_STORAGE_BACKEND=memory`, default).
- **Data & Feeds**: Train timetables and station layouts (`MAS`, `BZA`) remain simulated JSON fixtures (`VZM` layout is `UNKNOWN`). Live railway running-status feeds and platform-level crowd feeds remain unavailable (`UNAVAILABLE`).

## Architecture Overview

- **Configuration (`backend/config.py`)**: Environment-overridable `Settings` for data/frontend paths, crowd TTL/throttling windows, storage backend selection (`memory` or `dynamodb`), and the `15.0`-minute `UNKNOWN` layout fallback.
- **Domain & Station Models (`backend/models/`)**: Immutable dataclasses with timezone-aware timestamps and `DataAvailability` provenance (`VERIFIED`, `ESTIMATED`, `REPORTED`, `SIMULATED`, `UNAVAILABLE`, `UNKNOWN`).
- **Provider Interfaces & Local Adapters (`backend/providers/`)**:
  - `StationRegistryProvider` / `JsonStationRegistryProvider`: Registered stations (`MAS` = Chennai Central, `BZA` = Vijayawada Junction, `VZM` = Vizianagaram) with coordinates, metadata, and per-domain availability flags.
  - `StationGraphProvider` / `JsonStationGraphProvider`: Station-specific layouts (`PLATFORM`, `FOOTBRIDGE`, `CONCOURSE`, `ENTRANCE`, `EXIT`, `LIFT`, `SUBWAY`) and explicit `UNKNOWN` lookup state for incomplete stations.
  - `TimetableProvider` / `JsonTimetableProvider`: Scheduled train records separated from live running status.
  - `LiveObservationProvider` / `UnavailableLiveObservationProvider` & `CallerSuppliedObservationProvider`: Returns `UNAVAILABLE` when no authorised live feed exists; accepts caller-supplied observations without scraping.
  - `CrowdReportRepository` / `InMemoryCrowdReportRepository` & `DynamoDBCrowdReportRepository`: Encapsulated crowd-report storage supporting local in-memory storage (`memory`, default) or AWS DynamoDB persistence (`dynamodb` in `FogModeCrowdReports`), with 45-minute report TTL and 3-minute session duplicate throttling enforced by `CrowdService`. Journey state and alert deduplication remain in-memory and do not persist in DynamoDB.
- **Core Engines (`backend/engine/`)**: Arrival/departure prediction, Dijkstra crowd-aware transfer routing (plus `UNKNOWN` fallback), seeded Monte Carlo connection risk (keeping miss probability separate from evidence confidence), hysteresis state machine, deduplicated alert policy, and recovery ranking.
- **Modular FastAPI Layer (`backend/api/`)**: `app.py`, `dependencies.py`, `errors.py` (structured error envelopes), `schemas.py`, and routers (`system`, `stations`, `crowd`, `journeys`).
- **Dynamic Dashboard (`frontend/`)**: Loads registered stations, corridors, simulated trains, and station zones dynamically via API calls.

---

## Prerequisites (Windows)

- Windows 10 or Windows 11
- Python 3.11+ (tested with Python 3.13.2)
- PowerShell 5.1+ or Windows Command Prompt (CMD)

---

## Windows Setup Instructions

### 1. Clone and open the repository

```powershell
git clone https://github.com/bharathvinayak07/fog-mode.git
cd fog-mode
```

### 2. Create and activate a virtual environment

**PowerShell:**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**Windows CMD:**
```cmd
python -m venv .venv
.venv\Scripts\activate.bat
```

### 3. Install dependencies

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 4. Run all tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### 5. Start the FastAPI server

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

### 6. Open the dashboard and API docs

- Passenger Dashboard: `http://127.0.0.1:8000/`
- Interactive OpenAPI Docs: `http://127.0.0.1:8000/docs`

---

## Local vs AWS DynamoDB Storage Configuration

Fog Mode preserves local in-memory crowd storage by default and supports AWS DynamoDB persistence through environment variables:

| Variable | Default | Description |
|---|---|---|
| `FOG_MODE_STORAGE_BACKEND` | `memory` | Storage provider selection: `memory` (`InMemoryCrowdReportRepository`) or `dynamodb` (`DynamoDBCrowdReportRepository`) |
| `AWS_REGION` | `ap-southeast-2` | AWS region for DynamoDB |
| `FOG_MODE_CROWD_TABLE` | `FogModeCrowdReports` | DynamoDB table name for crowd reports |

### Local In-Memory Mode (Default)

No AWS credentials or network calls are required, and `boto3` is not imported:

```powershell
$env:FOG_MODE_STORAGE_BACKEND = "memory"
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

### AWS DynamoDB Mode

Uses the standard AWS credential chain (environment variables, shared credentials/profile, or IAM execution role such as `FogModeLambdaExecutionRole` in `ap-southeast-2`). Never hardcode AWS credentials in source files.

```powershell
$env:FOG_MODE_STORAGE_BACKEND = "dynamodb"
$env:AWS_REGION = "ap-southeast-2"
$env:FOG_MODE_CROWD_TABLE = "FogModeCrowdReports"
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

**DynamoDB table schema (`FogModeCrowdReports`):**
- Partition key: `station_zone` (`String`, formatted `STATION_CODE#ZONE_ID`)
- Sort key: `report_key` (`String`, deterministic `<UTC_ISO8601>#<report_id>`)
- TTL attribute: `expires_at` (`Number`, Unix epoch seconds)
- Access pattern: `list_reports(station_code, zone_id)` uses DynamoDB `Query` on `station_zone` (never `Scan`). Station-wide queries (`zone_id=None`) require adding a GSI on `station_code` and are intentionally rejected rather than scanning. `clear()` raises `NotImplementedError` to protect production records.

---

## AWS Deployment

Fog Mode is deployed using the following AWS resources in `ap-southeast-2`:

| AWS Service | Resource | Purpose |
|---|---|---|
| Amazon API Gateway | `FogModeHTTP` (HTTP API) | Public HTTP endpoint routing requests to Lambda |
| AWS Lambda | `FogModeBackend` | Runs FastAPI + Mangum (`backend.lambda_handler.handler`, Python 3.13, 512 MB memory, 30s timeout) and serves the dashboard/static assets |
| Amazon DynamoDB | `FogModeCrowdReports`, `FogModeJourneys` | `FogModeCrowdReports` persists passenger crowd reports (`station_zone`, `report_key`, TTL `expires_at`); `FogModeJourneys` exists as a provisioned table |
| AWS IAM | `FogModeLambdaExecutionRole` | Execution role with attached DynamoDB permissions for Lambda |
| Amazon S3 | Deployment bucket | Stores the Lambda deployment ZIP package (`dist/fog-mode-lambda.zip`), not the live dashboard |

Runtime environment configuration on `FogModeBackend`:
- `FOG_MODE_STORAGE_BACKEND=dynamodb`
- `FOG_MODE_CROWD_TABLE=FogModeCrowdReports`
AWS Lambda automatically provides the AWS_REGION environment variable.
> **Persistence scope:** Crowd-report persistence against `FogModeCrowdReports` has been implemented and verified. Journey state (`JourneyStateEngine`) and alert deduplication (`AlertPolicy`) remain in-memory in the current application code; `FogModeJourneys` is provisioned in DynamoDB but not yet wired for persistent journey storage.

To rebuild the deployment ZIP:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\package_lambda.ps1
```

The generated package is stored at `dist\fog-mode-lambda.zip`.

---
## API Endpoint Overview

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Dynamic passenger dashboard (`frontend/index.html`) |
| `GET` | `/health` | Service health, version, registered station count, and feed availability |
| `GET` | `/demo` | Default `MAS → BZA → VZM` demo summary + all `supported_demo_corridors` (`SIMULATED`) |
| `GET` | `/stations` | Registered stations with coordinates, metadata, and availability flags |
| `GET` | `/stations/{station_code}` | Single station metadata (`404` if unregistered) |
| `GET` | `/stations/{station_code}/zones` | Navigable zones (`200` with `layout_availability=UNKNOWN` and `zones=[]` for incomplete stations; `404` if unregistered) |
| `GET` | `/journeys/trains` | Available `SIMULATED` scheduled trains (filterable by `origin_code` and `destination_code`) |
| `POST` | `/journeys/evaluate` | Two-leg connection evaluation (`422` if interchange unregistered or zones invalid) |
| `GET` | `/crowd/zones/{station_code}` | Station zones available for crowd reporting (`404` if unregistered; `200` with `UNKNOWN` for incomplete stations) |
| `POST` | `/crowd/reports` | Submit passenger crowd report (`201 Created`, `422` invalid/unknown layout, `429` duplicate within 3 min) |
| `GET` | `/crowd/estimate/{station_code}/{zone_id}` | Current zone crowd estimate (`UNKNOWN` when no recent reports; `404` if station unregistered) |

---

## Demo Journey Instructions

1. **Comfortable connection (`MAS → BZA → VZM`)**:
   - Click the `MAS → BZA → VZM (SIMULATED)` corridor button (loaded as default, scheduled for `2026-12-20`).
   - Keep evaluation time at `2026-12-20T11:30` (`+05:30`), select `PLATFORM_1` to `PLATFORM_5` (or `PLATFORM_6`, or test **Prefer step-free routing** via `SOUTH_SUBWAY`), and click **Evaluate connection**.
   - Result: `MONITORING` with `0%` (`0.0`) miss probability.
2. **Second distinct station graph (`VZM → MAS → BZA`)**:
   - Click `VZM → MAS → BZA (SIMULATED)`. Notice the MAS zones (`FOOTBRIDGE_A`, `CONCOURSE`, `LIFT_CONCOURSE`, etc.) load dynamically and produce a `10.0`-minute base walk instead of BZA's `7.5`-minute base walk.
3. **Testing `AT_RISK` and recovery options**:
   - Keep the `MAS → BZA → VZM` corridor (`2026-12-20`, evaluation time `11:30 +05:30`) and expand **Optional: Caller-supplied incoming arrival observation**.
   - Enter a simulated incoming arrival delay of `55` minutes and observation confidence of `0.85`, leaving alternative ticket context at `UNKNOWN`, then click **Evaluate connection**. *(Note: a `30`-minute delay on this 60-minute scheduled gap leaves positive slack and remains `MONITORING` at `~0.2%` miss probability, whereas `55` minutes produces the demonstrated disruption state.)*
   - On the default `PLATFORM_1` → `PLATFORM_6` transfer route (as shown in the recovery preview above), the journey transitions to `AT_RISK` with `79.0%` (`~79%`) miss probability (or `~76.5%` via `PLATFORM_5`) and ranks two simulated direct recovery alternatives (`12805` and `12807`) with ticket status `UNKNOWN`.
   - Recovery suggestions are simulated estimates and do not represent confirmed ticket availability.
4. **Testing an `UNKNOWN`-layout station (`MAS → VZM → BZA`)**:
   - Click `MAS → VZM → BZA (UNKNOWN)`. Both the journey zone selectors and the crowd-reporting panel disable zone selection, `POST /journeys/evaluate` falls back to the unverified `15.0`-minute `ESTIMATED` transfer duration, and `connection_risk.confidence` is reduced with explicit warnings.
5. **Crowd reporting**:
   - Select `BZA` or `MAS` in **Zone crowd reporting**, choose a zone (e.g., `CENTRAL_FOB` or `FOOTBRIDGE_A`), submit `HIGH` or `SEVERE`, and re-evaluate a journey passing through that zone.

---

## Data Provenance: `SIMULATED` vs `UNAVAILABLE` vs `REPORTED` vs `UNKNOWN`

- **`SIMULATED`**: Illustrative timetable records (`data/train_schedules_demo.json`) and illustrative `MAS` / `BZA` station graphs (`data/stations/`). Useful for testing multi-station logic, not verified railway operations.
- **`UNAVAILABLE`**: Live railway train running status when no authorised CRIS/NTES/IRCTC feed is connected. Predictions fall back to scheduled times with wider heuristic intervals.
- **`REPORTED`**: Passenger-submitted zone crowd observations (`POST /crowd/reports`), weighted by a 20-minute half-life and expiring after 45 minutes.
- **`UNKNOWN`**: Registered station layouts that have not been mapped (`VZM`), or zones with zero active crowd reports. Fog Mode never treats `UNKNOWN` crowd conditions as `LOW` and never fabricates station walking routes.
- **`VERIFIED`**: Reserved for future integration with authorised railway data feeds and surveyed station layouts.

---


## Known Limitations

- No official live railway running-status feed is connected (`UNAVAILABLE`).
- Train timetables (`data/train_schedules_demo.json`) and station layouts (`MAS`, `BZA`) are simulated fixtures; incomplete stations (`VZM`) remain `UNKNOWN` and use a conservative `15.0`-minute fallback estimate.
- Crowd reports are passenger-submitted and not independently verified.
- Local mode uses in-memory crowd-report storage (`memory`); AWS mode uses DynamoDB (`FogModeCrowdReports`) for crowd-report persistence.
- Journey state (`JourneyStateEngine`) and alert deduplication (`AlertPolicy`) remain in-memory and are not persisted in DynamoDB (even though `FogModeJourneys` is provisioned).
- Predictions, crowd multipliers, risk probabilities, and recovery scores are heuristic and not calibrated against operational railway datasets.
- Recovery alternatives are suggestions, not confirmed reservations or confirmed ticket availability.
- Ticket validity, seat availability, booking, and boarding authority are not verified.
- Only two journey legs are supported per evaluation.

---

## Troubleshooting Common Windows Errors

1. **`Activate.ps1 cannot be loaded because running scripts is disabled on this system`**:
   - Either invoke the venv Python directly (`.\.venv\Scripts\python.exe -m uvicorn main:app --reload`) without activating, or allow local scripts for the current PowerShell session:
     ```powershell
     Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
     .\.venv\Scripts\Activate.ps1
     ```
2. **`[WinError 10048] Only one usage of each socket address` on port 8000**:
   - Run Uvicorn on an alternate port:
     ```powershell
     .\.venv\Scripts\python.exe -m uvicorn main:app --reload --port 8010
     ```
3. **`ModuleNotFoundError: No module named 'backend'`**:
   - Ensure your terminal is opened in the project root directory before running the test suite or starting the application.
4. **Browser shows stale JavaScript/CSS after updates**:
   - Hard-refresh (`Ctrl + F5`) in the browser.
