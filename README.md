# AI-Based Human Activity Anomaly Detection (SentinelAI)

An end-to-end, privacy-first surveillance analytics platform that learns normal human activity from video footage using unsupervised deep learning and detects unusual deviations without hardcoded rules for every abnormal event.

## Key Capabilities

- **Unsupervised Anomaly Detection**: PyTorch Convolutional Autoencoder (`ConvAutoencoder`) and `ConvLSTMAutoencoder` trained strictly on normal footage (`RGB + Farneback Optical Flow`), with ONNX export and ONNX Runtime inference.
- **Computer Vision Pipeline**: OpenCV frame sampling & ROI masking → YOLOv8 person detection (with offline OpenCV fallback) → ByteTrack ephemeral tracking (no facial recognition or persistent identity tracking) → kinematic, optical-flow, and optional YOLOv8-Pose feature extraction.
- **Adaptive Scoring & Localization**: Calibrated MSE reconstruction scoring, MAD-based adaptive thresholding, EMA temporal smoothing, minimum anomaly duration filtering, spatial error heatmaps, and pre/post-event MP4 clip extraction.
- **Full-Stack SOC Platform**:
  - **Backend**: FastAPI, SQLAlchemy, Alembic, PostgreSQL (11 tables), Redis + Celery async workers, Local/S3 storage abstraction, ReportLab PDF incident reports, WebSocket real-time alerts (`/api/v1/ws/alerts`).
  - **Auth & RBAC**: JWT authentication, `bcrypt` hashing, `Admin` / `Operator` / `Analyst` roles, and operator audit logging.
  - **Frontend**: React 18, TypeScript, Vite, Material UI dark SOC theme, Chart.js analytics, interactive camera/ROI management, incident clip review, and admin governance console.

## Project Structure

```
├── ai_engine/          # YOLOv8 detector, ByteTrack tracker, optical flow, pose, PyTorch/ONNX models, scoring, evaluation
├── backend/            # FastAPI app, SQLAlchemy models, Alembic migrations, Celery workers, storage & PDF services
├── training/           # Sample video generator, autoencoder training script, benchmark evaluator
├── frontend/           # React + TypeScript + Vite + Material UI + Chart.js dashboard
├── tests/              # Automated pytest unit, RBAC, pipeline, and end-to-end workflow tests
├── deploy/             # Docker Compose, NGINX reverse proxy, and .env.example
├── data/datasets/      # Dataset documentation, licenses, and benchmark setup notes
└── docs/               # Architecture, Evaluation Report, Demo Walkthrough, Presentation Outline
```

## Quick Start (Local Development)

### 1. Backend Setup
```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r backend\requirements.txt
```

### 2. Generate Sample Video, Train Baseline Model & Benchmark
```powershell
.\.venv\Scripts\python.exe training\generate_sample_video.py
.\.venv\Scripts\python.exe training\train_autoencoder.py --epochs 20
.\.venv\Scripts\python.exe training\evaluate_benchmark.py
```

### 3. Seed Database & Run API Server
```powershell
$env:SEED_ADMIN_PASSWORD="YourStrongDevPassword123!"
.\.venv\Scripts\python.exe backend\scripts\seed.py
.\.venv\Scripts\uvicorn.exe backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 4. Frontend Setup & Run
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.

## Docker Deployment (PostgreSQL + Redis + Celery + FastAPI + NGINX)

```bash
cp deploy/.env.example deploy/.env
# Edit deploy/.env to set strong POSTGRES_PASSWORD, SECRET_KEY, and SEED_ADMIN_PASSWORD
docker compose -f deploy/docker-compose.yml up --build
```

## Running Automated Tests

```powershell
.\.venv\Scripts\pytest.exe -v
```

## Model Status & Honesty Policy

- When no trained checkpoint is registered, the system explicitly reports `not_trained` or `demo_mode` (using real Farneback optical-flow energy and real CV detections) and never fabricates AI outputs or semantic event labels from reconstruction error alone.
- See [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md) for measured metrics and scope, and [docs/DEMO_WALKTHROUGH.md](docs/DEMO_WALKTHROUGH.md) for step-by-step usage.
