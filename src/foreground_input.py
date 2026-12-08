"""Track direct SendInput calls made by legacy character rotations."""
import atexit
import ctypes
import threading
import time

import win32api
import win32con

from ok import Logger
from ok.core.events import communicate
from ok.device.interaction_methods.keys import vk_key_dict, is_mouse_button, get_mouse_button
from src.combat.FKeyStart import f_key_watcher

logger = Logger.get_logger(__name__)

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_SCANCODE = 0x0008

MOUSEEVENTF_XDOWN = 0x0080
MOUSEEVENTF_XUP = 0x0100
MOUSEEVENTF_WHEEL = 0x0800
WHEEL_DELTA = 120
XBUTTON1 = 0x0001
XBUTTON2 = 0x0002

# 鼠标键: 名字 -> (按下标志, 抬起标志, mouseData)。mouse4/mouse5 走 XDOWN/XUP, 见 resolve_button
MOUSE_BUTTONS = {
    'left': (0x0002, 0x0004, 0),
    'right': (0x0008, 0x0010, 0),
    'middle': (0x0020, 0x0040, 0),
}
# 按下标志 -> 抬起标志 (记账用, 含侧键)
MOUSE_DOWN_UP = {down: up for down, up, _ in MOUSE_BUTTONS.values()}
MOUSE_DOWN_UP[MOUSEEVENTF_XDOWN] = MOUSEEVENTF_XUP
MOUSE_UP_DOWN = {up: down for down, up in MOUSE_DOWN_UP.items()}

# vk_key_dict 里没有、但 validate_key 认的键名
EXTRA_VK = {
    'ESCAPE': win32con.VK_ESCAPE,
    'ALT_GR': win32con.VK_RMENU,
    **{f'NUM{i}': win32con.VK_NUMPAD0 + i for i in range(10)},
}

