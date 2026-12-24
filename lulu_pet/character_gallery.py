from __future__ import annotations

import json
import shutil
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QPointF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QIcon,
    QImageReader,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .models import (
    FAVORITE_ROTATE_MAX_SECONDS,
    FAVORITE_ROTATE_MIN_SECONDS,
    clamp_favorite_rotate_seconds,
    is_supported_character_file,
)
from .paths import (
    legacy_user_characters_dir,
    legacy_user_favorites_path,
    user_characters_dir,
    user_favorites_path,
)


GALLERY_COLUMNS = 6
THUMBNAIL_SIZE = 92
CARD_WIDTH = 106
CARD_HEIGHT = 134
INDEX_FILE_NAME = "character_index.json"
MAX_CUSTOM_CHARACTER_BYTES = 25 * 1024 * 1024
CUSTOM_LABEL_PREFIX = "自定义"
SHELF_AVATAR_SIZE = 42
HEART_ICON_SIZE = 14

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
QToolButton[custom="true"] {
    border-style: dashed;
    border-color: #D8B98E;
}
QToolButton[custom="true"][current="true"] {
    border-style: solid;
    border-color: #C78652;
}
QToolButton#galleryAddButton {
    background-color: #FFFBF0;
    color: #7B4D32;
    border: 2px dashed #C78652;
    border-radius: 12px;
    font-size: 12px;
    font-weight: 700;
    padding: 4px;
}
QToolButton#galleryAddButton:hover {
    background-color: #FFEBC4;
    border-color: #A8622F;
}
QToolButton[custom="true"][pinned="true"],
QToolButton[pinned="true"] {
    border-color: #DE9F32;
    background-color: #FFF0C8;
}
QToolButton[pinned="true"]:hover {
    border-color: #CF8E1F;
    background-color: #FFE8B2;
}
QToolButton[pinned="true"][current="true"],
QToolButton[custom="true"][pinned="true"][current="true"] {
    border-color: #C78652;
    background-color: #FFE3B0;
}
QToolButton#favoriteButton {
    background-color: rgba(255, 248, 232, 235);
    border: 1px solid #E7CFA6;
    border-radius: 11px;
    padding: 0;
}
QToolButton#favoriteButton:hover {
    background-color: #FFF1D6;
    border-color: #D97757;
}
QToolButton#favoriteButton[favorite="true"] {
    background-color: #FFE3C8;
    border-color: #E08D6A;
}
QToolButton#deleteButton {
    background-color: rgba(255, 248, 232, 235);
    color: #B9A188;
    border: 1px solid #E7CFA6;
    border-radius: 11px;
    font-size: 13px;
    font-weight: 700;
    padding: 0;
}
QToolButton#deleteButton:hover {
    background-color: #FFDAD0;
    border-color: #D97757;
    color: #B7432B;
}
QLabel#pinBadge {
    background-color: #E0A63C;
    color: #FFFBF0;
    border-radius: 7px;
    font-size: 10px;
    font-weight: 700;
    padding: 0;
}
QFrame#galleryShelf {
    background-color: #FFFBF0;
    border: 2px solid #F0D9B0;
    border-radius: 14px;
}
QLabel#shelfTitle {
    color: #7B4D32;
    font-size: 13px;
    font-weight: 700;
}
QLabel#shelfEmpty {
    color: #A58A70;
    font-size: 12px;
}
QScrollArea#shelfScroll {
    border: none;
    background: transparent;
}
QWidget#shelfContainer {
    background: transparent;
}
QToolButton#shelfAvatar {
    background-color: #FFF8E8;
    border: 2px solid #E7CFA6;
    border-radius: 23px;
    padding: 1px;
}
QToolButton#shelfAvatar:hover {
    border-color: #D97757;
    background-color: #FFEBC4;
}
QToolButton#shelfAvatar[shelfCurrent="true"] {
    border-color: #C78652;
    background-color: #FFE3B0;
}
QToolButton#rotateCheck {
    background-color: #FFF8E8;
    color: #9B7B5E;
    border: 2px solid #E7CFA6;
    border-radius: 15px;
    font-size: 12px;
    font-weight: 700;
    padding: 4px 12px;
}
QToolButton#rotateCheck:hover {
    border-color: #C78652;
    color: #7B4D32;
}
QToolButton#rotateCheck:checked {
    background-color: #D97757;
    color: #FFFBF0;
    border-color: #C35F3F;
}
QToolButton#rotateCheck:checked:hover {
    background-color: #CE6A4B;
    border-color: #B55437;
}
QSpinBox#rotateSpin {
    background-color: #FFF8E8;
    color: #5A3B26;
    border: 2px solid #E7CFA6;
    border-radius: 8px;
    font-size: 12px;
    font-weight: 700;
    padding: 2px 4px;
    min-width: 58px;
}
QSpinBox#rotateSpin:hover, QSpinBox#rotateSpin:focus {
    border-color: #C78652;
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


