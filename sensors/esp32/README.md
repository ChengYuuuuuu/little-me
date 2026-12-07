# Digital Bonsai ESP32-C6 audio firmware

Target: **Waveshare ESP32-C6-Touch-AMOLED-2.16**, ESP-IDF v5.5.2, target `esp32c6`.
This is not compatible with ESP32-S3-LCD-1.85.

The firmware captures 16 kHz, stereo, signed 16-bit ES7210 samples in 100 ms windows.
It emits RMS, peak, measured-range-normalized intensity, adjacent-window variation and a
sudden-event flag. Thresholds are compile-time constants in `main/main.cpp`; they are
artistic/sensing calibration choices and require tuning in the actual installation.
Feature Mode remains the power-on default and records no raw audio. PCM Experiment
Mode is available only after an explicit `PCM_START` command from the local receiver;
it streams one verified interleaved input slot as mono and never uploads audio.

## PCM experiment mode

The experimental stream is 16,000 Hz, signed 16-bit little-endian mono. The ES7210
and I2S interface remain two-channel; firmware selects input channel zero rather than
averaging microphones. A 16 KiB bounded ring buffer decouples capture and USB output.
Packets include session/sequence/sample indices, device uptime and CRC32. Buffer loss
is reported and makes the host recording invalid.

From the repository root, after flashing the new firmware and closing ESP-IDF Monitor:

```powershell
.\.venv\Scripts\python.exe -m sensors.pcm_receiver --port COM5 --duration 30 --batch pilot
.\.venv\Scripts\python.exe -m sensors.acoustic_collector
```

The GUI uses a silent visual countdown. Raw WAV data stays under `data/acoustic/` and
is git-ignored. Do not begin formal collection until the 30-second, 10-minute and
five-class pilot gates have been completed and reviewed.

## VS Code / ESP-IDF v5.5.2 setup

The Espressif extension 2.2.0 is installed on this computer, but `idf.py` is not on the
current shell PATH and an ESP-IDF v5.5.2 toolchain could not be verified from this
workspace. In VS Code:

1. Install ESP-IDF v5.5.2 with Espressif Installation Manager if it is not already
   installed. Include the USB/JTAG driver.
2. Press `Ctrl+Shift+P` → **ESP-IDF: Select Current ESP-IDF Version** → choose v5.5.2.
3. Use **File → Open Folder** and select `sensors/esp32` (not the repository root).
4. Run **ESP-IDF: Set Espressif Device Target**, select `esp32c6`.
5. Run **ESP-IDF: SDK Configuration editor** and confirm flash size 16 MB and USB
   Serial/JTAG console.
6. Run **ESP-IDF: Build your project**. The Component Manager will fetch
   `espressif/esp_codec_dev ~1.4.0` declared by the vendored licensed component.

Equivalent commands in an ESP-IDF v5.5.2 terminal:

```powershell
cd sensors\esp32
idf.py set-target esp32c6
idf.py build
```

## Physical flash and monitor checkpoint

Physical access is required from here:

1. Connect the board directly by a data-capable USB-C cable.
2. In Device Manager → **Ports (COM & LPT)**, note the new COM port. If absent, hold
   BOOT, tap/reset power, then release BOOT; also check the Espressif USB driver.
3. In VS Code's bottom status bar choose the port, or run **ESP-IDF: Select Port to Use**.
4. Run **ESP-IDF: Flash your project**, then **ESP-IDF: Monitor your device**.
5. Expected diagnostic line:
   `ES7210 capture started: 16000 Hz, 2 channels, 100 ms windows`.
6. Expected machine-readable lines begin exactly with `DBONSAI_JSON:`. Clap or speak
   near each microphone: `rms` and `peak` should rise, and sufficiently sharp changes
   should set `event` to `true`.

Do not claim microphone success if codec initialization fails, values remain fixed, or
only fabricated/test input has been observed. Exit the monitor with `Ctrl+]`.

## Windows receiver

From the repository root, the simplest command is:

```powershell
.\start_audio_collection.ps1
```

The launcher uses the project virtual environment and auto-detects an Espressif port.
Pass `-Port COM5` only when needed. The receiver shows a short live line, rescans and
reconnects after disconnects, adds a UTC reception timestamp, and initializes/inserts
the dedicated `audio_features` table in the project-root `data/bonsai.db` regardless
of the launch directory. It ignores normal ESP-IDF logs because telemetry has the
`DBONSAI_JSON:` prefix. Stop with `Ctrl+C`. ESP-IDF Monitor must be stopped first so
it does not retain exclusive ownership of the COM port.
