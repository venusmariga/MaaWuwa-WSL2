#pragma once

#include "common.h"
#include <optional>
#include <set>
#include <winrt/Windows.Data.Json.h>

class Input {
public:
    explicit Input(HWND window) : window_(window) {}
    void execute(winrt::hstring const& op, winrt::Windows::Data::Json::JsonArray const& args,
                 int width, int height);
    void release() noexcept;

private:
    POINT point(double x, double y) const;
    unsigned flags() const;
    void post(UINT message, WPARAM wparam, LPARAM lparam);
    void activate();
    void move(POINT position);
    void button(size_t contact, bool up, bool activate_window = true);
    void key(winrt::Windows::Data::Json::IJsonValue const& value, bool up, bool activate_window = true);

    HWND window_;
    std::optional<bool> last_foreground_;
    POINT center_{};
    std::optional<POINT> position_;
    std::set<size_t> buttons_;
    std::set<UINT> keys_;
};
