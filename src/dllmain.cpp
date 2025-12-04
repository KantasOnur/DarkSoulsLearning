// dllmain.cpp
#include "pch.h"
#include "Log.h"
#include "DXGIDLL.h"
#include "func_signatures.h"
#include "func_hooks.h"

HRESULT WINAPI CreateDXGIFactoryHook(REFIID riid, _COM_Outptr_ void** ppFactory)
{
    HMODULE dll = DXGIDLL::getModule();
    LOG("YABADABADOOOO!");
    DXGIFnPointer::CreateDXGIFactory fn_og = (DXGIFnPointer::CreateDXGIFactory)GetProcAddress(dll, "CreateDXGIFactory");
    return fn_og(riid, ppFactory);
}

DWORD WINAPI MainThread(LPVOID lpParam)
{
	Log::init();
	DXGIDLL* dxgi = new DXGIDLL();

	Hook<DXGIFnPointer::CreateDXGIFactory>::install(CreateDXGIFactoryHook);
    MessageBox(NULL, TEXT("Proxy loaded"), TEXT("Success"), 0);

    return 0;
}

BOOL WINAPI DllMain(HINSTANCE hinstDLL, DWORD ul_reason_for_call, LPVOID lpvReserved)
{
    DXGIDLL* dxgi = nullptr;

    if (ul_reason_for_call == DLL_PROCESS_ATTACH)
    {
        DisableThreadLibraryCalls(hinstDLL);
        CreateThread(nullptr, 0, MainThread, nullptr, 0, nullptr);
    }

    return true;
}