#include "lvgl_bsp.h"

#include "esp_heap_caps.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

static const char *TAG = "lvgl_bsp";
static SemaphoreHandle_t lvgl_mutex;
static lv_display_t *lvgl_display;
static esp_lcd_panel_handle_t panel;

static void flush_cb(lv_display_t *display, const lv_area_t *area, uint8_t *pixels)
{
    esp_err_t err = esp_lcd_panel_draw_bitmap(panel, area->x1, area->y1,
                                               area->x2 + 1, area->y2 + 1, pixels);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Panel flush failed: %s", esp_err_to_name(err));
        lv_display_flush_ready(display);
    }
}

static bool color_done_cb(esp_lcd_panel_io_handle_t io,
                          esp_lcd_panel_io_event_data_t *event_data, void *user_ctx)
{
    lv_display_flush_ready(static_cast<lv_display_t *>(user_ctx));
    return false;
}

static void tick_cb(void *arg)
{
    lv_tick_inc(2);
}

static void lvgl_task(void *arg)
{
    for (;;) {
        uint32_t delay_ms = 10;
        if (Lvgl_lock(-1) == ESP_OK) {
            delay_ms = lv_timer_handler();
            Lvgl_unlock();
        }
        if (delay_ms < 2) delay_ms = 2;
        if (delay_ms > 20) delay_ms = 20;
        vTaskDelay(pdMS_TO_TICKS(delay_ms));
    }
}

esp_err_t Lvgl_lock(int timeout_ms)
{
    TickType_t ticks = timeout_ms < 0 ? portMAX_DELAY : pdMS_TO_TICKS(timeout_ms);
    return xSemaphoreTakeRecursive(lvgl_mutex, ticks) == pdTRUE ? ESP_OK : ESP_ERR_TIMEOUT;
}

void Lvgl_unlock(void)
{
    xSemaphoreGiveRecursive(lvgl_mutex);
}

void Lvgl_PortInit(DisplayPort &display)
{
    lv_init();
    lvgl_mutex = xSemaphoreCreateRecursiveMutex();
    ESP_ERROR_CHECK(lvgl_mutex ? ESP_OK : ESP_ERR_NO_MEM);

    panel = display.Get_PanelHandle();
    lvgl_display = lv_display_create(display.Get_Width(), display.Get_Height());
    ESP_ERROR_CHECK(lvgl_display ? ESP_OK : ESP_ERR_NO_MEM);

    const size_t pixel_count = display.Get_Width() * 40;
    void *buffer1 = heap_caps_malloc(pixel_count * sizeof(lv_color_t), MALLOC_CAP_DMA);
    void *buffer2 = heap_caps_malloc(pixel_count * sizeof(lv_color_t), MALLOC_CAP_DMA);
    ESP_ERROR_CHECK(buffer1 && buffer2 ? ESP_OK : ESP_ERR_NO_MEM);
    lv_display_set_buffers(lvgl_display, buffer1, buffer2,
                           pixel_count * sizeof(lv_color_t), LV_DISPLAY_RENDER_MODE_PARTIAL);
    lv_display_set_flush_cb(lvgl_display, flush_cb);

    esp_lcd_panel_io_callbacks_t callbacks = {};
    callbacks.on_color_trans_done = color_done_cb;
    ESP_ERROR_CHECK(esp_lcd_panel_io_register_event_callbacks(display.Get_IoHandle(),
                                                               &callbacks, lvgl_display));

    esp_timer_create_args_t timer_args = {};
    timer_args.callback = tick_cb;
    timer_args.name = "lvgl_tick";
    esp_timer_handle_t tick_timer;
    ESP_ERROR_CHECK(esp_timer_create(&timer_args, &tick_timer));
    ESP_ERROR_CHECK(esp_timer_start_periodic(tick_timer, 2000));
    xTaskCreate(lvgl_task, "lvgl", 8192, nullptr, 5, nullptr);
}

void Lvgl_Refresh(void)
{
    lv_refr_now(lvgl_display);
}
