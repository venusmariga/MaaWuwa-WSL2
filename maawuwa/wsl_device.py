"""Run Maa recognition and game tasks in WSL, using a Windows I/O process."""

import os
from pathlib import Path
import select
import subprocess
from threading import Lock
import time

from maa.controller import CustomController
import numpy as np

from maawuwa.bridge_protocol import read_packet, write_packet
from maawuwa.maa_runtime import MaaTaskRuntime
from ok.device.interaction_methods.base import BaseInteraction
from ok.device.interaction_methods.keys import get_mouse_button, is_mouse_button, vk_key_dict
from ok.task.exceptions import CaptureException, HotkeyConfigException
from ok.util.logger import Logger
from src.combat.FKeyStart import f_key_watcher

logger = Logger.get_logger(__name__)


class TimedReader:
    def __init__(self, stream):
        self.fd = stream.fileno()

    def read(self, size):
        deadline = time.monotonic() + 5
        result = bytearray()
        while len(result) < size:
            if not select.select([self.fd], [], [], max(0, deadline - time.monotonic()))[0]:
                raise TimeoutError('Windows bridge did not respond')
            chunk = os.read(self.fd, min(size - len(result), 1024 * 1024))
            if not chunk:
                break
            result.extend(chunk)
        return result


class Bridge:
    def __init__(self, root, fps, *, test_args=()):
        default = root / 'bin' / 'MaaWuwaBridge.exe'
        executable = Path(os.environ.get('MAAWUWA_BRIDGE_EXE', default)).expanduser()
        if not executable.is_file():
            raise CaptureException(f'未找到 Windows 桥接程序 {executable}，请先构建 MaaWuwaBridge.exe')
        try:
            self.process = subprocess.Popen([str(executable.resolve()), '--fps', str(fps), '--defer-attach', *test_args],
                                            cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        except OSError as error:
            raise CaptureException(f'无法启动 Windows 桥接程序，请检查 WSL Windows 互操作：{error}') from error
        self.reader = TimedReader(self.process.stdout)
        self.lock = Lock()
        self.attached = False
        try:
            self.status, _ = self._response()
            if self.status.get('attached') is not False:
                raise CaptureException('Windows 桥接版本不匹配，请更新 MaaWuwaBridge.exe')
        except BaseException:
            self.close()
            raise

    def _response(self):
        data, frame = read_packet(self.reader)
        if 'attached' in data:
            self.attached = data['attached']
        if not data.get('ok'):
            raise CaptureException(data.get('error') or 'Windows 接收端失败')
        return data, frame

    def attach(self):
        self.status, _ = self.request('attach')

    def request(self, op, **request):
        with self.lock:
            try:
                write_packet(self.process.stdin, {'op': op, **request})
                return self._response()
            except (OSError, EOFError, ValueError) as error:
                # Closing the Windows process's stdin also activates its release path.
                self.process.stdin.close()
                raise CaptureException(f'Windows 桥接断开：{error}') from error

    @property
    def connected(self):
        return self.process.poll() is None and not self.process.stdin.closed

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait(timeout=2)
        finally:
            self.process.stdout.close()


class RemoteWindow:
    def __init__(self, device):
        self.device = device
        self.hwnd = None

    @property
    def hwnd_title(self):
        bridge = self.device.bridge
        return bridge.status.get('title', '') if bridge and self.exists else ''

    @property
    def exists(self):
        return self.device.capture_method.connected()

    @property
    def visible(self):
        return self.exists and self.device.capture_method.visible

    def is_foreground(self):
        return self.exists and self.device.capture_method.foreground


class BridgeCapture:
    def __init__(self, device):
        self.device = device
        self.reset()
        self.lock = Lock()

    def reset(self):
        self.width = self.height = 0
        self.sequence = -1
        self.foreground = self.visible = False
        self.frame_age = None
        self.last_f_press = 0
        f_key_watcher.last_press = -1.0

    def connected(self):
        bridge = self.device.bridge
        return bool(bridge and bridge.connected and bridge.attached)

    def get_frame(self, busy_wait=0):
        if not self.connected() or not self.lock.acquire(timeout=max(0, busy_wait)):
            return None
        try:
            start = time.monotonic()
            bridge = self.device.bridge
            if bridge is None or not bridge.attached:
                return None
            data, frame = bridge.request('frame', after=self.sequence)
            self.foreground = data['foreground']
            self.visible = data['visible']
            if data['f_press'] != self.last_f_press:
                # AutoCombat compares this with time.time(), like the native F watcher.
                f_key_watcher.last_press = time.time() - data['f_age']
                self.last_f_press = data['f_press']
            if not frame:
                return None
            width, height = data['width'], data['height']
            if len(frame) != width * height * 3:
                raise CaptureException('桥接帧尺寸与数据长度不符')
            self.width, self.height = width, height
            self.sequence = data['seq']
            self.frame_age = data['age'] + time.monotonic() - start
            return np.frombuffer(frame, dtype=np.uint8).reshape(height, width, 3)
        finally:
            self.lock.release()


class BridgeInteraction(BaseInteraction):
    system_input = False
    post = None

    def __init__(self, device):
        super().__init__(device.capture_method)
        self.device = device
        self.held_inputs = set()

    @property
    def hwnd_window(self):
        return self.device.hwnd_window

    def _send(self, operation, *args, **kwargs):
        self.device.bridge.request(operation, args=args, kwargs=kwargs)

    def should_capture(self):
        return self.capture.connected()

    def get_key_by_str(self, key):
        key = str(key).upper()
        if key in vk_key_dict or is_mouse_button(key):
            return vk_key_dict.get(key, key)
        if len(key) == 1 and key.isascii():
            return ord(key)
        raise HotkeyConfigException(key)

    def click(self, x=-1, y=-1, move_back=False, name=None, move=True, down_time=0.01, key='left'):
        self._send('click', x, y, move_back, name, move, down_time, key)

    def move(self, x, y):
        self._send('move', x, y)

    def mouse_down(self, x=-1, y=-1, name=None, key='left'):
        self._send('mouse_down', x, y, name, key)
        self.held_inputs.add(('mouse', key))

    def mouse_up(self, key='left'):
        self._send('mouse_up', key)
        self.held_inputs.discard(('mouse', key))

    def scroll(self, x, y, count):
        self._send('scroll', x, y, count)

    def swipe(self, x, y, to_x, to_y, duration, settle_time=0):
        self._send('swipe', x, y, to_x, to_y, duration, settle_time)

    def send_key(self, key, down_time=0.02):
        self._send('send_key', self._input_key(key), down_time)

    def send_key_down(self, key, activate=True):
        self._send('send_key_down', self._input_key(key), activate)
        self.held_inputs.add(('key', key))

    def send_key_up(self, key):
        self._send('send_key_up', self._input_key(key))
        self.held_inputs.discard(('key', key))

    @staticmethod
    def _input_key(key):
        name = str(key).strip().upper()
        if name in vk_key_dict:
            return vk_key_dict[name]
        if name == 'ESCAPE':
            return vk_key_dict['ESC']
        if name == 'ALT_GR':
            return vk_key_dict['RALT']
        if len(name) == 4 and name.startswith('NUM') and name[-1] in '0123456789':
            return 0x60 + int(name[-1])
        if is_mouse_button(name):
            return f'x{get_mouse_button(name)}'
        if len(name) == 1:
            return name
        raise HotkeyConfigException(key)

    def input_text(self, text):
        self._send('input_text', text)

    def release_inputs(self, **kwargs):
        try:
            if self.capture.connected():
                self._send('release_inputs')
        except CaptureException as error:
            logger.debug(f'Windows 桥接松键请求失败：{error}')
        finally:
            self.held_inputs.clear()

    def on_destroy(self):
        self.device.close()


class RelayController(CustomController):
    def __init__(self, capture):
        super().__init__()
        self.capture = capture

    def connect(self):
        return self.connected()

    def connected(self):
        return self.capture.connected()

    def request_uuid(self):
        return 'MaaWuwa-WSL'

    def screencap(self):
        return self.capture.get_frame(busy_wait=0.1)


class WslDevice(MaaTaskRuntime):
    def __init__(self, resource_dir, fps=60):
        super().__init__(resource_dir, cpu=True)
        self.root = Path(resource_dir).resolve().parent
        self.supported_ratio = 16 / 9
        self.fps = fps
        self.config = {'interaction': 'PostMessage', 'capture': 'FramePool'}
        self.bridge = None
        self.bridge_error = ''
        self._bridge_lock = Lock()
        self._closed = False
        self._game_ready = False
        self.capture_method = BridgeCapture(self)
        self.interaction = BridgeInteraction(self)
        self.hwnd_window = RemoteWindow(self)

    @property
    def bridge_running(self):
        bridge = self.bridge
        return bool(bridge and bridge.connected)

    def _ensure_bridge(self):
        if self._closed:
            raise CaptureException('MaaWuwa 已关闭')
        if not self.bridge_running:
            try:
                if self.bridge is not None:
                    self.bridge.close()
                self.bridge = Bridge(self.root, self.fps)
            except Exception as error:
                self.bridge = None
                self.bridge_error = str(error)
                raise
            self.bridge_error = ''
        return self.bridge

    def start_bridge(self):
        with self._bridge_lock:
            self._ensure_bridge()

    def connect(self):
        with self._bridge_lock:
            bridge = self._ensure_bridge()
            if self._game_ready and self.capture_method.connected():
                return
            self._game_ready = False
            self.capture_method.reset()
            self.interaction.held_inputs.clear()
            bridge.attach()
            try:
                self.bind_bridge()
                self._game_ready = True
            except BaseException:
                if bridge.connected and bridge.attached:
                    try:
                        bridge.request('detach')
                    except CaptureException as error:
                        logger.debug(f'Windows 桥接断开游戏连接失败：{error}')
                self.capture_method.reset()
                raise

    def bind_bridge(self):
        controller = RelayController(self.capture_method)
        if not controller.set_screenshot_use_raw_size(True) or not controller.post_connection().wait().succeeded:
            raise CaptureException('MaaFramework 无法连接 WSL 桥接设备')
        if self.capture_method.get_frame() is None:
            raise CaptureException('Windows 桥接未返回有效 WGC 画面')
        self.bind_controller(controller)

    def get_preferred_device(self):
        if not self._game_ready or not self.capture_method.connected():
            return None
        return {'device': 'wsl', 'hwnd': None, 'connected': True,
                'resolution': f'{self.capture_method.width}x{self.capture_method.height}'}

    def run_pipeline(self, entry, run):
        try:
            return super().run_pipeline(entry, run)
        finally:
            if self.interaction.held_inputs:
                self.interaction.release_inputs()

    def stop_hwnd(self):
        if self.capture_method.connected():
            self.bridge.request('exit_game')

    def close(self):
        with self._bridge_lock:
            self._closed = True
            self._game_ready = False
            bridge, self.bridge = self.bridge, None
            if bridge is not None:
                bridge.close()
            self.capture_method.reset()
            self.interaction.held_inputs.clear()
