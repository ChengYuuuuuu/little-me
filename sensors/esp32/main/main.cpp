/* Digital Bonsai audio telemetry and AMOLED status display. */
#include <math.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "codec_board.h"
#include "codec_init.h"
#include "display_bsp.h"
#include "esp_codec_dev.h"
#include "esp_err.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_rom_crc.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/ringbuf.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "lvgl.h"
#include "lvgl_bsp.h"
#include "power_bsp.h"

#define SAMPLE_RATE_HZ 16000
#define CHANNELS 2
#define PCM_CHANNELS 1
#define BITS_PER_SAMPLE 16
#define WINDOW_MS 100
#define FRAMES_PER_WINDOW ((SAMPLE_RATE_HZ * WINDOW_MS) / 1000)
#define SAMPLE_COUNT (FRAMES_PER_WINDOW * CHANNELS)
#define PCM_FRAMES 320
#define PCM_RING_BYTES (16 * 1024)
#define NOISE_FLOOR 0.0005f
#define INTENSITY_CEILING 0.0200f
#define EVENT_THRESHOLD 0.015f
#define EVENT_VARIATION_THRESHOLD 0.20f

static const char *TAG = "bonsai_audio";

enum packet_type_t : uint8_t { PCM_START = 1, PCM_AUDIO = 2, PCM_STOP = 3, PCM_STATUS = 4 };
typedef struct __attribute__((packed)) {
    char magic[4];
    uint8_t version, type;
    uint16_t header_length;
    uint32_t session_id, sequence;
    uint64_t first_sample, uptime_us;
    uint16_t sample_count, flags;
    uint32_t payload_length;
} pcm_header_t;
typedef struct __attribute__((packed)) {
    uint32_t sample_rate;
    uint16_t bits_per_sample, channels;
    uint32_t ring_buffer_bytes, free_heap, minimum_free_heap, largest_free_block;
    uint8_t selected_input_channel, reserved[3];
} pcm_metadata_t;
typedef struct __attribute__((packed)) {
    uint64_t captured_samples, transmitted_samples, dropped_samples;
    uint32_t overflow_count, transmission_errors, free_heap, minimum_free_heap, largest_free_block;
} pcm_status_t;
typedef struct {
    uint64_t first_sample;
    uint16_t sample_count;
    int16_t samples[PCM_FRAMES];
} pcm_chunk_t;

static volatile bool pcm_enabled = false;
static RingbufHandle_t pcm_ring;
static SemaphoreHandle_t pcm_tx_mutex;
static uint32_t pcm_session, pcm_sequence, pcm_overflows, pcm_tx_errors;
static uint64_t pcm_captured, pcm_transmitted, pcm_dropped;
static volatile uint32_t pcm_queued_chunks;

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

static pcm_status_t make_pcm_status(void)
{
    pcm_status_t s = {};
    s.captured_samples = pcm_captured;
    s.transmitted_samples = pcm_transmitted;
    s.dropped_samples = pcm_dropped;
    s.overflow_count = pcm_overflows;
    s.transmission_errors = pcm_tx_errors;
    s.free_heap = esp_get_free_heap_size();
    s.minimum_free_heap = esp_get_minimum_free_heap_size();
    s.largest_free_block = heap_caps_get_largest_free_block(MALLOC_CAP_8BIT);
    return s;
}

static void send_pcm_packet(packet_type_t type, uint64_t first_sample, uint16_t count,
                            const void *payload, uint32_t payload_length, uint16_t flags = 0)
{
    xSemaphoreTake(pcm_tx_mutex, portMAX_DELAY);
    pcm_header_t h = {};
    memcpy(h.magic, "DBPC", 4);
    h.version = 1;
    h.type = type;
    h.header_length = sizeof(h);
    h.session_id = pcm_session;
    h.sequence = pcm_sequence++;
    h.first_sample = first_sample;
    h.uptime_us = esp_timer_get_time();
    h.sample_count = count;
    h.flags = flags;
    h.payload_length = payload_length;
    uint32_t crc = esp_rom_crc32_le(0, reinterpret_cast<const uint8_t *>(&h), sizeof(h));
    if (payload_length) crc = esp_rom_crc32_le(crc, reinterpret_cast<const uint8_t *>(payload), payload_length);
    size_t expected = sizeof(h) + payload_length + sizeof(crc);
    size_t written = fwrite(&h, 1, sizeof(h), stdout);
    if (payload_length) written += fwrite(payload, 1, payload_length, stdout);
    written += fwrite(&crc, 1, sizeof(crc), stdout);
    if (written != expected || fflush(stdout) != 0) pcm_tx_errors++;
    xSemaphoreGive(pcm_tx_mutex);
}

