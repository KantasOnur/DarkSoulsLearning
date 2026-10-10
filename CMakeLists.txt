cmake_minimum_required(VERSION 3.21)
project(DarkSoulsLearning LANGUAGES CXX)

add_subdirectory(dxgiHook)
add_custom_target(agent SOURCES agent/tools/dsr_reader.py)
set_property(DIRECTORY PROPERTY VS_STARTUP_PROJECT dxgiHook)
