/* Little Me thin client for Waveshare ESP32-S3-Touch-LCD-1.85B. */
#include <math.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdarg.h>
#include <string.h>
#include <strings.h>

#include "bsp/esp-bsp.h"
#include "bsp/board.h"
#include "bsp_board_extra.h"
#include "cJSON.h"
#include "esp_check.h"
#include "esp_err.h"
#include "esp_heap_caps.h"
#include "esp_event.h"
#include "esp_http_client.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_netif_ip_addr.h"
#include "esp_rom_crc.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/ringbuf.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "lvgl.h"
#include "misc/cache/lv_cache.h"
#include "pet_assets.h"
#include "nvs_flash.h"

#if __has_include("device_display_config.h")
#include "device_display_config.h"
#define DEVICE_DISPLAY_CONFIGURED 1
#else
#define DEVICE_DISPLAY_CONFIGURED 0
#define DEVICE_WIFI_SSID ""
#define DEVICE_WIFI_PASSWORD ""
#define DEVICE_SERVER_BASE_URL ""
#define DEVICE_FRAME_POLL_MS 200
#define DEVICE_JPEG_MAX_BYTES (160 * 1024)
#endif
#ifndef DEVICE_ACOUSTIC_TEST_MODE
#define DEVICE_ACOUSTIC_TEST_MODE 1
#endif
#ifndef DEVICE_ENABLE_LCD_LVGL
#define DEVICE_ENABLE_LCD_LVGL 1
#endif
#ifndef DEVICE_ENABLE_WIFI
#define DEVICE_ENABLE_WIFI 1
#endif
#ifndef DEVICE_ENABLE_JPEG_STREAMING
#define DEVICE_ENABLE_JPEG_STREAMING 0
#endif
#ifndef DEVICE_ENABLE_STATE_SYNC
#define DEVICE_ENABLE_STATE_SYNC 1
#endif
#ifndef DEVICE_STATE_POLL_MS
#define DEVICE_STATE_POLL_MS 500
#endif
#ifndef DEVICE_ENABLE_AUDIO
#define DEVICE_ENABLE_AUDIO 1
#endif
#ifndef DEVICE_ENABLE_IMU
#define DEVICE_ENABLE_IMU 0
#endif
#ifndef DEVICE_TIMER_DIAGNOSTICS
#define DEVICE_TIMER_DIAGNOSTICS 0
#endif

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
static const char *DISPLAY_TAG = "little_me_display";
static volatile bool wifi_connected = false;
static TaskHandle_t wifi_control_task_handle = nullptr;
static volatile uint8_t wifi_disconnect_reason = 0;
static esp_netif_ip_info_t wifi_ip_info = {};
enum : uint32_t { WIFI_CONTROL_START = 1, WIFI_CONTROL_DISCONNECTED = 2, WIFI_CONTROL_GOT_IP = 4 };
static volatile bool frame_active = false;
static uint8_t *jpeg_buffer;
static size_t jpeg_size;
static lv_image_dsc_t jpeg_image = {};
static uint32_t displayed_sequence;
static uint32_t display_failures, dropped_frames;

enum packet_type_t : uint8_t { PCM_START = 1, PCM_AUDIO = 2, PCM_STOP = 3, PCM_STATUS = 4, PCM_DIAGNOSTIC = 5 };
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
typedef struct {
    char label[48];
    float confidence;
    bool available;
} classification_result_t;
static classification_result_t classification = {};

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

