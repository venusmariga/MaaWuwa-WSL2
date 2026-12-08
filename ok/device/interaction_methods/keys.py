# Windows virtual-key values are shared by the Windows input bridge and Linux task validation.

PYDIRECT_KEY_MAP = {
    'alt_l': 'altleft',
    'alt_r': 'altright',
    'lalt': 'altleft',
    'ralt': 'altright',
    'ctrl_l': 'ctrlleft',
    'ctrl_r': 'ctrlright',
    'lctrl': 'ctrlleft',
    'rctrl': 'ctrlright',
    'lcontrol': 'ctrlleft',
    'rcontrol': 'ctrlright',
    'shift_l': 'shiftleft',
    'shift_r': 'shiftright',
    'lshift': 'shiftleft',
    'rshift': 'shiftright',
    'page_up': 'pageup',
    'page_down': 'pagedown',
    'caps_lock': 'capslock',
    'num_lock': 'numlock',
    'scroll_lock': 'scrolllock',
    'print_screen': 'printscreen',
    'cmd': 'win',
    'cmd_l': 'win',
    'cmd_r': 'win',
    'command': 'win',
    'meta': 'win',
    'windows': 'win',
}



def normalize_pydirect_key(key):
    key = str(key)
    return PYDIRECT_KEY_MAP.get(key.lower(), key)



vk_key_dict = {
    'F1': 0x70,
    'F2': 0x71,
    'F3': 0x72,
    'F4': 0x73,
    'F5': 0x74,
    'F6': 0x75,
    'F7': 0x76,
    'F8': 0x77,
    'F9': 0x78,
    'F10': 0x79,
    'F11': 0x7a,
    'F12': 0x7b,
    'ESC': 0x1b,
    'CTRL': 0x11,
    'CONTROL': 0x11,
    'LCTRL': 0xa2,
    'RCTRL': 0xa3,
    'CTRL_L': 0xa2,
    'CTRL_R': 0xa3,
    'LCONTROL': 0xa2,
    'RCONTROL': 0xa3,
    'ALT': 0x12,
    'LALT': 0xa4,
    'RALT': 0xa5,
    'ALT_L': 0xa4,
    'ALT_R': 0xa5,
    'SHIFT': 0x10,
    'LSHIFT': 0xa0,
    'RSHIFT': 0xa1,
    'SHIFT_L': 0xa0,
    'SHIFT_R': 0xa1,
    'TAB': 0x9,
    'ENTER': 0xd,
    'RETURN': 0xd,
    'SPACE': 0x20,
    'LEFT': 0x25,
    'UP': 0x26,
    'RIGHT': 0x27,
    'DOWN': 0x28,
    'BACKSPACE': 0x8,
    'PAGEUP': 0x21,
    'PAGE_UP': 0x21,
    'PAGEDOWN': 0x22,
    'PAGE_DOWN': 0x22,
    'HOME': 0x24,
    'END': 0x23,
    'INSERT': 0x2d,
    'DELETE': 0x2e,
    'CAPSLOCK': 0x14,
    'CAPS_LOCK': 0x14,
    'NUMLOCK': 0x90,
    'NUM_LOCK': 0x90,
    'SCROLLLOCK': 0x91,
    'SCROLL_LOCK': 0x91,
    'PRINTSCREEN': 0x2c,
    'PRINT_SCREEN': 0x2c,
    'WIN': 0x5b,
    'WINDOWS': 0x5b,
    'COMMAND': 0x5b,
    'CMD': 0x5b,
    'CMD_L': 0x5b,
    'CMD_R': 0x5c,
    'META': 0x5b,
    # Add more keys as needed
}



ADB_KEY_MAP = {
    'esc': 'KEYCODE_ESCAPE',
    'enter': 'KEYCODE_ENTER',
    'return': 'KEYCODE_ENTER',
    'space': 'KEYCODE_SPACE',
    'backspace': 'KEYCODE_DEL',
    'delete': 'KEYCODE_FORWARD_DEL',
    'tab': 'KEYCODE_TAB',
    'home': 'KEYCODE_HOME',
    'pageup': 'KEYCODE_PAGE_UP',
    'page_up': 'KEYCODE_PAGE_UP',
    'pagedown': 'KEYCODE_PAGE_DOWN',
    'page_down': 'KEYCODE_PAGE_DOWN',
    'up': 'KEYCODE_DPAD_UP',
    'down': 'KEYCODE_DPAD_DOWN',
    'left': 'KEYCODE_DPAD_LEFT',
    'right': 'KEYCODE_DPAD_RIGHT',
    'alt': 'KEYCODE_ALT_LEFT',
    'lalt': 'KEYCODE_ALT_LEFT',
    'alt_l': 'KEYCODE_ALT_LEFT',
    'ralt': 'KEYCODE_ALT_RIGHT',
    'alt_r': 'KEYCODE_ALT_RIGHT',
    'alt_gr': 'KEYCODE_ALT_RIGHT',
    'ctrl': 'KEYCODE_CTRL_LEFT',
    'control': 'KEYCODE_CTRL_LEFT',
    'lctrl': 'KEYCODE_CTRL_LEFT',
    'lcontrol': 'KEYCODE_CTRL_LEFT',
    'ctrl_l': 'KEYCODE_CTRL_LEFT',
    'rctrl': 'KEYCODE_CTRL_RIGHT',
    'rcontrol': 'KEYCODE_CTRL_RIGHT',
    'ctrl_r': 'KEYCODE_CTRL_RIGHT',
    'shift': 'KEYCODE_SHIFT_LEFT',
    'lshift': 'KEYCODE_SHIFT_LEFT',
    'shift_l': 'KEYCODE_SHIFT_LEFT',
    'rshift': 'KEYCODE_SHIFT_RIGHT',
    'shift_r': 'KEYCODE_SHIFT_RIGHT',
    'capslock': 'KEYCODE_CAPS_LOCK',
    'caps_lock': 'KEYCODE_CAPS_LOCK',
    'numlock': 'KEYCODE_NUM_LOCK',
    'num_lock': 'KEYCODE_NUM_LOCK',
    'scrolllock': 'KEYCODE_SCROLL_LOCK',
    'scroll_lock': 'KEYCODE_SCROLL_LOCK',
    'printscreen': 'KEYCODE_SYSRQ',
    'print_screen': 'KEYCODE_SYSRQ',
}

XBUTTON1 = 0x0001
XBUTTON2 = 0x0002
MOUSEEVENTF_XDOWN = 0x0080
MOUSEEVENTF_XUP = 0x0100

WM_XBUTTONDOWN = 0x020B
WM_XBUTTONUP = 0x020C
MK_XBUTTON1 = 0x0020
MK_XBUTTON2 = 0x0040

MOUSE_BUTTON_MAP = {
    'mouse4': XBUTTON1,
    'xbutton1': XBUTTON1,
    'mouse5': XBUTTON2,
    'xbutton2': XBUTTON2,
}


def is_mouse_button(key) -> bool:
    if not isinstance(key, str):
        return False
    return key.strip().lower() in MOUSE_BUTTON_MAP


def get_mouse_button(key) -> int:
    if not isinstance(key, str):
        return 0
    return MOUSE_BUTTON_MAP.get(key.strip().lower(), 0)

