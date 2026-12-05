/* Digital Bonsai audio telemetry and AMOLED status display. */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#include "codec_board.h"
#include "codec_init.h"
#include "display_bsp.h"
#include "esp_codec_dev.h"
#include "esp_err.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lvgl.h"
#include "lvgl_bsp.h"
#include "power_bsp.h"

#define SAMPLE_RATE_HZ 16000
#define CHANNELS 2
#define WINDOW_MS 100
#define FRAMES_PER_WINDOW ((SAMPLE_RATE_HZ * WINDOW_MS) / 1000)
#define SAMPLE_COUNT (FRAMES_PER_WINDOW * CHANNELS)
#define NOISE_FLOOR 0.0005f
#define INTENSITY_CEILING 0.0200f
#define EVENT_THRESHOLD 0.015f
#define EVENT_VARIATION_THRESHOLD 0.20f

static const char *TAG = "bonsai_audio";

typedef struct {
    float rms, peak, intensity, variation;
    uint32_t seq;
    bool event, reading;
    int error;
} audio_snapshot_t;

static portMUX_TYPE snapshot_lock = portMUX_INITIALIZER_UNLOCKED;
static audio_snapshot_t latest = {};

static float clamp01(float value)
{
    if (value < 0.0f) return 0.0f;
    if (value > 1.0f) return 1.0f;
    return value;
}

static void publish_snapshot(const audio_snapshot_t *snapshot)
{
    taskENTER_CRITICAL(&snapshot_lock);
    latest = *snapshot;
    taskEXIT_CRITICAL(&snapshot_lock);
}

static audio_snapshot_t read_snapshot(void)
{
    audio_snapshot_t snapshot;
    taskENTER_CRITICAL(&snapshot_lock);
    snapshot = latest;
    taskEXIT_CRITICAL(&snapshot_lock);
    return snapshot;
}

static void audio_task(void *arg)
{
    esp_codec_dev_handle_t recorder = static_cast<esp_codec_dev_handle_t>(arg);
    int16_t *samples = static_cast<int16_t *>(malloc(SAMPLE_COUNT * sizeof(int16_t)));
    if (samples == nullptr) {
        audio_snapshot_t failed = {};
        failed.error = ESP_ERR_NO_MEM;
        publish_snapshot(&failed);
        ESP_LOGE(TAG, "Audio buffer allocation failed");
        vTaskDelete(nullptr);
        return;
    }

    uint32_t seq = 0;
    float previous_intensity = 0.0f;
    ESP_LOGI(TAG, "ES7210 capture started: %d Hz, %d channels, %d ms windows",
             SAMPLE_RATE_HZ, CHANNELS, WINDOW_MS);

    for (;;) {
        int result = esp_codec_dev_read(recorder, samples, SAMPLE_COUNT * sizeof(int16_t));
        if (result != ESP_CODEC_DEV_OK) {
            audio_snapshot_t failed = read_snapshot();
            failed.reading = false;
            failed.error = result;
            publish_snapshot(&failed);
            ESP_LOGW(TAG, "Audio read failed: %d", result);
            vTaskDelay(pdMS_TO_TICKS(20));
            continue;
        }

        double squares = 0.0;
        int32_t peak_raw = 0;
        for (size_t i = 0; i < SAMPLE_COUNT; ++i) {
            int32_t magnitude = samples[i] < 0 ? -(int32_t)samples[i] : samples[i];
            squares += (double)samples[i] * (double)samples[i];
            if (magnitude > peak_raw) peak_raw = magnitude;
        }

        audio_snapshot_t snapshot = {};
        snapshot.rms = clamp01((float)(sqrt(squares / SAMPLE_COUNT) / 32768.0));
        snapshot.peak = clamp01((float)peak_raw / 32768.0f);
        /* RMS and peak remain full-scale PCM ratios.  Intensity maps the useful
         * measured microphone range so ordinary nearby sound is not rounded to
         * zero merely because it is far below digital clipping. */
        snapshot.intensity = clamp01((snapshot.rms - NOISE_FLOOR) /
                                     (INTENSITY_CEILING - NOISE_FLOOR));
        snapshot.variation = clamp01(fabsf(snapshot.intensity - previous_intensity));
        snapshot.event = snapshot.peak >= EVENT_THRESHOLD ||
                         snapshot.variation >= EVENT_VARIATION_THRESHOLD;
        snapshot.seq = seq++;
        snapshot.reading = true;
        previous_intensity = snapshot.intensity;
        publish_snapshot(&snapshot);

        printf("DBONSAI_JSON:{\"type\":\"audio\",\"seq\":%lu,\"uptime_ms\":%lld,"
               "\"rms\":%.6f,\"peak\":%.6f,\"intensity\":%.6f,"
               "\"variation\":%.6f,\"event\":%s}\n",
               (unsigned long)snapshot.seq, esp_timer_get_time() / 1000,
               snapshot.rms, snapshot.peak, snapshot.intensity, snapshot.variation,
               snapshot.event ? "true" : "false");
        fflush(stdout);
    }
}

