"""让无边框弹窗可以用鼠标拖动，并默认出现在屏幕中央而不是贴着桌宠。"""
from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QCursor, QGuiApplication


class DraggableDialogMixin:
    """无边框窗口拖动支持（点击按钮、输入框、滑块等控件时不会误拖窗口）。"""

    _drag_offset: QPoint | None = None

    def init_drag_support(self) -> None:
        self._drag_offset = None

    def center_on_screen(self) -> None:
        """把弹窗放到当前屏幕可用区域的中央，避免固定在桌宠所在的角落挡住它。"""
        self.adjustSize()
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        frame = self.frameGeometry()
        frame.moveCenter(area.center())
        self.move(frame.topLeft())

    def mousePressEvent(self, event):  # noqa: N802 - Qt override
        if event.button() == Qt.LeftButton and self._drag_offset is None:
            self._drag_offset = event.globalPosition().toPoint() - self.pos()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):  # noqa: N802 - Qt override
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802 - Qt override
        if event.button() == Qt.LeftButton and self._drag_offset is not None:
            self._drag_offset = None
            event.accept()
            return
        super().mouseReleaseEvent(event)
