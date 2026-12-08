idf_component_register(SRCS "lvgl_bsp.cpp"
    REQUIRES port_bsp lvgl esp_timer driver esp_lcd
    INCLUDE_DIRS ".")
