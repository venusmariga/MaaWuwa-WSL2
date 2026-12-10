"""MaaWuwa overview, with a team banner and two task controls."""
import json
import re
import time
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QLabel, QMenu, QPushButton,
                               QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from ok import Logger, og
from ok.ui.qt.kit.icons import icon as kit_icon
from ok.ui.qt.kit.theme import set_style_property, theme
from ok.ui.qt.shell.run_bar import format_elapsed
from ok.util.config import Config
from src.endgame.axis_catalog import MODE_MATRIX, MODE_TOWER, MODE_WASTES
from src.endgame.last_runs import LAST_RUNS_FILE, count_done, load_last_runs
from src.endgame.planner import WASTES_ENDLESS
from src.endgame.settings import load_settings, matrix_stable, tower_copy, wastes_level_picks

logger = Logger.get_logger(__name__)

CONFIG_NAME = 'HomeTab'
BG_KEY = 'Background Image'
BG_FILE_STEM = 'home_background'
DEFAULT_BACKGROUND = Path(__file__).resolve().parents[2] / 'assets' / 'wulan-home.png'
QUICK_TASK_KEY = 'Quick Task'
DEFAULT_QUICK_TASK = 'FarmEchoTask'
ENDGAME_SHORTCUTS = {
    'TowerTask': (MODE_TOWER, '逆境深塔'),
    'MatrixTask': (MODE_MATRIX, '终焉矩阵'),
    'WastesTask': (MODE_WASTES, '冥歌海墟'),
}
BG_MAX_SIDE = 3840
CHAR_HEADS = Path('assets') / 'char_heads'
RUNS_DIR = Path('logs') / 'axis_runs'

REFRESH_MS = 1000
LAST_RUN_CACHE_SECONDS = 15

NO_TELEPORT = 'No'


# --- 纯逻辑 (有单元测试) -------------------------------------------------------------

def cover_source_rect(src_w, src_h, dst_w, dst_h):
    """原图按「铺满、居中裁切」画进 dst_w×dst_h 时, 取原图的哪一块: (x, y, w, h)。"""
    if min(src_w, src_h, dst_w, dst_h) <= 0:
        return 0, 0, 0, 0
    scale = max(dst_w / src_w, dst_h / src_h)
    w = min(src_w, round(dst_w / scale))
    h = min(src_h, round(dst_h / scale))
    return (src_w - w) // 2, (src_h - h) // 2, w, h


def class_name(cls_or_name):
    return getattr(cls_or_name, '__name__', None) or (str(cls_or_name) if cls_or_name else None)


def team_from_tasks(tasks, char_info):
    """执行器任务里最近认出来的队伍 (按 1/2/3 号位), 认不全返回 None。"""
    for task in tasks:
        chars = getattr(task, 'chars', None)
        if not chars or len(chars) != 3 or any(char is None for char in chars):
            continue
        names = [class_name((char_info.get(getattr(char, 'char_name', None)) or {}).get('cls')) for char in chars]
        if None not in names and len(set(names)) == 3:
            return names
    return None


def team_from_last_run(folder=RUNS_DIR, newest=5):
    """最近一局跑轴记录开头写的队伍 (按 1/2/3 号位), 用在这次启动后还没进过战斗的时候。"""
    try:
        files = sorted(Path(folder).glob('*.jsonl'), key=lambda p: p.name)
    except OSError:
        return None
    for path in reversed(files[-newest:]):
        try:
            with open(path, encoding='utf-8') as f:
                first = json.loads(f.readline())
        except (OSError, ValueError):
            continue
        team = first.get('team') if isinstance(first, dict) and first.get('e') == 'start' else None
        if not isinstance(team, list) or len(team) != 3:
            continue
        members = sorted((m for m in team if isinstance(m, dict)), key=lambda m: m.get('i', 0))
        names = [m.get('cls') or m.get('n') for m in members]
        if len(names) == 3 and all(names) and len(set(names)) == 3:
            return names
    return None


def _seconds(value):
    try:
        return max(0.0, float(value or 0))
    except (TypeError, ValueError):
        return 0.0


def combat_chips(config, f_start_key='按 F 开始战斗', f_delay_key='F 之后等待(秒)'):
    """自动战斗卡片上的几个小标签, 最多三个。用大招是默认, 只在关掉时提一句。"""
    chips = []
    if config.get(f_start_key):
        wait = _seconds(config.get(f_delay_key))
        chips.append(f'按 F 开打 · {wait:g} 秒' if wait else '按 F 开打')
    if config.get('Auto Target', True):
        chips.append('自动选敌')
    if not config.get('Use Liberation', True):
        chips.append('大世界不放大招')
    return chips


def run_view(run_button, hotkey):
    """右上角总开关: (文字, 图标, 按钮样式, 能不能点)。

    run_button 是运行栏按钮现在的状态 (start / pause / cancel / disabled), 点它就是按 F9。
    """
    suffix = f'({hotkey})' if hotkey else ''
    if run_button == 'pause':
        return f'暂停{suffix}', 'pause', 'dark', True
    if run_button == 'cancel':
        return '取消启动', 'x', 'dark', True
    if run_button == 'disabled':
        return f'启动{suffix}', 'play', 'dark', False
    return f'启动{suffix}', 'play', 'accent', True


