# Waveshare ESP32-C6-Touch-AMOLED-2.16 hardware map

Status: source-verified research snapshot, 2026-11-08. This document applies only to
**Waveshare ESP32-C6-Touch-AMOLED-2.16**. It must not be reused for ESP32-S3 boards.

## Primary sources

- Waveshare schematic: `ESP32-C6-Touch-AMOLED-2.16-Schematic.pdf`, three pages,
  downloaded from the official Resources and Documents page.
- Official repository commit `b77979b8302e1f94b81a7f18696ce60d7afde94a`, especially
  `02_Example/ESP-IDF-v5.5.3/{01_AXP2101_Test,02_I2C_QMI8658,03_I2C_PCF85063,
  04_SD_Card,07_Audio_Test,09_LVGL_V9_Test}`.
- `07_Audio_Test/main/user_config.h`, `components/ExternLib/codec_board/board_cfg.txt`,
  `components/port_bsp/codec_bsp.{h,cpp}`, and `09_LVGL_V9_Test` display BSP.

Waveshare's web documentation recommends ESP-IDF **v5.5.2**. The current repository
directory is named `ESP-IDF-v5.5.3`, but its `sdkconfig.defaults` states that it was
generated as an ESP-IDF 5.5.2 minimal configuration. This project therefore targets
v5.5.2, matching the documentation and embedded configuration comment.

## Verified signals

| Function | ESP32-C6 GPIO / address | Evidence and constraints |
|---|---:|---|
| Shared I2C SCL | GPIO7 | Every official `user_config.h`; schematic net `ESP32_SCL` |
| Shared I2C SDA | GPIO8 | Every official `user_config.h`; schematic net `ESP32_SDA` |
| ES7210 MCLK | GPIO19 | Audio `user_config.h`, board config, schematic |
| ES7210 BCLK/SCLK | GPIO20 | Same sources |
| ES7210 LRCK/WS | GPIO22 | Same sources |
| ES7210 ADC data to ESP (`din`) | GPIO21 | Same sources; schematic `SDOUT1/TDMOUT` |
| ES7210 I2C address | `0x40` | Schematic address straps and official `codec_bsp.h` |
| ES8311 MCLK | GPIO19 | Shared audio clock |
| ES8311 BCLK/SCLK | GPIO20 | Shared audio clock |
| ES8311 LRCK/WS | GPIO22 | Shared audio word select |
| ES8311 ESP-to-codec data (`dout`) | GPIO23 | Audio board config and schematic `DSDIN` |
| ES8311 I2C address | `0x18` | Official `codec_bsp.h` |
| CO5300 QSPI clock | GPIO0 | Official configuration and schematic LCD connector |
| CO5300 QSPI data 0..3 | GPIO1, GPIO2, GPIO3, GPIO4 | Official configuration and schematic |
| CO5300 chip select | GPIO15 | Schematic and `DisplayPort` default actually used by official main |
| CO5300 reset | GPIO11 | Schematic; controlled/pulled from ALDO3 rail |
| Touch I2C | GPIO7 / GPIO8 | Shared I2C bus |
| Touch interrupt | GPIO5 | Schematic and `DisplayPort` default actually used by official main |
| Touch reset | GPIO11 | Official display BSP; shared with display reset network |
| QMI8658 I2C | GPIO7 / GPIO8, `0x6B` | Schematic and QMI example (`QMI8658_ADDRESS_HIGH`) |
| QMI8658 INT1 | GPIO16 | Schematic |
| QMI8658 INT2 | GPIO17 | Schematic |
| AXP2101 I2C | GPIO7 / GPIO8, `0x34` | Official examples and `AXP2101Constants.h` |
| PCF85063 RTC I2C | GPIO7 / GPIO8 | Schematic and RTC example |
| PCF85063 address | **unverified in checked-in source** | Address macro is supplied by the managed `waveshare/pcf85063a` component at build time |
| PCF85063 interrupt | Net `RTC_INT` | Schematic; no direct ESP32 GPIO connection was verified |
| microSD CLK | GPIO0 | SD example and schematic |
| microSD CMD/MOSI | GPIO1 | SD example and schematic |
| microSD D0/MISO | GPIO2 | SD example and schematic |
| microSD CS/CD-D3 | GPIO6 | SD example and schematic |
| BOOT button | GPIO9, active low | Schematic Key1 |
| PWR button | AXP2101 `PWRON` | Schematic Key2; not a normal ESP GPIO |
| User KEY | GPIO18, active low | Schematic Key3 and board feature description |
| External I2C pads | GPIO7 SCL, GPIO8 SDA | Schematic and rear silkscreen |
| External UART pads | GPIO16 TX, GPIO17 RX | Schematic header/pad labels; these also carry QMI interrupts |
| External USB pads | GPIO12 D-, GPIO13 D+ | Schematic; native USB Serial/JTAG use reserves these |

