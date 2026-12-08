#include "capture.h"

#include <dwmapi.h>
#include <windows.graphics.capture.interop.h>
#include <windows.graphics.directx.direct3d11.interop.h>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Foundation.Metadata.h>
#include <winrt/Windows.Graphics.DirectX.h>
#include <algorithm>
#include <cmath>
#include <stdexcept>

using namespace winrt;
using winrt::Windows::Graphics::SizeInt32;
using winrt::Windows::Graphics::Capture::Direct3D11CaptureFramePool;
using winrt::Windows::Graphics::Capture::GraphicsCaptureItem;
using winrt::Windows::Graphics::Capture::GraphicsCaptureSession;
using winrt::Windows::Graphics::DirectX::DirectXPixelFormat;

Capture::Capture(HWND window, int fps) :
    window_(window), interval_(std::chrono::duration_cast<Clock::duration>(std::chrono::duration<double>(1.0 / fps))) {
    if (!GraphicsCaptureSession::IsSupported())
        throw std::runtime_error("当前 Windows 环境不支持 WGC");

    check_hresult(D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr,
        D3D11_CREATE_DEVICE_BGRA_SUPPORT, nullptr, 0, D3D11_SDK_VERSION, graphics_.put(), nullptr, context_.put()));
    com_ptr<IInspectable> device;
    check_hresult(CreateDirect3D11DeviceFromDXGIDevice(graphics_.as<IDXGIDevice>().get(), device.put()));
    device_ = device.as<winrt::Windows::Graphics::DirectX::Direct3D11::IDirect3DDevice>();
    auto interop = get_activation_factory<GraphicsCaptureItem, IGraphicsCaptureItemInterop>();
    GraphicsCaptureItem item{nullptr};
    check_hresult(interop->CreateForWindow(window, guid_of<GraphicsCaptureItem>(), put_abi(item)));
    pool_size_ = item.Size();
    pool_ = Direct3D11CaptureFramePool::CreateFreeThreaded(device_, DirectXPixelFormat::B8G8R8A8UIntNormalized,
                                                           2, pool_size_);
    session_ = pool_.CreateCaptureSession(item);
    if (winrt::Windows::Foundation::Metadata::ApiInformation::IsPropertyPresent(
            L"Windows.Graphics.Capture.GraphicsCaptureSession", L"IsCursorCaptureEnabled"))
        session_.IsCursorCaptureEnabled(false);
    subscription_ = pool_.FrameArrived([this](auto const& sender, auto const&) { receive(sender); });
    try {
        session_.StartCapture();
    } catch (...) {
        shutdown();
        throw;
    }
}

Capture::~Capture() {
    shutdown();
}

void Capture::shutdown() noexcept {
    {
        std::lock_guard lock(capture_mutex_);
        closing_ = true;
    }
    pool_.FrameArrived(subscription_);
    try {
        session_.Close();
        pool_.Close();
    } catch (...) {
    }
}

std::shared_ptr<const Frame> Capture::latest(int64_t after, Clock::duration timeout) {
    std::unique_lock lock(frame_mutex_);
    frame_ready_.wait_for(lock, timeout, [&] { return error_ || (frame_ && frame_->sequence > after); });
    if (error_)
        std::rethrow_exception(error_);
    return frame_;
}

bool Capture::fresh() {
    std::lock_guard lock(frame_mutex_);
    return frame_ && !error_ && Clock::now() - frame_->captured <= 500ms;
}

static RECT client_crop(HWND window, SizeInt32 size) {
    RECT client{};
    if (!GetClientRect(window, &client) || client.right <= 0 || client.bottom <= 0)
        return {};
    if (size.Width == client.right && size.Height == client.bottom)
        return client;

    POINT origin{};
    if (!ClientToScreen(window, &origin))
        return {};
    RECT bounds{};
    if (FAILED(DwmGetWindowAttribute(window, DWMWA_EXTENDED_FRAME_BOUNDS, &bounds, sizeof(bounds))) ||
        bounds.right - bounds.left != size.Width || bounds.bottom - bounds.top != size.Height) {
        if (!GetWindowRect(window, &bounds) ||
            bounds.right - bounds.left != size.Width || bounds.bottom - bounds.top != size.Height)
            return {};  // Client geometry can change while WGC is still draining the old size.
    }
    const LONG x = origin.x - bounds.left;
    const LONG y = origin.y - bounds.top;
    if (x < 0 || y < 0 || x + client.right > size.Width || y + client.bottom > size.Height)
        return {};
    return {x, y, x + client.right, y + client.bottom};
}