def combat_view(run_button, enabled, in_combat, farm_active):
    """自动战斗卡片标题下的状态: (文字, 色调)。

    enabled 是自动战斗自己的开关; run_button 是总开关 (运行栏按钮) 的状态, 见 run_view。
    """
    if run_button == 'disabled':
        return '被其他程序接管中', 'warning'
    if run_button == 'cancel':
        return '正在启动游戏', 'accent'
    running = run_button == 'pause'
    if running and farm_active:
        return '交给刷4C', 'accent'
    if not enabled:
        return '已关闭', 'idle'
    if not running:
        return '等启动识别', 'warning'
    if in_combat:
        return '战斗中', 'accent'
    return '待命 · 进战斗自动开打', 'success'


def combat_hint(run_button, enabled, f_start, hotkey, farm_active=False):
    if farm_active and run_button == 'pause':
        return '刷4C 进本后自己打，这里不用管'
    if not enabled:
        return '打开下面的开关，进战斗就自动打'
    if run_button == 'start':
        return f'识别还没启动，点右上角「启动」或按 {hotkey}' if hotkey else '识别还没启动，点右上角「启动」'
    if f_start:
        return '进战斗自动打，副本里按 F 直接开'
    return '进战斗自动打'


def farm_target(config, teleport_keys, tr=lambda s: s):
    """刷4C 卡片上的目标: (标题, 副标题)。"""
    mode = config.get('Teleport to Boss', NO_TELEPORT)
    if mode in teleport_keys:
        name = config.get(teleport_keys[mode][0]) or '还没选 Boss'
        level = config.get('Boss Level')
        return name, f'{tr(mode)} · {level} 级' if level else tr(mode)
    return '不传送', '进本或走到 Boss 跟前再点开始'


def format_number(value):
    if value is None or value == '':
        return '—'
    if isinstance(value, float):
        return f'{value:.1f}' if value != int(value) else str(int(value))
    return str(value)


# --- 小部件 ---------------------------------------------------------------------------

def _label(text='', role=None):
    label = QLabel(text)
    if role:
        label.setProperty('role', role)
    return label


def _button(text, kind='secondary', height=36, icon_name=None):
    button = QPushButton(text)
    button.setProperty('wulanButton', True)
    button.setProperty('kind', kind)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setMinimumHeight(height)
    if icon_name:
        _set_icon(button, icon_name, kind)
    return button


def _set_icon(button, icon_name, kind='secondary'):
    button.setIcon(kit_icon(icon_name, theme.color('on_accent' if kind == 'accent' else 'text')))
    button.setIconSize(QSize(16, 16))


def _icon_button(icon_name, tooltip):
    button = _button('', 'icon', 32, icon_name)
    button.setFixedWidth(32)
    button.setToolTip(tooltip)
    button.setAccessibleName(tooltip)
    return button


def _panel(appearance):
    frame = QFrame()
    frame.setProperty('wulanPanel', appearance)
    return frame


class Dot(QWidget):
    def __init__(self, size=8):
        super().__init__()
        self.setFixedSize(size, size)
        self._tone = 'idle'
        theme.changed.connect(self.update)

    def set_tone(self, tone):
        if tone != self._tone:
            self._tone = tone
            self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.color('text_tertiary' if self._tone == 'idle' else self._tone))
        painter.drawEllipse(self.rect())