static void diagnostic_log(const char *format, ...)
{
    char message[240]; va_list args; va_start(args, format); vsnprintf(message, sizeof(message), format, args); va_end(args);
    if (pcm_enabled && pcm_tx_mutex) send_pcm_packet(PCM_DIAGNOSTIC, pcm_captured, 0, message, strlen(message));
    else ESP_LOGI(DISPLAY_TAG, "%s", message);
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

static void audio_task(void *)
{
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
        size_t bytes_read = 0;
        int result = bsp_audio_voice_read(samples, read_samples * sizeof(int16_t), &bytes_read, 250);
        if (result != ESP_OK || bytes_read != read_samples * sizeof(int16_t)) {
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

    }
}

typedef struct {
    lv_obj_t *frame;
    lv_obj_t *title;
    lv_obj_t *rms;
    lv_obj_t *details;
    lv_obj_t *event;
    lv_obj_t *status;
    lv_obj_t *pet_name;
    lv_obj_t *progress;
} ui_objects_t;

static ui_objects_t ui = {};
static char last_pet_event_id[96] = {};
static char last_evolution_event_id[96] = {};

static void pet_scale_anim(void *object, int32_t value) { lv_image_set_scale(static_cast<lv_obj_t *>(object), value); }
static void pet_y_anim(void *object, int32_t value) { lv_obj_set_y(static_cast<lv_obj_t *>(object), value); }
static void run_local_animation(const char *type)
{
    if (!ui.frame) return;
    lv_anim_delete(ui.frame, nullptr);
    lv_anim_t animation; lv_anim_init(&animation); lv_anim_set_var(&animation, ui.frame);
    if (strcmp(type, "cough") == 0) {
        lv_anim_set_exec_cb(&animation, pet_scale_anim); lv_anim_set_values(&animation, 256, 220);
        lv_anim_set_duration(&animation, 120); lv_anim_set_playback_duration(&animation, 120); lv_anim_set_repeat_count(&animation, 2);
    } else if (strcmp(type, "feeding") == 0) {
        lv_anim_set_exec_cb(&animation, pet_scale_anim); lv_anim_set_values(&animation, 256, 292);
        lv_anim_set_duration(&animation, 260); lv_anim_set_playback_duration(&animation, 360);
    } else {
        lv_anim_set_exec_cb(&animation, pet_y_anim); lv_anim_set_values(&animation, lv_obj_get_y(ui.frame), lv_obj_get_y(ui.frame)-18);
        lv_anim_set_duration(&animation, 220); lv_anim_set_playback_duration(&animation, 260); lv_anim_set_repeat_count(&animation, strcmp(type,"evolution")==0 ? 2 : 0);
    }
    lv_anim_start(&animation);
}

static void pet_touch_event(lv_event_t *event)
{
    if (lv_event_get_code(event) == LV_EVENT_CLICKED) run_local_animation("happy");
}

static void display_task(void *arg)
{
    for (;;) {
        audio_snapshot_t snapshot = read_snapshot();
        if (bsp_display_lock(50)) {
            if (frame_active) {
                bsp_display_unlock();
                vTaskDelay(pdMS_TO_TICKS(100));
                continue;
            }
            classification_result_t result;
            taskENTER_CRITICAL(&snapshot_lock);
            result = classification;
            taskEXIT_CRITICAL(&snapshot_lock);
            lv_label_set_text(ui.title, DEVICE_ACOUSTIC_TEST_MODE ? "SOUND CLASSIFIER" : (pcm_enabled ? "PCM STREAM" : "MIC ACTIVE"));
            if (DEVICE_ACOUSTIC_TEST_MODE && pcm_enabled) {
                lv_label_set_text(ui.rms, result.available ? result.label : "WAITING FOR MODEL");
                lv_label_set_text_fmt(ui.details,
                                  "CONFIDENCE   %.1f%%\nSAMPLES      %llu\nDROPPED      %llu\nSESSION      %lu",
                                  result.confidence * 100.0f, pcm_captured, pcm_dropped,
                                  (unsigned long)pcm_session);
                lv_label_set_text(ui.event, pcm_overflows ? "STREAM DATA LOSS" : "LIVE INFERENCE");
            } else if (pcm_enabled) {
                lv_label_set_text_fmt(ui.rms, "SAMPLES  %llu", pcm_captured);
                lv_label_set_text_fmt(ui.details, "BUFFER FREE  %u\nOVERFLOWS    %lu\nDROPPED      %llu\nSESSION      %lu",
                                      (unsigned)xRingbufferGetCurFreeSize(pcm_ring),
                                      (unsigned long)pcm_overflows, pcm_dropped, (unsigned long)pcm_session);
                lv_label_set_text(ui.event, pcm_overflows ? "INVALID: DATA LOSS" : "PCM STREAM");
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
                lv_label_set_text(ui.status, pcm_enabled ? (DEVICE_ACOUSTIC_TEST_MODE ? "TRAINED MODEL TEST" : "EXPLICIT PCM MODE") : (snapshot.reading ? "FEATURE MODE" : "STARTING"));
            }
            bsp_display_unlock();
        }
        vTaskDelay(pdMS_TO_TICKS(100));
    }
}

static void create_ui(void)
{
    lv_obj_t *screen = lv_screen_active();
    lv_obj_set_style_bg_color(screen, lv_color_hex(0x07111f), 0);
    lv_obj_set_style_text_color(screen, lv_color_hex(0xeaf2ff), 0);
    lv_obj_set_style_pad_all(screen, 24, 0);

    ui.frame = lv_image_create(screen);
    lv_obj_set_size(ui.frame, 250, 250);
    lv_obj_center(ui.frame);
    const lv_image_dsc_t *neutral_asset=little_me_asset("neutral.png");bool neutral_found=neutral_asset!=nullptr;
    lv_image_set_src(ui.frame,neutral_asset);
    diagnostic_log("startup sprite=neutral.png asset=%s descriptor=%p LVGL_source=%s",neutral_found?"found":"fallback",neutral_asset,lv_image_get_src(ui.frame)==neutral_asset?"updated":"mismatch");
    lv_obj_add_flag(ui.frame, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_add_event_cb(ui.frame, pet_touch_event, LV_EVENT_CLICKED, nullptr);

    ui.pet_name = lv_label_create(screen); lv_label_set_text(ui.pet_name, "Little Me");
    lv_obj_align(ui.pet_name, LV_ALIGN_BOTTOM_MID, 0, -34);
    ui.progress = lv_bar_create(screen); lv_obj_set_size(ui.progress, 180, 8); lv_bar_set_range(ui.progress, 0, 100);
    lv_obj_align(ui.progress, LV_ALIGN_BOTTOM_MID, 0, -14);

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
    if (DEVICE_ENABLE_STATE_SYNC) {
        lv_obj_add_flag(ui.title, LV_OBJ_FLAG_HIDDEN); lv_obj_add_flag(ui.rms, LV_OBJ_FLAG_HIDDEN);
        lv_obj_add_flag(ui.details, LV_OBJ_FLAG_HIDDEN); lv_obj_add_flag(ui.event, LV_OBJ_FLAG_HIDDEN);
        lv_obj_add_flag(ui.status, LV_OBJ_FLAG_HIDDEN);
    }
}

typedef struct { char data[2048]; size_t length; bool overflow; } pet_state_http_context_t;
static esp_err_t pet_state_http_event(esp_http_client_event_t *event)
{
    pet_state_http_context_t *context=static_cast<pet_state_http_context_t *>(event->user_data);
    if(event->event_id==HTTP_EVENT_ON_DATA && event->data_len>0){size_t room=sizeof(context->data)-context->length-1;
        if((size_t)event->data_len>room){context->overflow=true;return ESP_OK;}memcpy(context->data+context->length,event->data,event->data_len);
        context->length+=event->data_len;context->data[context->length]='\0';}
    return ESP_OK;
}

static const char *json_string(cJSON *root,const char *key,const char *fallback){cJSON *v=cJSON_GetObjectItemCaseSensitive(root,key);return cJSON_IsString(v)?v->valuestring:fallback;}
static void pet_state_sync_task(void *)
{
    char url[192];snprintf(url,sizeof(url),"%s/api/v1/device/pet-state",DEVICE_SERVER_BASE_URL);
    diagnostic_log("state-sync started url=%s poll=%dms buffer=2048",url,DEVICE_STATE_POLL_MS);
    pet_state_http_context_t context={};esp_http_client_config_t config={};config.url=url;config.event_handler=pet_state_http_event;config.user_data=&context;config.timeout_ms=1000;
    esp_http_client_handle_t client=esp_http_client_init(&config);
    if(!client){diagnostic_log("state-sync HTTP client init failed");vTaskDelete(nullptr);return;}
    int previous_status=-1;int64_t last_error_log=0;bool waiting_logged=false;char previous_sprite[64]={};
    for(;;){
        if(!wifi_connected){if(!waiting_logged){diagnostic_log("state-sync waiting for Wi-Fi IP");waiting_logged=true;}vTaskDelay(pdMS_TO_TICKS(500));continue;}waiting_logged=false;context={};
        esp_err_t request_result=esp_http_client_perform(client);int status=request_result==ESP_OK?esp_http_client_get_status_code(client):0;
        if(status!=previous_status){diagnostic_log("state-sync HTTP result=%s status=%d bytes=%u overflow=%d",esp_err_to_name(request_result),status,(unsigned)context.length,context.overflow);previous_status=status;}
        if(request_result!=ESP_OK){int64_t now=esp_timer_get_time();if(now-last_error_log>5000000){diagnostic_log("state-sync request failed: %s",esp_err_to_name(request_result));last_error_log=now;}}
        else if(status==200 && !context.overflow){
            cJSON *root=cJSON_ParseWithLength(context.data,context.length);if(root){
                const char *sprite=json_string(root,"sprite","neutral.png"),*name=json_string(root,"name","Little Me");
                cJSON *progress=cJSON_GetObjectItemCaseSensitive(root,"progress"),*event=cJSON_GetObjectItemCaseSensitive(root,"event");
                const char *event_id="",*event_type="idle";if(cJSON_IsObject(event)){event_id=json_string(event,"id","");event_type=json_string(event,"type","idle");}
                const char *evolution_id=json_string(root,"evolution_event_id","");
                const lv_image_dsc_t *neutral_asset=little_me_asset("neutral.png"),*asset=little_me_asset(sprite);
                bool asset_found=strcmp(sprite,"neutral.png")==0||asset!=neutral_asset;bool sprite_changed=strcmp(previous_sprite,sprite)!=0;
                if(sprite_changed){diagnostic_log("state-sync JSON bytes=%u sprite=%s asset=%s descriptor=%p",(unsigned)context.length,sprite,asset_found?"found":"fallback",asset);strlcpy(previous_sprite,sprite,sizeof(previous_sprite));}
                if(bsp_display_lock(100)){
                    frame_active=false;lv_image_set_src(ui.frame,asset);bool source_ok=lv_image_get_src(ui.frame)==asset;lv_label_set_text(ui.pet_name,name);
                    lv_bar_set_value(ui.progress,cJSON_IsNumber(progress)?(int)(progress->valuedouble*100):0,LV_ANIM_OFF);
                    if(event_id[0] && strcmp(event_id,last_pet_event_id)!=0){strlcpy(last_pet_event_id,event_id,sizeof(last_pet_event_id));run_local_animation(event_type);}
                    if(evolution_id[0] && last_evolution_event_id[0] && strcmp(evolution_id,last_evolution_event_id)!=0)run_local_animation("evolution");
                    strlcpy(last_evolution_event_id,evolution_id,sizeof(last_evolution_event_id));bsp_display_unlock();
                    if(sprite_changed)diagnostic_log("state-sync LVGL sprite=%s source=%s",sprite,source_ok?"updated":"mismatch");
                }cJSON_Delete(root);
            }else diagnostic_log("state-sync JSON parse failed at: %.48s",cJSON_GetErrorPtr()?cJSON_GetErrorPtr():"unknown");
        }else if(context.overflow)diagnostic_log("state-sync response overflow bytes=%u",(unsigned)context.length);
        vTaskDelay(pdMS_TO_TICKS(DEVICE_STATE_POLL_MS));
    }
}

static void imu_reaction_task(void *)
{
    int64_t last_trigger=0;for(;;){bsp_imu_data_t sample={};if(bsp_imu_get_data(&sample)==ESP_OK){float motion=fabsf(sample.gyro_x)+fabsf(sample.gyro_y)+fabsf(sample.gyro_z);
        int64_t now=esp_timer_get_time();if(motion>180.0f && now-last_trigger>1500000 && bsp_display_lock(20)){run_local_animation("happy");bsp_display_unlock();last_trigger=now;}}
        vTaskDelay(pdMS_TO_TICKS(50));}
}

typedef struct {
    size_t length;
    uint32_t sequence;
    bool overflow;
} frame_http_context_t;

static esp_err_t frame_http_event(esp_http_client_event_t *event)
{
    frame_http_context_t *context = static_cast<frame_http_context_t *>(event->user_data);
    if (event->event_id == HTTP_EVENT_ON_HEADER && event->header_key && event->header_value &&
        strcasecmp(event->header_key, "X-Frame-Sequence") == 0) {
        context->sequence = strtoul(event->header_value, nullptr, 10);
    } else if (event->event_id == HTTP_EVENT_ON_DATA && event->data_len > 0) {
        if (context->length + event->data_len <= DEVICE_JPEG_MAX_BYTES) {
            memcpy(jpeg_buffer + context->length, event->data, event->data_len);
            context->length += event->data_len;
        } else context->overflow = true;
    }
    return ESP_OK;
}

typedef struct { char data[1024]; size_t length; } classification_http_context_t;

static esp_err_t classification_http_event(esp_http_client_event_t *event)
{
    classification_http_context_t *context = static_cast<classification_http_context_t *>(event->user_data);
    if (event->event_id == HTTP_EVENT_ON_DATA && event->data_len > 0) {
        size_t room = sizeof(context->data) - context->length - 1;
        size_t copy = event->data_len < room ? event->data_len : room;
        memcpy(context->data + context->length, event->data, copy);
        context->length += copy;
        context->data[context->length] = '\0';
    }
    return ESP_OK;
}

static void classification_display_task(void *)
{
    char url[192];
    snprintf(url, sizeof(url), "%s/api/v1/activity/current", DEVICE_SERVER_BASE_URL);
    classification_http_context_t context = {};
    esp_http_client_config_t config = {};
    config.url = url; config.event_handler = classification_http_event; config.user_data = &context; config.timeout_ms = 1000;
    esp_http_client_handle_t client = esp_http_client_init(&config);
    for (;;) {
        if (!wifi_connected) { vTaskDelay(pdMS_TO_TICKS(500)); continue; }
        context = {};
        if (esp_http_client_perform(client) == ESP_OK && esp_http_client_get_status_code(client) == 200) {
            const char *label_key = strstr(context.data, "\"predicted_class\":");
            const char *confidence_key = strstr(context.data, "\"confidence\":");
            classification_result_t next = {};
            if (label_key && confidence_key) {
                const char *start = strchr(label_key + 18, '"');
                const char *end = start ? strchr(start + 1, '"') : nullptr;
                if (start && end) {
                    size_t length = (size_t)(end - start - 1);
                    if (length >= sizeof(next.label)) length = sizeof(next.label) - 1;
                    memcpy(next.label, start + 1, length); next.label[length] = '\0';
                    next.confidence = strtof(confidence_key + 13, nullptr);
                    next.available = true;
                    taskENTER_CRITICAL(&snapshot_lock); classification = next; taskEXIT_CRITICAL(&snapshot_lock);
                }
            }
        }
        vTaskDelay(pdMS_TO_TICKS(200));
    }
}

static void wifi_event(void *, esp_event_base_t base, int32_t id, void *data)
{
    uint32_t notification=0;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        notification = WIFI_CONTROL_START;
    }
    else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        wifi_connected = false;
        const wifi_event_sta_disconnected_t *event = static_cast<const wifi_event_sta_disconnected_t *>(data);
        wifi_disconnect_reason = event ? event->reason : 0;
        notification = WIFI_CONTROL_DISCONNECTED;
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        const ip_event_got_ip_t *event = static_cast<const ip_event_got_ip_t *>(data);
        if (event) {
            wifi_ip_info = event->ip_info;
        }
        wifi_connected = true;
        notification = WIFI_CONTROL_GOT_IP;
    }
    if (notification && wifi_control_task_handle) {
        xTaskNotify(wifi_control_task_handle, notification, eSetBits);
    }
}

