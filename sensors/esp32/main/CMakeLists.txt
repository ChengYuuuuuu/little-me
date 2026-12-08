set(PET_ASSET_DIR "${CMAKE_CURRENT_BINARY_DIR}/generated_pet_assets")
execute_process(COMMAND "${PYTHON}" "${CMAKE_CURRENT_LIST_DIR}/../tools/generate_pet_assets.py"
    "${CMAKE_CURRENT_LIST_DIR}/../../../visualisation/public/sprites" "${PET_ASSET_DIR}"
    RESULT_VARIABLE PET_ASSET_RESULT)
if(NOT PET_ASSET_RESULT EQUAL 0)
    message(FATAL_ERROR "Little Me LVGL asset generation failed")
endif()
idf_component_register(SRCS "main.cpp" "${PET_ASSET_DIR}/pet_assets.cpp" INCLUDE_DIRS "." "${PET_ASSET_DIR}"
    REQUIRES esp32_s3_touch_lcd_1_85B bsp_extra esp_timer lvgl
             esp_wifi esp_event esp_netif nvs_flash esp_http_client json)
