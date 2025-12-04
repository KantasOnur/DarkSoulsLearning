#pragma once
class DXGIDLL
{
private:
	static HMODULE m_module;
	static int m_instanceCount;
public:
	DXGIDLL();
	~DXGIDLL();

	static HMODULE getModule();
};

