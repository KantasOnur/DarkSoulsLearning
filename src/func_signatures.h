#pragma once
#include "pch.h"

namespace DXGIFnPointer
{
	typedef HRESULT(WINAPI *CreateDXGIFactory)(
        REFIID riid, 
        _COM_Outptr_ void** ppFactory);

	typedef HRESULT(WINAPI *CreateDXGIFactory1)(
        REFIID riid, 
        _COM_Outptr_ void** ppFactory);

	typedef HRESULT(WINAPI *CreateDXGIFactory2)(UINT Flags, 
        REFIID riid, 
        _COM_Outptr_ void** ppFactory);

    typedef HRESULT(STDMETHODCALLTYPE *CreateSwapChain)(
		IDXGIFactory* pFactory,                         // this pointer
        _In_ IUnknown* pDevice,
        _In_ DXGI_SWAP_CHAIN_DESC* pDesc,
        _COM_Outptr_ IDXGISwapChain** ppSwapChain);

    typedef HRESULT (STDMETHODCALLTYPE *Present)(
        IDXGISwapChain* pSwapChain,
        UINT SyncInterval,
        UINT Flags);
};