# 扩展键: 不带 KEYEVENTF_EXTENDEDKEY 的话, 方向键/Home/End 会被当成小键盘上的, 右 Ctrl/Alt 会变成左边的
EXTENDED_VK = frozenset({
    win32con.VK_RCONTROL, win32con.VK_RMENU,
    win32con.VK_INSERT, win32con.VK_DELETE, win32con.VK_HOME, win32con.VK_END,
    win32con.VK_PRIOR, win32con.VK_NEXT,
    win32con.VK_LEFT, win32con.VK_UP, win32con.VK_RIGHT, win32con.VK_DOWN,
    win32con.VK_NUMLOCK, win32con.VK_SNAPSHOT, win32con.VK_DIVIDE,
    win32con.VK_LWIN, win32con.VK_RWIN, win32con.VK_APPS,
})


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [('wVk', ctypes.c_ushort), ('wScan', ctypes.c_ushort), ('dwFlags', ctypes.c_ulong),
                ('time', ctypes.c_ulong), ('dwExtraInfo', ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [('dx', ctypes.c_long), ('dy', ctypes.c_long), ('mouseData', ctypes.c_ulong),
                ('dwFlags', ctypes.c_ulong), ('time', ctypes.c_ulong), ('dwExtraInfo', ctypes.c_size_t)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [('uMsg', ctypes.c_ulong), ('wParamL', ctypes.c_ushort), ('wParamH', ctypes.c_ushort)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [('ki', KEYBDINPUT), ('mi', MOUSEINPUT), ('hi', HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [('type', ctypes.c_ulong), ('u', _INPUTUNION)]


def resolve_key(key):
    """键名 -> (虚拟键, 扫描码, 是不是扩展键); 认不出返回 None。

    命名键和后台 PostMessage 查同一张 vk_key_dict; 单个字符按当前键盘布局取虚拟键, 不管大小写和 Shift。
    """
    name = str(key).strip()
    upper = name.upper()
    vk = vk_key_dict.get(upper) or EXTRA_VK.get(upper)
    if vk is None:
        if len(name) != 1:
            return None
        scanned = win32api.VkKeyScan(name)
        if scanned == -1 or scanned & 0xFF == 0xFF:
            return None
        vk = scanned & 0xFF
    scan = win32api.MapVirtualKey(vk, 0)
    return vk, scan, vk in EXTENDED_VK


def resolve_button(key):
    """'left' / 'right' / 'middle' / 'mouse4' / 'mouse5' -> (按下标志, 抬起标志, mouseData); 别的都当左键。"""
    if is_mouse_button(key):
        return MOUSEEVENTF_XDOWN, MOUSEEVENTF_XUP, get_mouse_button(key)
    return MOUSE_BUTTONS.get(str(key).strip().lower(), MOUSE_BUTTONS['left'])


def key_input(vk, scan, extended, up):
    flags = (KEYEVENTF_EXTENDEDKEY if extended else 0) | (KEYEVENTF_KEYUP if up else 0)
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.u.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
    return inp


def unicode_input(code_unit, up):
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.u.ki = KEYBDINPUT(0, code_unit, KEYEVENTF_UNICODE | (KEYEVENTF_KEYUP if up else 0), 0, 0)
    return inp


def mouse_input(flags, data=0):
    inp = INPUT(type=INPUT_MOUSE)
    inp.u.mi = MOUSEINPUT(0, 0, data & 0xFFFFFFFF, flags, 0, 0)
    return inp


_BUTTON_NAMES = {(down, data): name for name, (down, _, data) in MOUSE_BUTTONS.items()}
_BUTTON_NAMES.update({(MOUSEEVENTF_XDOWN, 1): 'mouse4', (MOUSEEVENTF_XDOWN, 2): 'mouse5'})
_VK_NAMES = {}
for _name, _vk in list(vk_key_dict.items()) + list(EXTRA_VK.items()):
    _VK_NAMES.setdefault(_vk, _name.lower())


def token_label(token):
    """记账用的 token -> 日志里看的键名。"""
    if token[0] == 'mouse':
        return _BUTTON_NAMES.get(token[1:], f'mouse{token[1:]}')
    if token[0] == 'scan':
        return f'sc{token[1]:02x}'
    vk = token[1]
    if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
        return chr(vk).lower()
    return _VK_NAMES.get(vk, f'vk{vk:02x}')


def utf16_units(text):
    data = str(text).encode('utf-16-le')
    return [int.from_bytes(data[i:i + 2], 'little') for i in range(0, len(data), 2)]


# ---- 本进程用 SendInput 按下、还没松开的键 (谁按的都算) ----

def _input_address(pointer):
    """SendInput 第二个参数 (byref / 指针 / 数组 / 结构) -> 地址; 认不出返回 None。"""
    obj = getattr(pointer, '_obj', None)  # ctypes.byref(...)
    if obj is not None:
        return ctypes.addressof(obj)
    if isinstance(pointer, ctypes._Pointer):
        return ctypes.cast(pointer, ctypes.c_void_p).value
    if isinstance(pointer, (ctypes.Structure, ctypes.Array)):
        return ctypes.addressof(pointer)
    return None


def _input_events(raw, size):
    """INPUT 数组的原始字节 -> 一串 (token, 是不是按下, 松开用的 INPUT)。

    按的什么结构都行 (队伍代码有自己的 _INPUT), 只要布局和 Win32 INPUT 一样。
    Unicode 包 (打字) 不改按键状态, 纯移动、滚轮没有按住这回事, 都不记。
    """
    union_offset = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 4
    for start in range(0, len(raw) - size + 1, size):
        chunk = raw[start:start + size]
        kind = int.from_bytes(chunk[0:4], 'little')
        body = chunk[union_offset:]
        if kind == INPUT_KEYBOARD and len(body) >= 8:
            vk = int.from_bytes(body[0:2], 'little')
            scan = int.from_bytes(body[2:4], 'little')
            flags = int.from_bytes(body[4:8], 'little')
            if flags & KEYEVENTF_UNICODE:
                continue
            extended = bool(flags & KEYEVENTF_EXTENDEDKEY)
            if flags & KEYEVENTF_SCANCODE:  # 带这个标志时系统只看扫描码
                token = ('scan', scan, extended)
            elif vk:
                token = ('key', vk)
            else:
                continue
            release = INPUT(type=INPUT_KEYBOARD)
            release.u.ki = KEYBDINPUT(vk, scan, (flags & (KEYEVENTF_EXTENDEDKEY | KEYEVENTF_SCANCODE)) | KEYEVENTF_KEYUP,
                                      0, 0)
            yield token, not flags & KEYEVENTF_KEYUP, release
        elif kind == INPUT_MOUSE and len(body) >= 16:
            data = int.from_bytes(body[8:12], 'little')
            flags = int.from_bytes(body[12:16], 'little')
            for down, up in MOUSE_DOWN_UP.items():
                if not flags & (down | up):
                    continue
                buttons = [b for b in (XBUTTON1, XBUTTON2) if data & b] if down == MOUSEEVENTF_XDOWN else [0]
                for button in buttons:
                    token = ('mouse', down, button)
                    if flags & down:
                        yield token, True, mouse_input(up, button)
                    if flags & up:
                        yield token, False, None


class InjectedInputs:
    """本进程用 SendInput 按下、还没松开的键和鼠标键。

    token 和 SendInput 后端记账用的一样: ('key', 虚拟键) / ('scan', 扫描码, 扩展键) / ('mouse', 按下标志, mouseData)。
    """

    def __init__(self):
        self._lock = threading.RLock()
        self._held = {}  # token -> 松开用的 INPUT

    def note_raw(self, raw, size):
        with self._lock:
            for token, down, release in _input_events(raw, size):
                if down:
                    self._held[token] = release
                else:
                    self._held.pop(token, None)

    def note_call(self, args, sent):
        """SendInput(个数, 数组, 结构大小) 发出去了前 sent 个: 记账。认不出参数就不记。"""
        if len(args) < 3:
            return
        count, size = int(args[0]), int(args[2])
        sent = min(int(sent or 0), count)
        if sent <= 0 or not 0 < size <= 64:
            return
        address = _input_address(args[1])
        if address:
            self.note_raw(ctypes.string_at(address, sent * size), size)

    def is_held(self, token):
        with self._lock:
            return token in self._held

    def held(self):
        with self._lock:
            return list(self._held)

    def take_all(self):
        """清空账本, 返回 [(token, 松开用的 INPUT)]。"""
        with self._lock:
            held = list(self._held.items())
            self._held.clear()
            return held

    def clear(self):
        with self._lock:
            self._held.clear()


# send_inputs 发的时候, 记账那一层记过了就置 True; 没置说明那一层不在 (被别的代码换掉了), 自己补记
_local = threading.local()


class _SendInputHook:
    """套在 ctypes.windll.user32.SendInput 外面: 照常转发, 顺手把发出去的按下/抬起记到 InjectedInputs。

    argtypes/restype 这类属性读写都转给原函数, 别处设置它们不受影响 (pynput 导入时会设)。
    跑轴记录的 _SendInputTap 是同一个套法, 两层谁在外面都行。
    """

    def __init__(self, original, tracker):
        object.__setattr__(self, '_original', original)
        object.__setattr__(self, '_tracker', tracker)

    def __call__(self, *args):
        result = self._original(*args)
        _local.noted = True
        try:
            self._tracker.note_call(args, result)
        except Exception:
            pass
        return result

    def __getattr__(self, name):
        return getattr(self._original, name)

    def __setattr__(self, name, value):
        setattr(self._original, name, value)


def _layers(func):
    """SendInput 外面套的一层层 (_SendInputTap / _SendInputHook), 从外往里, 最后一个是原函数。"""
    layers = [func]
    while len(layers) < 8:
        try:
            inner = vars(layers[-1]).get('_original')
        except TypeError:
            inner = None
        if inner is None:
            break
        layers.append(inner)
    return layers


def install_send_input_hook(tracker):
    """给 ctypes.windll.user32.SendInput 套上记账那一层, 返回那一层; 已经套过 (模块重新导入) 就用原来那层。

    跑轴记录已经先套了的话插到它里面、紧贴原函数; 它之后卸下时会把 SendInput 还原成这一层。
    """
    user32 = ctypes.windll.user32
    layers = _layers(user32.SendInput)
    for layer in layers:
        if type(layer).__name__ == '_SendInputHook':
            return layer
    hook = _SendInputHook(layers[-1], tracker)
    if len(layers) == 1:
        user32.SendInput = hook
    else:
        object.__setattr__(layers[-2], '_original', hook)
    return hook


_hook = install_send_input_hook(InjectedInputs())
injected = object.__getattribute__(_hook, '_tracker')


def send_inputs(*inputs):
    """发一串 INPUT, 返回发出去几个。按下/抬起都会记到 injected。"""
    count = len(inputs)
    if not count:
        return 0
    array = (INPUT * count)(*inputs)
    _local.noted = False
    try:
        # 每次现取: 跑轴记录会把 user32.SendInput 换成记录器
        sent = ctypes.windll.user32.SendInput(count, ctypes.byref(array), ctypes.sizeof(INPUT))
        if not _local.noted:
            injected.note_call((count, array, ctypes.sizeof(INPUT)), sent)
    finally:
        _local.noted = False
    return sent


def release_injected(reason=''):
    """松开本进程用 SendInput 按着的所有键和鼠标键 (游戏在不在前台都发, 不然会在整个系统里一直按着)。返回松了几个。"""
    held = injected.take_all()
    if not held:
        return 0
    failed = []
    for token, release in held:
        if send_inputs(release) != 1:
            failed.append(token)
        if token == ('key', ord('F')):
            f_key_watcher.note_self_key_up('f')
    names = ', '.join(token_label(token) for token, _ in held)
    logger.info(f'SendInput: {reason}, 松开还按着的 {len(held)} 个键: {names}')
    if failed:
        logger.error(f'SendInput: 松开 {", ".join(token_label(t) for t in failed)} 没发出去 — 如果卡住了, 手动按一下')
    return len(held)


def _on_executor_paused(paused):
    # 不管用哪种交互方式: 队伍代码自己用 SendInput 按住的 (比如后台输入下奥古斯塔的左键) 也松掉
    if paused:
        release_injected('MaaWuwa 暂停')


communicate.executor_paused.connect(_on_executor_paused)


def _release_at_exit():
    try:
        release_injected('MaaWuwa 退出')
    except Exception:
        pass


atexit.register(_release_at_exit)
