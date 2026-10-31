#pragma once

#include <d3d11.h>
#include <dxgi.h>
#include <wrl/client.h>

// Wire values preserve the old one-byte frame notification (1).
enum class ScreenState : unsigned char { Gameplay = 1, Loading = 2, Unknown = 3 };

class LoadingScreen
{
public:
    ScreenState Inspect(IDXGISwapChain* swapChain);

private:
    Microsoft::WRL::ComPtr<ID3D11Texture2D> m_staging;
    Microsoft::WRL::ComPtr<ID3D11Texture2D> m_resolved;
    Microsoft::WRL::ComPtr<ID3D11Device> m_device;
    D3D11_TEXTURE2D_DESC m_desc{};
};