class Avatar(QWidget):
    """角色头像: assets/char_heads/<类名>.png 剪成圆, 没有图就画名字的第一个字。"""

    def __init__(self, size=60, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._pixmap = None
        self._text = ''
        self._key = None

    def set_char(self, cls_name, label):
        if cls_name == self._key:
            return
        self._key = cls_name
        path = CHAR_HEADS / f'{cls_name}.png'
        pixmap = QPixmap(str(path)) if cls_name and path.exists() else QPixmap()
        self._pixmap = None if pixmap.isNull() else pixmap
        self._text = (label or cls_name or '?')[:1]
        self.setToolTip(label or cls_name or '')
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addEllipse(rect)
        painter.setClipPath(path)
        painter.fillPath(path, QColor('#F4F4F5') if self._pixmap else QColor(255, 255, 255, 40))
        if self._pixmap is not None:
            x, y, w, h = cover_source_rect(self._pixmap.width(), self._pixmap.height(), rect.width(), rect.height())
            painter.drawPixmap(rect, self._pixmap, QRectF(x, y, w, h))
        else:
            painter.setPen(theme.color('text'))
            font = painter.font()
            font.setPixelSize(int(self.height() * 0.36))
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._text)
        painter.setClipping(False)
        painter.setPen(QPen(QColor(255, 255, 255, 110), 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(rect)


class TeamBackdrop(QFrame):
    """Only this banner is allowed to paint the user's background image."""

    CORNER = 18

    def __init__(self):
        super().__init__()
        self.image = QImage()
        self.scrim_regions = ()
        theme.changed.connect(self.update)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect())
        outline = QPainterPath()
        outline.addRoundedRect(rect, self.CORNER, self.CORNER)
        painter.setClipPath(outline)
        paper = theme.color('surface_alt')
        if self.image.isNull():
            painter.fillRect(rect, paper)
            return
        crop = cover_source_rect(self.image.width(), self.image.height(), rect.width(), rect.height())
        painter.drawImage(rect, self.image, QRectF(*crop))
        max_opacity = 0.74 if theme.is_dark() else 0.44
        for region in self.scrim_regions:
            copy = QRectF(region.mapTo(self, QPoint(0, 0)), region.size())
            painter.save()
            painter.translate(copy.center())
            painter.scale(copy.width() * 0.69 + 48, copy.height() * 0.64 + 36)
            wash = QRadialGradient(QPointF(0, 0), 1)
            for position, opacity in ((0, 1), (0.48, 0.92), (0.75, 0.5), (1, 0)):
                paper.setAlphaF(max_opacity * opacity)
                wash.setColorAt(position, paper)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(wash)
            painter.drawEllipse(QRectF(-1, -1, 2, 2))
            painter.restore()


class TaskCard(QFrame):
    """Two complementary sloped edges, with enough inset for the controls."""

    SLOPE = 28
    CORNER = 16

    def __init__(self, quick=False):
        super().__init__()
        self.quick = quick
        theme.changed.connect(self.update)

    def _outline(self):
        left, top, right, bottom = 0.5, 0.5, self.width() - 0.5, self.height() - 0.5
        points = (QPointF(left + (self.SLOPE if self.quick else 0), top), QPointF(right, top),
                  QPointF(right - (0 if self.quick else self.SLOPE), bottom), QPointF(left, bottom))

        def inset(origin, target):
            edge = target - origin
            return origin + edge * (self.CORNER / (abs(edge.x()) + abs(edge.y())))

        path = QPainterPath(inset(points[-1], points[0]))
        for index, corner in enumerate(points):
            previous, following = points[index - 1], points[(index + 1) % len(points)]
            path.lineTo(inset(corner, previous))
            path.quadTo(corner, inset(corner, following))
        path.closeSubpath()
        return path

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        hue = theme.accent().hslHueF()
        dark = theme.is_dark()
        lightness = (0.25 if self.quick else 0.22) if dark else (0.91 if self.quick else 0.95)
        wash = QLinearGradient(0, 0, self.width(), self.height())
        wash.setColorAt(0, QColor.fromHslF(hue, 0.31, lightness + 0.018))
        wash.setColorAt(1, QColor.fromHslF(hue, 0.28, lightness - 0.018))
        painter.setPen(QPen(theme.color('border_strong'), 1))
        painter.setBrush(wash)
        painter.drawPath(self._outline())


class _CardHeader(QWidget):
    def __init__(self, title, icon_name, settings_tip):
        super().__init__()
        self.icon_name = icon_name
        self.tile = QLabel()
        self.tile.setProperty('wulanIcon', True)
        self.tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tile.setFixedSize(40, 40)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        row.addWidget(self.tile)
        text = QVBoxLayout()
        text.setSpacing(2)
        self.title = _label(title, 'subtitle')
        text.addWidget(self.title)
        status_row = QHBoxLayout()
        status_row.setSpacing(6)
        self.dot = Dot(6)
        self.status = _label('', 'secondary')
        status_row.addWidget(self.dot)
        status_row.addWidget(self.status, 1)
        text.addLayout(status_row)
        row.addLayout(text, 1)
        self.settings_button = _icon_button('gear', settings_tip)
        row.addWidget(self.settings_button)
        theme.changed.connect(self.recolor)
        self.recolor()

    def recolor(self):
        self.tile.setPixmap(kit_icon(self.icon_name, theme.color('text')).pixmap(20, 20))
        _set_icon(self.settings_button, 'gear')

    def set_status(self, text, tone):
        self.status.setText(text)
        self.dot.set_tone(tone)


class SwitchKnob(QWidget):
    """开关的样子, 只管画; 点击交给外面那一整行。"""

    WIDTH = 40
    HEIGHT = 22

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._on = False

    def set_on(self, on):
        if on != self._on:
            self._on = on
            self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        radius = self.HEIGHT / 2
        painter.setBrush(theme.accent() if self._on else theme.color('switch_off'))
        painter.drawRoundedRect(QRectF(0, 0, self.WIDTH, self.HEIGHT), radius, radius)
        knob = self.HEIGHT - 6
        x = self.WIDTH - 3 - knob if self._on else 3
        painter.setBrush(QColor('white'))
        painter.drawEllipse(QRectF(x, 3, knob, knob))


class ToggleRow(QPushButton):
    """卡片底下一整行的开关: 左边写开没开, 右边是开关, 点哪儿都算。"""

    def __init__(self, height=46, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(height)
        self.setProperty('wulanButton', True)
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 0, 14, 0)
        row.setSpacing(10)
        self.text = _label('', 'strong')
        self.knob = SwitchKnob()
        self.text.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        row.addWidget(self.text)
        row.addStretch(1)
        row.addWidget(self.knob)
        self._on = None

    @property
    def on(self):
        return bool(self._on)

    def set_on(self, on):
        if on == self._on:
            return
        self._on = on
        self.knob.set_on(on)
        self.text.setText('已开启' if on else '已关闭')
        self.setAccessibleName('自动战斗：' + self.text.text())


# --- 主页 -----------------------------------------------------------------------------

class HomeTab(QWidget):
    # MainWindow 读这几个: 放在「运行」分组最上面, 打开程序先显示它
    add_after_default_tabs = False
    nav_section = 'run'
    startup_page = True
    # 主页保留唯一的启动入口。
    show_run_bar = False
    icon = 'home'
    wallpaper_changed = Signal(QImage)

    def __init__(self):
        super().__init__()
        self.setObjectName('coco_home')
        self.name = '首页'
        self.executor = None
        self.config = Config(CONFIG_NAME, {BG_KEY: '', QUICK_TASK_KEY: DEFAULT_QUICK_TASK})
        self._combat_wanted = None
        self._last_run_team = None
        self._last_run_read = 0.0
        self._endgame_results = {}
        self._endgame_results_stamp = None

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(REFRESH_MS)
        self._refresh_timer.timeout.connect(self.refresh)

        self._build()
        self._load_background()
        try:
            from ok.ui.qt.Communicate import communicate
            for signal in (communicate.executor_paused, communicate.task, communicate.window):
                signal.connect(self._on_event)
        except Exception as e:
            logger.warning(f'主页: 接不上执行器信号 ({e}), 只靠定时刷新')

    # --- 搭界面 ---------------------------------------------------------------------

    def _build(self):
        # Primary: start recognition. Secondary: the fixed combat toggle and selected task.
        # Keep selection and status near their action; imagery stays in the team banner.
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 0, 24, 24)
        root.setSpacing(16)
        self.team_block = self._build_team_block()
        root.addWidget(self.team_block, 1)

        cards = QHBoxLayout()
        cards.setContentsMargins(0, 0, 0, 0)
        cards.setSpacing(0)
        self.combat_card = self._build_combat_card()
        self.quick_card = self._build_quick_card()
        cards.addWidget(self.combat_card, 1)
        cards.addWidget(self.quick_card, 1)
        root.addLayout(cards)
        theme.changed.connect(self._recolor)
        self._recolor()

    def _build_team_block(self):
        block = TeamBackdrop()
        block.setMinimumHeight(332)
        layout = QHBoxLayout(block)
        layout.setContentsMargins(32, 24, 24, 24)
        layout.setSpacing(12)
        copy = QWidget(block)
        copy.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        layout.addWidget(copy)
        layout.addStretch(1)

        top = QHBoxLayout()
        top.setSpacing(8)
        top.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.live_strip = _panel('toolbar')
        strip = QHBoxLayout(self.live_strip)
        strip.setContentsMargins(12, 2, 4, 2)
        self.live_dot = Dot(7)
        self.live_dot.set_tone('accent')
        self.live_title = _label('', 'strong')
        self.live_detail = _label('', 'secondary')
        self.live_button = _button('详情', 'icon', 28)
        self.live_button.setMinimumWidth(48)
        self.live_button.clicked.connect(lambda: self._open_page('DashboardTab'))
        for widget in (self.live_dot, self.live_title, self.live_detail, self.live_button):
            strip.addWidget(widget)
        self.live_strip.hide()
        self.background_button = _button('', height=32, icon_name='image')
        self.background_button.setFixedWidth(34)
        self.background_button.setAccessibleName('更换队伍背景')
        self.background_button.setToolTip('更换队伍背景')
        self.background_button.clicked.connect(self._open_background_menu)
        top.addWidget(self.background_button)
        self.run_button = _button('启动', 'accent', 40, 'play')
        self.run_button.setObjectName('wulanHeroLaunch')
        self.run_button.setMinimumWidth(120)
        self.run_button.setToolTip('启动或暂停 MaaWuwa')
        self.run_button.clicked.connect(self._on_run_action)
        top.addWidget(self.run_button)
        controls = QVBoxLayout()
        controls.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
        controls.addLayout(top)
        controls.addWidget(self.live_strip, 0, Qt.AlignmentFlag.AlignRight)
        layout.addLayout(controls)

        column = QVBoxLayout(copy)
        column.setContentsMargins(0, 24, 0, 0)
        column.setSpacing(0)
        brand_box = QWidget(copy)
        brand_stack = QVBoxLayout(brand_box)
        brand_stack.setContentsMargins(0, 0, 0, 0)
        brand_stack.setSpacing(4)
        brand = _label('MaaWuwa')
        brand.setProperty('wulanRole', 'brand')
        brand_stack.addWidget(brand)
        tagline = _label('飞行雪绒，陪你畅游鸣潮', 'secondary')
        tagline.setProperty('wulanRole', 'tagline')
        brand_stack.addWidget(tagline)
        underline = QFrame()
        underline.setObjectName('wulanBrandUnderline')
        underline.setFixedSize(36, 4)
        brand_stack.addSpacing(6)
        brand_stack.addWidget(underline)
        column.addWidget(brand_box, 0, Qt.AlignmentFlag.AlignLeft)
        column.addStretch(1)
        column.addSpacing(24)
        team_box = QWidget(copy)
        team_stack = QVBoxLayout(team_box)
        team_stack.setContentsMargins(0, 0, 0, 0)
        team_stack.setSpacing(7)
        team_heading = QHBoxLayout()
        team_heading.setSpacing(8)
        team_marker = QFrame()
        team_marker.setObjectName('wulanTeamMarker')
        team_marker.setFixedSize(4, 14)
        team_heading.addWidget(team_marker, 0, Qt.AlignmentFlag.AlignVCenter)
        team_heading.addWidget(_label('当前队伍', 'secondary'), 1)
        team_stack.addLayout(team_heading)
        self.team_name = _label('')
        self.team_name.setProperty('wulanRole', 'team')
        team_stack.addWidget(self.team_name)
        avatars = QHBoxLayout()
        avatars.setSpacing(10)
        self.avatars = [Avatar(64) for _ in range(3)]
        for avatar in self.avatars:
            avatars.addWidget(avatar)
        avatars.addStretch()
        team_stack.addLayout(avatars)
        column.addWidget(team_box, 0, Qt.AlignmentFlag.AlignLeft)
        column.addStretch(1)
        block.scrim_regions = (brand_box, team_box)
        return block

    def _recolor(self):
        _set_icon(self.background_button, 'image')
        _set_icon(self.quick_picker, 'chevron-down')
        _set_icon(self.target_button, 'chevron-down')
        _set_icon(self.farm_button, 'stop' if self.farm_button.text() == '停止' else 'play')
        _set_icon(self.quick_action, 'stop' if self.quick_action.text() == '停止' else 'play')
        self._refresh_run()

    def _build_combat_card(self):
        card = TaskCard()
        card.setMinimumHeight(256)
        column = QVBoxLayout(card)
        column.setContentsMargins(22, 20, TaskCard.SLOPE + 16, 20)
        column.setSpacing(12)
        self.combat_header = _CardHeader('自动战斗', 'bolt', '自动战斗设置')
        self.combat_header.settings_button.clicked.connect(lambda: self._show_task(self._auto_task()))
        column.addWidget(self.combat_header)
        self.combat_hint = _label('', 'secondary')
        self.combat_hint.setWordWrap(True)
        column.addWidget(self.combat_hint)
        self.chip_row = QHBoxLayout()
        self.chip_row.setSpacing(8)
        self.chips = [_label('', 'chip') for _ in range(3)]
        for chip in self.chips:
            self.chip_row.addWidget(chip)
        self.chip_row.addStretch(1)
        column.addLayout(self.chip_row)
        column.addStretch(1)
        self.combat_toggle = ToggleRow(40)
        self.combat_toggle.clicked.connect(self._on_combat_toggle)
        column.addWidget(self.combat_toggle)
        return card

    def _build_quick_card(self):
        card = TaskCard(quick=True)
        column = QVBoxLayout(card)
        column.setContentsMargins(TaskCard.SLOPE + 16, 12, 22, 16)
        column.setSpacing(8)
        picker = QHBoxLayout()
        picker.addWidget(_label('快捷任务', 'section'))
        picker.addStretch(1)
        self.quick_picker = _button('更换', height=28, icon_name='chevron-down')
        self.quick_picker.setAccessibleName('更换快捷任务')
        self.quick_picker.clicked.connect(self._choose_quick_task)
        picker.addWidget(self.quick_picker)
        column.addLayout(picker)
        self.quick_pages = QStackedWidget()
        self.farm_card = self._build_farm_card()
        self.quick_generic = self._build_generic_card()
        self.quick_pages.addWidget(self.farm_card)
        self.quick_pages.addWidget(self.quick_generic)
        column.addWidget(self.quick_pages)
        return card

    def _build_farm_card(self):
        panel = QWidget()
        column = QVBoxLayout(panel)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        self.farm_header = _CardHeader('刷 4C 声骸', 'layers', '刷 4C 声骸设置')
        self.farm_header.settings_button.clicked.connect(lambda: self._show_task(self._farm_task()))
        column.addWidget(self.farm_header)

        self.target_button = _button('', height=44)
        self.target_button.setAccessibleName('选择首领与传送方式')
        self.target_button.clicked.connect(self._open_boss_menu)
        column.addWidget(self.target_button)
        stats = QHBoxLayout()
        stats.setSpacing(16)
        self.echo_value, self.echo_caption = self._stat(stats)
        self.rate_value, self.rate_caption = self._stat(stats)
        column.addLayout(stats)
        self.farm_button = _button('开始刷', icon_name='play')
        self.farm_button.clicked.connect(lambda: self._on_quick_action(self._farm_task()))
        column.addWidget(self.farm_button)
        return panel

    def _build_generic_card(self):
        panel = QWidget()
        column = QVBoxLayout(panel)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        self.quick_header = _CardHeader('', 'layers', '当前快捷任务设置')
        self.quick_header.settings_button.clicked.connect(self._show_quick_settings)
        column.addWidget(self.quick_header)
        self.quick_description = _label('', 'secondary')
        self.quick_description.setWordWrap(True)
        column.addWidget(self.quick_description)
        column.addStretch()
        self.quick_action = _button('开始', icon_name='play')
        self.quick_action.clicked.connect(lambda: self._on_quick_action(self._selected_quick_task()))
        column.addWidget(self.quick_action)
        return panel

    @staticmethod
    def _stat(row):
        column = QVBoxLayout()
        column.setSpacing(2)
        value = _label('—')
        value.setProperty('wulanRole', 'stat')
        caption = _label('', 'secondary')
        column.addWidget(value)
        column.addWidget(caption)
        row.addLayout(column, 1)
        return value, caption

    def _background_path(self):
        value = self.config.get(BG_KEY)
        return Path(value) if value else None

    def _load_background(self):
        path = self._background_path() or DEFAULT_BACKGROUND
        image = QImage(str(path))
        if image.isNull() and path != DEFAULT_BACKGROUND:
            logger.warning(f'主页: 背景图读不出来 {path}')
            image = QImage(str(DEFAULT_BACKGROUND))
        if not image.isNull() and max(image.width(), image.height()) > BG_MAX_SIDE:
            image = image.scaled(BG_MAX_SIDE, BG_MAX_SIDE, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
        self.team_block.image = image
        self.team_block.update()
        self.wallpaper_changed.emit(image)

    def _open_background_menu(self):
        menu = QMenu(self)
        menu.addAction('选择图片…', self._choose_background)
        clear = menu.addAction('恢复默认背景', self._clear_background)
        clear.setEnabled(self._background_path() is not None)
        # 按钮贴着右边, 菜单右边对齐按钮往左展开
        button = self.background_button
        menu.exec(button.mapToGlobal(QPoint(button.width() - menu.sizeHint().width(), button.height() + 4)))

    def _choose_background(self):
        path, _ = QFileDialog.getOpenFileName(self, '选择背景图片', '', '图片 (*.png *.jpg *.jpeg *.bmp *.webp)')
        if not path:
            return
        source = Path(path)
        if QImage(str(source)).isNull():
            self._toast('这张图读不出来，换一张试试', 'danger')
            return
        folder = Path(Config.config_folder)
        destination = folder / f'{BG_FILE_STEM}{source.suffix.lower()}'
        try:
            folder.mkdir(parents=True, exist_ok=True)
            data = source.read_bytes()
            self._remove_stored_backgrounds()
            destination.write_bytes(data)
        except OSError as e:
            self._toast(f'背景图保存失败: {e}', 'danger')
            return
        self.config[BG_KEY] = destination.as_posix()
        self._load_background()

    def _clear_background(self):
        self._remove_stored_backgrounds()
        self.config[BG_KEY] = ''
        self._load_background()

    @staticmethod
    def _remove_stored_backgrounds():
        for old in Path(Config.config_folder).glob(f'{BG_FILE_STEM}.*'):
            try:
                old.unlink()
            except OSError as e:
                logger.warning(f'主页: 删不掉旧背景图 {old}: {e}')

    # --- 刷新 -----------------------------------------------------------------------

    def showEvent(self, event):
        super().showEvent(event)
        self._refresh_timer.start()
        self.refresh()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._refresh_timer.stop()

    def _on_event(self, *_args):
        if self.isVisible():
            self.refresh()

    def _executor(self):
        return self.executor or getattr(og, 'executor', None)

    def _task(self, module, name):
        executor = self._executor()
        if executor is None:
            return None
        try:
            cls = getattr(__import__(module, fromlist=[name]), name)
            return executor.get_task_by_class(cls)
        except Exception:
            return None

    def _auto_task(self):
        return self._task('src.task.AutoCombatTask', 'AutoCombatTask')

    def _farm_task(self):
        return self._task('src.task.FarmEchoTask', 'FarmEchoTask')

    @staticmethod
    def _run_bar():
        return getattr(getattr(og, 'main_window', None), 'run_bar', None)

    def _run_button(self):
        run_bar = self._run_bar()
        try:
            return run_bar._compute_state().button if run_bar is not None else 'start'
        except Exception:
            return 'start'

    def _hotkey(self):
        run_bar = self._run_bar()
        try:
            return run_bar.hotkey() if run_bar is not None else ''
        except Exception:
            return ''

    @staticmethod
    def _tr(text):
        app = getattr(og, 'app', None)
        return app.tr(text) if app is not None and text else (text or '')

    def refresh(self):
        try:
            self._refresh_run()
            self._refresh_team()
            farm_active = self._refresh_farm()
            self._refresh_combat(farm_active)
            self._refresh_quick()
        except Exception as e:
            logger.error(f'主页刷新出错: {e}')

    def _current_team(self):
        executor = self._executor()
        if executor is not None:
            try:
                from src.char.CharFactory import char_dict
                tasks = list(getattr(executor, 'trigger_tasks', [])) + list(getattr(executor, 'onetime_tasks', []))
                team = team_from_tasks(tasks, char_dict)
                if team:
                    return team
            except Exception as e:
                logger.debug(f'主页: 读当前队伍失败 {e}')
        now = time.monotonic()
        if now - self._last_run_read > LAST_RUN_CACHE_SECONDS:
            self._last_run_team = team_from_last_run()
            self._last_run_read = now
        return self._last_run_team

    def _refresh_team(self):
        team = self._current_team()
        if not team:
            self.team_name.setText('还没认出队伍')
            for avatar in self.avatars:
                avatar.hide()
            return
        labels = [self._tr(name) for name in team]
        self.team_name.setText(' · '.join(labels))
        for avatar, name, label in zip(self.avatars, team, labels):
            avatar.set_char(name, label)
            avatar.show()

    def _refresh_run(self):
        text, icon_name, kind, enabled = run_view(self._run_button(), self._hotkey())
        button = self.run_button
        button.setText(text)
        _set_icon(button, icon_name, kind)
        button.setEnabled(enabled)
        set_style_property(button, 'kind', kind)

    def _combat_enabled(self, task):
        if self._combat_wanted is not None:
            wanted, deadline = self._combat_wanted
            if bool(task.enabled) != wanted and time.monotonic() < deadline:
                return wanted
            self._combat_wanted = None
        return bool(task.enabled)

    def _refresh_combat(self, farm_active):
        task = self._auto_task()
        self.combat_card.setVisible(task is not None)
        if task is None:
            return
        executor = self._executor()
        in_combat = executor is not None and getattr(executor, 'current_task', None) is task
        enabled = self._combat_enabled(task)
        run_button = self._run_button()
        status, tone = combat_view(run_button, enabled, in_combat, farm_active)
        self.combat_header.set_status(status, tone)
        self.combat_toggle.set_on(enabled)
        f_start_key = getattr(task, 'F_START_KEY', '按 F 开始战斗')
        f_start = bool(task.config.get(f_start_key))
        self.combat_hint.setText(combat_hint(run_button, enabled, f_start, self._hotkey(), farm_active))
        chips = combat_chips(task.config, f_start_key, getattr(task, 'F_DELAY_KEY', 'F 之后等待(秒)'))
        # 一行放不下就从后面往前藏, 不让标签被截掉半个字
        room = max(220, self.combat_card.width() - 48)
        for chip, text in zip(self.chips, chips + [''] * 3):
            chip.setText(text)
            width = chip.sizeHint().width() if text else 0
            fits = bool(text) and width <= room
            chip.setVisible(fits)
            if fits:
                room -= width + self.chip_row.spacing()
        hotkey = self._hotkey()
        if in_combat and not farm_active:
            self.live_title.setText('自动战斗 · 战斗中')
            self.live_detail.setText(f'按 {hotkey} 暂停' if hotkey else '')
            self.live_strip.show()
        elif not farm_active:
            self.live_strip.hide()

    def _refresh_farm(self):
        task = self._farm_task()
        if task is None:
            return False
        from ok.ui.qt.tasks.tasks_page import task_active, task_status
        active = task_active(task)
        status = task_status(task, self._executor()) if self._executor() is not None else None
        text, tone = (status[0], 'accent' if status[1] in ('accent', 'success') else status[1]) if status else ('待命', 'idle')
        self.farm_header.set_status(text, tone)
        title, sub = farm_target(task.config, getattr(task, 'TELEPORT_KEYS', {}), self._tr)
        full_target = ' · '.join(part for part in (title, sub) if part)
        self.target_button.setToolTip(full_target)
        self.target_button.setText(self.target_button.fontMetrics().elidedText(
            full_target, Qt.TextElideMode.ElideRight, max(180, self.target_button.width() - 30)))
        info = getattr(task, 'info', None) or {}
        prefix = '' if active else '上次'
        self.echo_value.setText(format_number(info.get('Echo Count')))
        self.echo_caption.setText(f'{prefix}获得声骸')
        self.rate_value.setText(format_number(info.get('Echo per Hour')))
        self.rate_caption.setText('每小时声骸')
        if active:
            self.farm_button.setText('停止')
            _set_icon(self.farm_button, 'stop')
            started = getattr(task, 'start_time', 0) or 0
            elapsed = format_elapsed(time.time() - started) if started and task.enabled else ''
            self.live_title.setText(f'刷4C · 已用 {elapsed}' if elapsed else '刷4C · 准备中')
            count = info.get('Echo Count')
            self.live_detail.setText(title + (f' · 获得 {format_number(count)}' if count not in (None, '') else ''))
            self.live_strip.show()
        else:
            self.farm_button.setText('开始刷')
            _set_icon(self.farm_button, 'play')
        return active

    # --- 操作 -----------------------------------------------------------------------

    def _on_run_action(self):
        """右上角总开关: 跟按 F9 一样, 交给运行栏去启动/暂停/取消启动。"""
        try:
            run_bar = self._run_bar()
            if run_bar is not None:
                run_bar.refresh()
                run_bar.toggle_executor()
            else:
                og.app.start_controller.start()
        except Exception as e:
            logger.error(f'主页: 启动按钮出错 {e}')
            self._toast(str(e), 'danger')
        QTimer.singleShot(200, self.refresh)

    def _on_combat_toggle(self):
        """自动战斗自己的开关: 只开关这个任务, 不启动也不暂停整个识别。"""
        task = self._auto_task()
        if task is None:
            return
        wanted = not self.combat_toggle.on
        try:
            from ok.ui.qt.tasks.tasks_page import set_trigger_enabled
            set_trigger_enabled(task, wanted)
            self._combat_wanted = (wanted, time.monotonic() + 3)
        except Exception as e:
            logger.error(f'主页: 自动战斗开关出错 {e}')
            self._toast(str(e), 'danger')
        self.refresh()
        QTimer.singleShot(300, self.refresh)

    def _quick_tasks(self):
        executor = self._executor()
        if executor is None:
            return {}
        return {type(task).__name__: task for task in executor.onetime_tasks
                if getattr(task, 'visible', True) or type(task).__name__ in ENDGAME_SHORTCUTS}

    def _selected_quick_task(self):
        tasks = self._quick_tasks()
        return tasks.get(self.config.get(QUICK_TASK_KEY)) or tasks.get(DEFAULT_QUICK_TASK)

    def _task_label(self, task):
        if shortcut := ENDGAME_SHORTCUTS.get(type(task).__name__):
            return shortcut[1]
        return re.sub(r'^[^\w]+', '', self._tr(task.name))

    def _show_quick_settings(self):
        task = self._selected_quick_task()
        if shortcut := ENDGAME_SHORTCUTS.get(type(task).__name__):
            self.window().open_endgame(shortcut[0])
        else:
            self._show_task(task)

    def _endgame_detail(self, task, mode, active):
        unit = '队' if mode == MODE_MATRIX else '层'
        if active:
            progress = (getattr(task, 'info', None) or {}).get(task.name) or '准备中'
            done = count_done(mode, getattr(task, 'results', ())) if task.running else 0
            return f'{progress} · 已完成 {done} {unit}'
        try:
            stamp = LAST_RUNS_FILE.stat().st_mtime_ns
        except OSError:
            stamp = None
        if stamp != self._endgame_results_stamp:
            self._endgame_results = load_last_runs()
            self._endgame_results_stamp = stamp
        record = self._endgame_results.get(mode)
        target = self._endgame_target(task, mode)
        if not record:
            return target
        try:
            date = time.strftime('%m-%d', time.localtime(float(record['time'])))
            done = int(record['done'])
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            return target
        action = '只编队' if record.get('rehearsal') else '完成'
        return f'{target}\n上次 {date} · {action} {done} {unit}'

    @staticmethod
    def _endgame_target(task, mode):
        settings = load_settings()
        if mode == MODE_TOWER:
            floors = str(task.config.get(task.CONFIG_ONLY) or '').strip()
            copy = tower_copy(settings)
            target = floors or (f'复写到第 {copy} 层' if copy else '从第 1 层开始')
        elif mode == MODE_MATRIX:
            target = task.config.get(task.CONFIG_SUB) if matrix_stable(settings) else '奇点扩张'
        else:
            levels = wastes_level_picks(settings)
            floors = '、'.join(str(level) for level in levels if level != WASTES_ENDLESS)
            picks = ([f'{floors} 层'] if floors else []) + (['无尽湍渊'] if WASTES_ENDLESS in levels else [])
            target = ' · '.join(picks) or '尚未选择挑战层数'
        return f'{target} · 只编队' if task.config.get(task.CONFIG_REHEARSAL) else target

    def _choose_quick_task(self):
        menu = QMenu(self)
        selected = self._selected_quick_task()
        for key, task in self._quick_tasks().items():
            label = '刷 4C 声骸' if key == DEFAULT_QUICK_TASK else self._task_label(task)
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(task is selected)
            action.triggered.connect(lambda _checked=False, key=key: self._set_quick_task(key))
        menu.exec(self.quick_picker.mapToGlobal(QPoint(0, self.quick_picker.height() + 4)))

    def _set_quick_task(self, key):
        if key in self._quick_tasks():
            self.config[QUICK_TASK_KEY] = key
            self._refresh_quick()

    def _refresh_quick(self):
        from ok.ui.qt.tasks.tasks_page import task_active, task_status

        self.quick_picker.setEnabled(bool(self._quick_tasks()))
        task = self._selected_quick_task()
        if task is not None and type(task).__name__ == DEFAULT_QUICK_TASK:
            self.quick_pages.setCurrentWidget(self.farm_card)
            return
        self.quick_pages.setCurrentWidget(self.quick_generic)
        self.quick_header.title.setText(self._task_label(task) if task is not None else '暂无快捷任务')
        self.quick_header.settings_button.setEnabled(task is not None)
        self.quick_action.setEnabled(task is not None)
        if task is None:
            self.quick_header.set_status('', 'idle')
            self.quick_description.clear()
            return
        status = task_status(task, self._executor())
        self.quick_header.set_status(*(status[:2] if status else ('待命', 'idle')))
        active = task_active(task)
        shortcut = ENDGAME_SHORTCUTS.get(type(task).__name__)
        detail = self._endgame_detail(task, shortcut[0], active) if shortcut else self._tr(task.description)
        self.quick_description.setText(detail)
        self.quick_action.setText('停止' if active else '继续' if task.paused and task.enabled else '开始')
        _set_icon(self.quick_action, 'stop' if active else 'play')

    def _on_quick_action(self, task):
        if task is None:
            return
        from ok.ui.qt.tasks.tasks_page import start_task, stop_task, task_active
        try:
            if task_active(task):
                stop_task(task)
            else:
                start_task(task, self)
        except Exception as error:
            logger.error(f'主页: 快捷任务启动失败 {error}')
            self._toast(str(error), 'danger')
        QTimer.singleShot(200, self.refresh)

    def _open_boss_menu(self):
        task = self._farm_task()
        if task is None:
            return
        keys = getattr(task, 'TELEPORT_KEYS', {})
        mode = task.config.get('Teleport to Boss', NO_TELEPORT)
        menu = QMenu(self)
        if mode in keys:
            from src.task import BossBook
            name_key = keys[mode][0]
            current = task.config.get(name_key)
            options = BossBook.known_options(BossBook.CATEGORY_OF_MODE[mode])
            for option in options:
                action = menu.addAction(option)
                action.setCheckable(True)
                action.setChecked(option == current)
                action.triggered.connect(lambda _=False, k=name_key, v=option: self._set_farm(task, k, v))
            if not options:
                menu.addAction('跑过一次后这里会列出 Boss').setEnabled(False)
            menu.addSeparator()
        modes = menu.addMenu('传送方式')
        for value in [NO_TELEPORT] + list(keys):
            action = modes.addAction(self._tr(value))
            action.setCheckable(True)
            action.setChecked(value == mode)
            action.triggered.connect(lambda _=False, v=value: self._set_farm(task, 'Teleport to Boss', v))
        menu.exec(self.target_button.mapToGlobal(QPoint(0, self.target_button.height() + 4)))

    def _set_farm(self, task, key, value):
        task.config[key] = value
        self.refresh()

    def _show_task(self, task):
        window = getattr(og, 'main_window', None)
        if task is not None and window is not None:
            window.show_task(task)

    def _open_page(self, class_name_):
        window = getattr(og, 'main_window', None)
        if window is not None and hasattr(window, 'open_page'):
            window.open_page(class_name_)
            return
        pages = getattr(window, '_pages', {}) if window is not None else {}
        for page in pages.values():
            if type(page).__name__ == class_name_:
                window.switch_to(page)
                return

    def _toast(self, message, tone='neutral'):
        try:
            from ok.ui.qt.kit.feedback import show_toast
            show_toast(self.window(), message, tone=tone)
        except Exception:
            logger.warning(message)
