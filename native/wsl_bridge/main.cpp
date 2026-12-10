#include "capture.h"
#include "input.h"

#include <cstdio>
#include <fcntl.h>
#include <io.h>
#include <span>
#include <stdexcept>
#include <string_view>
#include <thread>
#include <winrt/Windows.Foundation.Collections.h>

using namespace winrt;
using namespace Windows::Data::Json;

namespace {
constexpr uint32_t max_metadata = 8192;
constexpr uint32_t max_frame = 3840 * 2160 * 3;

void write_packet(JsonObject const& data, std::span<const uint8_t> payload = {}) {
    const auto metadata = to_string(data.Stringify());
    if (metadata.empty() || metadata.size() > max_metadata || payload.size() > max_frame)
        throw std::runtime_error("Windows 桥接消息超出协议限制");
    const uint32_t header[]{uint32_t(metadata.size()), uint32_t(payload.size())};
    if (std::fwrite(header, 1, sizeof(header), stdout) != sizeof(header) ||
        std::fwrite(metadata.data(), 1, metadata.size(), stdout) != metadata.size() ||
        (!payload.empty() && std::fwrite(payload.data(), 1, payload.size(), stdout) != payload.size()) ||
        std::fflush(stdout) != 0)
        throw std::runtime_error("WSL 桥接管道已关闭");
}

std::optional<JsonObject> read_request() {
    uint32_t header[2]{};
    const auto read = std::fread(header, 1, sizeof(header), stdin);
    if (read == 0 && std::feof(stdin))
        return std::nullopt;
    if (read != sizeof(header) || !header[0] || header[0] > max_metadata || header[1] != 0)
        throw std::runtime_error("Windows 桥接请求头无效");
    std::string metadata(header[0], '\0');
    if (std::fread(metadata.data(), 1, metadata.size(), stdin) != metadata.size())
        throw std::runtime_error("Windows 桥接请求不完整");
    return JsonObject::Parse(to_hstring(metadata));
}

JsonObject status(bool ok, hstring const& error = {}) {
    JsonObject data;
    data.Insert(L"ok", JsonValue::CreateBooleanValue(ok));
    if (!ok)
        data.Insert(L"error", JsonValue::CreateStringValue(error));
    return data;
}

HWND find_game_window() {
    struct Search {
        HWND first{};
        HWND foreground = GetForegroundWindow();
    } search;
    EnumWindows([](HWND hwnd, LPARAM context) -> BOOL {
        if (!IsWindowVisible(hwnd))
            return TRUE;
        wchar_t class_name[256]{};
        GetClassNameW(hwnd, class_name, ARRAYSIZE(class_name));
        if (std::wstring_view(class_name) != L"UnrealWindow")
            return TRUE;
        DWORD pid = 0;
        GetWindowThreadProcessId(hwnd, &pid);
        auto process = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pid);
        if (!process)
            return TRUE;
        wchar_t path[32768]{};
        DWORD length = ARRAYSIZE(path);
        const bool found = QueryFullProcessImageNameW(process, 0, path, &length) != FALSE;
        CloseHandle(process);
        if (!found)
            return TRUE;
        const std::wstring_view full(path, length);
        const auto filename = full.substr(full.find_last_of(L"\\/") + 1);
        if (_wcsicmp(filename.data(), L"client-win64-shipping.exe"))
            return TRUE;
        auto& match = *reinterpret_cast<Search*>(context);
        if (!match.first || hwnd == match.foreground)
            match.first = hwnd;
        return hwnd != match.foreground;
    }, reinterpret_cast<LPARAM>(&search));
    return search.first;
}

void dimensions(JsonObject const& data, Frame const& frame) {
    data.Insert(L"width", JsonValue::CreateNumberValue(frame.width));
    data.Insert(L"height", JsonValue::CreateNumberValue(frame.height));
}

