#include "pch.h"
#include "LoadingScreen.h"
#include <algorithm>

using Microsoft::WRL::ComPtr;

ScreenState LoadingScreen::Inspect(IDXGISwapChain* swapChain)
{
    ComPtr<ID3D11Texture2D> backBuffer;
    ComPtr<ID3D11Device> device;
    if (FAILED(swapChain->GetBuffer(0, IID_PPV_ARGS(&backBuffer))) ||
        FAILED(swapChain->GetDevice(IID_PPV_ARGS(&device))))
        return ScreenState::Unknown;

    D3D11_TEXTURE2D_DESC desc{};
    backBuffer->GetDesc(&desc);
    const bool bgra = desc.Format == DXGI_FORMAT_B8G8R8A8_UNORM ||
                      desc.Format == DXGI_FORMAT_B8G8R8A8_UNORM_SRGB;
    const bool rgba = desc.Format == DXGI_FORMAT_R8G8B8A8_UNORM ||
                      desc.Format == DXGI_FORMAT_R8G8B8A8_UNORM_SRGB;
    if ((!bgra && !rgba) || !desc.Width || !desc.Height)
        return ScreenState::Unknown;

    if (!m_staging || m_device.Get() != device.Get() ||
        desc.Width != m_desc.Width || desc.Height != m_desc.Height ||
        desc.Format != m_desc.Format || desc.SampleDesc.Count != m_desc.SampleDesc.Count ||
        desc.SampleDesc.Quality != m_desc.SampleDesc.Quality)
    {
        m_staging.Reset();
        m_resolved.Reset();
        m_device = device;
        m_desc = desc;
        D3D11_TEXTURE2D_DESC copy = desc;
        copy.MipLevels = 1;
        copy.ArraySize = 1;
        copy.SampleDesc = {1, 0};
        copy.BindFlags = 0;
        copy.MiscFlags = 0;
        copy.Usage = D3D11_USAGE_STAGING;
        copy.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
        if (FAILED(device->CreateTexture2D(&copy, nullptr, &m_staging)))
            return ScreenState::Unknown;
        if (desc.SampleDesc.Count > 1)
        {
            copy.Usage = D3D11_USAGE_DEFAULT;
            copy.CPUAccessFlags = 0;
            if (FAILED(device->CreateTexture2D(&copy, nullptr, &m_resolved)))
            {
                m_staging.Reset();
                return ScreenState::Unknown;
            }
        }
    }

    ComPtr<ID3D11DeviceContext> context;
    device->GetImmediateContext(&context);
    if (m_resolved)
    {
        context->ResolveSubresource(m_resolved.Get(), 0, backBuffer.Get(), 0, desc.Format);
        context->CopyResource(m_staging.Get(), m_resolved.Get());
    }
    else
        context->CopyResource(m_staging.Get(), backBuffer.Get());

    D3D11_MAPPED_SUBRESOURCE mapped{};
    // Deliberately read the current frame: a delayed read could stop the game
    // on the first loading frame while Python waits for input.
    if (FAILED(context->Map(m_staging.Get(), 0, D3D11_MAP_READ, 0, &mapped)))
        return ScreenState::Unknown;

    unsigned dark = 0, samples = 0, edgeDark = 0, edgeSamples = 0, hudColor = 0;
    const unsigned columns = (std::min)(desc.Width, 160u);
    const unsigned rows = (std::min)(desc.Height, 90u);
    for (unsigned gy = 0; gy < rows; ++gy)
        for (unsigned gx = 0; gx < columns; ++gx)
        {
            const unsigned x = gx * desc.Width / columns;
            const unsigned y = gy * desc.Height / rows;
            const auto* pixel = static_cast<const unsigned char*>(mapped.pData) +
                                y * mapped.RowPitch + x * 4;
            const unsigned r = pixel[bgra ? 2 : 0], g = pixel[1], b = pixel[bgra ? 0 : 2];
            const bool black = (std::max)({r, g, b}) <= 24;
            ++samples;
            dark += black;
            // Loading cards have dark margins; letterboxed gameplay alone
            // cannot pass the separate full-frame darkness check.
            if (gx < columns / 10 || gx >= columns * 9 / 10 ||
                gy < rows / 10 || gy >= rows * 9 / 10)
            {
                ++edgeSamples;
                edgeDark += black;
            }
            // Reject dark gameplay with visible red HP / green stamina bars.
            if (gx < columns / 2 && gy < rows / 5 &&
                ((r > 60 && r > g * 2 && r > b * 2) ||
                 (g > 60 && g > r * 3 / 2 && g > b * 3 / 2)))
                ++hudColor;
        }
    context->Unmap(m_staging.Get(), 0);

    // Visual heuristic, including black fades. Tune against real captures;
    // very dark HUD-less gameplay or menus may also match.
    const bool loading = dark * 100 >= samples * 85 &&
                         edgeDark * 100 >= edgeSamples * 95 && hudColor < 8;
    return loading ? ScreenState::Loading : ScreenState::Gameplay;
}
