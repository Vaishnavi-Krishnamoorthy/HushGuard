# HushGuard AI – Model Performance Report

## 1. Model Architecture & Training Configuration

- **Architecture:** `AcousticDistressCNN` (Dual-branch 2D Residual CNN over 64-bin Log-Mel Spectrogram `(1, 64, 126)` and 40-coeff MFCC + Δ + Δ² `(3, 40, 126)`)
- **Parameters:** `1,324,429` trainable parameters
- **Model Version:** `1.0.0`
- **Training Regime:**
  - Optimizer: `AdamW` (`lr=1.5e-3`, `weight_decay=2e-4`)
  - Scheduler: `CosineAnnealingLR` (`T_max=35`, `eta_min=1e-5`)
  - Loss: Inverse-sqrt class-weighted `CrossEntropyLoss` with `label_smoothing=0.05`
  - Regularization: SpecAugment time/frequency masking + Gaussian feature noise + 2D spatial & head dropout
  - Early Stopping: Patience `8` on validation Macro-F1; stopped at **Epoch 31**, best checkpoint saved at **Epoch 23**

## 2. Aggregate Evaluation Metrics

| Split | Samples | Accuracy | Macro-F1 | Weighted-F1 | Loss |
| :--- | ---: | ---: | ---: | ---: | ---: |
| **Train (best epoch 23)** | 4,825 | 0.9436 | — | — | 0.5384 |
| **Validation (epoch 23)** | 987 | **0.7791** | **0.7747** | **0.7803** | 0.9931 |
| **Held-Out Test** | 2,228 | **0.6041** | **0.6192** | **0.5935** | 1.7137 |

> Note: The validation-to-test gap reflects domain shift into the official FSD50K `eval` split (strictly unseen Freesound contributors, recording equipment, and acoustic environments) vs. FSD50K `dev` clips.

## 3. Held-Out Test Per-Class Metrics (`n = 2,228`)

| Class | Precision | Recall | F1-Score | Support |
| :--- | ---: | ---: | ---: | ---: |
| `agitated_speech` | 0.7237 | 1.0000 | 0.8397 | 55 |
| `silence` | 0.6569 | 1.0000 | 0.7930 | 90 |
| `glass_breaking` | 0.7111 | 0.7619 | 0.7356 | 126 |
| `screaming` | 0.6604 | 0.7192 | 0.6885 | 146 |
| `laughing` | 0.6857 | 0.6261 | 0.6545 | 230 |
| `whispering` | 0.8116 | 0.4912 | 0.6120 | 114 |
| `door_slamming` | 0.6211 | 0.5732 | 0.5962 | 246 |
| `background_noise` | 0.4806 | 0.7678 | 0.5912 | 323 |
| `vehicle_noise` | 0.5178 | 0.6250 | 0.5664 | 256 |
| `crying` | 0.5676 | 0.5455 | 0.5563 | 77 |
| `shouting` | 0.5877 | 0.4653 | 0.5194 | 144 |
| `normal_speech` | 0.7236 | 0.3836 | 0.5014 | 232 |
| `sharp_impacts` | 0.6709 | 0.2804 | 0.3955 | 189 |

### Key Error & Confusion Observations

1. **Strong high-severity distress recall:** `screaming` achieves `0.7192` recall (`0.6885` F1), `glass_breaking` achieves `0.7619` recall (`0.7356` F1), `agitated_speech` achieves `1.0000` recall (`0.8397` F1), and `silence` achieves `1.0000` recall (`0.7930` F1).
2. **Primary confusion pairs on unseen FSD50K `eval` clips:**
   - `sharp_impacts` (53 correct) is frequently confused with `door_slamming` (43) and `background_noise` (49), which is acoustically expected because short knocks/thuds share transient impulse envelopes with door slams.
   - `normal_speech` in FSD50K `eval` often contains ambient background sound, causing 44 test windows to predict `background_noise` and 18 low-energy pauses to predict `silence`.
   - `vehicle_noise` (160 correct) and `background_noise` (248 correct) overlap across broadband outdoor road/wind recordings (66 `vehicle_noise` predicted as `background_noise`, 48 `background_noise` predicted as `vehicle_noise`).
   - `shouting` vs. `screaming`: 15 `shouting` windows predicted as `screaming` and 17 `screaming` windows predicted as `shouting`, reflecting continuous vocal-strain boundaries.

## 4. ONNX Export & Numerical Parity

- **Exported Artifact:** `models/hushguard_cnn.onnx` (`5,304,536` bytes, opset 18, dynamic batch axis)
- **Parity Check (`scripts/evaluate_model.py` on 256 held-out test samples):**
  - Max absolute logit difference (`PyTorch` vs. `ONNX Runtime`): `3.81e-06`
  - Top-1 prediction agreement: **`1.0000` (100%)**
  - Full test set accuracy (`n = 2,228`): PyTorch `0.6041` == ONNX Runtime `0.6041`

## 5. False-Positive Prevention Behavior

Because raw single-window audio classifiers inevitably make single-frame errors in noisy environments, the `RiskAssessmentEngine` (`DETECT → VERIFY → ASSESS → ALERT`) enforces:
- No single isolated `shouting`, `laughing`, `door_slamming`, `sharp_impacts`, or `crying` window can trigger an emergency alert (`should_alert=False`).
- Contextual laughter suppression attenuates prior shouting/impact scores.
- High ambient noise floors apply explicit attenuation.
- Hysteresis smoothing prevents rapid alert flickering across boundary frames.

These rules are heuristics tested against unit scenarios; they do not make the classifier or complete product emergency-grade. The measured held-out result is 60.41% accuracy and 0.6192 macro-F1 on the documented test set. Do not claim guaranteed detection, zero false alarms, or suitability as the sole emergency decision-maker.