typedef struct {
    lv_obj_t *rms;
    lv_obj_t *details;
    lv_obj_t *event;
    lv_obj_t *status;
} ui_objects_t;

static ui_objects_t ui = {};

static void display_task(void *arg)
{
    for (;;) {
        audio_snapshot_t snapshot = read_snapshot();
        if (Lvgl_lock(50) == ESP_OK) {
            lv_label_set_text_fmt(ui.rms, "RMS  %.3f", snapshot.rms);
            lv_label_set_text_fmt(ui.details,
                                  "PEAK         %.3f\nINTENSITY    %.3f\nVARIATION    %.3f\nSEQ          %lu",
                                  snapshot.peak, snapshot.intensity, snapshot.variation,
                                  (unsigned long)snapshot.seq);
            lv_label_set_text(ui.event, snapshot.event ? "SOUND EVENT" : "QUIET");
            lv_obj_set_style_text_color(ui.event,
                                        snapshot.event ? lv_color_hex(0xff4d6d) : lv_color_hex(0x5ee6a8), 0);
            if (snapshot.error != 0) {
                lv_label_set_text_fmt(ui.status, "ERROR %d", snapshot.error);
            } else {
                lv_label_set_text(ui.status, snapshot.reading ? "READING" : "STARTING");
            }
            Lvgl_unlock();
        }
        vTaskDelay(pdMS_TO_TICKS(100));
    }
}

static void create_ui(void)
{
    lv_obj_t *screen = lv_screen_active();
    lv_obj_set_style_bg_color(screen, lv_color_hex(0x07111f), 0);
    lv_obj_set_style_text_color(screen, lv_color_hex(0xeaf2ff), 0);
    lv_obj_set_style_pad_all(screen, 32, 0);

    lv_obj_t *title = lv_label_create(screen);
    lv_label_set_text(title, "MIC ACTIVE");
    lv_obj_set_style_text_color(title, lv_color_hex(0x50d7ff), 0);
    lv_obj_align(title, LV_ALIGN_TOP_LEFT, 0, 0);

    ui.rms = lv_label_create(screen);
    lv_label_set_text(ui.rms, "RMS  0.000");
    lv_obj_align(ui.rms, LV_ALIGN_TOP_LEFT, 0, 58);

    ui.details = lv_label_create(screen);
    lv_label_set_text(ui.details, "PEAK         0.000\nINTENSITY    0.000\nVARIATION    0.000\nSEQ          0");
    lv_obj_set_style_text_line_space(ui.details, 14, 0);
    lv_obj_align(ui.details, LV_ALIGN_TOP_LEFT, 0, 135);

    ui.event = lv_label_create(screen);
    lv_label_set_text(ui.event, "QUIET");
    lv_obj_set_style_text_color(ui.event, lv_color_hex(0x5ee6a8), 0);
    lv_obj_align(ui.event, LV_ALIGN_BOTTOM_LEFT, 0, -35);

    ui.status = lv_label_create(screen);
    lv_label_set_text(ui.status, "STARTING");
    lv_obj_set_style_text_color(ui.status, lv_color_hex(0x8aa0b8), 0);
    lv_obj_align(ui.status, LV_ALIGN_BOTTOM_LEFT, 0, 0);
}

extern "C" void app_main(void)
{
    /* Official BSP owns the shared GPIO7/8 I2C bus; codec_board reuses it. */
    static I2cMasterBus i2c_bus(7, 8, 0);
    Custom_PmicPortInit(&i2c_bus, 0x34);
    static DisplayPort display(i2c_bus, 480, 480);
    /* Send the polling 0x51 command before LVGL starts asynchronous flushes. */
    display.Set_Backlight(80);
    Lvgl_PortInit(display);
    if (Lvgl_lock(-1) == ESP_OK) {
        create_ui();
        Lvgl_unlock();
    }
    xTaskCreate(display_task, "display_status", 4096, nullptr, 4, nullptr);

    set_codec_board_type("C6_AMOLED_2_16");
    codec_init_cfg_t codec_cfg = {};
    codec_cfg.in_mode = CODEC_I2S_MODE_TDM;
    codec_cfg.out_mode = CODEC_I2S_MODE_TDM;
    codec_cfg.in_use_tdm = false;
    codec_cfg.reuse_dev = false;
    ESP_ERROR_CHECK(static_cast<esp_err_t>(init_codec(&codec_cfg)));

    esp_codec_dev_handle_t recorder = get_record_handle();
    if (recorder == nullptr) {
        ESP_LOGE(TAG, "ES7210 record handle unavailable");
        abort();
    }
    esp_codec_dev_sample_info_t format = {};
    format.sample_rate = SAMPLE_RATE_HZ;
    format.channel = CHANNELS;
    format.bits_per_sample = 16;
    ESP_ERROR_CHECK(static_cast<esp_err_t>(esp_codec_dev_open(recorder, &format)));
    ESP_ERROR_CHECK(static_cast<esp_err_t>(esp_codec_dev_set_in_gain(recorder, 25.0f)));
    xTaskCreate(audio_task, "audio_capture", 6144, recorder, 8, nullptr);
}