void Capture::receive(Direct3D11CaptureFramePool const& sender) {
    std::lock_guard callback(capture_mutex_);
    if (closing_)
        return;
    try {
        auto source = sender.TryGetNextFrame();
        if (!source || !visible(window_))
            return;
        const auto arrived = Clock::now();
        if (arrived + 1ms < next_capture_)
            return;
        const auto size = source.ContentSize();
        if (size.Width <= 0 || size.Height <= 0)
            return;
        if (size.Width != pool_size_.Width || size.Height != pool_size_.Height) {
            source.Close();
            sender.Recreate(device_, DirectXPixelFormat::B8G8R8A8UIntNormalized, 2, size);
            pool_size_ = size;
            return;
        }

        const auto crop = client_crop(window_, size);
        const int width = crop.right - crop.left;
        const int height = crop.bottom - crop.top;
        if (!width || !height)
            return;
        if (width < 1280 || height < 720 || std::abs(double(width) / height - 16.0 / 9) > 0.01 ||
            uint64_t(width) * height > 3840 * 2160)
            throw std::runtime_error("游戏客户区需要 16:9、至少 1280x720，且像素数不超过 3840x2160");

        if (!staging_ || staging_size_.cx != width || staging_size_.cy != height) {
            D3D11_TEXTURE2D_DESC desc{};
            desc.Width = width;
            desc.Height = height;
            desc.MipLevels = desc.ArraySize = desc.SampleDesc.Count = 1;
            desc.Format = DXGI_FORMAT_B8G8R8A8_UNORM;
            desc.Usage = D3D11_USAGE_STAGING;
            desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
            staging_ = nullptr;
            check_hresult(graphics_->CreateTexture2D(&desc, nullptr, staging_.put()));
            staging_size_ = {width, height};
        }

        auto access = source.Surface().as<::Windows::Graphics::DirectX::Direct3D11::IDirect3DDxgiInterfaceAccess>();
        com_ptr<ID3D11Texture2D> texture;
        check_hresult(access->GetInterface(__uuidof(ID3D11Texture2D), texture.put_void()));
        D3D11_BOX box{UINT(crop.left), UINT(crop.top), 0, UINT(crop.right), UINT(crop.bottom), 1};
        context_->CopySubresourceRegion(staging_.get(), 0, 0, 0, 0, texture.get(), 0, &box);

        auto next = recycled_ && recycled_.use_count() == 1 ? std::move(recycled_) : std::make_shared<Frame>();
        next->bgr.resize(size_t(width) * height * 3);
        D3D11_MAPPED_SUBRESOURCE mapped{};
        check_hresult(context_->Map(staging_.get(), 0, D3D11_MAP_READ, 0, &mapped));
        auto out = next->bgr.data();
        for (int row = 0; row < height; ++row) {
            const auto* in = static_cast<const uint8_t*>(mapped.pData) + size_t(row) * mapped.RowPitch;
            for (int col = 0; col < width; ++col, in += 4) {
                *out++ = in[0];
                *out++ = in[1];
                *out++ = in[2];
            }
        }
        context_->Unmap(staging_.get(), 0);
        if (std::none_of(next->bgr.begin(), next->bgr.end(), [](auto value) { return value != 0; }))
            return;

        next->width = width;
        next->height = height;
        next->captured = arrived;
        next_capture_ = next_capture_ > arrived - interval_ ? next_capture_ + interval_ : arrived + interval_;
        std::lock_guard lock(frame_mutex_);
        next->sequence = frame_ ? frame_->sequence + 1 : 0;
        recycled_ = std::exchange(frame_, std::move(next));
        frame_ready_.notify_all();
    } catch (...) {
        std::lock_guard lock(frame_mutex_);
        error_ = std::current_exception();
        frame_ready_.notify_all();
    }
}
