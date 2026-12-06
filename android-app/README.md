# HushGuard Android

Native Kotlin Android client using Jetpack Compose, Material 3, MVVM, Retrofit/OkHttp, Room with SQLCipher, Firebase Cloud Messaging, Fused Location Provider, Android `AudioRecord`, and ONNX Runtime Mobile.

## Architecture

- `ui/`: Compose screens and a coroutine-backed `HushGuardViewModel` for onboarding, auth, protection, SOS, contacts, location, history, profile, privacy, settings, and notifications.
- `data/api/`: backend DTOs, Retrofit API, JWT refresh authenticator, and typed error handling.
- `data/repository/`: backend synchronization, session token handling, and offline contact/emergency cache.
- `data/local/`: encrypted Room database for session metadata, contact/history cache, and settings.
- `data/security/`: Android Keystore AES-GCM storage for access/refresh tokens and SQLCipher passphrase.
- `ai/` and `service/`: 16 kHz PCM capture, Python-pipeline feature port, bundled ONNX inference, risk policy, and transparent microphone/location foreground services.

## Setup

1. Open `android-app/` in Android Studio (JDK 17, Android SDK Platform 36, Gradle wrapper 8.13).
2. Start the FastAPI backend. The debug default targets `http://10.0.2.2:8000/` for the Android emulator. For a device or another backend, set `hushguardApiBaseUrl` in `~/.gradle/gradle.properties`, for example `hushguardApiBaseUrl=https://api.example.test/`. Release builds require HTTPS.
3. To enable push notifications, provide a Firebase project `google-services.json` in `app/` and configure the matching Android app in Firebase. This file is ignored by Git. Without Firebase configuration, push-token registration is skipped.
4. Build with `./gradlew assembleDebug` (Windows: `gradlew.bat assembleDebug`). Run JVM unit tests with `./gradlew testDebugUnitTest`. Instrumented ONNX testing requires a connected Android device or emulator and `./gradlew connectedDebugAndroidTest`.

## Model and audio

`app/src/main/assets/hushguard_cnn.onnx` is the existing AI branch model. It consumes `mel_spec [1,1,64,126]` and `mfcc [1,3,40,126]`, with 16 kHz mono audio and the documented 13-label order. The Kotlin feature extractor ports the AI branch's spectral gate, RMS normalization, pre-emphasis, Slaney Mel filters, MFCC/deltas, and VAD checks. Audio windows are analyzed on-device and are not saved or uploaded. Only a qualifying risk assessment is sent to the backend.

The model's reported held-out accuracy is 60.41%; predictions are uncertain. A single event is suppressed, multi-window risk combines events over time, and a visible 15-second verification notification lets the user cancel or send. This app is not a substitute for emergency services.

## Permissions and privacy

Microphone monitoring begins only after an explicit in-app consent and Android microphone/notification permission. It runs in a persistent foreground service and provides a stop action. Location is uploaded only with Android location permission and backend `LIVE_LOCATION` consent. Event-scoped background sharing requires an active event, selected verified contact(s), and a visible location foreground service. Local DB pages are encrypted with SQLCipher; session tokens use an AES-GCM key held by Android Keystore. Network cleartext is disabled in release builds; only the debug network config permits emulator loopback.

## Screenshots

Captured from the API 36 Android emulator after launching the built debug app:

![HushGuard onboarding](screenshots/onboarding.png)

![HushGuard registration](screenshots/registration.png)

## Known limitations

- Backend service and HTTPS endpoint must be available; this client does not synthesize API data or emergency delivery results.
- Email/SMS delivery depends on backend provider configuration and verified contact channels. The app does not automatically contact police or emergency dispatch.
- Firebase push registration requires `google-services.json`; without it, push delivery is unavailable.
- No physical-device/emulator screenshots or end-to-end permission/service results are included unless verified on a device. Real-device audio quality, battery use, OEM background restrictions, location accuracy, and emergency delivery still need field testing.
- Runtime activation of a background location share is constrained by Android foreground-service and permission rules. Users can stop an active share from the persistent notification or app.
