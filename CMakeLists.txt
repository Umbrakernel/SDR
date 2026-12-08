cmake_minimum_required(VERSION 3.16)
project(PlutoLink C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

find_package(SoapySDR REQUIRED)

# Исходная программа SDR/ADALM-Pluto.
add_executable(sdr src/main.c)
target_include_directories(sdr PRIVATE ${SoapySDR_INCLUDE_DIRS})
target_link_libraries(sdr PRIVATE ${SoapySDR_LIBRARIES} m)

# Эксперимент BPSK: передатчик и приёмник.
add_executable(sdr_bpsk
    experiments/bpsk/main.c
    experiments/bpsk/waveform.c
)
target_include_directories(sdr_bpsk PRIVATE ${SoapySDR_INCLUDE_DIRS})
target_link_libraries(sdr_bpsk PRIVATE ${SoapySDR_LIBRARIES} m)

# Генератор BPSK для проверки без подключённой платы Pluto.
add_executable(bpsk_generate
    experiments/bpsk/generate.c
    experiments/bpsk/waveform.c
)
target_link_libraries(bpsk_generate PRIVATE m)
