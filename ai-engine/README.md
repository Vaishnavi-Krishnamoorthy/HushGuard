# HushGuard AI Acoustic Distress Detection Engine

Real-time and windowed acoustic distress detection engine for the HushGuard personal safety platform. Implements signal preprocessing, spectral-gating noise reduction, voice/acoustic activity detection (VAD), Log-Mel and MFCC feature extraction, a dual-branch PyTorch Residual CNN classifier exported to ONNX Runtime, a 4-stage false-positive prevention risk engine (`DETECT -> VERIFY -> ASSESS -> ALERT`), and a FastAPI integration layer compatible with the HushGuard backend.

## Architecture Overview

```text
Audio Stream / WAV Window (16 kHz mono, 2.0s window / 0.5s hop)
  │
  ├──► Preprocessing (DC removal, spectral-gating denoising, bounded RMS normalization)
  ├──► VAD (adaptive frame energy, zero-crossing rate, spectral flatness, crest factor)
  ├──► Feature Extraction (64-bin Log-Mel Spectrogram + 40-coeff MFCC/Δ/Δ²)
  │
  ├──► Dual-Branch 2D Residual CNN (PyTorch checkpoint & ONNX Runtime)
  │      └─► 13-class probability distribution
  │
  └──► False-Positive Prevention Engine (DETECT → VERIFY → ASSESS → ALERT)
         ├─ Confidence thresholds & ambient noise-floor attenuation
         ├─ Single-event suppression (isolated shout/laugh/door slam/impact/crying != emergency)
         ├─ Temporal horizon buffer & dangerous event-combination scoring
         ├─ Hysteresis smoothing & interpretable reason codes
         └─► Structured JSON + Backend /api/v1/emergencies client
```

## Supported Acoustic Classes (13)

| Class | Category | Emergency Role |
| :--- | :--- | :--- |
| `normal_speech` | Benign speech | Contextual counter-evidence |
| `whispering` | Quiet/guarded speech | Low-severity cue; requires context/repetition |
| `shouting` | Elevated vocalization | Distress candidate; single shout suppressed |
| `screaming` | High-arousal distress | High-severity distress cue |
| `crying` | Sobbing / crying | Distress cue; single crying event suppressed |
| `agitated_speech` | Angry / fearful speech | Distress candidate; escalates with repetition/combos |
| `laughing` | Benign vocalization | Contextual suppression counter-evidence |
| `sharp_impacts` | Thuds / knocks / impacts | Moderate cue; single impact suppressed |
| `door_slamming` | Door slam | Moderate cue; single slam suppressed |
| `glass_breaking` | Glass shatter | High-severity cue; escalates with vocal distress |
| `background_noise` | Ambient rain/wind/chatter | Noise floor baseline |
| `vehicle_noise` | Engine / traffic / horn | Benign ambient baseline |
| `silence` | Quiet / room-tone floor | Baseline non-event |

## Setup & Installation

> **Windows Smart App Control note:** On Windows environments with Application Control (ISG) enabled, pin `torch==2.6.0` and `numba==0.61.2` (`llvmlite==0.44.0`) as specified in `requirements.txt` so native DLLs load cleanly without policy blocks.

```powershell
cd ai-engine
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Execution Instructions

### 1. Prepare Legitimate Datasets

Downloads ESC-50, RAVDESS, and curated FSD50K clips, builds speaker/fold/recording-disjoint train/val/test splits, and extracts Log-Mel + MFCC features:

```powershell
.\.venv\Scripts\python.exe scripts/prepare_datasets.py
```

### 2. Train Model, Evaluate & Export ONNX

```powershell
.\.venv\Scripts\python.exe scripts/train_model.py --epochs 45 --batch-size 48
```

Artifacts produced in `ai-engine/models/`:
- `best_model.pt` — PyTorch checkpoint selected by validation Macro-F1
- `hushguard_cnn.onnx` — Verified ONNX opset-18 graph
- `training_metrics.json` — Real validation & held-out test accuracy, F1, per-class metrics, and confusion matrix
- `onnx_verification.json` — PyTorch vs. ONNX Runtime numerical parity check
- `labels.json` — Ordered class labels and `model_version`

### 3. Run Streaming Inference on an Audio File

```powershell
.\.venv\Scripts\python.exe scripts/run_inference.py path/to/audio.wav --backend onnx
```

### 4. Start the AI Microservice

Configure a unique bearer token for each authenticated owner. Keep real credentials in a secret manager or process environment; never commit them to Git.

```powershell
$env:PYTHONPATH = "src"
$env:HUSHGUARD_AI_API_TOKENS = '{"user-uuid":"replace-with-a-random-secret-of-at-least-32-characters"}'
.\.venv\Scripts\uvicorn.exe hushguard_ai.integration.api:create_app --factory --host 127.0.0.1 --port 8001
```

Send `Authorization: Bearer <owner-token>` with every service request. Keep the API on a private network behind TLS and a trusted identity gateway when it serves multiple users. See [Security and Safety](docs/security.md).

### 5. Run Automated Tests

```powershell
.\.venv\Scripts\python.exe -m pytest tests -v
```

## Documentation

- [Dataset Documentation](docs/dataset-documentation.md)
- [Model Performance](docs/model-performance.md)
- [Backend AI Integration](docs/ai-integration.md)
- [Security and Safety](docs/security.md)
