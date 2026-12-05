// dllmain.cpp
#include "pch.h"
#include "Log.h"
#include "DXGIDLL.h"
#include "func_signatures.h"
#include "func_hooks.h"
#include "Network.h"
#include "LoadingScreen.h"
#include "GameClock.h"
#include <memory>

std::unique_ptr<Network> network;

HRESULT STDMETHODCALLTYPE PresentHook(
    IDXGISwapChain* pSwapChain,
    UINT SyncInterval,
    UINT Flags)
{
    static bool semicolonWasDown = false;
    static bool check_loading = true;

    const bool semicolonDown = (GetAsyncKeyState(VK_OEM_1) & 0x8000) != 0;
    if (semicolonDown && !semicolonWasDown)
    {
        LOG("Semicolon key pressed");
    }
    semicolonWasDown = semicolonDown;

    if (!(Flags & DXGI_PRESENT_TEST) && network && network->IsConnected())
    {
        static LoadingScreen loadingScreen;
        const ScreenState screen = check_loading ? loadingScreen.Inspect(pSwapChain)
                                                  : ScreenState::Gameplay;
        char r_byte{};
        if (network->SendAndWaitForAck(static_cast<unsigned char>(screen), r_byte))
        {
            // Reply byte: bits 0-1 the ACK (1, or 2 to request loading checks),
            // bits 2-7 the game speed (0 = keep the current speed).
            const unsigned char reply = static_cast<unsigned char>(r_byte);
            GameClock::SetSpeed(reply >> 2);
            // A request on the first gameplay frame must not be lost when
            // leaving loading mode. The request is also that frame's ACK.
            check_loading = (reply & 3) == 2 || screen != ScreenState::Gameplay;
        }
    }
    if (!network || !network->IsConnected())
    {
        GameClock::SetSpeed(1);  // nobody driving: back to real time
    }
    if (GameClock::Speed() > 1)
    {
        SyncInterval = 0;  // vsync would cap the frame rate at the monitor's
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
    
    static bool first = true;
    if(first)
    {
        void** vtable = *reinterpret_cast<void***>(*ppFactory);
	    MethodHook<DXGIFnPointer::CreateSwapChain>::install(CreateSwapChainHook, vtable, 10);
        first = false;
    }
    return hr;
}

DWORD WINAPI MainThread(LPVOID lpParam)
{
    
	Log::init();
    GameClock::Install();
    network = std::make_unique<Network>();

	DXGIDLL* dxgi = new DXGIDLL();

	Hook<DXGIFnPointer::CreateDXGIFactory>::install(CreateDXGIFactoryHook);

    if (network->Start())
    {
        network->AcceptLoop();
    }
    // MessageBox(NULL, TEXT("Proxy loaded"), TEXT("Success"), 0);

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
