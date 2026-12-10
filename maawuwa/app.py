"""Desktop entry point shared by the original coco-ww pages."""
from __future__ import annotations

import argparse
import functools
import gettext
import importlib
import os
from pathlib import Path
import subprocess
import sys
import time
from threading import Thread
from types import SimpleNamespace

from PySide6.QtCore import QObject, QSize, QTimer, QTranslator, Qt, Signal
from PySide6.QtGui import QFont, QFontDatabase, QFontMetrics, QIcon
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QFrame, QHBoxLayout, QMessageBox, QPushButton, QScrollArea,
    QTabWidget, QVBoxLayout, QWidget,
)

from config import calculate_pc_exe_path, config
if sys.platform == 'win32':
    from ctypes import windll, wintypes
    from maawuwa.device import CAPTURE_MODES, INPUT_MODES, MaaDevice, find_game_window
else:
    from maawuwa.wsl_device import WslDevice
from maawuwa.vision import MaaVision
from ok import Config, ExitEvent, og
from ok.core.events import communicate, set_event_dispatcher
from ok.core.screenshot import Screenshot
from ok.core.translation import LocaleName, get_translations
from ok.feature.FeatureSet import FeatureSet
from ok.task.TaskExecutor import TaskExecutor
from ok.ui.qt.kit.cards import Card
from ok.ui.qt.kit.feedback import show_toast
from ok.ui.qt.kit.inputs import ComboBox
from ok.ui.qt.kit.icons import icon as kit_icon
from ok.ui.qt.kit.labels import Label
from ok.ui.qt.kit.theme import theme
from ok.ui.qt.kit.window import KitWindow
from ok.ui.qt.shell.log_page import LogPage
from ok.ui.qt.tasks.config_form import ConfigForm
from ok.ui.qt.tasks.tasks_page import TasksPage
from ok.util.GlobalConfig import GlobalConfig
from ok.util.logger import Logger, config_logger
from src.game_launcher import detect_game_package
from src.globals import Globals
from src.scene.WWScene import WWScene
from src.gui.wulan import wallpaper_theme

ROOT = Path(__file__).resolve().parents[1]
logger = Logger.get_logger(__name__)
HOTKEY_ID = 999
HOTKEY_KEYS = {"F9": 0x78, "F10": 0x79, "F11": 0x7A, "F12": 0x7B}


def configure_wsl_fonts(app):
    """Select an installed CJK family or load the host's fonts for this process."""
    sample = '鸣潮任务设置'
    if all(QFontMetrics(app.font()).inFontUcs4(ord(character)) for character in sample):
        return
    families = QFontDatabase.families(QFontDatabase.WritingSystem.SimplifiedChinese)
    if not families:
        font_dir = Path('/mnt/c/Windows/Fonts')
        for name in ('msyh.ttc', 'msyhbd.ttc', 'NotoSansSC-VF.ttf', 'simsun.ttc'):
            file = font_dir / name
            if file.is_file():
                font_id = QFontDatabase.addApplicationFont(str(file))
                if font_id >= 0:
                    families.extend(QFontDatabase.applicationFontFamilies(font_id))
    for family in dict.fromkeys(families):
        font = QFont(app.font())
        font.setFamily(family)
        if all(QFontMetrics(font).inFontUcs4(ord(character)) for character in sample):
            app.setFont(font)
            return
    logger.warning('WSL 未找到可用中文字体，可在发行版中安装 fonts-noto-cjk。')


class UiEvents(QObject):
    dispatch = Signal(object)

    def __init__(self):
        super().__init__()
        self.dispatch.connect(self.invoke, Qt.ConnectionType.QueuedConnection)

    def invoke(self, call):
        call()


class StartController(QObject):
    connected = Signal(object)

    def __init__(self, runtime):
        super().__init__()
        self.runtime = runtime
        self.connecting = False
        self.pending = []
        self.requested = False
        self.connected.connect(self._finish)

    def start(self, task=None, *, launch_if_missing=False):
        if task is not None and task not in self.pending:
            self.pending.append(task)
        self.requested = True
        if self.connecting:
            return
        if self.runtime.device.capture_method.connected():
            self._finish(None)
        else:
            self.connecting = True
            Thread(target=self._connect, args=(launch_if_missing,), name="MaaWin32Connect", daemon=True).start()

    start_device = start

    def is_task_pending(self, task):
        return task in self.pending

    def cancel_task(self, task):
        if task in self.pending:
            self.pending.remove(task)
        if not self.pending:
            self.requested = False

    def cancel(self):
        tasks, self.pending = self.pending, []
        self.requested = False
        for task in tasks:
            communicate.task.emit(task)

    def _connect(self, launch_if_missing):
        error = None
        try:
            self.runtime.connect_device(launch_if_missing=launch_if_missing)
        except Exception as exc:
            logger.warning(str(exc))
            error = str(exc)
        self.connected.emit(error)

    def _finish(self, error):
        self.connecting = False
        tasks, self.pending = self.pending, []
        requested, self.requested = self.requested, False
        if self.runtime.exit_event.is_set():
            return
        if error and requested:
            communicate.notification.emit(error, "连接鸣潮", True, False, None, None, None)
        elif not error and requested:
            self.runtime.executor.start()
            for task in tasks:
                task.enable()
        for task in tasks:
            communicate.task.emit(task)