def _file_mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def load_custom_character_entries(custom_dir: Path, reserved_names: set[str] | None = None) -> list[dict[str, Any]]:
    """扫描用户自定义形象目录，按添加时间排序，编号为「自定义1」「自定义2」…

    reserved_names 是内置形象文件名（小写），与内置重名的自定义文件会被跳过，避免选中歧义。
    """
    custom_dir = Path(custom_dir)
    if not custom_dir.is_dir():
        return []
    reserved = {name.lower() for name in (reserved_names or set())}
    try:
        files = [
            path
            for path in custom_dir.iterdir()
            if path.is_file()
            and is_supported_character_file(path.name)
            and path.name.lower() not in reserved
        ]
    except OSError:
        return []
    files.sort(key=lambda path: (_file_mtime(path), path.name.lower()))
    entries: list[dict[str, Any]] = []
    for index, path in enumerate(files, start=1):
        entries.append(
            {
                "file": path.name,
                "path": path,
                "label": f"{CUSTOM_LABEL_PREFIX}{index}",
                "custom": True,
            }
        )
    return entries


def load_character_entries(gifs_dir: Path, custom_dir: Path | None = None) -> list[dict[str, Any]]:
    """Return every GIF in the character folder, numbered like the confirmation sheet.

    传入 custom_dir 时，把用户自行添加的自定义形象追加在内置形象之后（位于全部形象底部）。
    """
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
    if custom_dir is not None:
        entries.extend(load_custom_character_entries(custom_dir, {entry["file"] for entry in entries}))
    return entries


def _unique_custom_path(directory: Path, file_name: str, reserved_names: set[str] | None = None) -> Path:
    """自定义目录里重名（或与内置同名）时自动加序号，避免覆盖或歧义。"""
    reserved = {name.lower() for name in (reserved_names or set())}
    candidate = directory / file_name
    if not candidate.exists() and candidate.name.lower() not in reserved:
        return candidate
    stem = candidate.stem[:100]
    suffix = candidate.suffix
    index = 2
    while True:
        candidate = directory / f"{stem}_{index}{suffix}"
        if not candidate.exists() and candidate.name.lower() not in reserved:
            return candidate
        index += 1


def load_favorites(path: Path) -> list[str]:
    """读取收藏（置顶）列表，按最近喜欢在前排序。"""
    try:
        raw: Any = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if isinstance(raw, dict):
        raw = raw.get("favorites")
    if not isinstance(raw, list):
        return []
    favorites: list[str] = []
    for item in raw:
        if isinstance(item, str) and item and item not in favorites:
            favorites.append(item)
    return favorites


