cmake_minimum_required(VERSION 3.16)
set(EXTRA_COMPONENT_DIRS
    "${CMAKE_CURRENT_LIST_DIR}/../../.vendor/waveshare-board/01_Arduino_Libraries/lvgl9/lvgl")
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(digital_bonsai_audio)