class Runtime:
    def __init__(self, debug=False, wsl_fps=60):
        self.config = dict(config, debug=debug, locale=LocaleName("zh_CN"))
        self.wsl = sys.platform != 'win32'
        self.bridge_starting = False
        if self.wsl:
            self.config['log_file'] = 'logs/MaaWuwa-WSL.log'
            self.config['error_log_file'] = 'logs/MaaWuwa-WSL_error.log'
        self.locale = self.config["locale"]
        self.translations = gettext.NullTranslations()
        try:
            self.translations = get_translations(self.locale)
        except FileNotFoundError:
            pass
        self.exit_event = ExitEvent()
        self.events = UiEvents()
        set_event_dispatcher(lambda fn, args, kwargs: self.events.dispatch.emit(functools.partial(fn, *args, **kwargs)))
        config_logger(self.config, name="MaaWuwa-WSL" if self.wsl else "MaaWuwa")

        if self.wsl:
            self.device = WslDevice(ROOT / 'resource', wsl_fps)
        else:
            self.device_config = Config("Maa Windows", {"interaction": "PostMessage", "capture": "FramePool"})
            for key, values in (("interaction", INPUT_MODES), ("capture", CAPTURE_MODES)):
                if self.device_config.get(key) not in values:
                    self.device_config[key] = self.device_config.get_default(key)
            self.device = MaaDevice(ROOT / "resource", self.device_config)
        global_config = GlobalConfig(self.config["global_configs"])
        features = FeatureSet(debug, str(ROOT / "assets" / "coco_annotations.json"),
                              **self.config["template_matching"])
        self.executor = TaskExecutor(
            self.device, exit_event=self.exit_event, feature_set=features, debug=debug,
            config=self.config, global_config=global_config,
            wait_until_settle_time=self.config["wait_until_settle_time"],
        )
        self.executor.scene = WWScene()
        self.executor.vision = features.maa_vision = MaaVision(self.device)
        self.start_controller = StartController(self)
        og.app = og.ok = self
        og.config = self.config
        og.executor = self.executor
        og.device_manager = self.device
        og.global_config = global_config
        og.my_app = Globals(self.exit_event)
        self.screenshots = Screenshot(self.exit_event, debug)

        for config_key, destination in (("onetime_tasks", self.executor.onetime_tasks),
                                        ("trigger_tasks", self.executor.trigger_tasks)):
            for module, name in self.config[config_key]:
                destination.append(getattr(importlib.import_module(module), name)(self.executor, self))
        for task in self.executor.get_all_tasks():
            task.after_init()
        for task in self.executor.get_all_tasks():
            task.post_init()

    def tr(self, text):
        return self.translations.gettext(text) if text else text

    def prepare_bridge(self):
        self.bridge_starting = True
        Thread(target=self._start_bridge, name="MaaWSLBridge", daemon=True).start()

    def _start_bridge(self):
        try:
            self.device.start_bridge()
        except Exception as error:
            logger.warning(f'Windows 桥接启动失败：{error}')
        finally:
            self.bridge_starting = False

    def connect_device(self, *, launch_if_missing=False):
        if self.wsl:
            self.device.connect()
            return
        window = find_game_window()
        if window is None and launch_if_missing:
            self.launch_game()
            deadline = time.monotonic() + 90
            while window is None and time.monotonic() < deadline:
                if self.exit_event.wait(0.5):
                    return
                window = find_game_window()
        if window is None:
            raise RuntimeError('请先启动鸣潮并进入游戏')
        if self.device.config['interaction'] == 'Seize':
            window.activate()
        self.device.connect(window)

    @staticmethod
    def launch_game():
        executable = calculate_pc_exe_path(None)
        if not executable or not Path(executable).is_file():
            raise RuntimeError("没有找到鸣潮启动程序，请从官方启动器打开游戏")
        package = detect_game_package(executable)
        args = [executable, f"-krqlv={package}"] if package else [executable]
        subprocess.Popen(args, cwd=Path(executable).parent)

    def close(self):
        self.executor.stop()
        thread = self.executor.thread
        if thread and thread.is_alive():
            thread.join(timeout=4)
        else:
            self.executor.destroy()