def save_favorites(path: Path, favorites: list[str]) -> None:
    try:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + ".tmp")
        temp.write_text(
            json.dumps({"favorites": list(favorites)}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temp.replace(path)
    except OSError:
        pass


def migrate_legacy_gallery_data() -> None:
    """把旧版放在用户数据目录（%APPDATA%）的自定义形象和喜欢记录迁到桌宠目录 config 下。"""
    old_chars = legacy_user_characters_dir()
    new_chars = user_characters_dir()
    if old_chars != new_chars and old_chars.is_dir() and not new_chars.is_dir():
        try:
            shutil.copytree(old_chars, new_chars)
        except OSError:
            pass
    old_favorites = legacy_user_favorites_path()
    new_favorites = user_favorites_path()
    if old_favorites != new_favorites and old_favorites.is_file() and not new_favorites.is_file():
        favorites = load_favorites(old_favorites)
        if favorites:
            save_favorites(new_favorites, favorites)


def _add_button_icon(size: int = THUMBNAIL_SIZE) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor("#C78652"), 4)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(QColor("#FFF1D6"))
    inset = 14
    painter.drawRoundedRect(inset, inset, size - inset * 2, size - inset * 2, 18, 18)
    center = size / 2
    arm = size * 0.18
    painter.drawLine(QPointF(center - arm, center), QPointF(center + arm, center))
    painter.drawLine(QPointF(center, center - arm), QPointF(center, center + arm))
    painter.end()
    return pixmap


def forget_character_thumbnail(path: Path) -> None:
    """删除自定义形象后清掉缩略图缓存，避免同名文件再次导入时仍显示旧图。"""
    prefix = f"{path}:"
    for key in [key for key in _THUMBNAIL_CACHE if key.startswith(prefix)]:
        _THUMBNAIL_CACHE.pop(key, None)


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


_HEART_ICON_CACHE: dict[tuple[bool, int], QIcon] = {}


def heart_icon(filled: bool, size: int = HEART_ICON_SIZE) -> QIcon:
    """手绘爱心图标：喜欢点亮为珊瑚红实心，未喜欢为浅棕描边空心。"""
    key = (bool(filled), size)
    cached = _HEART_ICON_CACHE.get(key)
    if cached is not None:
        return cached
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    path = QPainterPath()
    path.moveTo(size * 0.50, size * 0.88)
    path.cubicTo(size * 0.10, size * 0.60, size * 0.04, size * 0.30, size * 0.24, size * 0.17)
    path.cubicTo(size * 0.38, size * 0.08, size * 0.49, size * 0.16, size * 0.50, size * 0.28)
    path.cubicTo(size * 0.51, size * 0.16, size * 0.62, size * 0.08, size * 0.76, size * 0.17)
    path.cubicTo(size * 0.96, size * 0.30, size * 0.90, size * 0.60, size * 0.50, size * 0.88)
    path.closeSubpath()
    if filled:
        painter.setPen(QPen(QColor("#C95A3D"), max(1.0, size * 0.09)))
        painter.setBrush(QColor("#E2603F"))
    else:
        painter.setPen(QPen(QColor("#A58A70"), max(1.2, size * 0.11)))
        painter.setBrush(QColor("#FFFBF0"))
    painter.drawPath(path)
    painter.end()
    icon = QIcon(pixmap)
    _HEART_ICON_CACHE[key] = icon
    return icon


def _circular_thumbnail(path: Path, diameter: int = SHELF_AVATAR_SIZE) -> QPixmap:
    """顶部「我的置顶」收藏条用的圆形头像。"""
    source = character_thumbnail(path, diameter)
    pixmap = QPixmap(diameter, diameter)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    clip = QPainterPath()
    clip.addEllipse(0, 0, diameter, diameter)
    painter.setClipPath(clip)
    painter.fillRect(0, 0, diameter, diameter, QColor("#FFF1D6"))
    x = (diameter - source.width()) // 2
    y = (diameter - source.height()) // 2
    painter.drawPixmap(x, y, source)
    painter.end()
    return pixmap


def build_delete_confirm(parent: QWidget | None, label: str):
    """构造删除二次确认弹窗，返回 (弹窗, 删除按钮, 取消按钮)；默认焦点与 Esc 都落在取消。"""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Warning)
    box.setWindowTitle("删除自定义形象")
    box.setText(f"确定删除自定义形象「{label}」吗？")
    box.setInformativeText("删除后原文件会从桌宠目录中移除，无法恢复。")
    delete_button = box.addButton("删除", QMessageBox.ButtonRole.DestructiveRole)
    cancel_button = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel_button)
    box.setEscapeButton(cancel_button)
    return box, delete_button, cancel_button


