# FoodBridge

FoodBridge is a food rescue platform that connects surplus food donors with verified NGOs and volunteers to reduce food waste and support communities.

## Overview

FoodBridge coordinates surplus food redistribution through a centralized dashboard and API.

### Implemented Features

- Food donation registration
- Explainable smart NGO matching
- Distance-based matching using the Haversine formula
- NGO capacity and dietary compatibility filtering
- Weighted priority scoring and ranked recommendations
- Donation reservation and acceptance
- Volunteer pickup assignment
- Food collection and delivery tracking
- Automatic donation expiry
- Donation status history and audit events
- Interactive dashboard with matching explanations

## Technology Stack

| Component | Technology |
|---|---|
| Backend | Python 3.13, FastAPI |
| Database | SQLite |
| Frontend | HTML, CSS, JavaScript |
| Server | Uvicorn |
| Testing | Python unittest, HTTPX |
| Distance calculation | Haversine formula |
| Matching | Deterministic weighted scoring |

## Current Status

- Functional hackathon MVP
- End-to-end donation lifecycle implemented
- Explainable smart matching implemented
- Background expiry scheduler implemented
- Interactive web dashboard implemented
- 53 automated tests passed in the latest local run

This is a prototype, not a production-ready food safety or logistics system.

## Installation

Requirements: Python 3.13 and pip.

Clone the standalone repository:

```bash
git clone https://github.com/Naveen-Bisht007/FoodBridge.git
cd FoodBridge
```

Create and activate a virtual environment on Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install dependencies:

```powershell
python -m pip install -r requirements.txt
```

## Running the Application

```powershell
python -m uvicorn app.main:app --reload
```

- Dashboard: http://127.0.0.1:8000/dashboard
- API documentation: http://127.0.0.1:8000/docs
- Health endpoint: http://127.0.0.1:8000/health

The database initializes when the application starts.

## Running Automated Tests

```powershell
python -m unittest discover -s tests -v
```

Run this command from the FoodBridge project directory.

The latest local run passed all 53 automated tests.

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/` | Project information |
| GET | `/health` | Health check |
| GET | `/dashboard` | Web dashboard |
| POST | `/donations` | Create donation |
| GET | `/donations` | List donations |
| GET | `/donations/{id}/matches` | Find ranked NGO matches |
| POST | `/donations/{id}/reserve` | Reserve donation |
| POST | `/donations/{id}/accept` | Accept donation |
| POST | `/donations/{id}/assign-pickup` | Assign volunteer |
| POST | `/donations/{id}/collect-pickup` | Collect food |
| POST | `/donations/{id}/deliver-pickup` | Deliver food |
| GET | `/donations/{id}/history` | View status history |

## Donation Lifecycle

```text
available
    ↓
reserved
    ↓
accepted
    ↓
pickup_assigned
    ↓
collected
    ↓
delivered
```

Eligible overdue donations can transition to `expired`.

Expiry is checked when donations are listed and by a background scheduler running every 60 seconds.

## Smart NGO Matching Engine

FoodBridge uses a deterministic, explainable matching engine to recommend suitable NGOs for each donation.

### 1. Eligibility Filtering

An NGO must:

- Be verified.
- Have sufficient capacity for the donated meals.
- Satisfy the donation's dietary compatibility requirements.

### 2. Distance Calculation

The Haversine formula calculates the geographical distance between the donor and NGO using latitude and longitude.

The distance score is calculated as:

```text
Distance Score = max(0, 100 - distance_km × 10)
```

Closer NGOs receive higher distance scores.

### 3. Capacity Utilization

```text
Utilization Score = donated_meals / NGO_capacity × 100
```

This measures how much of the NGO's available capacity the donation would occupy.

### 4. Weighted Priority Scoring

```text
Priority Score =
    (0.70 × Distance Score)
    + (0.30 × Utilization Score)
```

| Factor | Weight |
|---|---:|
| Distance | 70% |
| Capacity utilization | 30% |

Matches are sorted by:

1. Highest priority score.
2. Shortest distance when scores are equal.
3. NGO ID when both are equal.

### Example Matching Result

The following is an actual local API demonstration using a donation of 25 vegetarian meals.

| Metric | Umeed Relief Network | Asha Food Foundation |
|---|---:|---:|
| Rank | 1 | 2 |
| Distance | 0.75 km | 0.47 km |
| NGO capacity | 25 meals | 100 meals |
| Distance score | 92.47 | 95.27 |
| Utilization score | 100.00 | 25.00 |
| Priority score | 94.73 | 74.19 |

Although Asha is geographically closer, Umeed receives a higher priority score because the donation fully utilizes its capacity.

The dashboard displays:

- Recommended NGO rank.
- Priority score.
- Distance and distance score.
- Capacity utilization.
- Best match indicator.

This makes recommendations transparent and explainable.

## Testing and Reliability

The latest local test run completed successfully:

```text
53 automated tests passed
```

Test coverage includes:

- Donation workflows.
- NGO matching and eligibility.
- Weighted priority scoring.
- Concurrent reservation handling.
- Concurrent acceptance handling.
- Volunteer pickup assignment.
- Food collection and delivery.
- Donation expiry.
- Status history and audit integrity.

## Prototype Limitations

- Simulated identities; production authentication and authorization are not implemented.
- Food safety and quality are not independently verified.
- Matching uses deterministic distance, capacity and dietary rules rather than an AI model.
- Matching weights are manually defined and not learned from historical data.
- SQLite and the in-process scheduler are intended for prototype use.
- Automated expiry currently covers available, reserved and accepted donations.
- Automated expiry events currently use the donor's actor ID due to the existing audit schema.
- Deployment and clean-environment installation have not been verified.

## Future Roadmap

The following features are proposed and are not part of the current implementation.

### Phase 1 — Intelligent Pickup Urgency

Introduce deadline-based urgency classification:

| Remaining pickup time | Proposed priority |
|---|---|
| More than 4 hours | Low |
| 2–4 hours | Medium |
| 1–2 hours | High |
| Less than 1 hour | Critical |
| Deadline passed | Expired |

Future matching could incorporate urgency alongside distance and capacity.

### Phase 2 — AI and Machine Learning

- Predict NGO demand using historical donations.
- Estimate pickup success probability.
- Recommend volunteers based on availability and reliability.
- Learn adaptive matching weights from completed deliveries.
- Forecast food redistribution demand.

### Phase 3 — Secure Operations

- Authentication and role-based access control.
- Secure donor, NGO and volunteer identities.
- Food safety verification workflows.
- Dedicated system identities for automated audit events.
- Real-time pickup notifications and alerts.

### Phase 4 — Logistics Optimization

- Volunteer route optimization.
- Multi-donation pickup planning.
- Improved pickup scheduling.
- Live delivery status updates.
- Estimated pickup and delivery times.

### Phase 5 — Scalability and Impact Analytics

- Multi-city support.
- Production database and cloud deployment.
- Administrative monitoring dashboard.
- Food waste reduction analytics.
- Meals redistributed and delivery performance metrics.

## Project Goal

FoodBridge aims to make surplus food redistribution faster, more transparent and more efficient by connecting available food with suitable organizations through explainable matching and coordinated pickup workflows.
