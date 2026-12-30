from __future__ import annotations

import math
import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .care import FOODS, STAT_KEYS, STAT_LABELS, CareEngine
from .care_assets import load_icon
from .dialog_drag import DraggableDialogMixin

STAT_COLORS = {
    "hunger": "#F08A2C",
    "clean": "#4FA3E3",
    "mood": "#F2C14E",
    "energy": "#6DBE6A",
    "bond": "#F08CA8",
}

CARE_BUTTONS = (
    ("feed", "喂食", "care_feed"),
    ("bath", "洗澡", "care_bath"),
    ("wipe", "擦脸", "care_wipe"),
    ("play", "陪玩", "care_play"),
    ("sleep", "哄睡", "care_sleep"),
    ("check_status", "看状态", "care_status"),
)

PANEL_STYLE = """
QFrame#careCard {
    background-color: #FFF8EA;
    border: 2px solid #3B271C;
    border-radius: 18px;
}
QLabel#careTitle {
    color: #3B271C;
    font-size: 15px;
    font-weight: 700;
}
QLabel#levelPill {
    background-color: #FFE3BC;
    color: #7B4D32;
    border: 1px solid #C78652;
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}
QPushButton#careCloseButton {
    background: transparent;
    color: #7B4D32;
    border: none;
    font-size: 16px;
    font-weight: 700;
    padding: 0 0 2px 0;
}
QPushButton#careCloseButton:hover {
    background-color: rgba(199, 134, 82, 80);
    border-radius: 10px;
}
QLabel#statName {
    color: #3B271C;
    font-size: 12px;
}
QLabel#statValue {
    color: #7B4D32;
    font-size: 12px;
    font-weight: 600;
}
QProgressBar {
    background-color: #F3E3C8;
    border: 1px solid #C78652;
    border-radius: 6px;
    height: 12px;
}
QProgressBar::chunk {
    border-radius: 5px;
}
QToolButton#careActionButton {
    background-color: #FFF1D8;
    border: 1px solid #C78652;
    border-radius: 12px;
    color: #3B271C;
    font-size: 11px;
    padding: 4px 0 2px 0;
}
QToolButton#careActionButton:hover {
    background-color: #FFE3BC;
    border-color: #3B271C;
}
QToolButton#careActionButton:disabled {
    color: #B79A82;
    background-color: #F5EAD8;
    border-color: #D8C2A8;
}
QToolButton#foodButton {
    background-color: #FFFDF7;
    border: 1px solid #D8B487;
    border-radius: 12px;
    color: #3B271C;
    font-size: 11px;
    padding: 4px 2px;
}
QToolButton#foodButton:hover {
    border-color: #C78652;
    background-color: #FFF1D8;
}
QToolButton#foodButton:checked {
    background-color: #FFE8C9;
    border: 2px solid #F08A2C;
    padding: 3px 1px;
    color: #3B271C;
}
QToolButton#foodButton:disabled {
    color: #B79A82;
    background-color: #F5EAD8;
}
QPushButton#feedButton {
    background-color: #F08A2C;
    border: 1px solid #3B271C;
    border-radius: 12px;
    color: #FFF8E8;
    font-size: 13px;
    font-weight: 700;
    padding: 7px 0;
}
QPushButton#feedButton:hover {
    background-color: #E27A1C;
}
QPushButton#feedButton:disabled {
    background-color: #E7C6A2;
    border-color: #C7A98C;
    color: #FFF8E8;
}
QLabel#foodHint {
    color: #9C7A5E;
    font-size: 11px;
}
"""


def food_button_text(food) -> str:
    """食物卡片文案固定三行：名称 + 两行效果，避免文字被省略号截断且各卡片对齐。"""
    tokens = food.summary.split()
    if len(tokens) <= 2:
        lines = tokens
    else:
        lines = [" ".join(tokens[i : i + 2]) for i in range(0, len(tokens), 2)]
    return "\n".join([food.name, *lines[:2]])


