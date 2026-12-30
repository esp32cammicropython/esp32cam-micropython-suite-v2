# Hardware support and GPIO safety

## Verified baseline

The intended reference target is the AI-Thinker ESP32-CAM with a compatible
ESP32 MicroPython firmware build containing the upstream `camera` API (and
`acamera` only when that optional module is included). The firmware is a
compiled dependency; the application, services, and device-side logic in this
repository are MicroPython. A board profile alone does not make a different
camera module supported: camera pin mappings must be compiled into or accepted
by the installed driver and then verified on real hardware.

The ESP32-CAM-MB is a USB/serial programming adapter for an ESP32-CAM module,
not a separate camera pinout. M5Stack Timer Camera and ESP-EYE profiles are
experimental metadata only in this release; they are not claimed as tested
runtime targets.

## AI-Thinker GPIO cautions

GPIO use depends on SD mode, PSRAM, boot strapping, board revision, and attached
peripherals. The old generic `available_gpios` list was unsafe and has been
removed for the AI-Thinker profile. Treat these as constraints, not as a
promise that every remaining pin is free:

- GPIO 0, 5, 18, 19, 21, 22, 23, 25, 26, 27, 32, 34, 35, 36, 39 are used by
  the common camera wiring (input-only pins cannot drive outputs).
- GPIO 4 is the white flash LED; GPIO 2, 14, 15, 13 and 12 can be involved in
  SD wiring or boot-strapping depending on SD mode and board configuration.
- GPIO 12 is a boot strap pin. An attached circuit can prevent booting.
- GPIO 13 is ADC2 and conflicts with Wi-Fi ADC use; it is also commonly part
  of the SD data bus. Do not assume it is a safe battery ADC input.
- GPIO 16/17 may be reserved by PSRAM on common ESP32 modules.
- GPIO 1/3 are UART pins and may be needed for flashing and diagnostics.

For battery measurement, use a board-specific documented ADC input and
voltage-divider calibration. Many ESP32-CAM boards have no battery measurement
circuit at all. For ultrasonic sensors, never connect a 5 V Echo output
directly to an ESP32 input; use a suitable level shifter or divider and verify
pin/boot constraints first.

The default battery ADC and tank-monitor trigger/echo pins are now unset. Set
them only after checking the exact board schematic and attached hardware.

The settings shortcut reads GPIO 0 for three seconds at start-up, before the
camera uses that pin as its clock. Grounding it *during* reset enters the
bootloader instead, so connect it after pressing RST.

## Doorbell button

IO13 to GND is the default on USB power. It is free while the SD card runs in
1-bit mode, which is how this suite mounts it. In battery mode set "Button pin"
to 13 and add a 10 kohm pull-up to 3V3. See `docs/wiring-doorbell.svg`.

## Tested boards

Add a row only after running the checklist in KNOWN_ISSUES.md.

| Board | Camera sensor | Firmware | What was tested | By |
|---|---|---|---|---|
| | | | | |

## Adding a board

A board is considered supported only after all of the following are available:

1. Exact board/revision and schematic.
2. Compatible MicroPython camera firmware build and documented driver pin
   configuration.
3. Camera capture, LED, SD, Wi-Fi, and reset/boot tests on physical hardware.
4. GPIO reservation table, including strapping, PSRAM, SD, UART, and
   input-only constraints.
5. Power/battery circuitry documentation and calibrated ADC readings where
   applicable.

Do not infer PSRAM from flash capacity. Runtime auto-detection is not reliable
for identifying camera pinouts; select an explicit, tested board profile.
