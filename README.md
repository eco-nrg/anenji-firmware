# ANENJI stand firmware releases

This public repository contains versioned firmware binaries and the Windows updater for the ESP32 telemetry stand. The updater downloads the current firmware from `latest.json` when the user clicks its update button.

## Download and use the Windows updater

1. Download `ANENJI-Windows-Updater.zip` from the [RS-232 updater release](https://github.com/eco-nrg/anenji-firmware/releases/tag/rs232-6200-v1.0.2).
2. Extract the ZIP and open `INSTRUCTIONS-RU.md`.
3. Connect the ESP32 to the Windows computer by USB and start `ANENJI-Updater.exe`.
4. Choose the ESP32's COM port, click **Обновить прошивку**, and wait for the success message.

The RS-485 11 kW kit is in the [separate branch](https://github.com/eco-nrg/anenji-firmware/tree/anenji-rs485-11kw/rs485-11kw).

The ZIP also contains `firmware.bin` for manual flashing and a separate Arduino IDE guide. Install the USB serial driver first if Windows does not show a COM port.

## Publish a new version

1. Add the compiled application binary at a new immutable path such as `v1.0.2/firmware.bin`.
2. Calculate its SHA-256 digest.
3. Update `latest.json` with the model, version, relative binary path, fixed flash offset `0x10000`, and SHA-256.
4. Commit and push. The Windows updater fetches `latest.json` over HTTPS, verifies the model, offset, and digest, then writes the binary to the ESP32.

Never replace a binary in an existing version folder. Keep earlier folders for rollback/reference. Do not publish bootloader or partition-table images here: the updater writes the application only and must preserve the stand's LittleFS log.

## Current image

`v1.0.2/firmware.bin` is the current ESP32 application for the ANENJI ANJ-6200W-48V-W telemetry stand. It is written at flash address `0x10000` on the existing ESP32 partition layout.
