#include "pch.h"
#include "func_hooks.h"
#include "DXGIDLL.h"
#include "Log.h"


extern "C" HRESULT WINAPI CreateDXGIFactory(REFIID riid, _COM_Outptr_ void** ppFactory)
{
	if (Hook<DXGIFnPointer::CreateDXGIFactory>::isInstalled())
	{
		return Hook<DXGIFnPointer::CreateDXGIFactory>::call(riid, ppFactory);
	}

	// if not installed just forward it to original function
	HMODULE dll = DXGIDLL::getModule();
	LOG("WAZZAAAP");
	DXGIFnPointer::CreateDXGIFactory fn_og = (DXGIFnPointer::CreateDXGIFactory)GetProcAddress(dll, "CreateDXGIFactory");
	return fn_og(riid, ppFactory);
}

HRESULT WINAPI CreateDXGIFactory1(REFIID riid, _COM_Outptr_ void** ppFactory)
{
	HMODULE dll = DXGIDLL::getModule();
	LOG("DXGI DLL Module Address: %p", dll);

	DXGIFnPointer::CreateDXGIFactory1 fn_og = (DXGIFnPointer::CreateDXGIFactory1)GetProcAddress(dll, "CreateDXGIFactory1");
	return fn_og(riid, ppFactory);
}

HRESULT WINAPI CreateDXGIFactory2(UINT Flags, REFIID riid, _COM_Outptr_ void** ppFactory)
{
	HMODULE dll = DXGIDLL::getModule();
	LOG("DXGI DLL Module Address: %p", dll);
	DXGIFnPointer::CreateDXGIFactory2 fn_og = (DXGIFnPointer::CreateDXGIFactory2)GetProcAddress(dll, "CreateDXGIFactory2");
	return fn_og(Flags, riid, ppFactory);
}