class Window(KitWindow):
    """Pages share a source sidebar and the wallpaper-derived Qt palette."""
    def __init__(self, runtime):
        super().__init__(client_frame=True)
        self.runtime = runtime
        self._pages = {}
        self.run_bar = self
        self._registered_hotkey = ""
        self.setWindowTitle("MaaWuwa")
        self.setWindowIcon(QIcon(str(ROOT / "icons" / "icon.png")))
        self.title_bar.setProperty('wulan', True)
        self.title_bar.set_badge('尚未连接鸣潮')
        # Both status labels use the Qt Kit caption style and title-bar spacing.
        self.bridge_badge = None
        if runtime.wsl:
            self.bridge_badge = Label('', 'caption', self.title_bar)
            self.bridge_badge.setObjectName('titleBadge')
            layout = self.title_bar.layout()
            layout.insertWidget(layout.indexOf(self.title_bar.badge_label) + 1, self.bridge_badge,
                                0, Qt.AlignmentFlag.AlignVCenter)
        self.title_bar.minimize_button.setAccessibleName('最小化')
        self.title_bar.maximize_button.setAccessibleName('最大化或还原')
        self.title_bar.close_button.setAccessibleName('关闭')
        self.setMinimumSize(1000, 700)
        self.resize(1200, 800)

        root = self.body
        root.setObjectName('wulanRoot')
        shell = QHBoxLayout(root)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        sidebar = QFrame()
        sidebar.setObjectName('wulanSidebar')
        sidebar.setFixedWidth(176)
        navigation = QVBoxLayout(sidebar)
        navigation.setContentsMargins(12, 20, 12, 16)
        navigation.setSpacing(6)
        shell.addWidget(sidebar)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        shell.addWidget(body, 1)

        self.tabs = QTabWidget()
        self.tabs.setObjectName('wulanPages')
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().hide()
        layout.addWidget(self.tabs, 1)
        og.main_window = self
        from src.gui.HomeTab import HomeTab
        from src.gui.CharacterCodeTab import CharacterCodeTab
        from src.gui.DashboardTab import DashboardTab
        from src.gui.EndgameTab import EndgameTab
        from src.recorder.RecorderTab import AxisRecorderTab
        home = HomeTab()
        home.wallpaper_changed.connect(self._apply_wallpaper)
        settings = self.settings()
        pages = [("首页", "home", home), ("任务设置", "tasks", TasksPage(title="任务设置")),
                 ("队伍工坊", "code", CharacterCodeTab()), ("自动打本", "gamepad", EndgameTab()),
                 ("跑轴记录", "play", AxisRecorderTab()),
                 ("实时面板", "pulse", DashboardTab()),
                 ("日志", "file", LogPage(runtime.config["log_file"])), ("设置", "gear", settings)]
        self._nav = QButtonGroup(self)
        self._nav_icons = []
        for index, (title, icon_name, page) in enumerate(pages):
            if hasattr(page, "executor"):
                page.executor = runtime.executor
            self._pages[type(page).__name__] = page
            self.tabs.addTab(page, title)
            button = QPushButton(title)
            button.setObjectName('wulanNav')
            button.setCheckable(True)
            button.setMinimumHeight(40)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setIconSize(QSize(16, 16))
            self._nav.addButton(button, index)
            self._nav_icons.append((button, icon_name))
            if page is settings:
                navigation.addStretch(1)
            navigation.addWidget(button)
        self._pages['SettingsPage'] = settings
        self._nav.button(0).setChecked(True)
        self._nav.idClicked.connect(self.tabs.setCurrentIndex)
        self.tabs.currentChanged.connect(self._select_navigation)

        self._apply_wallpaper(home.team_block.image)
        theme.changed.connect(self._recolor_navigation)
        self._recolor_navigation()

        theme.install(self)
        communicate.notification.connect(self.notify)
        communicate.config_validation.connect(lambda message: self.notify(message, "设置", True))
        communicate.tab.connect(self.open_page)
        communicate.quit.connect(self.close)
        self.tabs.currentChanged.connect(self.refresh)
        self._bind_hotkey()
        self.timer = QTimer(self, interval=250)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        if runtime.wsl:
            runtime.prepare_bridge()
        self.refresh()

    @staticmethod
    def _apply_wallpaper(image):
        theme.set_surface_palette(*wallpaper_theme(image))

    def _recolor_navigation(self):
        for button, icon_name in self._nav_icons:
            button.setIcon(kit_icon(icon_name, theme.color('text_secondary')))

    def _select_navigation(self, index):
        button = self._nav.button(index)
        if button is not None:
            button.setChecked(True)

    def settings(self):
        panel = QWidget()
        panel.setObjectName('scrollContents')
        content = QVBoxLayout(panel)
        content.setContentsMargins(24, 20, 24, 24)
        content.setSpacing(16)
        content.addWidget(Label('设置', 'title'))
        connection = Card()
        connection_layout = QVBoxLayout(connection)
        connection_layout.setContentsMargins(16, 12, 16, 12)
        connection_layout.setSpacing(8)
        connection_layout.addWidget(Label('连接与操作', 'subtitle'))
        content.addWidget(connection)
        if self.runtime.wsl:
            connection_layout.addWidget(Label("WSL 桥接 · WGC 原始 BGR · 后台 PostMessage", "secondary"))
        else:
            connection_layout.addWidget(Label("连接方式在下次启动 MaaWuwa 后生效", "secondary"))
        for key, title, values in (() if self.runtime.wsl else (
            ("interaction", "输入方式", {"PostMessage": "后台 PostMessage", "Seize": "前台 Seize"}),
            ("capture", "截图方式", {"FramePool": "Windows Graphics Capture", "PrintWindow": "PrintWindow",
                                    "ScreenDC": "屏幕 DC"}),
        )):
            device_config = self.runtime.device_config
            row = QHBoxLayout()
            row.addWidget(Label(title))
            row.addStretch()
            combo = ComboBox(list(values.values()))
            combo.setCurrentIndex(list(values).index(device_config[key]))
            combo.currentIndexChanged.connect(
                lambda index, key=key, keys=tuple(values): device_config.__setitem__(key, keys[index])
            )
            row.addWidget(combo)
            connection_layout.addLayout(row)

        for option in self.runtime.config["global_configs"]:
            if option.name == "Basic Options":
                if self.runtime.wsl:
                    continue
                row = QHBoxLayout()
                row.addWidget(Label("启动 / 暂停热键"))
                row.addStretch()
                options = ["None", *HOTKEY_KEYS]
                keys = ComboBox(["关闭", *HOTKEY_KEYS])
                values = og.global_config.get_config(option)
                current = values.get("Start/Stop")
                keys.setCurrentIndex(options.index(current) if current in options else 0)

                def update_hotkey(index):
                    values["Start/Stop"] = options[index]
                    self._bind_hotkey()

                keys.currentIndexChanged.connect(update_hotkey)
                row.addWidget(keys)
                connection_layout.addLayout(row)
                continue
            if option.name not in {"Game Hotkey", "Character Config", "Monthly Card Config"}:
                continue
            content.addWidget(Label(self.runtime.tr(option.name), "subtitle"))
            settings = og.global_config.get_config(option)
            content.addWidget(ConfigForm(None, settings, option.default_config, option.config_description,
                                          option.config_type))
        content.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(panel)
        return scroll

    def switch_to(self, page):
        self.tabs.setCurrentWidget(page)

    def open_page(self, name):
        if isinstance(name, str) and name in self._pages:
            self.switch_to(self._pages[name])

    def open_endgame(self, mode):
        page = self._pages["EndgameTab"]
        page.show_mode(mode)
        self.switch_to(page)

    def show_task(self, task):
        page = self._pages["TasksPage"]
        self.switch_to(page)
        page.select_task(task)

    def hotkey(self):
        return self._registered_hotkey

    def _bind_hotkey(self):
        if self.runtime.wsl:
            return
        hwnd = wintypes.HWND(int(self.winId()))
        windll.user32.UnregisterHotKey(hwnd, HOTKEY_ID)
        self._registered_hotkey = ""
        wanted = self.runtime.executor.basic_options.get("Start/Stop")
        if wanted in HOTKEY_KEYS:
            if windll.user32.RegisterHotKey(hwnd, HOTKEY_ID, 0x4000, HOTKEY_KEYS[wanted]):
                self._registered_hotkey = wanted
            else:
                self.notify(f"{wanted} 已被其他程序占用", "启动 / 暂停热键", True)

    def nativeEvent(self, event_type, message):
        if sys.platform == 'win32' and event_type == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x0312 and msg.wParam == HOTKEY_ID:
                self.toggle_executor()
                return True, 0
        return super().nativeEvent(event_type, message)

    def _compute_state(self):
        executor = self.runtime.executor
        control = self.runtime.start_controller
        if control.connecting and control.requested:
            button = "cancel"
        elif executor.connected() and not executor.paused:
            button = "pause"
        else:
            button = "start"
        return SimpleNamespace(button=button)

    def toggle_executor(self):
        if self._compute_state().button == "cancel":
            self.runtime.start_controller.cancel()
        else:
            self.toggle_pause()

    def toggle_pause(self):
        executor = self.runtime.executor
        if executor.paused or not executor.connected():
            self.runtime.start_controller.start(launch_if_missing=not self.runtime.wsl)
        else:
            executor.pause()

    def refresh(self):
        device = self.runtime.device.get_preferred_device()
        control = self.runtime.start_controller
        connected = device and device["connected"]
        if control.connecting and control.requested:
            message = "正在启动或连接鸣潮…"
        elif connected:
            state = "已暂停" if self.runtime.executor.paused else "已连接"
            message = f"鸣潮 {state} · {device['resolution']}"
        else:
            message = "尚未连接鸣潮"
        self.title_bar.set_badge(message)
        if self.bridge_badge is not None:
            bridge = self.runtime.device
            if bridge.bridge_running:
                status = '桥接已启动'
            elif self.runtime.bridge_starting:
                status = '正在启动桥接…'
            elif bridge.bridge_error:
                status = '桥接启动失败'
            else:
                status = '桥接未启动'
            if self.bridge_badge.text() != status:
                self.bridge_badge.setText(status)
            self.bridge_badge.setToolTip(bridge.bridge_error)

    def notify(self, message, title=None, error=False, tray=False, show_tab=None, params=None, images=None):
        message = self.runtime.tr(message)
        if params:
            message = message.format(**params)
        show_toast(self, message, self.runtime.tr(title), tone="danger" if error else "neutral")
        self.open_page(show_tab)

    def closeEvent(self, event):
        if not self.runtime.wsl:
            windll.user32.UnregisterHotKey(wintypes.HWND(int(self.winId())), HOTKEY_ID)
        self.runtime.close()
        super().closeEvent(event)


