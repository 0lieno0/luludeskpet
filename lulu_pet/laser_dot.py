from __future__ import annotations

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QRadialGradient
from PySide6.QtWidgets import QWidget

from .native_window import remove_windows_frame_artifacts


class LaserDotWidget(QWidget):
    """逗噜棒的红点光标：鼠标穿透的小浮窗，只负责绘制红色光晕与亮点。"""

    SIZE = 76

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.NoDropShadowWindowHint
            | Qt.BypassWindowManagerHint
            | Qt.WindowTransparentForInput
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.resize(self.SIZE, self.SIZE)

    def show_at(self, x: float, y: float) -> None:
        self.move_to(x, y)
        if not self.isVisible():
            self.show()
        self.raise_()

    def move_to(self, x: float, y: float) -> None:
        self.move(int(round(x)) - self.SIZE // 2, int(round(y)) - self.SIZE // 2)

    def showEvent(self, event):  # noqa: N802 - Qt override
        super().showEvent(event)
        remove_windows_frame_artifacts(int(self.winId()))

    def paintEvent(self, event):  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setCompositionMode(QPainter.CompositionMode_Source)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 0))
        painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
        painter.setPen(Qt.NoPen)

        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        radius = self.SIZE / 2.0
        glow = QRadialGradient(center, radius)
        glow.setColorAt(0.0, QColor(255, 130, 130, 235))
        glow.setColorAt(0.22, QColor(255, 70, 70, 190))
        glow.setColorAt(0.55, QColor(255, 40, 40, 72))
        glow.setColorAt(1.0, QColor(255, 30, 30, 0))
        painter.setBrush(glow)
        painter.drawEllipse(center, radius, radius)

        core = QRadialGradient(center, 7.0)
        core.setColorAt(0.0, QColor(255, 255, 255, 255))
        core.setColorAt(0.55, QColor(255, 195, 195, 245))
        core.setColorAt(1.0, QColor(255, 80, 80, 220))
        painter.setBrush(core)
        painter.drawEllipse(center, 7.0, 7.0)
