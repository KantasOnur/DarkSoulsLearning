// dllmain.cpp
#include "pch.h"
#include "Log.h"
#include "DXGIDLL.h"
#include "func_signatures.h"
#include "func_hooks.h"

HRESULT STDMETHODCALLTYPE CreateSwapChainHook(
	IDXGIFactory* pFactory,
	_In_ IUnknown* pDevice,
	_In_ DXGI_SWAP_CHAIN_DESC* pDesc,
	_COM_Outptr_ IDXGISwapChain** ppSwapChain)
{
	LOG("CreateSwapChainHook called!");
	return MethodHook<DXGIFnPointer::CreateSwapChain>::callOriginal(pFactory, pDevice, pDesc, ppSwapChain);
}

HRESULT WINAPI CreateDXGIFactoryHook(REFIID riid, _COM_Outptr_ void** ppFactory)
{
    HMODULE dll = DXGIDLL::getModule();
    DXGIFnPointer::CreateDXGIFactory fn_og = (DXGIFnPointer::CreateDXGIFactory)GetProcAddress(dll, "CreateDXGIFactory");
    HRESULT hr = fn_og(riid, ppFactory);
    
    void** vtable = *reinterpret_cast<void***>(*ppFactory);
	MethodHook<DXGIFnPointer::CreateSwapChain>::install(CreateSwapChainHook, vtable, 10);
    return hr;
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