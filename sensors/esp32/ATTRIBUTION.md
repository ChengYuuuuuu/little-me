# Third-party attribution

`components/codec_board/` is copied unmodified from Waveshare's official
`ESP32-C6-Touch-AMOLED-2.16`, example `07_Audio_Test`, repository commit
`b77979b8302e1f94b81a7f18696ce60d7afde94a` (retrieved 2026-11-08).

That component declares version 0.5.5 and carries the Espressif Modified MIT
License (`components/codec_board/LICENSE`). Its managed dependency is
`espressif/esp_codec_dev ~1.4.0`. The license notice has been preserved.

The display integration is derived from Waveshare's official ESP-IDF 5.5.3
`09_LVGL_V9_Test` example at commit
`294543798f1a44e2f2c4d2976522323f2beee11d`. In particular, the local
`port_bsp`, `pmicpower`, `app_bsp`, and `esp_lcd_sh8601` components retain the
official board pin mapping, AXP2101 power sequence, SH8601 initialization
commands, and dependency license notices. The LVGL 9 source used by the build
comes from the repository-local Waveshare vendor checkout.

The upstream Waveshare repository does not specify a repository-wide license;
the copied files therefore remain subject to their individual notices and are
recorded here for traceability rather than relicensed by this project.
# Local pet rendering architecture

The state-message/local-animation split was informed by Mochi Desk Robot,
esp32-s3-tamagotchi, and esp32-pet-tamagotchi. No source or assets were copied;
Little Me retains its Waveshare 1.85B BSP, original sprites, and existing code.

