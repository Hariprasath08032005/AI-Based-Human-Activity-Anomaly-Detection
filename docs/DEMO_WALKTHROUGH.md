# Demo Walkthrough Instructions

Follow this end-to-end walkthrough to demonstrate the complete platform locally.

## Prerequisites
- Python virtual environment `.venv` configured (`backend/requirements.txt` installed)
- Node.js dependencies installed in `frontend/` (`npm install`)

## Step 1: Generate Sample Footage & Train the Unsupervised Baseline Model
```powershell
.\.venv\Scripts\python.exe training\generate_sample_video.py
.\.venv\Scripts\python.exe training\train_autoencoder.py --epochs 20
.\.venv\Scripts\python.exe training\evaluate_benchmark.py
```
This produces:
- `data/samples/normal_walkway.mp4` (normal walking only)
- `data/samples/anomaly_test.mp4` (normal walking followed by a rapid erratic anomaly window)
- `data/storage/models/conv_autoencoder_baseline.pt` & `.onnx`
- `docs/EVALUATION_REPORT.md`

## Step 2: Seed Database & Start Backend API
Set your development seed password in the environment (never commit real passwords):
```powershell
$env:SEED_ADMIN_PASSWORD="ChangeMeDevAdmin123!"
.\.venv\Scripts\python.exe backend\scripts\seed.py
.\.venv\Scripts\uvicorn.exe backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

## Step 3: Start Frontend Dashboard
In a second terminal:
```powershell
cd frontend
npm run dev
```
Open `http://localhost:5173` in your browser.

## Step 4: Live Demonstration Flow
1. **Login**: Sign in with username `admin` and your `SEED_ADMIN_PASSWORD`.
2. **Register Trained Model**: Navigate to **Models**, upload `data/storage/models/conv_autoencoder_baseline.pt`, set version `1.0.0`, and click **Upload & Activate Model**.
3. **Upload Video**: Navigate to **Video Upload**, select `CAM-01 Main Walkway`, upload `data/samples/anomaly_test.mp4`, and click **Upload & Run Anomaly Detection**.
4. **Real-Time Alert**: Watch the processing progress reach 100% and observe the real-time WebSocket alert toast in the bottom-right corner and unread badge in the top bar.
5. **Simulated Live Playback**: Open **Live Monitoring** (clearly labeled as Demo Playback of uploaded footage) to see synchronized bounding boxes, ephemeral ByteTrack IDs, and anomaly scores.
6. **Incident Review & PDF Report**: Open **Incidents**, play the extracted incident clip, mark the incident as `True Alert` with operator notes, and click **PDF Report** to download the generated forensic PDF.
7. **Analytics & Governance**: Open **Analytics** to inspect the score timeline, camera distribution, and 12×8 spatial heatmap, and **Admin** to review audit logs, queue status, and privacy controls.
