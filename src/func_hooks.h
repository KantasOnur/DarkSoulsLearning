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

template <typename T>
class MethodHook
{
private:
	T m_hook = nullptr;
	T m_original = nullptr;

	MethodHook() = default;
	static MethodHook& spawn()
	{
		static MethodHook<T> instance;
		return instance;
	}

public:

	static void install(T hook, void** vtable, unsigned int index)
	{
		auto& inst = spawn();
		DWORD oldProtect;
		VirtualProtect(
			&vtable[index],
			sizeof(void*),
			PAGE_EXECUTE_READWRITE,
			&oldProtect
		);

		if (!inst.m_original)
		{
			inst.m_original = reinterpret_cast<T>(vtable[index]);
			LOG("original function: %p", inst.m_original);
		}

		inst.m_hook = hook;

		vtable[index] = reinterpret_cast<void*>(hook);

		VirtualProtect(
			&vtable[index],
			sizeof(void*),
			oldProtect,
			&oldProtect
		);
	}



	~MethodHook() = default;
	static bool isInstalled()
	{

		return spawn().m_original != nullptr;
	}

	template <typename... Args>
	static auto callOriginal(Args&&... args)
	{
		T original = MethodHook::spawn().m_original;
		LOG("calling this %p", original);
		return original(std::forward<Args>(args)...);
	}

	template <typename... Args>
	static auto callHook(Args&&... args)
	{
		T hook = MethodHook::spawn().m_hook;
		return hook(std::forward<Args>(args)...);
	}
};