cmake_minimum_required(VERSION 3.16)
project(dxgiHook)

set(DSR_LOCATION "C:/Program Files (x86)/Steam/steamapps/common/DARK SOULS REMASTERED/")

file(GLOB SOURCES "src/*.cpp")
file(GLOB HEADERS "src/*.h")

source_group("Header Files" FILES ${HEADERS})
source_group("Source Files" FILES ${SOURCES})

add_library(dxgiHook SHARED ${SOURCES} ${HEADERS})

set_target_properties(dxgiHook PROPERTIES LINK_FLAGS "/DEF:${CMAKE_CURRENT_SOURCE_DIR}/dxgiHook.def")

set_target_properties(dxgiHook PROPERTIES CXX_STANDARD 17 CXX_STANDARD_REQUIRED YES)

set_target_properties(dxgiHook PROPERTIES
    RUNTIME_OUTPUT_DIRECTORY_RELEASE ${CMAKE_CURRENT_SOURCE_DIR}/bin
    LIBRARY_OUTPUT_DIRECTORY_RELEASE ${CMAKE_CURRENT_SOURCE_DIR}/bin
    ARCHIVE_OUTPUT_DIRECTORY_RELEASE ${CMAKE_CURRENT_SOURCE_DIR}/lib
)

set_target_properties(dxgiHook PROPERTIES
    MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>"
    WINDOWS_EXPORT_ALL_SYMBOLS ON
)

target_link_libraries(dxgiHook
    PRIVATE
        user32
        kernel32
)

add_custom_command(TARGET dxgiHook POST_BUILD
	COMMAND ${CMAKE_COMMAND} -E remove ${DSR_LOCATION}/dxgi.dll
	COMMAND ${CMAKE_COMMAND} -E copy ${CMAKE_CURRENT_SOURCE_DIR}/bin/dxgiHook.dll ${DSR_LOCATION}
	COMMAND ${CMAKE_COMMAND} -E copy ${DSR_LOCATION}/dxgiHook.dll ${DSR_LOCATION}/dxgi.dll
	COMMAND start steam://rungameid/570940
)

