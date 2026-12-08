# AI Engine Security and Safety

## Standalone API authentication

The standalone FastAPI service requires a bearer credential on every route, including `/health`. OpenAPI, Swagger UI, and ReDoc are disabled by default. Configure `HUSHGUARD_AI_API_TOKENS` as a JSON object mapping authenticated owner identifiers to unique random bearer tokens. Each token must contain at least 32 characters. The owner is derived from the validated token; clients cannot select or override it.

Example shape only (replace both values through a deployment secret manager; do not commit real credentials):

```powershell
$env:HUSHGUARD_AI_API_TOKENS = '{"user-uuid":"replace-with-a-random-secret-of-at-least-32-characters"}'
```

Generate a token with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Issue a different token to each principal, rotate tokens when access changes, and never log authorization headers. A shared token intentionally creates one shared owner and is unsuitable for a multi-user deployment. A trusted gateway should map the application's authenticated user to that user's AI Engine credential.

The API must run behind TLS when traffic leaves loopback. Keep it on a private service network; do not expose the development server directly to the public internet. The outgoing backend credential used by `BackendEmergencyClient` is separate from these incoming API credentials.

## Request and session limits

- Maximum HTTP request body: 12 MiB. Bodies are spooled to disk after 1 MiB while the cap is enforced.
- Waveform requests: 160 to 480,000 finite float samples, at most 5 seconds, 8–96 kHz, normalized to `[-1, 1]`.
- Audio uploads: 10 MiB, at most 10 seconds, 8–96 kHz, mono or stereo. The service checks container metadata before decoding and does not first copy the entire upload into a Python bytes object.
- Sessions are keyed by authenticated owner and session ID, capped at 16 active sessions per owner and 128 per service process, and expire after 30 minutes idle. Stream chunks are limited to 5 seconds and the sliding buffer retains less than one analysis window after each accepted chunk.
- Client timestamps are checked against a 30-second skew window; risk evaluation uses server receive time. Future-dated evidence is rejected by the risk engine.

Treat these as safe defaults, not a substitute for upstream connection, request-rate, and concurrency limits. Monitor the private service and configure reverse-proxy limits consistent with these values.

## Model integrity

At startup the classifier checks the exact 13-label order, the model version, the SHA-256 of the selected model artifact, and the ONNX input/output signature. The PyTorch checkpoint uses `weights_only=True`; ONNX Runtime is restricted to the CPU execution provider. Update `models/model_manifest.json` only alongside a reviewed model export, label-order verification, real held-out evaluation, and PyTorch/ONNX parity verification. The manifest detects mismatched or corrupted packaged files; source-control and release-signing controls are still needed to protect the manifest itself.

## Risk assessment safeguards and limitations

Risk confirmation groups distress windows into acoustic episodes. Overlapping or adjacent windows remain one episode regardless of sample-interval overlap. A new episode requires a full near-silent window with no VAD activity after the active episode began, followed by distress evidence whose start is at or after the quiet interval's end and whose end is later than that boundary. A window overlapping the quiet interval, a class change, or a non-overlapping window by itself cannot start a new episode. This conservative boundary rule may delay confirmation when audio never becomes quiet; it reduces repeated-window false positives but does not guarantee event identity or alert correctness. Future timestamps cannot keep risk history alive.

The reported held-out result is 60.41% accuracy and 0.6192 macro-F1 over the documented test set. The model has notable class and domain limitations and is **not validated as emergency-grade**. It is not a substitute for emergency services, human judgment, or a tested end-to-end safety process. Do not claim guaranteed detection or absence of false alarms.

## Dataset licensing and provenance

The pipeline pins source revisions, fetches ESC-50 from an immutable commit URL and verifies its archive SHA-256 plus extracted file hashes, checks the RAVDESS archive against its pinned SHA-256, verifies FSD50K commit/object identities, and rejects stale or damaged dataset caches. Its local FSD50K `curated_index.csv` preserves the selected clip IDs, licenses, uploader/title metadata, source revision, and content SHA-256. Keep that provenance with any training run and conduct a rights review before distributing weights. The checkpoint uses mixed-license FSD50K clips, RAVDESS CC BY-NC-SA material, and the full ESC-50 set under CC BY-NC terms. Commercial redistribution rights for the resulting model have not been established.
