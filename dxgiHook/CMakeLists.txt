cmake_minimum_required(VERSION 3.21)
project(dxgiHook LANGUAGES CXX)

if(NOT WIN32 OR NOT MSVC)
    message(FATAL_ERROR "dxgiHook requires Windows and the Visual Studio C++ toolchain.")
endif()
if(NOT CMAKE_SIZEOF_VOID_P EQUAL 8)
    message(FATAL_ERROR "Dark Souls Remastered requires an x64 build. Configure with -A x64.")
endif()

add_library(dxgiHook SHARED
    src/dllmain.cpp
    src/DXGIDLL.cpp
    src/func_hooks.cpp
    src/Log.cpp
    src/pch.cpp
    src/DXGIDLL.h
    src/framework.h
    src/func_hooks.h
    src/func_signatures.h
    src/Log.h
    src/pch.h
    src/Network.h
    src/Network.cpp
    src/LoadingScreen.cpp
    src/LoadingScreen.h
    src/GameClock.cpp
    src/GameClock.h
    dxgiHook.def
)
target_compile_features(dxgiHook PRIVATE cxx_std_17)
target_precompile_headers(dxgiHook PRIVATE src/pch.h)
target_link_libraries(dxgiHook PRIVATE user32 kernel32)
target_link_libraries(dxgiHook PRIVATE user32 kernel32 ws2_32)
set_target_properties(dxgiHook PROPERTIES
    OUTPUT_NAME dxgi
    MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>"
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/bin/$<CONFIG>"
    ARCHIVE_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/lib/$<CONFIG>"
    PDB_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/bin/$<CONFIG>"
)

set(DSR_LOCATION "C:/Program Files (x86)/Steam/steamapps/common/DARK SOULS REMASTERED" CACHE PATH "Dark Souls Remastered installation directory")
if(DSR_LOCATION)
    add_custom_target(deploy_dxgi
        COMMAND ${CMAKE_COMMAND} -E copy_if_different
            "$<TARGET_FILE:dxgiHook>" "${DSR_LOCATION}/dxgi.dll"
        DEPENDS dxgiHook
        COMMENT "Deploying dxgi.dll to Dark Souls Remastered"
        VERBATIM
    )
    set_target_properties(dxgiHook PROPERTIES
        VS_DEBUGGER_COMMAND "${DSR_LOCATION}/DarkSoulsRemastered.exe"
        VS_DEBUGGER_WORKING_DIRECTORY "${DSR_LOCATION}"
    )
endif()

option(DSR_RUN_AFTER_BUILD "Deploy the DLL and launch Dark Souls after building" ON)
if(DSR_RUN_AFTER_BUILD)
    if(NOT EXISTS "${DSR_LOCATION}/DarkSoulsRemastered.exe")
        message(FATAL_ERROR "Set DSR_LOCATION to the game installation, or disable DSR_RUN_AFTER_BUILD.")
    endif()
    add_custom_target(run_dark_souls ALL
        COMMAND powershell.exe -NoProfile -NonInteractive -Command
            "Start-Process -FilePath 'steam://rungameid/570940' -WindowStyle Hidden"
        DEPENDS deploy_dxgi
        COMMENT "Launching Dark Souls Remastered through Steam"
        VERBATIM
    )
endif()