static void diagnose_configured_ap(void)
{
    wifi_scan_config_t scan = {};
    scan.show_hidden = true;
    esp_err_t result = esp_wifi_scan_start(&scan, true);
    if (result != ESP_OK) {
        diagnostic_log("Wi-Fi AP scan failed: %s", esp_err_to_name(result));
        return;
    }
    uint16_t count = 0;
    if (esp_wifi_scan_get_ap_num(&count) != ESP_OK || count == 0) {
        diagnostic_log("Wi-Fi AP scan found no networks; check 2.4GHz availability and signal");
        return;
    }
    uint16_t capacity = count > 32 ? 32 : count;
    wifi_ap_record_t *records = static_cast<wifi_ap_record_t *>(calloc(capacity, sizeof(*records)));
    if (!records) {
        diagnostic_log("Wi-Fi AP scan result allocation failed");
        return;
    }
    result = esp_wifi_scan_get_ap_records(&capacity, records);
    bool found = false;
    if (result == ESP_OK) {
        for (uint16_t i = 0; i < capacity; ++i) {
            if (strcmp(reinterpret_cast<const char *>(records[i].ssid), DEVICE_WIFI_SSID) == 0) {
                found = true;
                diagnostic_log("Configured AP visible channel=%u RSSI=%d auth=%d pairwise=%d group=%d",
                               (unsigned)records[i].primary, (int)records[i].rssi,
                               (int)records[i].authmode, (int)records[i].pairwise_cipher,
                               (int)records[i].group_cipher);
            }
        }
    } else {
        diagnostic_log("Wi-Fi AP scan read failed: %s", esp_err_to_name(result));
    }
    free(records);
    if (!found) {
        diagnostic_log("Configured AP not visible; ESP32-S3 requires a 2.4GHz AP with this SSID");
    }
}

