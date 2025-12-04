#include "pch.h"
#include "Log.h"

void Log::init()
{
    AllocConsole();

    // Redirect stdout and stderr to the new console
    FILE* file;
    freopen_s(&file, "CONOUT$", "w", stdout);
    freopen_s(&file, "CONOUT$", "w", stderr);

    // Print to the console
    std::cout << "Hello from the DLL!" << std::endl;
}

void Log::destroy()
{
    FreeConsole();
}

void Log::log(const char* format, ...)
{
    va_list args;
    va_start(args, format);
    vprintf(format, args);
    printf("\n"); // Add newline automatically
    va_end(args);
}