def run_task(settings, task=None, debug=False):
    args = ["--debug"] if debug else []
    if task is not None:
        args.extend(["--task", task.__name__])
    return main(args)


def main(argv=None):
    parser = argparse.ArgumentParser(description="鸣潮自动化")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--check", action="store_true", help="检查本地依赖、资源和任务注册")
    parser.add_argument("--task", choices=["AutoCombatTask", "FarmEchoTask", "DailyTask",
                                           "NightmareNestTask", "TacetTask", "EnhanceEchoTask",
                                           "TowerTask", "MatrixTask", "WastesTask"])
    parser.add_argument('--wsl-fps', type=int, choices=range(1, 121), default=60, metavar='1..120')
    parser.add_argument('--probe-wgc', action='store_true', help='通过 WSL 实测 3 秒 WGC 读帧，不发送输入')
    options = parser.parse_args(argv)
    os.chdir(ROOT)
    qt = QApplication.instance() or QApplication([])
    if sys.platform != 'win32':
        configure_wsl_fonts(qt)
    translator = QTranslator(qt)
    if translator.load(str(ROOT / "ok" / "ui" / "qt" / "i18n" / "zh_CN.qm")):
        qt.installTranslator(translator)
    try:
        runtime = Runtime(options.debug, wsl_fps=options.wsl_fps)
    except Exception as error:
        logger.error("MaaWuwa 初始化失败", error)
        if not options.check:
            QMessageBox.critical(None, "MaaWuwa 初始化失败", str(error))
        return 1
    if options.check:
        logger.info(f"Maa 资源入口 {', '.join(sorted(runtime.device.resource.node_list))}")
        runtime.close()
        return 0
    if options.probe_wgc:
        try:
            if not runtime.wsl:
                parser.error('--probe-wgc 在 WSL 下使用')
            runtime.connect_device()
            capture = runtime.device.capture_method
            start = time.monotonic()
            ages = []
            while time.monotonic() - start < 3:
                if capture.get_frame() is not None:
                    ages.append(capture.frame_age)
            if not ages:
                raise RuntimeError('WGC 未返回可用画面')
            ages.sort()
            logger.info(f'WGC {capture.width}x{capture.height} BGR · {len(ages) / (time.monotonic() - start):.1f} fps · '
                        f'帧龄上界 P95 {ages[int(0.95 * (len(ages) - 1))] * 1000:.1f} ms')
        finally:
            runtime.close()
        return 0
    window = Window(runtime)
    window.show()
    if options.task:
        task = runtime.executor.get_task_by_class_name(options.task)
        QTimer.singleShot(0, lambda: runtime.start_controller.start(task))
    return qt.exec()
