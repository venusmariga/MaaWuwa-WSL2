#include "input.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <stdexcept>
#include <thread>
#include <winrt/Windows.Foundation.Collections.h>

using namespace winrt::Windows::Data::Json;

namespace {
struct Button {
    UINT down, up, flag, extra;
};
constexpr std::array<Button, 5> buttons{{
    {WM_LBUTTONDOWN, WM_LBUTTONUP, MK_LBUTTON, 0},
    {WM_RBUTTONDOWN, WM_RBUTTONUP, MK_RBUTTON, 0},
    {WM_MBUTTONDOWN, WM_MBUTTONUP, MK_MBUTTON, 0},
    {WM_XBUTTONDOWN, WM_XBUTTONUP, MK_XBUTTON1, XBUTTON1},
    {WM_XBUTTONDOWN, WM_XBUTTONUP, MK_XBUTTON2, XBUTTON2},
}};

size_t contact(winrt::hstring const& name) {
    if (name == L"left") return 0;
    if (name == L"right") return 1;
    if (name == L"middle") return 2;
    if (name == L"x1" || name == L"mouse4") return 3;
    if (name == L"x2" || name == L"mouse5") return 4;
    throw std::runtime_error("不支持的鼠标键");
}

UINT virtual_key(IJsonValue const& value) {
    if (value.ValueType() == JsonValueType::Number) {
        const auto number = value.GetNumber();
        if (number > 0 && number <= 254 && number == std::trunc(number))
            return static_cast<UINT>(number);
    } else if (value.ValueType() == JsonValueType::String) {
        const auto name = value.GetString();
        if (name.size() == 1) {
            SHORT translated = VkKeyScanW(name[0]);
            if (translated != -1)
                return LOBYTE(translated);
        }
    }
    throw std::runtime_error("不支持的键盘按键");
}

void pause(double duration) {
    std::this_thread::sleep_for(std::chrono::duration<double>(std::clamp(duration, 0.0, 10.0)));
}
}

POINT Input::point(double x, double y) const {
    if (x < 0 || y < 0)
        return position_.value_or(center_);
    return {LONG(std::min(x, 32767.0)), LONG(std::min(y, 32767.0))};
}

unsigned Input::flags() const {
    unsigned result = 0;
    for (auto id : buttons_)
        result |= buttons[id].flag;
    if (keys_.contains(VK_CONTROL) || keys_.contains(VK_LCONTROL) || keys_.contains(VK_RCONTROL))
        result |= MK_CONTROL;
    if (keys_.contains(VK_SHIFT) || keys_.contains(VK_LSHIFT) || keys_.contains(VK_RSHIFT))
        result |= MK_SHIFT;
    return result;
}

void Input::post(UINT message, WPARAM wparam, LPARAM lparam) {
    if (!PostMessageW(window_, message, wparam, lparam))
        throw std::runtime_error("PostMessage 失败，Win32 错误码 " + std::to_string(GetLastError()));
}

void Input::activate() {
    const bool foreground = GetForegroundWindow() == window_;
    if (last_foreground_ != foreground) {
        post(WM_ACTIVATE, WA_ACTIVE, 0);
        last_foreground_ = foreground;
    }
}

void Input::move(POINT position) {
    activate();
    position_ = position;
    post(WM_MOUSEMOVE, flags(), MAKELPARAM(position.x, position.y));
}

void Input::button(size_t id, bool up, bool activate_window) {
    if (!up && activate_window)
        activate();
    if (up)
        buttons_.erase(id);
    else
        buttons_.insert(id);
    const auto position = position_.value_or(center_);
    const auto& data = buttons[id];
    post(up ? data.up : data.down, MAKEWPARAM(flags(), data.extra), MAKELPARAM(position.x, position.y));
}