static void wifi_control_task(void *)
{
    uint32_t retries=0;
    for(;;){
        uint32_t events = 0;
        xTaskNotifyWait(0, UINT32_MAX, &events, portMAX_DELAY);
        if (events & WIFI_CONTROL_GOT_IP) {
            retries = 0;
            diagnostic_log("Wi-Fi connected IP=" IPSTR " gateway=" IPSTR, IP2STR(&wifi_ip_info.ip), IP2STR(&wifi_ip_info.gw));
        }
        if (events & WIFI_CONTROL_START) {
            diagnostic_log("Wi-Fi station started; connecting to configured SSID");
            diagnose_configured_ap();
            esp_err_t result = esp_wifi_connect();
            if (result != ESP_OK) {
                diagnostic_log("Wi-Fi initial connect failed: %s", esp_err_to_name(result));
            }
        }
        if (events & WIFI_CONTROL_DISCONNECTED) {
            uint32_t backoff_ms = 500U << (retries < 3 ? retries : 3);
            if (backoff_ms > 5000) {
                backoff_ms = 5000;
            }
            retries++;
            diagnostic_log("Wi-Fi disconnected reason=%u; retry in %lums",(unsigned)wifi_disconnect_reason,(unsigned long)backoff_ms);
            vTaskDelay(pdMS_TO_TICKS(backoff_ms));
            esp_err_t result = esp_wifi_connect();
            if (result != ESP_OK) {
                diagnostic_log("Wi-Fi reconnect failed: %s", esp_err_to_name(result));
            }
        }
    }
}

