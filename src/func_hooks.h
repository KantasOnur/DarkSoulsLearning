#pragma once
#include "func_signatures.h"
#include <functional>
#include "pch.h"
#include "DXGIDLL.h"
#include "Log.h"

template <typename T>
class Hook
{
private:
	T m_hook = nullptr;
	Hook() = default;
	static Hook& spawn()
	{
		static Hook<T> instance;
		return instance;
	}

public:
	static void install(T hook)
	{
		spawn().m_hook = hook;
	}
	~Hook() = default;
	static bool isInstalled()
	{

		return spawn().m_hook != nullptr;
	}

	template <typename... Args>
	static auto call(Args&&... args)
	{
		T hook = Hook::spawn().m_hook;
		return hook(std::forward<Args>(args)...);
	}
};
