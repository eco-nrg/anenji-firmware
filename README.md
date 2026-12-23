# ANENJI stand firmware releases

This public repository contains only versioned firmware binaries for the ESP32 telemetry stand. It is the updater's read-only download source.

## Publish a new version

1. Add the compiled application binary at a new immutable path such as `v1.0.1/firmware.bin`.
2. Calculate its SHA-256 digest.
3. Update `latest.json` with the model, version, relative binary path, fixed flash offset `0x10000`, and SHA-256.
4. Commit and push. The Windows updater fetches `latest.json` over HTTPS, verifies the model, offset, and digest, then writes the binary to the ESP32.

Never replace a binary in an existing version folder. Keep earlier folders for rollback/reference. Do not publish bootloader or partition-table images here: the updater writes the application only and must preserve the stand's LittleFS log.

## Current image

`v1.0.0/firmware.bin` is the ESP32 application for the ANENJI ANJ-6200W-48V-W telemetry stand. It is written at flash address `0x10000` on the existing ESP32 partition layout.
