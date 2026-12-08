#pragma once

#include <windows.h>
#include <chrono>

using Clock = std::chrono::steady_clock;
using namespace std::chrono_literals;

inline bool visible(HWND window) {
    return IsWindowVisible(window) && !IsIconic(window);
}

inline double seconds(Clock::duration duration) {
    return std::chrono::duration<double>(duration).count();
}