bool serve(HWND window, int fps) {
    if (!window)
        throw std::runtime_error("请先打开鸣潮并进入游戏");
    if (!visible(window))
        throw std::runtime_error("请先恢复鸣潮窗口");
    Capture capture(window, fps);
    auto first = capture.latest(-1, 4s);
    if (!first)
        throw std::runtime_error("WGC 未返回有效画面");

    Input input(window);
    std::mutex input_mutex;
    auto last_activity = Clock::now();
    std::mutex physical_f_mutex;
    Clock::time_point physical_f{};
    unsigned f_press = 0;
    std::jthread watchdog([&](std::stop_token stop) {
        bool was_down = (GetAsyncKeyState('F') & 0x8000) != 0;
        auto next_check = Clock::now();
        while (!stop.stop_requested()) {
            const auto now = Clock::now();
            const bool down = (GetAsyncKeyState('F') & 0x8000) != 0;
            if (down && !was_down && GetForegroundWindow() == window) {
                std::lock_guard lock(physical_f_mutex);
                physical_f = now;
                ++f_press;
            }
            was_down = down;
            if (now >= next_check) {
                std::unique_lock lock(input_mutex, std::try_to_lock);
                if (lock && (now - last_activity > 1500ms || !visible(window) || !capture.fresh()))
                    input.release();
                next_check = now + 100ms;
            }
            std::this_thread::sleep_for(5ms);
        }
    });

    bool keep_open = true;
    try {
        auto hello = status(true);
        hello.Insert(L"attached", JsonValue::CreateBooleanValue(true));
        wchar_t title[256]{};
        GetWindowTextW(window, title, ARRAYSIZE(title));
        hello.Insert(L"title", JsonValue::CreateStringValue(title));
        hello.Insert(L"capture", JsonValue::CreateStringValue(L"WGC FramePool"));
        hello.Insert(L"fps_limit", JsonValue::CreateNumberValue(fps));
        dimensions(hello, *first);
        first.reset();
        write_packet(hello);

        while (auto request = read_request()) {
            {
                std::lock_guard lock(input_mutex);
                last_activity = Clock::now();
            }
            const auto op = request->GetNamedString(L"op", L"");
            if (op == L"close") {
                write_packet(status(true));
                keep_open = false;
                break;
            }
            if (op == L"detach") {
                std::lock_guard lock(input_mutex);
                input.release();
                auto response = status(true);
                response.Insert(L"attached", JsonValue::CreateBooleanValue(false));
                write_packet(response);
                break;
            }
            if (op == L"frame") {
                if (!IsWindow(window))
                    throw std::runtime_error("鸣潮窗口已关闭");
                const auto after = request->GetNamedNumber(L"after", -1);
                if (after < -1 || after > 9007199254740991.0)
                    throw std::runtime_error("Windows 桥接帧序号无效");
                const auto frame = capture.latest(static_cast<int64_t>(after), 150ms);
                const auto now = Clock::now();
                const double age = frame ? seconds(now - frame->captured) : 0.0;
                const bool can_see = visible(window);
                auto response = status(true);
                response.Insert(L"seq", JsonValue::CreateNumberValue(frame ? double(frame->sequence) : -1.0));
                response.Insert(L"age", JsonValue::CreateNumberValue(age));
                response.Insert(L"visible", JsonValue::CreateBooleanValue(can_see));
                response.Insert(L"foreground", JsonValue::CreateBooleanValue(GetForegroundWindow() == window));
                // Monotonic time origins differ between Windows and WSL. Send elapsed time.
                {
                    std::lock_guard lock(physical_f_mutex);
                    response.Insert(L"f_press", JsonValue::CreateNumberValue(f_press));
                    response.Insert(L"f_age", JsonValue::CreateNumberValue(f_press ?
                        std::max(0.0, seconds(now - physical_f)) : -1.0));
                }
                if (frame && can_see && age <= 0.5 && double(frame->sequence) > after) {
                    dimensions(response, *frame);
                    write_packet(response, frame->bgr);
                } else {
                    write_packet(response);
                }
                continue;
            }
            std::lock_guard lock(input_mutex);
            auto response = status(true);
            try {
                if (op == L"release_inputs" || op == L"exit_game") {
                    input.release();
                    if (op == L"exit_game" && IsWindow(window) && !PostMessageW(window, WM_CLOSE, 0, 0))
                        throw std::runtime_error("无法关闭鸣潮窗口");
                } else {
                    if (!visible(window) || !capture.fresh())
                        throw std::runtime_error("输入已暂停，WGC 画面不可用");
                    const auto frame = capture.latest(-1, 0ms);
                    input.execute(op, request->GetNamedArray(L"args", JsonArray()), frame->width, frame->height);
                }
            } catch (const std::exception& error) {
                input.release();
                response = status(false, to_hstring(error.what()));
            } catch (const hresult_error& error) {
                input.release();
                response = status(false, error.message());
            }
            const bool exiting = op == L"exit_game" && response.GetNamedBoolean(L"ok");
            if (exiting)
                response.Insert(L"attached", JsonValue::CreateBooleanValue(false));
            write_packet(response);
            if (exiting)
                break;
        }
    } catch (...) {
        watchdog.request_stop();
        watchdog.join();
        input.release();
        throw;
    }
    watchdog.request_stop();
    watchdog.join();
    input.release();
    return keep_open;
}

void serve_idle(HWND window, int fps) {
    auto hello = status(true);
    hello.Insert(L"attached", JsonValue::CreateBooleanValue(false));
    write_packet(hello);
    while (auto request = read_request()) {
        const auto op = request->GetNamedString(L"op", L"");
        if (op == L"close") {
            write_packet(status(true));
            return;
        }
        hstring error;
        if (op == L"attach") {
            try {
                if (!serve(window ? window : find_game_window(), fps))
                    return;
                continue;
            } catch (const std::exception& exception) {
                error = to_hstring(exception.what());
            } catch (const hresult_error& exception) {
                error = exception.message();
            }
        } else {
            error = L"Windows 桥接尚未连接鸣潮";
        }
        auto response = status(false, error);
        response.Insert(L"attached", JsonValue::CreateBooleanValue(false));
        write_packet(response);
    }
}
}

int wmain(int argc, wchar_t** argv) {
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    init_apartment();
    hstring error;
    try {
        int fps = 60;
        HWND window = nullptr;
        bool defer_attach = false;
        for (int index = 1; index < argc; ++index) {
            const std::wstring_view option(argv[index]);
            if (option == L"--fps" && index + 1 < argc) {
                fps = std::stoi(argv[++index]);
                if (fps < 1 || fps > 120)
                    throw std::runtime_error("--fps 必须在 1 至 120 之间");
            } else if (option == L"--defer-attach") {
                defer_attach = true;
#ifdef MAAWUWA_BRIDGE_TEST_WINDOW
            } else if (option == L"--test-hwnd" && index + 1 < argc) {
                window = reinterpret_cast<HWND>(std::stoull(argv[++index]));
                if (!IsWindow(window))
                    throw std::runtime_error("无效的测试窗口");
#endif
            } else {
                throw std::runtime_error("无法识别 Windows 桥接启动参数");
            }
        }
        if (defer_attach)
            serve_idle(window, fps);
        else
            serve(window ? window : find_game_window(), fps);
        return 0;
    } catch (const std::exception& exception) {
        error = to_hstring(exception.what());
    } catch (const hresult_error& exception) {
        error = exception.message();
    }
    try { write_packet(status(false, error)); } catch (...) {}
    return 1;
}
