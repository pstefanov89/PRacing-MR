cmake_minimum_required(VERSION 3.20)
project(pracing_layer LANGUAGES CXX)
if(WIN32)
  enable_language(RC)
endif()
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

if(MSVC)
  add_compile_options(/utf-8)  # коментарите са на кирилица
endif()

add_library(pracing_core INTERFACE)
target_include_directories(pracing_core INTERFACE include)

enable_testing()
add_executable(test_layer tests/test_layer.cpp)
target_link_libraries(test_layer PRIVATE pracing_core)
if(MSVC)
  target_compile_options(test_layer PRIVATE /W4 /WX)
else()
  target_compile_options(test_layer PRIVATE -Wall -Wextra -Werror)
endif()
add_test(NAME layer COMMAND test_layer ${CMAKE_SOURCE_DIR}/../tests_golden/shm_v2.bin)

# OpenXR API layer DLL (само Windows). От OpenXR-SDK трябват само хедърите, затова не се билдва loader-а
# (SOURCE_SUBDIR сочи несъществуваща папка).
if(WIN32)
  include(FetchContent)
  if(POLICY CMP0135)
    cmake_policy(SET CMP0135 NEW)
  endif()
  FetchContent_Declare(openxr_sdk
    URL https://github.com/KhronosGroup/OpenXR-SDK/archive/refs/tags/release-1.1.43.tar.gz
    SOURCE_SUBDIR _headers_only_)
  FetchContent_MakeAvailable(openxr_sdk)

  set(LAYER_NAME XR_APILAYER_PRACINGLAB)
  # Version info of the DLL: from the VERSION file, numbers only (0.20.0-beta.1 -> 0.20.0.0), as in the exe.
  set(VERSION_FILE ${CMAKE_SOURCE_DIR}/../VERSION)
  set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${VERSION_FILE})
  file(READ ${VERSION_FILE} PRACING_VERSION)
  if(NOT PRACING_VERSION MATCHES "^([0-9]+)\\.([0-9]+)\\.([0-9]+)")
    message(FATAL_ERROR "VERSION: expected x.y.z, got ${PRACING_VERSION}")
  endif()
  set(PRACING_VERSION_DOTS "${CMAKE_MATCH_1}.${CMAKE_MATCH_2}.${CMAKE_MATCH_3}.0")
  set(PRACING_VERSION_COMMAS "${CMAKE_MATCH_1},${CMAKE_MATCH_2},${CMAKE_MATCH_3},0")
  configure_file(src/version.rc.in ${CMAKE_CURRENT_BINARY_DIR}/version.rc @ONLY)
  add_library(${LAYER_NAME} SHARED src/layer.cpp src/renderer_d3d11.cpp src/log.cpp src/overlay_draw.cpp src/vram_watch.cpp
              src/perf_draw.cpp src/perf_preview.cpp src/perf_watch.cpp src/perf_sensors.cpp src/gpu_frame_timer.cpp
              ${CMAKE_CURRENT_BINARY_DIR}/version.rc)
  target_include_directories(${LAYER_NAME} PRIVATE ${openxr_sdk_SOURCE_DIR}/include)
  target_link_libraries(${LAYER_NAME} PRIVATE pracing_core d3d11 d3dcompiler gdi32 dxgi pdh)
  if(MSVC)
    # Без /WX, докато слоят е спайк: предупрежденията от Windows SDK хедърите не бива да спират билда.
    target_compile_options(${LAYER_NAME} PRIVATE /W4)
  endif()
  # Инструмент за интеграционния тест Python <-> C++ през истинската споделена памет.
  add_executable(shm_probe tools/shm_probe.cpp)
  target_link_libraries(shm_probe PRIVATE pracing_core)
  # Фалшив OpenXR runtime, който зарежда истинския DLL на слоя (studio/tests/test_layer_harness.py).
  add_executable(layer_harness tests/layer_harness.cpp)
  target_include_directories(layer_harness PRIVATE ${openxr_sdk_SOURCE_DIR}/include)
  target_link_libraries(layer_harness PRIVATE pracing_core d3d11 d3d12 dxgi)
  add_dependencies(layer_harness ${LAYER_NAME})

  # Манифестът стои до DLL-а; library_path в него е относителен.
  add_custom_command(TARGET ${LAYER_NAME} POST_BUILD
    COMMAND ${CMAKE_COMMAND} -E copy_if_different
            ${CMAKE_SOURCE_DIR}/manifest/${LAYER_NAME}.json $<TARGET_FILE_DIR:${LAYER_NAME}>/${LAYER_NAME}.json)
endif()
