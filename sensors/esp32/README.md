# Little Me — Waveshare ESP32-S3-Touch-LCD-1.85B

Target hardware is **only** the ESP32-S3-Touch-LCD-1.85B (ESP32-S3R8,
16 MB flash, 8 MB octal PSRAM). The active firmware uses Waveshare's official
ESP-IDF 5.5.4 BSP for the 360×360 ST77916 QSPI LCD, CST816S touch and ES7210
dual microphones. The previous C6 sources are retained outside the active
component path in `legacy_c6_components/` and are not compiled.

## Configure and run

1. Copy `main/device_display_config.example.h` to
   `main/device_display_config.h`, then set 2.4 GHz Wi-Fi credentials and the
   LAN URL printed by `start_device_display.ps1`.
2. In an ESP-IDF 5.5.4 shell:

   ```powershell
   cd sensors\esp32
   idf.py set-target esp32s3
   idf.py build
   idf.py -p COM5 flash monitor
   ```

3. From the repository root run:

   ```powershell
   .\start_device_display.ps1 -ComPort COM5 -Fps 5 -DeviceMode historical
   ```

Use the homepage or Studio **Mirror on device** button to change the source.
The browser renders a 360×360 JPEG and uploads only when state/animation
changes. The firmware polls with ETags, keeps the last frame on failure, uses
PSRAM for the JPEG buffer, reconnects Wi-Fi, and posts measured device metrics
to `outputs/device_metrics_esp32.csv`. PC encoding/frame metrics are written to
`outputs/device_metrics_pc.csv`.

Microphone acquisition remains 16 kHz, signed PCM16, two channel. Feature mode
prints `DBONSAI_JSON` records for the existing Random Forest pipeline. Explicit
`PCM_START` experiment mode streams MIC1 through the bounded ring buffer.

Official board facts and pins are defined in the vendored Waveshare BSP under
`components/esp32_s3_touch_lcd_1_85B`; do not substitute C6 assignments.
