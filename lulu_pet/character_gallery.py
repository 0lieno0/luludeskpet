from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from PySide6.QtCore import QPointF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImageReader, QPainter, QPen, QPixmap, QShowEvent
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .models import is_supported_character_file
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
QToolButton#favoriteButton {
    background-color: rgba(255, 248, 232, 220);
    color: #B9A188;
    border: 1px solid #E7CFA6;
    border-radius: 11px;
    font-size: 13px;
    font-weight: 700;
    padding: 0;
}
QToolButton#favoriteButton:hover {
    border-color: #C78652;
    color: #C78652;
}
QToolButton#favoriteButton[favorite="true"] {
    background-color: #FFE3B0;
    color: #D98E2B;
    border-color: #D9A441;
}
QToolButton#deleteButton {
    background-color: rgba(255, 248, 232, 220);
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
        *,
        custom_dir: Path | None = None,
        favorites_path: Path | None = None,
        fallback_character: Path | None = None,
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
        self.setWindowTitle("更换形象 · 全部形象")
        self.setModal(True)
        self.resize(748, 672)
        self.setStyleSheet(GALLERY_STYLE)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)

        self._title = QLabel(self)
        self._title.setObjectName("galleryTitle")
        layout.addWidget(self._title)

        self._subtitle = QLabel(self)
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

    def _rebuild_grid(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._buttons = []
        self._current_button = None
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

    def _create_button(self, entry: dict[str, Any], is_current: bool) -> QToolButton:
        is_favorite = entry["file"] in self._favorites
        button = QToolButton(self)
        button.setProperty("characterFile", entry["file"])
        button.setProperty("current", bool(is_current))
        button.setProperty("custom", bool(entry.get("custom")))
        button.setProperty("favorite", is_favorite)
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
        favorite.setFixedSize(22, 22)
        favorite.move(CARD_WIDTH - 26, 4)
        favorite.setCursor(Qt.CursorShape.PointingHandCursor)
        favorite.setText("★" if is_favorite else "☆")
        favorite.setToolTip("取消喜欢" if is_favorite else "喜欢并置顶")
        favorite.clicked.connect(lambda checked=False, name=entry["file"]: self._toggle_favorite(name))

        if entry.get("custom"):
            delete = QToolButton(button)
            delete.setObjectName("deleteButton")
            delete.setProperty("deleteFor", entry["file"])
            delete.setFixedSize(22, 22)
            delete.move(4, 4)
            delete.setCursor(Qt.CursorShape.PointingHandCursor)
            delete.setText("×")
            delete.setToolTip(f"删除自定义形象「{entry['label']}」")
            delete.clicked.connect(lambda checked=False, name=entry["file"]: self.delete_custom_character(name))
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
        text = "编号与确认图一致，点击卡片即可更换形象；点右上角 ☆ 喜欢后会置顶；底部「添加自定义」可多选导入，自定义形象左上角 × 可删除。"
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
        """删除自定义形象：移除文件、收藏记录并重建网格；删的是当前形象则回退默认形象。"""
        entry = next(
            (item for item in self._entries if item["file"] == file_name and item.get("custom")),
            None,
        )
        if entry is None:
            return False
        if confirm:
            answer = QMessageBox.question(
                self,
                "删除自定义形象",
                f"确定删除自定义形象「{entry['label']}」吗？\n原文件会从桌宠目录中移除，无法恢复。",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return False
        try:
            Path(entry["path"]).unlink()
        except OSError as exc:
            QMessageBox.warning(self, "删除自定义形象", f"删除失败：{exc}")
            return False
        if file_name in self._favorites:
            self._favorites.remove(file_name)
            save_favorites(self._favorites_path, self._favorites)
        removed_current = self._current_file == file_name
        builtin = [item for item in self._entries if not item.get("custom")]
        reserved = {item["file"] for item in builtin}
        self._entries = builtin + load_custom_character_entries(self._custom_dir, reserved)
        self._rebuild_grid()
        if removed_current:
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
        else:
            self._mark_current(self._current_file or "")
        return True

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