class CharacterGalleryDialog(QDialog):
    characterChosen = Signal(str)
    rotateSettingsChanged = Signal(bool, int)

    def __init__(
        self,
        entries: list[dict[str, Any]],
        current_file: str | None = None,
        parent: QWidget | None = None,
        *,
        custom_dir: Path | None = None,
        favorites_path: Path | None = None,
        fallback_character: Path | None = None,
        rotate_enabled: bool = False,
        rotate_seconds: int = 10,
    ):
        super().__init__(parent)
        if custom_dir is None and favorites_path is None:
            migrate_legacy_gallery_data()
        self._entries = list(entries)
        self._custom_dir = Path(custom_dir) if custom_dir is not None else user_characters_dir()
        self._favorites_path = Path(favorites_path) if favorites_path is not None else user_favorites_path()
        self._fallback_character = Path(fallback_character) if fallback_character is not None else None
        self._favorites = load_favorites(self._favorites_path)
        self.selected_character: Path | None = None
        self._current_file = current_file
        self._positioned = False
        self._buttons: list[QToolButton] = []
        self._current_button: QToolButton | None = None
        self._card_parts: dict[str, dict[str, Any]] = {}
        self._hovered_file: str | None = None
        self._shelf_buttons: dict[str, QToolButton] = {}
        self._rotate_enabled = bool(rotate_enabled)
        self._rotate_seconds = clamp_favorite_rotate_seconds(rotate_seconds)
        self.setWindowTitle("更换形象 · 全部形象")
        self.setModal(True)
        self.resize(748, 684)
        self.setStyleSheet(GALLERY_STYLE)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)

        self._title = QLabel(self)
        self._title.setObjectName("galleryTitle")
        layout.addWidget(self._title)

        self._subtitle = QLabel(self)
        self._subtitle.setObjectName("gallerySubtitle")
        self._subtitle.setWordWrap(True)
        layout.addWidget(self._subtitle)

        layout.addWidget(self._create_shelf())

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        container = QWidget(scroll)
        container.setObjectName("galleryContainer")
        grid = QGridLayout(container)
        grid.setContentsMargins(4, 4, 4, 4)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        scroll.setWidget(container)
        self._scroll = scroll
        self._container = container
        self._grid = grid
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

        self._rebuild_grid()

    def _ordered_entries(self) -> list[dict[str, Any]]:
        """收藏（喜欢）的形象置顶，按最近喜欢在前；其余保持原顺序。"""
        by_file = {entry["file"]: entry for entry in self._entries}
        pinned: list[dict[str, Any]] = []
        for name in self._favorites:
            entry = by_file.get(name)
            if entry is not None:
                pinned.append(entry)
        pinned_files = {entry["file"] for entry in pinned}
        rest = [entry for entry in self._entries if entry["file"] not in pinned_files]
        return pinned + rest

    def _create_shelf(self) -> QFrame:
        shelf = QFrame(self)
        shelf.setObjectName("galleryShelf")
        shelf_layout = QHBoxLayout(shelf)
        shelf_layout.setContentsMargins(10, 6, 10, 6)
        shelf_layout.setSpacing(8)

        title = QLabel("我的置顶", shelf)
        title.setObjectName("shelfTitle")
        shelf_layout.addWidget(title)

        shelf_scroll = QScrollArea(shelf)
        shelf_scroll.setObjectName("shelfScroll")
        shelf_scroll.setWidgetResizable(True)
        shelf_scroll.setFrameShape(QFrame.Shape.NoFrame)
        shelf_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        shelf_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        shelf_scroll.setFixedHeight(56)
        container = QWidget(shelf_scroll)
        container.setObjectName("shelfContainer")
        row = QHBoxLayout(container)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        row.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        row.setSizeConstraint(QLayout.SizeConstraint.SetMinAndMaxSize)
        shelf_scroll.setWidget(container)
        shelf_layout.addWidget(shelf_scroll, 1)

        self._rotate_check = QToolButton(shelf)
        self._rotate_check.setObjectName("rotateCheck")
        self._rotate_check.setText("自动轮播")
        self._rotate_check.setCheckable(True)
        self._rotate_check.setToolTip("开启后，桌宠会按设定间隔自动在喜欢的形象之间切换")
        self._rotate_check.setChecked(self._rotate_enabled)
        self._rotate_check.setCursor(Qt.CursorShape.PointingHandCursor)
        shelf_layout.addWidget(self._rotate_check)

        self._rotate_spin = QSpinBox(shelf)
        self._rotate_spin.setObjectName("rotateSpin")
        self._rotate_spin.setRange(FAVORITE_ROTATE_MIN_SECONDS, FAVORITE_ROTATE_MAX_SECONDS)
        self._rotate_spin.setValue(self._rotate_seconds)
        self._rotate_spin.setSuffix(" 秒")
        self._rotate_spin.setToolTip(
            f"每隔多少秒切换下一个喜欢的形象（{FAVORITE_ROTATE_MIN_SECONDS}–{FAVORITE_ROTATE_MAX_SECONDS} 秒）"
        )
        self._rotate_spin.setCursor(Qt.CursorShape.PointingHandCursor)
        shelf_layout.addWidget(self._rotate_spin)

        self._shelf = shelf
        self._shelf_scroll = shelf_scroll
        self._shelf_container = container
        self._shelf_row = row
        self._rotate_check.toggled.connect(self._on_rotate_controls_changed)
        self._rotate_spin.valueChanged.connect(self._on_rotate_controls_changed)
        return shelf

    def _on_rotate_controls_changed(self, *_args: Any) -> None:
        enabled = self._rotate_check.isChecked()
        seconds = clamp_favorite_rotate_seconds(self._rotate_spin.value())
        if enabled == self._rotate_enabled and seconds == self._rotate_seconds:
            return
        self._rotate_enabled = enabled
        self._rotate_seconds = seconds
        self.rotateSettingsChanged.emit(enabled, seconds)

    def _rebuild_grid(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._buttons = []
        self._current_button = None
        self._card_parts = {}
        self._hovered_file = None
        ordered = self._ordered_entries()
        for index, entry in enumerate(ordered):
            is_current = entry["file"] == self._current_file
            button = self._create_button(entry, is_current)
            self._grid.addWidget(button, index // GALLERY_COLUMNS, index % GALLERY_COLUMNS)
            self._buttons.append(button)
            if is_current and self._current_button is None:
                self._current_button = button
        add_index = len(ordered)
        add_button = self._create_add_button()
        self._grid.addWidget(add_button, add_index // GALLERY_COLUMNS, add_index % GALLERY_COLUMNS)
        self._grid.setRowStretch(add_index // GALLERY_COLUMNS + 1, 1)
        self._grid.setColumnStretch(GALLERY_COLUMNS, 1)
        self._title.setText(f"全部形象 · 共 {len(self._entries)} 个")
        self._subtitle.setText(self._subtitle_text())
        self._container.adjustSize()
        self._rebuild_shelf()
        self._apply_hover_state()

    def _rebuild_shelf(self) -> None:
        """重建顶部「我的置顶」收藏条：按喜欢顺序显示圆头像，空时给出提示。"""
        while self._shelf_row.count():
            item = self._shelf_row.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._shelf_buttons = {}
        by_file = {entry["file"]: entry for entry in self._entries}
        shelf_entries = [by_file[name] for name in self._favorites if name in by_file]
        if not shelf_entries:
            empty = QLabel("还没有喜欢的形象：鼠标移到卡片上，点右上角 ♥ 即可置顶到这里", self._shelf_container)
            empty.setObjectName("shelfEmpty")
            self._shelf_row.addWidget(empty)
        else:
            for entry in shelf_entries:
                avatar = QToolButton(self._shelf_container)
                avatar.setObjectName("shelfAvatar")
                avatar.setProperty("shelfFor", entry["file"])
                avatar.setFixedSize(50, 50)
                avatar.setIcon(QIcon(_circular_thumbnail(entry["path"], SHELF_AVATAR_SIZE)))
                avatar.setIconSize(QSize(SHELF_AVATAR_SIZE, SHELF_AVATAR_SIZE))
                avatar.setToolTip(f"置顶 · {entry['label']} · {entry['file']}（点击切换）")
                avatar.setCursor(Qt.CursorShape.PointingHandCursor)
                avatar.clicked.connect(lambda checked=False, path=entry["path"]: self._choose(Path(path)))
                self._shelf_row.addWidget(avatar)
                self._shelf_buttons[entry["file"]] = avatar
        self._update_shelf_current()

    def _update_shelf_current(self) -> None:
        for name, button in self._shelf_buttons.items():
            current = name == self._current_file
            if bool(button.property("shelfCurrent")) == current:
                continue
            button.setProperty("shelfCurrent", current)
            button.style().unpolish(button)
            button.style().polish(button)
            button.update()

    def _apply_hover_state(self) -> None:
        """方案 C：卡片平时干净，悬停才浮出 ♥（普通卡）/ ×（自定义卡）；已喜欢的心形常显。"""
        for name, parts in self._card_parts.items():
            hovered = self._hovered_file == name
            pinned = name in self._favorites
            parts["favorite"].setVisible(hovered or pinned)
            delete = parts.get("delete")
            if delete is not None:
                delete.setVisible(hovered)

    def _set_hover_card(self, file_name: str | None) -> None:
        if self._hovered_file == file_name:
            return
        self._hovered_file = file_name
        self._apply_hover_state()

    def eventFilter(self, watched, event) -> bool:
        event_type = event.type()
        if event_type in (QEvent.Type.Enter, QEvent.Type.Leave):
            name = watched.property("hoverFor")
            if name:
                if event_type == QEvent.Type.Enter:
                    self._set_hover_card(str(name))
                elif self._hovered_file == name:
                    # 移到同一张卡片的子按钮时保持浮标显示；真正离开卡片才收起。
                    widget = QApplication.widgetAt(QCursor.pos())
                    keep = False
                    while widget is not None:
                        if widget.property("hoverFor") == name:
                            keep = True
                            break
                        widget = widget.parentWidget()
                    if not keep:
                        self._set_hover_card(None)
        return super().eventFilter(watched, event)

    def _create_button(self, entry: dict[str, Any], is_current: bool) -> QToolButton:
        is_favorite = entry["file"] in self._favorites
        button = QToolButton(self)
        button.setProperty("characterFile", entry["file"])
        button.setProperty("current", bool(is_current))
        button.setProperty("custom", bool(entry.get("custom")))
        button.setProperty("favorite", is_favorite)
        button.setProperty("pinned", is_favorite)
        button.setProperty("hoverFor", entry["file"])
        button.installEventFilter(self)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        button.setIcon(QIcon(character_thumbnail(entry["path"])))
        button.setIconSize(QSize(THUMBNAIL_SIZE, THUMBNAIL_SIZE))
        button.setText(entry["label"])
        tip = f"{entry['label']} · {entry['file']}"
        if entry.get("custom"):
            tip += "（自定义）"
        if is_favorite:
            tip += "（已喜欢，已置顶）"
        button.setToolTip(tip)
        button.setFixedSize(CARD_WIDTH, CARD_HEIGHT)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda checked=False, path=entry["path"]: self._choose(path))

        favorite = QToolButton(button)
        favorite.setObjectName("favoriteButton")
        favorite.setProperty("favoriteFor", entry["file"])
        favorite.setProperty("favorite", is_favorite)
        favorite.setProperty("hoverFor", entry["file"])
        favorite.installEventFilter(self)
        favorite.setIcon(heart_icon(is_favorite))
        favorite.setIconSize(QSize(HEART_ICON_SIZE, HEART_ICON_SIZE))
        favorite.setFixedSize(22, 22)
        favorite.move(CARD_WIDTH - 26, 4)
        favorite.setCursor(Qt.CursorShape.PointingHandCursor)
        favorite.setToolTip("取消喜欢" if is_favorite else "喜欢并置顶")
        favorite.clicked.connect(lambda checked=False, name=entry["file"]: self._toggle_favorite(name))

        delete: QToolButton | None = None
        if entry.get("custom"):
            delete = QToolButton(button)
            delete.setObjectName("deleteButton")
            delete.setProperty("deleteFor", entry["file"])
            delete.setProperty("hoverFor", entry["file"])
            delete.installEventFilter(self)
            delete.setFixedSize(22, 22)
            # 删除按钮放在喜欢（心形）下方，同一列右对齐。
            delete.move(CARD_WIDTH - 26, 4 + 22 + 4)
            delete.setCursor(Qt.CursorShape.PointingHandCursor)
            delete.setText("×")
            delete.setToolTip(f"删除自定义形象「{entry['label']}」")
            delete.clicked.connect(lambda checked=False, name=entry["file"]: self.delete_custom_character(name))

        badge: QLabel | None = None
        if is_favorite:
            badge = QLabel("置顶", button)
            badge.setObjectName("pinBadge")
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setFixedSize(30, 15)
            badge.move((CARD_WIDTH - 30) // 2, 5)
            badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self._card_parts[entry["file"]] = {
            "button": button,
            "favorite": favorite,
            "delete": delete,
            "badge": badge,
        }
        return button

    def _create_add_button(self) -> QToolButton:
        button = QToolButton(self)
        button.setObjectName("galleryAddButton")
        button.setProperty("galleryAdd", True)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        button.setIcon(QIcon(_add_button_icon()))
        button.setIconSize(QSize(THUMBNAIL_SIZE, THUMBNAIL_SIZE))
        button.setText("添加自定义")
        button.setToolTip("从电脑里选 GIF / PNG / JPG / WebP 图片添加为自定义形象，可按住 Ctrl 一次多选（整套微信表情一次导入）")
        button.setFixedSize(CARD_WIDTH, CARD_HEIGHT)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(self._on_add_clicked)
        return button

    def _subtitle_text(self) -> str:
        text = (
            "点击卡片即可换形象；悬停卡片点右上角 ♥ 喜欢并置顶（金边+「置顶」标），"
            "顶部「我的置顶」可点头像或自动轮播；自定义形象悬停心形下方的 × 删除（二次确认）。"
        )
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
            if is_current:
                self._current_button = button
            if bool(button.property("current")) == is_current:
                continue
            button.setProperty("current", is_current)
            button.style().unpolish(button)
            button.style().polish(button)
            button.update()
        self._update_shelf_current()
        if self._subtitle is not None:
            self._subtitle.setText(self._subtitle_text())

    def _toggle_favorite(self, file_name: str) -> None:
        """点右上角星标：喜欢后置顶，再点取消喜欢恢复原位。"""
        if file_name in self._favorites:
            self._favorites.remove(file_name)
        else:
            self._favorites.insert(0, file_name)
        save_favorites(self._favorites_path, self._favorites)
        self._rebuild_grid()
        bar = self._scroll.verticalScrollBar()
        if bar is not None:
            bar.setValue(0)

    def _on_add_clicked(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "添加自定义形象（可多选，整套表情一次导入）",
            str(Path.home()),
            "图片 (*.gif *.png *.jpg *.jpeg *.webp)",
        )
        if paths:
            self.add_custom_characters([Path(path) for path in paths])

    def add_custom_character(self, source: Path) -> Path | None:
        """把用户选择的图片复制到自定义目录，刷新图库并立即应用。"""
        added = self.add_custom_characters([Path(source)])
        return added[0] if added else None

    def add_custom_characters(self, sources: list[Path]) -> list[Path]:
        """批量导入（整套微信表情一次选完）：逐个校验复制，最后统一刷新并应用第一张。"""
        reserved = {entry["file"] for entry in self._entries if not entry.get("custom")}
        reserved_lower = {name.lower() for name in reserved}
        added: list[Path] = []
        errors: list[str] = []
        for source in sources:
            error, target = self._copy_custom_character(Path(source), reserved, reserved_lower)
            if error:
                errors.append(error)
            elif target is not None:
                added.append(target)
        if errors:
            if len(errors) == 1:
                message = errors[0]
            else:
                message = f"有 {len(errors)} 个文件没能添加：\n" + "\n".join(errors[:5])
                if len(errors) > 5:
                    message += f"\n…等 {len(errors)} 个"
            QMessageBox.warning(self, "添加自定义形象", message)
        if added:
            builtin = [entry for entry in self._entries if not entry.get("custom")]
            self._entries = builtin + load_custom_character_entries(self._custom_dir, reserved)
            self._rebuild_grid()
            self._choose(added[0])
            self._reveal_current_character()
        return added

    def delete_custom_character(self, file_name: str, *, confirm: bool = True) -> bool:
        """删除自定义形象：先把当前形象切走释放文件，再删文件/收藏记录并重建网格。"""
        entry = next(
            (item for item in self._entries if item["file"] == file_name and item.get("custom")),
            None,
        )
        if entry is None:
            return False
        if confirm and not self._confirm_delete(entry["label"]):
            return False
        path = Path(entry["path"])
        removed_current = self._current_file == file_name
        builtin = [item for item in self._entries if not item.get("custom")]
        if removed_current:
            # 先切回默认形象让桌宠释放正在播放的 GIF，Windows 上才能正常删除文件。
            fallback = self._fallback_character
            if fallback is None or not fallback.is_file():
                fallback = next(
                    (
                        Path(item["path"])
                        for item in builtin
                        if Path(item["path"]).is_file()
                    ),
                    None,
                )
            if fallback is not None:
                self._choose(fallback)
            else:
                self._current_file = None
                self._mark_current("")
        try:
            self._remove_character_file(path)
        except OSError as exc:
            if removed_current and path.is_file():
                self._choose(path)
            QMessageBox.warning(
                self,
                "删除自定义形象",
                f"删除失败：{exc}\n\n如果图片正被其他程序打开，请先关闭后再试。",
            )
            return False
        forget_character_thumbnail(path)
        if file_name in self._favorites:
            self._favorites.remove(file_name)
            save_favorites(self._favorites_path, self._favorites)
        reserved = {item["file"] for item in builtin}
        self._entries = builtin + load_custom_character_entries(self._custom_dir, reserved)
        self._rebuild_grid()
        self._mark_current(self._current_file or "")
        return True

    @staticmethod
    def _remove_character_file(path: Path, attempts: int = 4) -> None:
        """移除自定义形象文件；被短暂占用（索引/杀毒）时稍等重试。"""
        for index in range(attempts):
            try:
                path.unlink()
                return
            except FileNotFoundError:
                return
            except PermissionError:
                if index == attempts - 1:
                    raise
                QApplication.processEvents()
                time.sleep(0.12)

    def _confirm_delete(self, label: str) -> bool:
        """删除二次确认：弹窗默认停在「取消」，只有明确点「删除」才返回 True。"""
        box, delete_button, _cancel = build_delete_confirm(self, label)
        box.exec()
        return box.clickedButton() is delete_button

    def _copy_custom_character(
        self,
        source: Path,
        reserved: set[str],
        reserved_lower: set[str],
    ) -> tuple[str, Path | None]:
        """校验并复制单个自定义形象，返回 (错误消息, 目标路径)。"""
        if not source.is_file() or not is_supported_character_file(source.name):
            return "请选择 GIF、PNG、JPG 或 WebP 图片。", None
        try:
            if source.stat().st_size > MAX_CUSTOM_CHARACTER_BYTES:
                return "图片太大了（最大 25 MB），换一张小一点的吧。", None
        except OSError:
            return "读不到这个文件，换一张试试。", None
        reader = QImageReader(str(source))
        reader.setAutoTransform(True)
        if not reader.canRead():
            return "这个图片无法读取，换一张试试。", None
        try:
            self._custom_dir.mkdir(parents=True, exist_ok=True)
            if source.parent.resolve() == self._custom_dir.resolve() and source.name.lower() not in reserved_lower:
                target = source
            else:
                target = _unique_custom_path(self._custom_dir, source.name, reserved)
                shutil.copy2(source, target)
        except OSError as exc:
            return f"保存自定义形象失败：{exc}", None
        return "", target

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
