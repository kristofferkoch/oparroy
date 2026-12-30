cmake_minimum_required(VERSION 3.20)
set(picotool_DIR "$ENV{picotool_DIR}")
include("$ENV{PICO_SDK_PATH}/pico_sdk_init.cmake")
project(supervisor LANGUAGES C CXX ASM)
set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
pico_sdk_init()

# Source packs have no .git. Identify the smoke image by its inputs.
set(inputs CMakeLists.txt rp2040/main.cpp rp2040/tusb_config.h usb.hpp
    pins.hpp scan.hpp x035_scan.hpp x035_program.hpp ../lib/array.hpp ../lib/span.hpp)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${inputs})
set(identity "${PICO_BOARD}-${PICO_SDK_VERSION_STRING}-${CMAKE_CXX_COMPILER_VERSION}")
foreach(input IN LISTS inputs)
    file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/${input}" digest)
    string(APPEND identity "${digest}")
endforeach()
string(SHA256 build_id "${identity}")

add_executable(supervisor rp2040/main.cpp)
set_source_files_properties(rp2040/main.cpp PROPERTIES
    COMPILE_OPTIONS "-Wall;-Wextra;-Werror;-fno-exceptions;-fno-rtti"
    COMPILE_DEFINITIONS "BUILD_ID=\"${build_id}\"")
target_include_directories(supervisor PRIVATE rp2040)
target_link_libraries(supervisor PRIVATE pico_stdlib pico_unique_id tinyusb_device)
pico_enable_stdio_usb(supervisor 0)
pico_enable_stdio_uart(supervisor 0)
pico_add_extra_outputs(supervisor)
