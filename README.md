# FoodBridge

FoodBridge is a food rescue platform that connects surplus food donors with verified NGOs and volunteers to reduce food waste and support communities.

## Overview

FoodBridge helps coordinate surplus food redistribution through a centralized dashboard and API.

The platform supports:

* Food donation registration
* NGO matching based on distance, capacity and dietary compatibility
* Donation reservation and acceptance
* Volunteer pickup assignment
* Food collection and delivery tracking
* Automatic donation expiry
* Donation status history and audit events

## Technology Stack

|Component|Technology|
|-|-|
|Backend|Python, FastAPI|
|Database|SQLite|
|Frontend|HTML, CSS, JavaScript|
|Server|Uvicorn|
|Testing|Python unittest, HTTPX|

## Current Status

* Functional hackathon MVP
* End-to-end donation lifecycle implemented
* Background expiry scheduler implemented
* 46 automated tests passed in the latest local run

This is a prototype, not a production-ready food safety or logistics system.





## Installation



Requirements: Python 3.13 and pip.



Clone the standalone repository:



```bash

git clone https://github.com/Naveen-Bisht007/FoodBridge.git

cd FoodBridge

```



Create and activate a virtual environment (Windows):



```powershell

python -m venv .venv

.\.venv\Scripts\Activate.ps1

```



Install dependencies:



```powershell

python -m pip install -r requirements.txt

```



## Running the application



```powershell

python -m uvicorn app.main:app --reload

```



- Dashboard: http://127.0.0.1:8000/dashboard

- API documentation: http://127.0.0.1:8000/docs

- Health endpoint: http://127.0.0.1:8000/health



The database initializes when the application starts.



## Running automated tests



```powershell

python -m unittest discover -s tests -v

```



Run this command from the FoodBridge project directory.


## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/` | Project information |
| GET | `/health` | Health check |
| GET | `/dashboard` | Web dashboard |
| POST | `/donations` | Create donation |
| GET | `/donations` | List donations |
| GET | `/donations/{id}/matches` | Find NGO matches |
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


## Prototype Limitations

- Simulated identities; production authentication and authorization are not implemented.
- Food safety and quality are not independently verified.
- Matching uses deterministic distance, capacity and dietary rules rather than an AI model.
- SQLite and the in-process scheduler are intended for prototype use.
- Automated expiry currently covers available, reserved and accepted donations.
- Automated expiry events currently use the donor's actor ID due to the existing audit schema.
- Deployment and clean-environment installation have not been verified.

## Future Improvements

- Secure authentication and role-based access control.
- Food safety verification workflows.
- Improved volunteer logistics and notifications.
- Dedicated system identities for automated audit events.
- Production database and deployment configuration.