### Touch-controller naming discrepancy

The product page calls the touch controller **CST9220**, while the official ESP-IDF
examples depend on `waveshare/esp_lcd_touch_cst9217 ^1.0.4` and invoke
`ESP_LCD_TOUCH_IO_I2C_CST9217_CONFIG()`. The managed component source and its address
are not checked into the repository. The electrical pins above are verified, but the
exact controller-compatible driver/address must be confirmed during a managed-component
build and on the physical board. Do not hard-code an assumed touch address.

### Display configuration discrepancy

`user_config.h` says LCD CS=GPIO5 and touch INT=GPIO15, but the official `main.cpp`
constructs `DisplayPort` without pin arguments. The constructor defaults are LCD
CS=GPIO15 and touch INT=GPIO5, matching the schematic net placement. The latter pair is
the verified operational mapping; the unused macros appear stale.

## Shared buses and conflicts

- GPIO7/8 are a single shared I2C bus used by AXP2101, PCF85063, QMI8658, ES7210,
  ES8311, touch, and external I2C pads. Initialize it once and share its bus handle.
- GPIO19/20/22 form the shared audio clocks for both codecs. GPIO21 is microphone ADC
  data into the ESP32; GPIO23 is speaker-codec data out.
- microSD and AMOLED cannot use their official pin mappings simultaneously without
  coordinated SPI bus reconfiguration: SD reuses display GPIO0/1/2, while using GPIO6
  as its own CS. Do not mount SD while display transfers are active unless the official
  arbitration design is reproduced.
- External UART GPIO16/17 conflicts with QMI8658 INT1/INT2. Polling the IMU may leave
  them usable as UART, but interrupt-driven IMU and external UART cannot coexist.
- GPIO12/13 are native USB D-/D+. They are reserved while USB Serial/JTAG telemetry is
  enabled and must not be treated as general external GPIO.
- GPIO9 is a boot strapping/button signal. GPIO18 is the user key and participates in
  the power-control circuit. GPIO10, GPIO11 and flash pins are not free expansion pins.

## Initialization dependencies

1. Bring up the shared I2C bus on GPIO7/8.
2. Initialize AXP2101 first (`0x34`) and establish the official rail voltages. The
   Waveshare audio example does this before display and codec initialization.
3. Select codec board `C6_AMOLED_2_16`; initialize the licensed codec-board component.
4. Open ES7210 input as 16-bit, two-channel audio. The official codec initializer uses
   16 kHz defaults and its example successfully requests 16 kHz in `codec_bsp.cpp`.
5. Only then start the feature task. Display, touch, IMU, RTC and SD are outside Phase 1.

The current minimal firmware reuses the official codec-board component and does not
copy the unlicensed Waveshare PMIC BSP. Consequently, AXP2101 power-rail behavior must
be confirmed on the board before Milestone C can be claimed. If codec initialization
fails, the next safe step is to obtain explicit licensing/permission for the Waveshare
PMIC BSP or use its separately MIT-licensed XPowersLib upstream component.
