cmake_minimum_required(VERSION 3.16)
project(wheelxr_layer LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_library(wheelxr_core INTERFACE)
target_include_directories(wheelxr_core INTERFACE include)

enable_testing()
add_executable(test_layer tests/test_layer.cpp)
target_link_libraries(test_layer PRIVATE wheelxr_core)
if(MSVC)
  target_compile_options(test_layer PRIVATE /W4 /WX)
else()
  target_compile_options(test_layer PRIVATE -Wall -Wextra -Werror)
endif()
add_test(NAME layer COMMAND test_layer ${CMAKE_SOURCE_DIR}/../tests_golden/shm_v1.bin)

# OpenXR API layer DLL се добавя след Spike 0 (src/layer.cpp).