static esp_err_t start_wifi(void)
{
    ESP_RETURN_ON_ERROR(esp_netif_init(), DISPLAY_TAG, "netif init failed");
    ESP_RETURN_ON_ERROR(esp_event_loop_create_default(), DISPLAY_TAG, "event loop failed");
    esp_netif_create_default_wifi_sta();
    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    ESP_RETURN_ON_ERROR(esp_wifi_init(&init), DISPLAY_TAG, "wifi init failed");
    /* Credentials are compiled from device_display_config.h. RAM storage prevents
       stale station/SAE fields in NVS from overriding this complete runtime config. */
    ESP_RETURN_ON_ERROR(esp_wifi_set_storage(WIFI_STORAGE_RAM), DISPLAY_TAG, "wifi storage failed");
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, wifi_event, nullptr));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, wifi_event, nullptr));
    wifi_config_t config = {};
    const size_t ssid_len = strlen(DEVICE_WIFI_SSID);
    const size_t password_len = strlen(DEVICE_WIFI_PASSWORD);
    if (ssid_len == 0 || ssid_len >= sizeof(config.sta.ssid) ||
        password_len < 8 || password_len >= sizeof(config.sta.password)) {
        ESP_LOGE(DISPLAY_TAG, "Invalid Wi-Fi credential lengths (ssid=%u/%u password=%u/%u)",
                 (unsigned)ssid_len, (unsigned)(sizeof(config.sta.ssid) - 1),
                 (unsigned)password_len, (unsigned)(sizeof(config.sta.password) - 1));
        return ESP_ERR_INVALID_ARG;
    }
    strlcpy(reinterpret_cast<char *>(config.sta.ssid), DEVICE_WIFI_SSID, sizeof(config.sta.ssid));
    strlcpy(reinterpret_cast<char *>(config.sta.password), DEVICE_WIFI_PASSWORD, sizeof(config.sta.password));
    /* Require WPA3 on the transition-mode AP and support both standard SAE
       derivation methods; the router can select its H2E path. */
    config.sta.threshold.authmode = WIFI_AUTH_WPA3_PSK;
    config.sta.scan_method = WIFI_ALL_CHANNEL_SCAN;
    config.sta.sort_method = WIFI_CONNECT_AP_BY_SIGNAL;
    config.sta.sae_pwe_h2e = WPA3_SAE_PWE_BOTH;
    config.sta.pmf_cfg.capable = true;
    config.sta.pmf_cfg.required = true;
    ESP_RETURN_ON_ERROR(esp_wifi_set_mode(WIFI_MODE_STA), DISPLAY_TAG, "wifi mode failed");
    ESP_RETURN_ON_ERROR(esp_wifi_set_config(WIFI_IF_STA, &config), DISPLAY_TAG, "wifi config failed");
    if (xTaskCreate(wifi_control_task, "wifi_control", 4096, nullptr, 4, &wifi_control_task_handle) != pdPASS) {
        return ESP_ERR_NO_MEM;
    }
    esp_err_t result = esp_wifi_start();
    if (result != ESP_OK) {
        vTaskDelete(wifi_control_task_handle);
        wifi_control_task_handle = nullptr;
    }
    return result;
}