class CarePanel(DraggableDialogMixin, QWidget):
    actionRequested = Signal(str, str)
    closed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.init_drag_support()
        self.setWindowTitle("照顾噜噜")
        self.setWindowFlags(
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet(PANEL_STYLE)
        self._busy = False
        self._selected_food = FOODS[0].id
        self._stat_bars: dict[str, QProgressBar] = {}
        self._stat_values: dict[str, QLabel] = {}
        self._action_buttons: dict[str, QToolButton] = {}
        self._food_buttons: dict[str, QToolButton] = {}
        self._build_ui()
        self.setFixedWidth(392)

    # ---- 界面搭建 ----
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QFrame(self)
        card.setObjectName("careCard")
        outer.addWidget(card)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 12, 16, 14)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.setSpacing(6)
        title = QLabel("照顾噜噜")
        title.setObjectName("careTitle")
        header.addWidget(title)
        header.addStretch(1)
        self.level_label = QLabel("Lv.1 初识")
        self.level_label.setObjectName("levelPill")
        header.addWidget(self.level_label)
        close_button = QPushButton("\u00d7")
        close_button.setObjectName("careCloseButton")
        close_button.setFixedSize(22, 22)
        close_button.setCursor(Qt.PointingHandCursor)
        close_button.setToolTip("关闭")
        close_button.clicked.connect(self.hide)
        header.addWidget(close_button)
        layout.addLayout(header)

        for key in STAT_KEYS:
            row = QHBoxLayout()
            row.setSpacing(6)
            icon = QLabel()
            icon.setFixedSize(22, 22)
            icon.setAlignment(Qt.AlignCenter)
            icon.setPixmap(load_icon(f"status_{key}", 22))
            row.addWidget(icon)
            name = QLabel(STAT_LABELS[key])
            name.setObjectName("statName")
            name.setFixedWidth(40)
            row.addWidget(name)
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setTextVisible(False)
            bar.setFixedHeight(12)
            bar.setStyleSheet(
                "QProgressBar { background-color: #F3E3C8; border: 1px solid #C78652;"
                " border-radius: 6px; height: 12px; }"
                f"QProgressBar::chunk {{ background-color: {STAT_COLORS[key]}; border-radius: 5px; }}"
            )
            row.addWidget(bar, 1)
            value = QLabel("0")
            value.setObjectName("statValue")
            value.setFixedWidth(34)
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            row.addWidget(value)
            layout.addLayout(row)
            self._stat_bars[key] = bar
            self._stat_values[key] = value

        actions = QHBoxLayout()
        actions.setSpacing(4)
        for key, label, icon_name in CARE_BUTTONS:
            button = QToolButton()
            button.setObjectName("careActionButton")
            button.setText(label)
            icon_pixmap = load_icon(icon_name, 28)
            button.setIcon(icon_pixmap)
            button.setIconSize(icon_pixmap.size())
            button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            button.setFixedSize(56, 58)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda checked=False, key=key: self._on_action_clicked(key))
            actions.addWidget(button)
            self._action_buttons[key] = button
        layout.addLayout(actions)

        hint = QLabel("选一份零食投喂")
        hint.setObjectName("foodHint")
        layout.addWidget(hint)

        grid = QGridLayout()
        grid.setHorizontalSpacing(4)
        grid.setVerticalSpacing(6)
        self._food_group = QButtonGroup(self)
        self._food_group.setExclusive(True)
        for index, food in enumerate(FOODS):
            button = QToolButton()
            button.setObjectName("foodButton")
            button.setCheckable(True)
            button.setChecked(food.id == self._selected_food)
            button.setText(food_button_text(food))
            food_pixmap = load_icon(f"food_{food.id}", 44)
            button.setIcon(food_pixmap)
            button.setIconSize(food_pixmap.size())
            button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            button.setFixedSize(116, 98)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda checked=False, food_id=food.id: self._select_food(food_id))
            self._food_group.addButton(button)
            grid.addWidget(button, index // 3, index % 3)
            self._food_buttons[food.id] = button
        layout.addLayout(grid)

        self.feed_button = QPushButton("投喂")
        self.feed_button.setObjectName("feedButton")
        self.feed_button.setCursor(Qt.PointingHandCursor)
        self.feed_button.clicked.connect(lambda: self.actionRequested.emit("feed", self._selected_food))
        layout.addWidget(self.feed_button)

    # ---- 外部接口 ----
    def selected_food(self) -> str:
        return self._selected_food

    def set_selected_food(self, food_id: str) -> None:
        if food_id not in self._food_buttons:
            return
        self._selected_food = food_id
        self._food_buttons[food_id].setChecked(True)

    def set_busy(self, busy: bool) -> None:
        self._busy = bool(busy)
        self._apply_enabled_state(time.time())

    def refresh(self, engine: CareEngine, now: float | None = None) -> None:
        timestamp = time.time() if now is None else float(now)
        snapshot = engine.snapshot()
        for key in STAT_KEYS:
            value = snapshot.get(key, 0)
            self._stat_bars[key].setValue(max(0, min(100, value)))
            self._stat_values[key].setText(str(value))
        level, level_name = engine.level_info()
        self.level_label.setText(f"Lv.{level} {level_name}")
        self._apply_enabled_state(timestamp, engine)

    def show_near(self, anchor: QWidget) -> None:
        self.adjustSize()
        anchor_rect = anchor.frameGeometry()
        screen = QGuiApplication.screenAt(anchor_rect.center()) or QGuiApplication.primaryScreen()
        x = anchor_rect.right() + 10
        if screen is not None:
            available = screen.availableGeometry()
            if x + self.width() > available.right():
                x = anchor_rect.left() - self.width() - 10
            x = max(available.left(), min(x, available.right() - self.width()))
            y = anchor_rect.center().y() - self.height() // 2
            y = max(available.top(), min(y, available.bottom() - self.height()))
        else:
            y = anchor_rect.center().y() - self.height() // 2
        self.move(int(x), int(y))
        self.show()
        self.raise_()

    # ---- 内部 ----
    def _on_action_clicked(self, key: str) -> None:
        if key == "feed":
            self.actionRequested.emit("feed", self._selected_food)
        else:
            self.actionRequested.emit(key, "")

    def _select_food(self, food_id: str) -> None:
        self._selected_food = food_id
        self._food_buttons[food_id].setChecked(True)

    def _apply_enabled_state(self, now: float, engine: CareEngine | None = None) -> None:
        engine = engine or getattr(self, "_last_engine", None)
        if engine is not None:
            self._last_engine = engine
        for key in ("feed", "bath", "wipe", "play"):
            button = self._action_buttons.get(key)
            if button is None:
                continue
            remaining = engine.cooldown_remaining(key, now) if engine is not None else 0.0
            enabled = not self._busy and remaining <= 0
            button.setEnabled(enabled)
            button.setToolTip(f"冷却中，{math.ceil(remaining)} 秒后可再用" if remaining > 0 else "")
        if engine is not None:
            remaining = engine.cooldown_remaining("feed", now)
        else:
            remaining = 0.0
        feed_enabled = not self._busy and remaining <= 0
        self.feed_button.setEnabled(feed_enabled)
        self.feed_button.setToolTip(f"冷却中，{math.ceil(remaining)} 秒后可再喂" if remaining > 0 else "")
        for button in self._food_buttons.values():
            button.setEnabled(not self._busy)
        for key in ("sleep", "check_status"):
            self._action_buttons[key].setEnabled(not self._busy)

    def keyPressEvent(self, event):  # noqa: N802 - Qt override
        if event.key() == Qt.Key_Escape:
            self.hide()
            event.accept()
            return
        super().keyPressEvent(event)

    def hideEvent(self, event):  # noqa: N802 - Qt override
        super().hideEvent(event)
        self.closed.emit()
