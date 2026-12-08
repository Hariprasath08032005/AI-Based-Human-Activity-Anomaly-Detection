# Final Project Presentation Outline (Slide Deck Guide)

## Slide 1 — Title & Motivation
- **Title**: AI-Based Human Activity Anomaly Detection (SentinelAI)
- **Problem**: Manual CCTV monitoring suffers from operator fatigue; rule-based systems fail on unseen abnormal events.
- **Solution**: Learn normal scene activity via unsupervised deep learning and flag sustained deviations automatically.

## Slide 2 — Objectives & Ethical Boundaries
- Detect unusual human behavior (sprinting, sudden commotion, restricted-zone intrusion, loitering) without enumerating every anomaly class.
- **Privacy First**: Zero facial recognition, zero persistent identity tracking, ROI masking, configurable data retention, human-in-the-loop review.

## Slide 3 — System Architecture
- **Frontend**: React 18, TypeScript, Material UI (dark SOC theme), Chart.js, WebSockets.
- **Backend**: FastAPI, SQLAlchemy, PostgreSQL (11 tables), Alembic, Celery + Redis, Local/S3 storage.
- **AI Engine**: YOLOv8 + ByteTrack + Farneback Optical Flow + PyTorch ConvAutoencoder + ONNX Runtime.

## Slide 4 — Computer Vision & Unsupervised Modeling Pipeline
1. Frame sampling & ROI polygon masking (`OpenCV`)
2. Person detection (`YOLOv8`, offline `MOG2/HOG` fallback)
3. Ephemeral tracking (`ByteTrack` two-stage IoU association)
4. Spatiotemporal feature extraction (kinematics + Farneback optical flow + optional `YOLOv8-Pose`)
5. Reconstruction error scoring (`ConvAutoencoder` trained solely on normal footage)
6. Adaptive thresholding (MAD), EMA smoothing, minimum duration filtering, clip extraction.

## Slide 5 — Database & Security Design
- 11 normalized PostgreSQL tables (`users`, `roles`, `audit_logs`, `cameras`, `videos`, `processing_jobs`, `model_versions`, `anomaly_detections`, `incidents`, `incident_feedback`, `notifications`).
- RBAC (`Admin`, `Security Operator`, `Analyst`), `bcrypt` password hashing, HS256 JWTs, signed/authenticated media access, full audit trail.

## Slide 6 — Quantitative Evaluation & Benchmarks
- Metrics supported: Frame-level ROC-AUC, Equal Error Rate (EER), Precision, Recall, F1-score, False Alarms/hour, and per-frame latency.
- Synthetic walkway benchmark results (`docs/EVALUATION_REPORT.md`):
  - Frame-level AUC: **0.9808** | EER: **0.042** | F1-Score: **0.9615**
  - Average CPU frame latency: **166.08 ms** (ONNX Runtime compatible for GPU/TensorRT acceleration).
- Public dataset support: UCSD Ped1/Ped2, CUHK Avenue, ShanghaiTech Campus (+ optional UCF-Crime classifier module).

## Slide 7 — Live Demo Screenshots / Walkthrough
- SOC Dashboard KPIs & Score Trend
- Video Upload & Async Queue Progress
- Incident Review Clip Player, Operator Feedback & PDF Forensic Report
- Analytics Spatial Heatmap & Admin Audit Governance

## Slide 8 — Limitations & Future Work
- Single-scene autoencoders require recalibration when lighting or camera angles change significantly.
- Future enhancements: ONNX/TensorRT GPU batching for live multi-RTSP streams, ConvLSTM sequence training on CUHK Avenue / ShanghaiTech, and threshold auto-tuning from operator feedback history.
