# Model Evaluation Report

## Overview
- **Model Checkpoint**: `conv_autoencoder_baseline.pt`
- **Inference Mode**: `trained`
- **Person Detector Backend**: `yolov8`
- **Evaluation Footage**: `anomaly_test.mp4` (70 sampled frames, 26 anomalous ground-truth frames)

## Quantitative Metrics

| Metric | Value |
| --- | ---: |
| **Frame-level ROC-AUC** | 0.9808 |
| **Equal Error Rate (EER)** | 0.0420 |
| **Precision** | 0.9615 |
| **Recall** | 0.9615 |
| **F1-Score** | 0.9615 |
| **False Alarms per Hour** | 514.29 |
| **Average Frame Latency (ms)** | 661.60 ms |
| **Threshold Used** | 0.6500 |
| **Incidents Generated** | 1 |

## Notes & Scope
- Metrics above are measured on the synthetic benchmark clip (`anomaly_test.mp4`).
- Public academic datasets (UCSD Ped1/Ped2, CUHK Avenue, ShanghaiTech Campus) are supported via `ai_engine/dataset.py` and documented in `data/datasets/README.md`.
- Do not extrapolate sub-second latency or cross-scene generalization beyond evaluated hardware and scenes.