static void post_device_metrics(uint32_t sequence, float download_ms, float display_ms, float fps)
{
    char url[192], body[384];
    snprintf(url, sizeof(url), "%s/api/v1/frame/device-metrics", DEVICE_SERVER_BASE_URL);
    snprintf(body, sizeof(body), "{\"frame_id\":%lu,\"download_ms\":%.2f,\"decode_ms\":null,\"display_ms\":%.2f,\"display_fps\":%.2f,\"free_heap\":%lu,\"free_psram\":%lu,\"download_failures\":%lu,\"dropped_frames\":%lu}",
             (unsigned long)sequence, download_ms, display_ms, fps,
             (unsigned long)esp_get_free_heap_size(), (unsigned long)heap_caps_get_free_size(MALLOC_CAP_SPIRAM),
             (unsigned long)display_failures, (unsigned long)dropped_frames);
    esp_http_client_config_t config = {};
    config.url = url; config.timeout_ms = 500;
    esp_http_client_handle_t client = esp_http_client_init(&config);
    if (!client) return;
    esp_http_client_set_method(client, HTTP_METHOD_POST);
    esp_http_client_set_header(client, "Content-Type", "application/json");
    esp_http_client_set_post_field(client, body, strlen(body));
    esp_http_client_perform(client);
    esp_http_client_cleanup(client);
}

