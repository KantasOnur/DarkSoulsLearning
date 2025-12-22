// dllmain.cpp
#include "pch.h"
#include "Log.h"
#include "DXGIDLL.h"
#include "func_signatures.h"
#include "func_hooks.h"


HRESULT STDMETHODCALLTYPE PresentHook(
    IDXGISwapChain* pSwapChain,
    UINT SyncInterval,
    UINT Flags)
{
    if (GetAsyncKeyState(VK_OEM_1) & 0x8000)
    {
        LOG("Semicolon key pressed! Clearing back buffer.");

        ID3D11Device* device = nullptr;
        HRESULT hr = pSwapChain->GetDevice(__uuidof(ID3D11Device), reinterpret_cast<void**>(&device));
        if (FAILED(hr))
            return MethodHook<DXGIFnPointer::Present>::callOriginal(pSwapChain, SyncInterval, Flags);

        ID3D11DeviceContext* context = nullptr;
        device->GetImmediateContext(&context);

        ID3D11Texture2D* backBuffer = nullptr;
        hr = pSwapChain->GetBuffer(0, __uuidof(ID3D11Texture2D), reinterpret_cast<void**>(&backBuffer));
        if (SUCCEEDED(hr))
        {
            ID3D11RenderTargetView* rtv = nullptr;
            device->CreateRenderTargetView(backBuffer, nullptr, &rtv);

            if (rtv)
            {
                FLOAT clearColor[4] = { 0.0f, 1.0f, 0.0f, 1.0f }; // RGBA green
                context->ClearRenderTargetView(rtv, clearColor);
                rtv->Release();
            }

            backBuffer->Release();
        }

        if (context) context->Release();
        if (device) device->Release();
    }

    return MethodHook<DXGIFnPointer::Present>::callOriginal(pSwapChain, SyncInterval, Flags);
}


HRESULT STDMETHODCALLTYPE CreateSwapChainHook(
	IDXGIFactory* pFactory,
	_In_ IUnknown* pDevice,
	_In_ DXGI_SWAP_CHAIN_DESC* pDesc,
	_COM_Outptr_ IDXGISwapChain** ppSwapChain)
{
	LOG("CreateSwapChainHook called!");
	HRESULT hr = MethodHook<DXGIFnPointer::CreateSwapChain>::callOriginal(pFactory, pDevice, pDesc, ppSwapChain);
	
	void** vtable = *reinterpret_cast<void***>(*ppSwapChain);
	MethodHook<DXGIFnPointer::Present>::install(PresentHook, vtable, 8);
    return hr;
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