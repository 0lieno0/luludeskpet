"""局域网串门客串窗口：朋友的噜噜在本机桌面散步一会儿后自己离开。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QMovie, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from .lan_protocol import (
    DEFAULT_CHARACTER_FILE,
    MAX_CHARACTER_TRANSFER_BYTES,
    clean_character_file,
    clean_name,
)
from .models import DEFAULT_CHARACTER_SCALE_PERCENT, clamp_character_scale_percent, scaled_window_size
from .paths import resource_path


GUEST_CHARACTER_BASE_SIZE = (184, 151)
GUEST_TAG_HEIGHT = 25
GUEST_TAG_FONT_POINT_SIZE = 8
GUEST_TAG_SCALE_MIN = 0.6
GUEST_TAG_SCALE_MAX = 2.0
GUEST_WINDOW_SIZE = (184, 176)
GUEST_SCREEN_MARGIN = 24
GUEST_VISIT_DURATION_MS = 18000
GUEST_DEFAULT_HOLD_MS = 2000
GUEST_TICK_MS = 40
GUEST_SPEED = 2


def _tag_scale(scale_percent: int) -> float:
    percent = clamp_character_scale_percent(scale_percent)
    return max(GUEST_TAG_SCALE_MIN, min(GUEST_TAG_SCALE_MAX, percent / 100))


def guest_tag_height(scale_percent: int) -> int:
    return max(18, round(GUEST_TAG_HEIGHT * _tag_scale(scale_percent)))


def guest_window_size(scale_percent: int, bounds: QRect | None = None) -> tuple[int, int]:
    """按发送方形象大小计算串门窗口，窗口过大时等比收缩到屏幕内。"""
    char_width, char_height = scaled_window_size(
        GUEST_CHARACTER_BASE_SIZE, clamp_character_scale_percent(scale_percent)
    )
    tag_height = guest_tag_height(scale_percent)
    width = max(40, char_width)
    height = max(tag_height + 40, char_height + tag_height)
    if bounds is not None and not bounds.isEmpty():
        max_width = max(40, bounds.width() - GUEST_SCREEN_MARGIN * 2)
        max_height = max(tag_height + 40, bounds.height() - GUEST_SCREEN_MARGIN * 2)
        if width > max_width or height > max_height:
            shrink = min(max_width / width, max_height / height)
            width = max(40, int(width * shrink))
            height = max(tag_height + 40, int(height * shrink))
    return width, height


def _resolve_guest_gif(character_file: str) -> Path:
    gifs_dir = resource_path("assets", "lulu_transparent_gifs")
    name = clean_character_file(character_file)
    if name and Path(name).name == name:
        candidate = gifs_dir / name
        if candidate.is_file():
            return candidate
    return gifs_dir / DEFAULT_CHARACTER_FILE


class LanGuestWindow(QWidget):
    visitFinished = Signal()

    def __init__(
        self,
        peer_name: str,
        character_file: str = DEFAULT_CHARACTER_FILE,
        *,
        duration_ms: int = GUEST_VISIT_DURATION_MS,
        default_hold_ms: int = GUEST_DEFAULT_HOLD_MS,
        start_side: str = "left",
        scale_percent: int = DEFAULT_CHARACTER_SCALE_PERCENT,
        character_data: bytes = b"",
    ):
        super().__init__(None)
        self.peer_name = clean_name(peer_name, "小伙伴")
        self.setWindowTitle(f"{self.peer_name} 的噜噜来串门")
        self.setWindowFlags(
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.NoDropShadowWindowHint
            | Qt.BypassWindowManagerHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.scale_percent = clamp_character_scale_percent(scale_percent)
        self._tag_scale = _tag_scale(self.scale_percent)
        self._tag_height = guest_tag_height(self.scale_percent)

        self._movie: QMovie | None = None
        self._pixmap = QPixmap()
        self._target_character_file = clean_character_file(character_file) or DEFAULT_CHARACTER_FILE
        # 对方带过来的自定义形象图片字节（仅「过去串门」会附带）；直接内存播放，不落盘。
        if isinstance(character_data, (bytes, bytearray)) and 0 < len(character_data) <= MAX_CHARACTER_TRANSFER_BYTES:
            self._target_character_data = bytes(character_data)
        else:
            self._target_character_data = b""
        # 入场先显示 #126，过一会儿再换成对方当前携带的形象。
        self._load_character(DEFAULT_CHARACTER_FILE)

        screen = QApplication.primaryScreen()
        bounds = screen.availableGeometry() if screen else QRect(0, 0, 1280, 720)
        self._bounds = bounds
        self._direction = 1 if start_side == "left" else -1
        width, height = guest_window_size(self.scale_percent, bounds)
        self.resize(width, height)
        x = bounds.left() - width if self._direction > 0 else bounds.right() + 1
        y = bounds.bottom() - height + 1
        self.move(x, y)
        self._speed = max(1, round(GUEST_SPEED * self.scale_percent / 100))

        self._switch_timer = QTimer(self)
        self._switch_timer.setSingleShot(True)
        self._switch_timer.timeout.connect(self._switch_to_target)
        self._switch_timer.start(max(0, int(default_hold_ms)))

        self._walk_timer = QTimer(self)
        self._walk_timer.timeout.connect(self._walk_step)
        self._walk_timer.start(GUEST_TICK_MS)

        self._leave_timer = QTimer(self)
        self._leave_timer.setSingleShot(True)
        self._leave_timer.timeout.connect(self.close)
        self._leave_timer.start(max(1, int(duration_ms)))
        self._finished_emitted = False

    @property
    def direction(self) -> int:
        return self._direction

    @property
    def current_character_file(self) -> str:
        return self._character_file

    @property
    def target_character_file(self) -> str:
        return self._target_character_file

    def _stop_movie(self) -> None:
        if self._movie is not None:
            self._movie.stop()
            self._movie.deleteLater()
            self._movie = None

    def _load_character_bytes(self, data: bytes, character_file: str) -> bool:
        """用内存字节播放形象（GIF 走 QMovie + QBuffer，静态图走 QPixmap），不占用磁盘文件。"""
        self._stop_movie()
        self._pixmap = QPixmap()
        if not data:
            return False
        movie = QMovie(self)
        buffer = QBuffer(movie)
        buffer.setData(QByteArray(data))
        if buffer.open(QBuffer.OpenModeFlag.ReadOnly):
            movie.setDevice(buffer)
            if movie.isValid():
                movie.setCacheMode(QMovie.CacheAll)
                movie.frameChanged.connect(self._on_movie_frame)
                self._movie = movie
                movie.start()
                self._character_file = character_file
                return True
        movie.deleteLater()
        pixmap = QPixmap()
        if pixmap.loadFromData(QByteArray(data)) and not pixmap.isNull():
            self._pixmap = pixmap
            self._character_file = character_file
            return True
        return False

    def _load_character(self, character_file: str) -> None:
        self._stop_movie()
        self._pixmap = QPixmap()
        path = _resolve_guest_gif(character_file)
        try:
            data = path.read_bytes()
        except OSError:
            data = b""
        if not self._load_character_bytes(data, path.name):
            self._character_file = path.name

    def _on_movie_frame(self, _frame: int) -> None:
        self.update()

    def _switch_to_target(self) -> None:
        if self._target_character_data:
            if not self._load_character_bytes(self._target_character_data, self._target_character_file):
                if self._target_character_file != self._character_file:
                    self._load_character(self._target_character_file)
            self.update()
        elif self._target_character_file and self._target_character_file != self._character_file:
            self._load_character(self._target_character_file)
            self.update()

    def _walk_step(self) -> None:
        x = self.x() + self._speed * self._direction
        if x >= self._bounds.right() - self.width() + 1:
            x = self._bounds.right() - self.width() + 1
            self._direction = -1
        elif x <= self._bounds.left():
            x = self._bounds.left()
            self._direction = 1
        self.move(x, self.y())
        self.update()

    def closeEvent(self, event):  # noqa: N802 - Qt override
        self._switch_timer.stop()
        self._walk_timer.stop()
        self._leave_timer.stop()
        if self._movie is not None:
            self._movie.stop()
        event.accept()
        if not self._finished_emitted:
            self._finished_emitted = True
            self.visitFinished.emit()

    def hideEvent(self, event):  # noqa: N802 - Qt override
        self._switch_timer.stop()
        self._walk_timer.stop()
        self._leave_timer.stop()
        if self._movie is not None:
            self._movie.stop()
        super().hideEvent(event)

    def _character_rect(self) -> QRect:
        return QRect(0, self._tag_height, self.width(), self.height() - self._tag_height)

    def paintEvent(self, event):  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.setCompositionMode(QPainter.CompositionMode_Source)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 0))
        painter.setCompositionMode(QPainter.CompositionMode_SourceOver)

        self._paint_tag(painter)
        pixmap = self._movie.currentPixmap() if self._movie is not None else self._pixmap
        if pixmap is None or pixmap.isNull():
            return
        area = self._character_rect()
        source_w = max(1, pixmap.width())
        source_h = max(1, pixmap.height())
        scale = min(area.width() / source_w, area.height() / source_h)
        target_w = max(1, int(source_w * scale))
        target_h = max(1, int(source_h * scale))
        target = QRect(
            area.left() + (area.width() - target_w) // 2,
            area.bottom() - target_h,
            target_w,
            target_h,
        )
        if self._direction < 0:
            painter.save()
            painter.translate(target.left() + target.width(), target.top())
            painter.scale(-1, 1)
            painter.drawPixmap(QRect(0, 0, target.width(), target.height()), pixmap)
            painter.restore()
        else:
            painter.drawPixmap(target, pixmap)

    def _paint_tag(self, painter: QPainter) -> None:
        text = f"「{self.peer_name}」来串门啦"
        font = QFont("Microsoft YaHei UI", max(7, round(GUEST_TAG_FONT_POINT_SIZE * self._tag_scale)), QFont.DemiBold)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        padding = max(8, round(10 * self._tag_scale))
        max_text_width = max(20, self.width() - padding * 2)
        text = metrics.elidedText(text, Qt.ElideRight, max_text_width)
        text_width = metrics.horizontalAdvance(text)
        tag_width = min(self.width() - 6, text_width + padding * 2)
        tag_height = self._tag_height - 4
        tag_rect = QRect((self.width() - tag_width) // 2, 0, tag_width, tag_height)
        path = QPainterPath()
        path.addRoundedRect(tag_rect, max(8, round(10 * self._tag_scale)), max(8, round(10 * self._tag_scale)))
        painter.fillPath(path, QColor(255, 244, 218, 240))
        painter.setPen(QPen(QColor(199, 134, 82, 220), 1))
        painter.drawPath(path)
        painter.setPen(QColor(92, 58, 39))
        painter.drawText(tag_rect, Qt.AlignCenter, text)
