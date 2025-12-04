// pch.h: This is a precompiled header file.
// Files listed below are compiled only once, improving build performance for future builds.
// This also affects IntelliSense performance, including code completion and many code browsing features.
// However, files listed here are ALL re-compiled if any one of them is updated between builds.
// Do not add files here that you will be updating frequently as this negates the performance advantage.

#ifndef PCH_H
#define PCH_H

// add headers that you want to pre-compile here
#include "framework.h"
#include <d3d11.h>
#include <dxgi.h>
#include <dxgi1_3.h>

#include <functional>

#include <cassert>
#include <wrl/client.h>  // For Microsoft::WRL::ComPtr
#include <iostream>

#include <vector>

#endif //PCH_H
