#pragma once

#include "common.h"

#include <condition_variable>
#include <memory>
#include <mutex>
#include <vector>
#include <d3d11.h>
#include <winrt/Windows.Graphics.Capture.h>
#include <winrt/Windows.Graphics.DirectX.Direct3D11.h>

struct Frame {
    int width = 0;
    int height = 0;
    int64_t sequence = 0;
    Clock::time_point captured;
    std::vector<uint8_t> bgr;
};

class Capture {
public:
    Capture(HWND window, int fps);
    ~Capture();
    std::shared_ptr<const Frame> latest(int64_t after, Clock::duration timeout);
    bool fresh();

private:
    void receive(winrt::Windows::Graphics::Capture::Direct3D11CaptureFramePool const&);
    void shutdown() noexcept;

    HWND window_;
    Clock::duration interval_;
    Clock::time_point next_capture_{};
    winrt::com_ptr<ID3D11Device> graphics_;
    winrt::com_ptr<ID3D11DeviceContext> context_;
    winrt::com_ptr<ID3D11Texture2D> staging_;
    SIZE staging_size_{};
    winrt::Windows::Graphics::DirectX::Direct3D11::IDirect3DDevice device_{nullptr};
    winrt::Windows::Graphics::Capture::Direct3D11CaptureFramePool pool_{nullptr};
    winrt::Windows::Graphics::Capture::GraphicsCaptureSession session_{nullptr};
    winrt::event_token subscription_;
    winrt::Windows::Graphics::SizeInt32 pool_size_{};
    std::mutex capture_mutex_;
    bool closing_ = false;
    std::mutex frame_mutex_;
    std::condition_variable frame_ready_;
    std::shared_ptr<Frame> frame_;
    std::shared_ptr<Frame> recycled_;
    std::exception_ptr error_;
};
