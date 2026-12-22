from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QImageReader, QPixmap, QShowEvent
from PySide6.QtWidgets import (
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


GALLERY_COLUMNS = 6
THUMBNAIL_SIZE = 92
CARD_WIDTH = 106
CARD_HEIGHT = 134
INDEX_FILE_NAME = "character_index.json"

GALLERY_STYLE = """
QDialog {
    background-color: #FFF4DA;
}
QLabel#galleryTitle {
    color: #3B271C;
    font-size: 18px;
    font-weight: 700;
}
QLabel#gallerySubtitle {
    color: #8A6A50;
    font-size: 12px;
}
QScrollArea {
    border: none;
    background: transparent;
}
QWidget#galleryContainer {
    background: transparent;
}
QToolButton {
    background-color: #FFF8E8;
    color: #5A3B26;
    border: 2px solid #E7CFA6;
    border-radius: 12px;
    font-size: 12px;
    font-weight: 700;
    padding: 4px;
}
QToolButton:hover {
    border-color: #C78652;
    background-color: #FFEBC4;
}
QToolButton[current="true"] {
    border-color: #C78652;
    background-color: #FFE3B0;
    color: #7B4D32;
}
QScrollBar:vertical {
    background: #F5E3C2;
    width: 10px;
    border-radius: 5px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #C78652;
    border-radius: 5px;
    min-height: 30px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QLabel#galleryHint {
    color: #9B7B5E;
    font-size: 12px;
}
QPushButton#galleryClose {
    background-color: #FFE3B0;
    color: #5A3B26;
    border: 2px solid #C78652;
    border-radius: 10px;
    font-size: 13px;
    font-weight: 700;
    padding: 6px 22px;
}
QPushButton#galleryClose:hover {
    background-color: #FFD58F;
}
QPushButton#galleryClose:pressed {
    background-color: #F2C172;
}
"""

_THUMBNAIL_CACHE: dict[str, QPixmap] = {}


def _load_index_numbers(gifs_dir: Path) -> dict[str, int]:
    index_path = gifs_dir.parent / INDEX_FILE_NAME
    try:
        raw: Any = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    numbers: dict[str, int] = {}
    for name, number in raw.items():
        if isinstance(name, str) and isinstance(number, int) and not isinstance(number, bool):
            numbers[name] = number
    return numbers


def load_character_entries(gifs_dir: Path) -> list[dict[str, Any]]:
    """Return every GIF in the character folder, numbered like the confirmation sheet."""
    gifs_dir = Path(gifs_dir)
    if not gifs_dir.is_dir():
        return []

    numbers = _load_index_numbers(gifs_dir)
    next_number = max(numbers.values(), default=0) + 1
    entries: list[dict[str, Any]] = []
    for path in sorted(gifs_dir.glob("*.gif"), key=lambda item: item.name):
        number = numbers.get(path.name)
        if number is None:
            number = next_number
            next_number += 1
        entries.append(
            {
                "file": path.name,
                "path": path,
                "number": number,
                "label": f"#{number}",
            }
        )
    entries.sort(key=lambda entry: (entry["number"], entry["file"]))
    return entries


def character_thumbnail(path: Path, size: int = THUMBNAIL_SIZE) -> QPixmap:
    key = f"{path}:{size}"
    cached = _THUMBNAIL_CACHE.get(key)
    if cached is not None:
        return cached

    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    image = reader.read()
    if image.isNull():
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
    else:
        pixmap = QPixmap.fromImage(image).scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    _THUMBNAIL_CACHE[key] = pixmap
    return pixmap


class CharacterGalleryDialog(QDialog):
    characterChosen = Signal(str)

    def __init__(
        self,
        entries: list[dict[str, Any]],
        current_file: str | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._entries = list(entries)
        self.selected_character: Path | None = None
        self._current_file = current_file
        self._positioned = False
        self.setWindowTitle("更换形象 · 全部形象")
        self.setModal(True)
        self.resize(748, 672)
        self.setStyleSheet(GALLERY_STYLE)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)

        title = QLabel(f"全部形象 · 共 {len(self._entries)} 个", self)
        title.setObjectName("galleryTitle")
        layout.addWidget(title)

        self._subtitle = QLabel(self._subtitle_text(), self)
        self._subtitle.setObjectName("gallerySubtitle")
        layout.addWidget(self._subtitle)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        container = QWidget(scroll)
        container.setObjectName("galleryContainer")
        grid = QGridLayout(container)
        grid.setContentsMargins(4, 4, 4, 4)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)

        self._buttons: list[QToolButton] = []
        self._current_button: QToolButton | None = None
        for index, entry in enumerate(self._entries):
            is_current = entry["file"] == current_file
            button = self._create_button(entry, is_current)
            grid.addWidget(button, index // GALLERY_COLUMNS, index % GALLERY_COLUMNS)
            self._buttons.append(button)
            if is_current and self._current_button is None:
                self._current_button = button
        grid.setRowStretch(grid.rowCount(), 1)
        grid.setColumnStretch(GALLERY_COLUMNS, 1)
        scroll.setWidget(container)
        self._scroll = scroll
        layout.addWidget(scroll, 1)

        footer = QHBoxLayout()
        footer.setContentsMargins(2, 0, 2, 0)
        hint = QLabel("点卡片立即生效，窗口不会关闭，可连续切换。", self)
        hint.setObjectName("galleryHint")
        footer.addWidget(hint, 1)
        close_button = QPushButton("关闭", self)
        close_button.setObjectName("galleryClose")
        close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        close_button.clicked.connect(self.accept)
        footer.addWidget(close_button)
        layout.addLayout(footer)

    def _create_button(self, entry: dict[str, Any], is_current: bool) -> QToolButton:
        button = QToolButton(self)
        button.setProperty("characterFile", entry["file"])
        button.setProperty("current", bool(is_current))
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        button.setIcon(QIcon(character_thumbnail(entry["path"])))
        button.setIconSize(QSize(THUMBNAIL_SIZE, THUMBNAIL_SIZE))
        button.setText(entry["label"])
        button.setToolTip(f"{entry['label']} · {entry['file']}")
        button.setFixedSize(CARD_WIDTH, CARD_HEIGHT)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda checked=False, path=entry["path"]: self._choose(path))
        return button

    def _subtitle_text(self) -> str:
        text = "编号与确认图一致，点击卡片即可更换形象。"
        current_label = next(
            (entry["label"] for entry in self._entries if entry["file"] == self._current_file),
            None,
        )
        if current_label:
            text += f" 当前主形象：{current_label}（已高亮）。"
        return text

    def _choose(self, path: Path) -> None:
        """即时切换形象：只更新高亮与信号，不关闭窗口，允许连续点选。"""
        self.selected_character = Path(path)
        self._mark_current(self.selected_character.name)
        self.characterChosen.emit(str(path))

    def _mark_current(self, file_name: str) -> None:
        self._current_file = file_name
        for button in self._buttons:
            is_current = button.property("characterFile") == file_name
            if bool(button.property("current")) == is_current:
                continue
            button.setProperty("current", is_current)
            button.style().unpolish(button)
            button.style().polish(button)
            button.update()
        if self._subtitle is not None:
            self._subtitle.setText(self._subtitle_text())

    def _reveal_current_character(self) -> None:
        button = self._current_button
        bar = self._scroll.verticalScrollBar()
        if button is None or bar is None:
            return
        viewport_height = self._scroll.viewport().height()
        target = button.y() - max(0, (viewport_height - button.height()) // 2)
        bar.setValue(max(bar.minimum(), min(bar.maximum(), target)))

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not self._positioned:
            self._positioned = True
            screen = self.screen()
            if screen is not None:
                available = screen.availableGeometry()
                frame = self.frameGeometry()
                frame.moveCenter(available.center())
                self.move(frame.topLeft())
        self._reveal_current_character()
