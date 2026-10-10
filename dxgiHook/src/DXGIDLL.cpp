#include "pch.h"
#include "DXGIDLL.h"
#include "func_signatures.h"
#include "Log.h"

HMODULE DXGIDLL::m_module = nullptr;
int DXGIDLL::m_instanceCount = 0;


DXGIDLL::DXGIDLL()
{
	if (m_instanceCount == 0)
	{
		char originalDLLPath[MAX_PATH];
		if (!GetSystemDirectoryA(originalDLLPath, MAX_PATH))
		{
			MessageBox(NULL, TEXT("Failed to Retrieve System Directory"), TEXT("Failure"), 0);
		}
		strcat_s(originalDLLPath, MAX_PATH * sizeof(char), "\\dxgi.dll");
		m_module = LoadLibraryA(originalDLLPath);

		if (!m_module)
		{
			MessageBox(NULL, TEXT("Failed to Load Proxy DLL"), TEXT("Failure"), 0);
		}
	}
	m_instanceCount++;
}

DXGIDLL::~DXGIDLL()
{
	m_instanceCount--;
	if (m_instanceCount == 0 && m_module)
	{
		FreeLibrary(m_module);
		m_module = nullptr;
		MessageBox(NULL, TEXT("Freed dxgi"), TEXT("Success"), 0);
	}
}

HMODULE DXGIDLL::getModule()
{
	return m_module;
}