static void pcm_transmit_task(void *)
{
    for (;;) {
        size_t size = 0;
        pcm_chunk_t *chunk = static_cast<pcm_chunk_t *>(xRingbufferReceive(pcm_ring, &size, pdMS_TO_TICKS(100)));
        if (!chunk) continue;
        size_t needed = offsetof(pcm_chunk_t, samples) + chunk->sample_count * sizeof(int16_t);
        if (size >= needed) {
            send_pcm_packet(PCM_AUDIO, chunk->first_sample, chunk->sample_count, chunk->samples,
                            chunk->sample_count * sizeof(int16_t));
            pcm_transmitted += chunk->sample_count;
        } else {
            pcm_tx_errors++;
        }
        vRingbufferReturnItem(pcm_ring, chunk);
        __atomic_sub_fetch(&pcm_queued_chunks, 1, __ATOMIC_SEQ_CST);
    }
}

static void pcm_command_task(void *)
{
    char line[64];
    for (;;) {
        if (!fgets(line, sizeof(line), stdin)) {
            clearerr(stdin);
            vTaskDelay(pdMS_TO_TICKS(20));
            continue;
        }
        unsigned long requested = 0;
        if (sscanf(line, "PCM_START %lu", &requested) == 1 && !pcm_enabled) {
            pcm_session = requested ? (uint32_t)requested : (uint32_t)esp_timer_get_time();
            pcm_sequence = pcm_overflows = pcm_tx_errors = 0;
            pcm_captured = pcm_transmitted = pcm_dropped = 0;
            pcm_queued_chunks = 0;
            esp_log_level_set("*", ESP_LOG_NONE);
            pcm_metadata_t m = {SAMPLE_RATE_HZ, BITS_PER_SAMPLE, PCM_CHANNELS, PCM_RING_BYTES,
                esp_get_free_heap_size(), esp_get_minimum_free_heap_size(),
                heap_caps_get_largest_free_block(MALLOC_CAP_8BIT), 0, {0, 0, 0}};
            send_pcm_packet(PCM_START, 0, 0, &m, sizeof(m));
            pcm_enabled = true;
        } else if (strncmp(line, "PCM_STOP", 8) == 0 && pcm_enabled) {
            pcm_enabled = false;
            /* One capture read may have observed the old mode; let it finish, then drain TX. */
            vTaskDelay(pdMS_TO_TICKS(25));
            while (__atomic_load_n(&pcm_queued_chunks, __ATOMIC_SEQ_CST)) vTaskDelay(pdMS_TO_TICKS(5));
            pcm_status_t status = make_pcm_status();
            send_pcm_packet(PCM_STOP, pcm_captured, 0, &status, sizeof(status),
                            (pcm_overflows || pcm_dropped || pcm_tx_errors) ? 1 : 0);
            esp_log_level_set("*", ESP_LOG_INFO);
        } else if (strncmp(line, "PCM_STATUS", 10) == 0 && pcm_enabled) {
            pcm_status_t status = make_pcm_status();
            send_pcm_packet(PCM_STATUS, pcm_captured, 0, &status, sizeof(status));
        }
    }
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
        const size_t read_samples = pcm_enabled ? PCM_FRAMES * CHANNELS : SAMPLE_COUNT;
        int result = esp_codec_dev_read(recorder, samples, read_samples * sizeof(int16_t));
        if (result != ESP_CODEC_DEV_OK) {
            audio_snapshot_t failed = read_snapshot();
            failed.reading = false;
            failed.error = result;
            publish_snapshot(&failed);
            ESP_LOGW(TAG, "Audio read failed: %d", result);
            vTaskDelay(pdMS_TO_TICKS(20));
            continue;
        }

        if (pcm_enabled) {
            pcm_chunk_t chunk = {};
            chunk.sample_count = PCM_FRAMES;
            for (size_t frame = 0; frame < PCM_FRAMES; ++frame) {
                /* Export MIC1 / interleaved channel zero. Never average the microphones. */
                chunk.samples[frame] = samples[frame * CHANNELS];
            }
            if (!pcm_enabled) continue;
            chunk.first_sample = pcm_captured;
            pcm_captured += PCM_FRAMES;
            size_t bytes = offsetof(pcm_chunk_t, samples) + PCM_FRAMES * sizeof(int16_t);
            __atomic_add_fetch(&pcm_queued_chunks, 1, __ATOMIC_SEQ_CST);
            if (xRingbufferSend(pcm_ring, &chunk, bytes, 0) != pdTRUE) {
                __atomic_sub_fetch(&pcm_queued_chunks, 1, __ATOMIC_SEQ_CST);
                pcm_overflows++;
                pcm_dropped += PCM_FRAMES;
            }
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
    lv_obj_t *title;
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
            lv_label_set_text(ui.title, pcm_enabled ? "PCM RECORDING" : "MIC ACTIVE");
            if (pcm_enabled) {
                lv_label_set_text_fmt(ui.rms, "SAMPLES  %llu", pcm_captured);
                lv_label_set_text_fmt(ui.details,
                                  "BUFFER FREE  %u\nOVERFLOWS    %lu\nDROPPED      %llu\nSESSION      %lu",
                                  (unsigned)xRingbufferGetCurFreeSize(pcm_ring),
                                  (unsigned long)pcm_overflows, pcm_dropped, (unsigned long)pcm_session);
                lv_label_set_text(ui.event, pcm_overflows ? "INVALID: DATA LOSS" : "RECORDING");
            } else {
                lv_label_set_text_fmt(ui.rms, "RMS  %.3f", snapshot.rms);
                lv_label_set_text_fmt(ui.details,
                                  "PEAK         %.3f\nINTENSITY    %.3f\nVARIATION    %.3f\nSEQ          %lu",
                                  snapshot.peak, snapshot.intensity, snapshot.variation,
                                  (unsigned long)snapshot.seq);
                lv_label_set_text(ui.event, snapshot.event ? "SOUND EVENT" : "QUIET");
            }
            lv_obj_set_style_text_color(ui.event,
                                        (pcm_enabled && pcm_overflows) || (!pcm_enabled && snapshot.event) ? lv_color_hex(0xff4d6d) : lv_color_hex(0x5ee6a8), 0);
            if (snapshot.error != 0) {
                lv_label_set_text_fmt(ui.status, "ERROR %d", snapshot.error);
            } else {
                lv_label_set_text(ui.status, pcm_enabled ? "EXPLICIT PCM MODE" : (snapshot.reading ? "FEATURE MODE" : "STARTING"));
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

    ui.title = lv_label_create(screen);
    lv_label_set_text(ui.title, "MIC ACTIVE");
    lv_obj_set_style_text_color(ui.title, lv_color_hex(0x50d7ff), 0);
    lv_obj_align(ui.title, LV_ALIGN_TOP_LEFT, 0, 0);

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
    setvbuf(stdout, nullptr, _IONBF, 0);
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
    pcm_ring = xRingbufferCreate(PCM_RING_BYTES, RINGBUF_TYPE_NOSPLIT);
    pcm_tx_mutex = xSemaphoreCreateMutex();
    if (!pcm_ring || !pcm_tx_mutex) {
        ESP_LOGE(TAG, "PCM ring buffer allocation failed");
        abort();
    }
    xTaskCreate(pcm_transmit_task, "pcm_tx", 4096, nullptr, 7, nullptr);
    xTaskCreate(pcm_command_task, "pcm_commands", 3072, nullptr, 6, nullptr);
    xTaskCreate(audio_task, "audio_capture", 6144, recorder, 8, nullptr);
}
