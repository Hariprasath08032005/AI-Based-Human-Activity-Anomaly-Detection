# Surveillance Anomaly Detection Datasets

This platform uses open-source datasets for training and benchmarking unsupervised human activity anomaly detection models. Large dataset archives are excluded from version control.

## Supported Public Benchmarks

### 1. UCSD Pedestrian Dataset (Ped1 & Ped2)
- **Source**: http://www.svcl.ucsd.edu/projects/anomaly/dataset.htm
- **Description**: Stationary overhead walkway cameras. Normal footage contains walking pedestrians only; anomalies include cyclists, skaters, wheelchairs, and small carts.
- **License & Limitations**: Research/academic use only. Grayscale low-resolution frames (`158x238` / `240x360`), single fixed viewpoint per split.

### 2. CUHK Avenue Dataset
- **Source**: http://www.cse.cuhk.edu.hk/leojia/projects/detectabnormal/dataset.html
- **Description**: 16 training (normal) and 21 testing videos captured at a campus avenue (`640x360`). Anomalies include running, loitering, throwing objects, and walking in unusual directions.
- **License & Limitations**: Academic research use. Includes slight camera jitter in some test clips.

### 3. ShanghaiTech Campus Dataset
- **Source**: https://svip-lab.github.io/dataset/campus_dataset.html
- **Description**: Multi-scene benchmark covering 13 different campus scenes with varying lighting and camera angles (330 training normal videos, 107 testing videos).
- **License & Limitations**: Academic research use. Multi-scene diversity makes per-scene or scene-conditioned calibration important.

### 4. UCF-Crime (Optional Weakly-Supervised Module Only)
- **Source**: https://www.crcv.ucf.edu/projects/real-world/
- **Usage Policy**: Used **only** if enabling the optional weakly-supervised event classifier (`ai_engine/models/event_classifier.py`). Never used for unsupervised autoencoder training and never fabricated from reconstruction error alone.
- **License & Limitations**: Research use; real-world YouTube surveillance clips with varying quality and camera motion.

## Directory Layout

Place downloaded datasets under `data/datasets/<dataset_name>/`:
```
data/datasets/
├── ucsd_ped2/
│   ├── Train/
│   └── Test/
├── cuhk_avenue/
│   ├── training_videos/
│   └── testing_videos/
└── shanghaitech/
```

## Quick Local Sample Dataset (Included Generator)

To run end-to-end training and benchmarking immediately without downloading multi-gigabyte archives:

```bash
python training/generate_sample_video.py
python training/train_autoencoder.py
python training/evaluate_benchmark.py
```