static void frame_display_task(void *)
{
    jpeg_buffer = static_cast<uint8_t *>(heap_caps_malloc(DEVICE_JPEG_MAX_BYTES, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    if (!jpeg_buffer) { ESP_LOGE(DISPLAY_TAG, "JPEG buffer allocation failed"); vTaskDelete(nullptr); return; }
    char url[192], etag[32] = {};
    snprintf(url, sizeof(url), "%s/api/v1/frame/latest", DEVICE_SERVER_BASE_URL);
    frame_http_context_t context = {};
    esp_http_client_config_t config = {};
    config.url = url; config.event_handler = frame_http_event; config.user_data = &context;
    config.timeout_ms = 1500; config.buffer_size = 2048;
    esp_http_client_handle_t client = esp_http_client_init(&config);
    int64_t fps_started = esp_timer_get_time(); uint32_t fps_frames = 0; float fps = 0;
    for (;;) {
        if (!wifi_connected) { vTaskDelay(pdMS_TO_TICKS(500)); continue; }
        context = {}; if (etag[0]) esp_http_client_set_header(client, "If-None-Match", etag);
        int64_t download_started = esp_timer_get_time(); esp_err_t result = esp_http_client_perform(client);
        float download_ms = (esp_timer_get_time() - download_started) / 1000.0f;
        int status = result == ESP_OK ? esp_http_client_get_status_code(client) : 0;
        if (result != ESP_OK) display_failures++;
        else if (status == 200 && !context.overflow && context.length > 2) {
            if (context.sequence <= displayed_sequence) dropped_frames++;
            else {
                jpeg_size = context.length;
                jpeg_image.header.magic = LV_IMAGE_HEADER_MAGIC; jpeg_image.header.cf = LV_COLOR_FORMAT_RAW;
                jpeg_image.header.w = 360; jpeg_image.header.h = 360; jpeg_image.data = jpeg_buffer; jpeg_image.data_size = jpeg_size;
                int64_t display_started = esp_timer_get_time();
                if (bsp_display_lock(1000)) {
                    lv_image_cache_drop(&jpeg_image); lv_image_header_cache_drop(&jpeg_image);
                    lv_image_set_src(ui.frame, &jpeg_image); lv_obj_remove_flag(ui.frame, LV_OBJ_FLAG_HIDDEN);
                    /* The official adapter's LVGL task performs refresh after unlock. */
                    frame_active = true; bsp_display_unlock();
                    float display_ms = (esp_timer_get_time() - display_started) / 1000.0f;
                    displayed_sequence = context.sequence; snprintf(etag, sizeof(etag), "\"%lu\"", (unsigned long)displayed_sequence);
                    fps_frames++; int64_t elapsed = esp_timer_get_time() - fps_started;
                    if (elapsed >= 1000000) { fps = fps_frames * 1000000.0f / elapsed; fps_frames = 0; fps_started = esp_timer_get_time(); }
                    ESP_LOGI(DISPLAY_TAG, "frame=%lu download=%.1fms display=%.1fms fps=%.2f heap=%lu psram=%lu",
                             (unsigned long)displayed_sequence, download_ms, display_ms, fps,
                             (unsigned long)esp_get_free_heap_size(), (unsigned long)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
                    if (displayed_sequence % 10 == 0) post_device_metrics(displayed_sequence, download_ms, display_ms, fps);
                }
            }
        } else if (context.overflow) { dropped_frames++; ESP_LOGW(DISPLAY_TAG, "JPEG exceeds %d bytes", DEVICE_JPEG_MAX_BYTES); }
        vTaskDelay(pdMS_TO_TICKS(DEVICE_FRAME_POLL_MS));
    }
}

static void timer_diagnostics_task(void *)
{
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(10000));
#if CONFIG_ESP_TIMER_PROFILING
        ESP_LOGI(TAG, "esp_timer profiling dump follows");
        esp_timer_dump(stdout);
#else
        ESP_LOGW(TAG, "timer diagnostics require CONFIG_ESP_TIMER_PROFILING");
#endif
    }
}

extern "C" void app_main(void)
{
    setvbuf(stdout, nullptr, _IONBF, 0);
    ESP_LOGI(DISPLAY_TAG, "startup config: LCD=%d WiFi=%d state_sync=%d JPEG=%d audio=%d IMU=%d server=%s",
             DEVICE_ENABLE_LCD_LVGL, DEVICE_ENABLE_WIFI, DEVICE_ENABLE_STATE_SYNC,
             DEVICE_ENABLE_JPEG_STREAMING, DEVICE_ENABLE_AUDIO, DEVICE_ENABLE_IMU,
             DEVICE_SERVER_BASE_URL[0] ? DEVICE_SERVER_BASE_URL : "not configured");
    if (DEVICE_ENABLE_LCD_LVGL) {
        ESP_LOGI(DISPLAY_TAG, "display init: begin");
        lv_display_t *display = bsp_display_start();
        ESP_ERROR_CHECK(display ? ESP_OK : ESP_FAIL);
        ESP_LOGI(DISPLAY_TAG, "display init: complete; using board default rotation");
        ESP_LOGI(DISPLAY_TAG, "LVGL UI: waiting for lock");
        if (bsp_display_lock(UINT32_MAX)) {
            ESP_LOGI(DISPLAY_TAG, "LVGL UI: lock acquired; creating UI");
            create_ui();
            bsp_display_unlock();
            ESP_LOGI(DISPLAY_TAG, "LVGL UI: created and unlocked");
        } else {
            ESP_LOGE(DISPLAY_TAG, "LVGL UI: lock failed");
        }
        ESP_ERROR_CHECK(bsp_display_brightness_set(80));
        ESP_ERROR_CHECK(bsp_display_show());
        if (!DEVICE_ENABLE_STATE_SYNC) xTaskCreate(display_task, "display_status", 4096, nullptr, 4, nullptr);
    }
    if (DEVICE_ENABLE_IMU) ESP_ERROR_CHECK(bsp_imu_init());
    if (DEVICE_ENABLE_AUDIO) {
        ESP_ERROR_CHECK(bsp_extra_codec_init());
        ESP_ERROR_CHECK(bsp_extra_audio_session_acquire(BSP_EXTRA_AUDIO_OWNER_RECORDER));
        ESP_ERROR_CHECK(bsp_audio_voice_open(SAMPLE_RATE_HZ, true));
        xTaskCreate(audio_task, "audio_capture", 6144, nullptr, 8, nullptr);
    }
    if (DEVICE_TIMER_DIAGNOSTICS) xTaskCreate(timer_diagnostics_task, "timer_diag", 3072, nullptr, 1, nullptr);
    if (DEVICE_ENABLE_WIFI && DEVICE_DISPLAY_CONFIGURED && DEVICE_WIFI_SSID[0] && DEVICE_SERVER_BASE_URL[0]) {
        esp_err_t nvs_result = nvs_flash_init();
        if (nvs_result == ESP_ERR_NVS_NO_FREE_PAGES || nvs_result == ESP_ERR_NVS_NEW_VERSION_FOUND) {
            ESP_ERROR_CHECK(nvs_flash_erase()); nvs_result = nvs_flash_init();
        }
        if (nvs_result == ESP_OK && start_wifi() == ESP_OK) {
            if (DEVICE_ENABLE_LCD_LVGL && DEVICE_ENABLE_STATE_SYNC) {
                BaseType_t created=xTaskCreate(pet_state_sync_task, "pet_state_sync", 6144, nullptr, 3, nullptr);
                diagnostic_log("state-sync configuration enabled task=%s server=%s",created==pdPASS?"started":"FAILED",DEVICE_SERVER_BASE_URL);
            }
            else if (DEVICE_ENABLE_LCD_LVGL && DEVICE_ACOUSTIC_TEST_MODE)
                xTaskCreate(classification_display_task, "classification_display", 4096, nullptr, 3, nullptr);
            else if (DEVICE_ENABLE_LCD_LVGL && DEVICE_ENABLE_JPEG_STREAMING)
                xTaskCreate(frame_display_task, "little_me_frames", 8192, nullptr, 3, nullptr);
        }
        else ESP_LOGE(DISPLAY_TAG, "Wi-Fi display initialization failed");
    } else ESP_LOGW(DISPLAY_TAG, "device_display_config.h missing; microphone-only mode");
    if (DEVICE_ENABLE_LCD_LVGL && DEVICE_ENABLE_IMU) xTaskCreate(imu_reaction_task, "imu_reaction", 4096, nullptr, 2, nullptr);
}
