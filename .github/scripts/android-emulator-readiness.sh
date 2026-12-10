#!/usr/bin/env bash
set -euo pipefail

adb wait-for-device

boot_ready=false
for attempt in $(seq 1 60); do
  boot_status="$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r' || true)"
  if [ "$boot_status" = "1" ]; then
    boot_ready=true
    break
  fi
  sleep 2
done

if [ "$boot_ready" != "true" ]; then
  echo "::error::Android emulator did not finish booting within 120 seconds."
  adb shell getprop sys.boot_completed || true
  exit 1
fi
echo "Android emulator boot completed."

package_ready=false
for attempt in $(seq 1 30); do
  package_service="$(adb shell service check package 2>&1 | tr -d '\r' || true)"
  package_output="$(adb shell cmd package list packages 2>&1 | tr -d '\r' || true)"
  if printf '%s\n' "$package_service" | grep -Fq "Service package: found" && \
     printf '%s\n' "$package_output" | grep -Fq "package:"; then
    package_ready=true
    break
  fi
  sleep 2
done

if [ "$package_ready" != "true" ]; then
  echo "::error::Android package manager did not become available after boot."
  adb shell service check package || true
  adb shell cmd package list packages || true
  exit 1
fi
echo "Android package manager is available."

./gradlew connectedDebugAndroidTest
