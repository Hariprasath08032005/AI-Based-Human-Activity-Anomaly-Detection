# System Architecture

## 1. High-Level Overview

The **AI-Based Human Activity Anomaly Detection** platform (SentinelAI) is a modular surveillance analytics system designed around unsupervised normal-behavior modeling. Rather than maintaining brittle rule engines for every possible abnormal event, the system learns normal spatial-appearance and optical-flow motion patterns from normal footage using a PyTorch Convolutional Autoencoder (with optional ConvLSTM / future-frame modeling) and flags sustained deviations.

```
[React + Vite + MUI + Chart.js]
       │ HTTPS / REST (JWT) & WebSocket (/api/v1/ws/alerts)
       ▼
[NGINX Reverse Proxy]
       │
       ▼
[FastAPI Backend] ──► [PostgreSQL (11 Relational Tables)]
       │
       ├──► [StorageBackend: Local FS / AWS S3 (Videos, Clips, Heatmaps, Models)]
       │
       └──► [Redis + Celery Worker]
                   │
                   ▼
             [AI / CV Pipeline]
             1. OpenCV Frame Sampling + ROI Masking
             2. YOLOv8 Person Detection (with OpenCV MOG2/HOG offline fallback)
             3. ByteTrack Ephemeral Multi-Object Tracking (No Face/ID Recognition)
             4. Optical Flow (Farneback) + Bounding-Box Kinematics + Optional Pose
             5. PyTorch ConvAutoencoder / ONNX Runtime Reconstruction Scoring
             6. Adaptive Thresholding + Temporal Smoothing + Min-Duration Filter
             7. Clip Extraction + Incident Creation + WebSocket Alert Broadcast
```

## 2. Backend Modules (`backend/app/`)
- **`core/config.py`**: Environment-driven configuration via `pydantic-settings` (no hardcoded production credentials).
- **`core/security.py`**: `bcrypt` password hashing, `PyJWT` HS256 token issuance/verification, and role constants (`admin`, `operator`, `analyst`).
- **`models/`**: SQLAlchemy 2.0 ORM models for `roles`, `users`, `audit_logs`, `cameras`, `videos`, `processing_jobs`, `model_versions`, `anomaly_detections`, `incidents`, `incident_feedback`, and `notifications`, with Alembic migrations in `backend/alembic/`.
- **`services/storage.py`**: Unified `StorageBackend` interface (`LocalStorageBackend` and `S3StorageBackend` using `boto3` + presigned URLs).
- **`services/video_ingestion.py`**: Validates MP4/AVI containers, extracts metadata, handles corrupted/missing frames gracefully, samples frames at configurable FPS/resolution, and provides `RTSPStreamIngestor` for RTSP camera streams.
- **`services/clip_extractor.py`**: Extracts pre/post-event MP4 incident clips and bounding-box annotated thumbnails.
- **`services/reports.py`**: Generates downloadable PDF incident forensic reports via ReportLab.
- **`services/alerts.py`**: Real-time WebSocket `AlertConnectionManager`, plus optional SMTP email and webhook SMS adapters.

## 3. AI Engine (`ai_engine/`)
- **`detector.py`**: `PersonDetector` using Ultralytics YOLOv8 (`class=0` person only), with offline OpenCV HOG/MOG2 fallback when weights are not locally cached.
- **`tracker.py`**: `ByteTrackTracker` performing two-stage high/low-confidence IoU association with constant-velocity prediction and ephemeral per-video `track_id`s.
- **`features.py`**: Computes bounding-box speed/acceleration, dense Farneback optical flow magnitude, and 4-channel `(R, G, B, Flow)` input tensors.
- **`pose.py`**: Optional `PoseExtractor` using YOLOv8-Pose keypoints and torso-tilt estimation.
- **`models/autoencoder.py` & `onnx_export.py`**: PyTorch `ConvAutoencoder`, `ConvLSTMAutoencoder`, and ONNX export + ONNX Runtime runner.
- **`scoring.py`**: Calibrated MSE reconstruction scoring, per-object scoring, MAD-based adaptive thresholding, EMA temporal smoothing, minimum-duration incident grouping, and spatial heatmap rendering.
- **`evaluate.py`**: Frame-level ROC-AUC, EER, Precision, Recall, F1, False Alarms/hr, and per-frame latency calculation.

## 4. Security, Privacy & Ethics
- **No Facial Recognition**: The system detects person bounding boxes only and never extracts facial embeddings.
- **No Persistent Identity Tracking**: ByteTrack track IDs exist strictly within a single video processing run.
- **ROI Masking & Retention**: Camera-level ROI polygons mask out non-monitored areas before inference, and automated retention cleanup purges expired footage.