void Input::key(IJsonValue const& value, bool up, bool activate_window) {
    if (value.ValueType() == JsonValueType::String) {
        const auto name = value.GetString();
        if (name == L"x1" || name == L"x2" || name == L"mouse4" || name == L"mouse5") {
            button(contact(name), up, activate_window);
            return;
        }
    }
    const auto vk = virtual_key(value);
    if (!up && activate_window)
        activate();
    const auto scan = MapVirtualKeyW(vk, MAPVK_VK_TO_VSC_EX);
    // Win32 expects the scan code in bits 16–23 and the extended-key bit in bit 24.
    DWORD state = 1 | ((scan & 0xff) << 16);
    if ((scan >> 8) == 0xe0)
        state |= 1u << 24;
    if (up) {
        state |= 3u << 30;
        keys_.erase(vk);
    } else {
        keys_.insert(vk);
    }
    post(up ? WM_KEYUP : WM_KEYDOWN, vk, static_cast<LPARAM>(state));
}

void Input::release() noexcept {
    while (!keys_.empty()) {
        const auto vk = *keys_.begin();
        keys_.erase(vk);
        try { key(JsonValue::CreateNumberValue(vk), true); } catch (...) {}
    }
    while (!buttons_.empty()) {
        const auto id = *buttons_.begin();
        try { button(id, true); } catch (...) {}
    }
}

void Input::execute(winrt::hstring const& op, JsonArray const& args, int width, int height) {
    center_ = {width / 2, height / 2};
    if (op == L"send_key") {
        key(args.GetAt(0), false);
        pause(args.GetNumberAt(1));
        key(args.GetAt(0), true);
    } else if (op == L"send_key_down") {
        key(args.GetAt(0), false, args.GetBooleanAt(1));
    } else if (op == L"send_key_up") {
        key(args.GetAt(0), true);
    } else if (op == L"input_text") {
        activate();
        for (const auto code_unit : args.GetStringAt(0))
            post(WM_CHAR, code_unit, 1);
    } else if (op == L"click") {
        const auto target = point(args.GetNumberAt(0), args.GetNumberAt(1));
        const auto delay = args.GetNumberAt(5);
        const auto id = contact(args.GetStringAt(6));
        if (args.GetBooleanAt(4)) {
            move(target);
            pause(delay);
        }
        position_ = target;
        button(id, false);
        pause(delay);
        button(id, true);
    } else if (op == L"mouse_down") {
        position_ = point(args.GetNumberAt(0), args.GetNumberAt(1));
        button(contact(args.GetStringAt(3)), false);
    } else if (op == L"mouse_up") {
        button(contact(args.GetStringAt(0)), true);
    } else if (op == L"move") {
        move(point(args.GetNumberAt(0), args.GetNumberAt(1)));
    } else if (op == L"scroll") {
        auto target = point(args.GetNumberAt(0), args.GetNumberAt(1));
        move(target);
        if (!ClientToScreen(window_, &target))
            throw std::runtime_error("无法转换滚轮消息坐标");
        const auto delta = std::clamp(args.GetNumberAt(2) * WHEEL_DELTA, -32768.0, 32767.0);
        post(WM_MOUSEWHEEL, MAKEWPARAM(flags(), SHORT(delta)), MAKELPARAM(target.x, target.y));
    } else if (op == L"swipe") {
        const auto start = point(args.GetNumberAt(0), args.GetNumberAt(1));
        const auto end = point(args.GetNumberAt(2), args.GetNumberAt(3));
        const auto duration = std::clamp(args.GetNumberAt(4), 0.0, 10000.0);
        const int steps = std::max(1, int(duration / 16.0));
        const auto until = Clock::now();
        move(start);
        button(0, false);
        for (int step = 1; step <= steps; ++step) {
            const auto fraction = double(step) / steps;
            std::this_thread::sleep_until(until + std::chrono::duration<double, std::milli>(duration * fraction));
            move({LONG(std::lround(std::lerp(start.x, end.x, fraction))),
                  LONG(std::lround(std::lerp(start.y, end.y, fraction)))});
        }
        button(0, true);
        pause(args.GetNumberAt(5));
    } else {
        throw std::runtime_error("不支持的 Windows 桥接操作");
    }
}
