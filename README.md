# ChaosTwin — Autonomous Chaos-Testing & Self-Healing Sandbox

**Break it before your users do — then fix and verify it automatically.**

ChaosTwin is an AI-assisted autonomous chaos-testing and self-healing sandbox for web applications. It creates an isolated Shadow Twin of an application, introduces or detects performance issues, identifies the bottleneck, applies a constrained repair, and verifies the result before accepting the patch.

The goal is to help developers detect and repair problems before they affect real users.

## Project Overview

Traditional testing often identifies that an application is slow or failing, but developers still need to investigate the cause, implement a fix, and test it again.

ChaosTwin automates this process inside an isolated environment:

1. Run a controlled load test against the Shadow Twin.
2. Detect performance anomalies using latency and error-rate thresholds.
3. Prepare a targeted repair for the affected code.
4. Validate the proposed patch for syntax, scope, and security.
5. Apply the patch only to the Shadow Twin.
6. Run automated tests and repeat the same load test.
7. Keep the repair if verification succeeds, or roll it back if verification fails.

The live application remains untouched throughout the repair workflow.

## Key Features

- **Shadow Twin:** An isolated copy of the application for safe experimentation.
- **Asynchronous Load Testing:** Simulates concurrent users and measures response performance.
- **Anomaly Detection:** Identifies performance issues using configurable thresholds.
- **Scoped Repair Engine:** Restricts modifications to an approved function.
- **Patch Validation:** Checks syntax, scope, and potentially unsafe operations.
- **Automated Verification:** Runs tests and compares performance before and after repair.
- **Rollback:** Restores the previous version if verification fails.
- **Interactive Dashboard:** Displays workflow status, performance metrics, patch diff, and verification results.
- **Human Approval Ready:** Repairs can be reviewed before being accepted into the real application.

## System Architecture

```text
                 ┌─────────────────────┐
                 │    Live Store App   │
                 │     Port 8000      │
                 └─────────────────────┘
                           │
                    Isolated Copy
                           ▼
                 ┌─────────────────────┐
                 │     Shadow Twin     │
                 │     Port 8001      │
                 └─────────────────────┘
                           │
                    Load Testing
                           ▼
                 ┌─────────────────────┐
                 │   Chaos Load Tester │
                 │ Latency / Errors    │
                 └─────────────────────┘
                           │
                    Anomaly Detected
                           ▼
                 ┌─────────────────────┐
                 │   Repair Engine     │
                 │ Validate & Patch    │
                 └─────────────────────┘
                           │
                    Apply to Shadow
                           ▼
                 ┌─────────────────────┐
                 │ Automated Tests &  │
                 │ Performance Checks │
                 └─────────────────────┘
                           │
                    Verify / Rollback
                           ▼
                 ┌─────────────────────┐
                 │   Web Dashboard     │
                 │     Port 8002      │
                 └─────────────────────┘
```

## Technology Stack

| Component | Technology |
|---|---|
| Backend API | Python, FastAPI |
| Load Tester | Python, asyncio, httpx |
| Repair Engine | Python, AST-based validation |
| Testing | pytest |
| Dashboard | HTML, CSS, JavaScript |
| Server | Uvicorn |
| Version Control | Git, GitHub |

## Project Structure

```text
HELIOS-ChaosTwin/
├── store_app/                  # Store application
├── shadow/                     # Shadow application
├── shadow_twin/                 # Isolated repair environment
├── chaos/
│   └── runner.py               # Asynchronous load tester
├── control/
│   ├── main.py                 # Controller API
│   ├── patcher.py              # Patch application and rollback
│   ├── state.py                # Workflow state
│   ├── validator.py             # Patch validation
│   └── verifier.py              # Tests and performance verification
├── dashboard/
│   ├── index.html
│   ├── style.css
│   └── app.js
├── tests/                       # Automated test suite
├── requirements.txt
└── README.md
```

## Getting Started

### Prerequisites

- Python 3.11 or later
- Git
- Windows, Linux, or macOS

### 1. Clone the repository

```bash
git clone https://github.com/Parinitha-TG/HELIOS-ChaosTwin.git
cd HELIOS-ChaosTwin
```

### 2. Create a virtual environment

**Windows PowerShell:**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**Linux / macOS:**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

## Running the Application

ChaosTwin uses three local services during the demonstration.

### Terminal 1 — Shadow Twin

```powershell
.\.venv\Scripts\python.exe -m uvicorn shadow_twin.store_app.main:app --host 127.0.0.1 --port 8001 --reload
```

The Shadow Twin runs on:

`http://127.0.0.1:8001`

### Terminal 2 — Controller and Dashboard

```powershell
.\.venv\Scripts\python.exe -m uvicorn control.main:app --host 127.0.0.1 --port 8002
```

Open the dashboard:

`http://127.0.0.1:8002`

Controller API documentation:

`http://127.0.0.1:8002/docs`

### Terminal 3 — Load Tester

Example load test against the Shadow Twin:

```powershell
.\.venv\Scripts\python.exe -m chaos.runner --url http://127.0.0.1:8001/products/slow/5 --users 5 --duration 5 --output reports\load_test.json
```

The load tester reports request count, errors, throughput, and latency percentiles including P50, P95, and P99.

## Demonstrating Self-Healing

1. Start the Shadow Twin and controller.
2. Introduce a controlled artificial delay in the approved slow product lookup function **inside `shadow_twin/` only**.
3. Open the dashboard at `http://127.0.0.1:8002`.
4. Start the self-healing demo workflow.
5. ChaosTwin runs a baseline load test and detects the performance issue.
6. The repair engine prepares and validates a targeted patch.
7. The patch is applied to the Shadow Twin.
8. Automated tests and a second load test verify the repair.
9. The dashboard displays the before-and-after metrics, patch diff, and verification result.

Never introduce demo faults into the live application.

## Safety and Validation

ChaosTwin uses multiple safeguards to reduce the risk of unsafe automated modifications:

- Repairs are restricted to the isolated Shadow Twin.
- Patch scope is limited to an approved function.
- Syntax and security checks run before applying a patch.
- Automated tests run after the repair.
- Performance is measured again using the same load-test configuration.
- Failed verification triggers rollback.
- The live application is not modified by the demo workflow.

The system is designed for human-reviewed repairs rather than unrestricted autonomous changes to production code.

## Future Enhancements

- AI-generated repair suggestions using an LLM.
- More fault types and application frameworks.
- GitHub pull-request generation for human review.
- Expanded security and regression testing.
- Continuous monitoring and configurable recovery policies.

## Team

**Team Name:** Commit&Run  
**Institution:** Cambridge Institute of Technology, Bengaluru  
**Event:** HELIOS 2026 Innovation Sprint

## Disclaimer

ChaosTwin is a prototype developed for innovation and demonstration purposes. It should be tested in isolated environments and should not be connected to production systems without additional security, reliability, and operational safeguards.
