#include "pch.h"
#include "GameClock.h"
#include "Log.h"

#include <atomic>
#include <cstring>

namespace
{
    using QpcFn = BOOL(WINAPI*)(LARGE_INTEGER*);
    using TicksFn = long long(__cdecl*)();
    using ClockFn = long(__cdecl*)();
    using SleepFn = void(WINAPI*)(DWORD);
    using SleepExFn = DWORD(WINAPI*)(DWORD, BOOL);

    QpcFn realQpc = nullptr;
    TicksFn realPerfCounter = nullptr;  // msvcp140 _Query_perf_counter (std::chrono::steady_clock)
    TicksFn realXtimeTicks = nullptr;   // msvcp140 _Xtime_get_ticks (std::chrono::system_clock)
    ClockFn realClock = nullptr;        // ucrt clock()
    SleepFn realSleep = nullptr;
    SleepExFn realSleepEx = nullptr;

    // Each clock continues from where it was when the speed last changed:
    // fake = anchor.fake + (real - anchor.real) * speed.
    struct Anchor
    {
        long long real = 0;
        long long fake = 0;
    };

    SRWLOCK lock = SRWLOCK_INIT;
    double speed = 1.0;
    std::atomic<unsigned> speedSetting{ 1 };
    Anchor qpcAnchor, perfAnchor, xtimeAnchor, clockAnchor;

    long long Scale(const Anchor& anchor, long long real)
    {
        AcquireSRWLockShared(&lock);
        const long long fake = anchor.fake + static_cast<long long>((real - anchor.real) * speed);
        ReleaseSRWLockShared(&lock);
        return fake;
    }

    void Reanchor(Anchor& anchor, long long real)  // caller holds the lock exclusively
    {
        anchor.fake = anchor.fake + static_cast<long long>((real - anchor.real) * speed);
        anchor.real = real;
    }

    DWORD ScaleWait(DWORD milliseconds)
    {
        const unsigned current = speedSetting.load(std::memory_order_relaxed);
        if (milliseconds == 0 || milliseconds == INFINITE || current <= 1)
        {
            return milliseconds;
        }
        return milliseconds / current;  // 0 still yields the thread
    }

    BOOL WINAPI FakeQueryPerformanceCounter(LARGE_INTEGER* counter)
    {
        const BOOL ok = realQpc(counter);
        if (ok && counter)
        {
            counter->QuadPart = Scale(qpcAnchor, counter->QuadPart);
        }
        return ok;
    }

    long long __cdecl FakePerfCounter() { return Scale(perfAnchor, realPerfCounter()); }
    long long __cdecl FakeXtimeTicks() { return Scale(xtimeAnchor, realXtimeTicks()); }
    long __cdecl FakeClock() { return static_cast<long>(Scale(clockAnchor, realClock())); }
    void WINAPI FakeSleep(DWORD milliseconds) { realSleep(ScaleWait(milliseconds)); }
    DWORD WINAPI FakeSleepEx(DWORD milliseconds, BOOL alertable)
    {
        return realSleepEx(ScaleWait(milliseconds), alertable);
    }

    // Replace one import of `module`; returns the original function, or nullptr.
    void* PatchImport(HMODULE module, const char* dll, const char* name, void* replacement)
    {
        auto* base = reinterpret_cast<BYTE*>(module);
        auto* dos = reinterpret_cast<IMAGE_DOS_HEADER*>(base);
        auto* nt = reinterpret_cast<IMAGE_NT_HEADERS*>(base + dos->e_lfanew);
        const IMAGE_DATA_DIRECTORY& imports = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
        if (imports.VirtualAddress == 0)
        {
            return nullptr;
        }
        for (auto* desc = reinterpret_cast<IMAGE_IMPORT_DESCRIPTOR*>(base + imports.VirtualAddress);
             desc->Name; ++desc)
        {
            if (_stricmp(reinterpret_cast<const char*>(base + desc->Name), dll) != 0)
            {
                continue;
            }
            auto* thunk = reinterpret_cast<IMAGE_THUNK_DATA*>(base + desc->FirstThunk);
            auto* lookup = reinterpret_cast<IMAGE_THUNK_DATA*>(
                base + (desc->OriginalFirstThunk ? desc->OriginalFirstThunk : desc->FirstThunk));
            for (; lookup->u1.AddressOfData; ++lookup, ++thunk)
            {
                if (IMAGE_SNAP_BY_ORDINAL(lookup->u1.Ordinal))
                {
                    continue;
                }
                auto* byName = reinterpret_cast<IMAGE_IMPORT_BY_NAME*>(base + lookup->u1.AddressOfData);
                if (std::strcmp(reinterpret_cast<const char*>(byName->Name), name) != 0)
                {
                    continue;
                }
                void* original = reinterpret_cast<void*>(thunk->u1.Function);
                DWORD oldProtect;
                VirtualProtect(&thunk->u1.Function, sizeof(void*), PAGE_READWRITE, &oldProtect);
                thunk->u1.Function = reinterpret_cast<ULONG_PTR>(replacement);
                VirtualProtect(&thunk->u1.Function, sizeof(void*), oldProtect, &oldProtect);
                return original;
            }
        }
        return nullptr;
    }

    template <typename T>
    void Patch(T& original, HMODULE module, const char* dll, const char* name, T replacement)
    {
        original = reinterpret_cast<T>(PatchImport(module, dll, name, reinterpret_cast<void*>(replacement)));
        LOG("GameClock: %s!%s %s", dll, name, original ? "hooked" : "not imported");
    }
}

namespace GameClock
{
    void Install()
    {
        HMODULE game = GetModuleHandleW(nullptr);
        Patch(realQpc, game, "KERNEL32.dll", "QueryPerformanceCounter", &FakeQueryPerformanceCounter);
        Patch(realSleep, game, "KERNEL32.dll", "Sleep", &FakeSleep);
        Patch(realSleepEx, game, "KERNEL32.dll", "SleepEx", &FakeSleepEx);
        Patch(realPerfCounter, game, "MSVCP140.dll", "_Query_perf_counter", &FakePerfCounter);
        Patch(realXtimeTicks, game, "MSVCP140.dll", "_Xtime_get_ticks", &FakeXtimeTicks);
        Patch(realClock, game, "api-ms-win-crt-time-l1-1-0.dll", "clock", &FakeClock);
    }

    void SetSpeed(unsigned newSpeed)
    {
        if (newSpeed == 0 || newSpeed == speedSetting.load(std::memory_order_relaxed))
        {
            return;
        }
        AcquireSRWLockExclusive(&lock);
        if (realQpc)
        {
            LARGE_INTEGER now;
            realQpc(&now);
            Reanchor(qpcAnchor, now.QuadPart);
        }
        if (realPerfCounter) Reanchor(perfAnchor, realPerfCounter());
        if (realXtimeTicks) Reanchor(xtimeAnchor, realXtimeTicks());
        if (realClock) Reanchor(clockAnchor, realClock());
        speed = static_cast<double>(newSpeed);
        speedSetting.store(newSpeed, std::memory_order_relaxed);
        ReleaseSRWLockExclusive(&lock);
        LOG("GameClock: speed %ux", newSpeed);
    }

    unsigned Speed()
    {
        return speedSetting.load(std::memory_order_relaxed);
    }
}
