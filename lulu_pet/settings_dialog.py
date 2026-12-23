from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
)

from .dialog_drag import DraggableDialogMixin
from .models import (
    CHARACTER_SCALE_MAX_PERCENT,
    CHARACTER_SCALE_MIN_PERCENT,
    PetSettings,
    clamp_character_scale_percent,
)


LULU_CHARACTER_SIZE_DIALOG_STYLE = """
QDialog#characterSizeDialog {
    background-color: #FFF4DA;
    border: 1px solid #8F6346;
    border-radius: 10px;
}

QLabel#titleLabel {
    color: #3B271C;
    font-size: 17px;
    font-weight: 700;
}

QLabel#hintLabel {
    color: #6F4A33;
    font-size: 12px;
}

QLabel#rangeLabel {
    color: #8A6A50;
    font-size: 11px;
}

QLabel#valueBadge {
    background-color: #FFF9EC;
    color: #7B4D32;
    border: 1px solid #D8B487;
    border-radius: 8px;
    padding: 4px 6px;
    font-size: 14px;
    font-weight: 700;
}

QSlider::groove:horizontal {
    height: 8px;
    background: #E8D2AE;
    border-radius: 4px;
}

QSlider::sub-page:horizontal {
    background: #C78652;
    border-radius: 4px;
}

QSlider::add-page:horizontal {
    background: #E8D2AE;
    border-radius: 4px;
}

QSlider::handle:horizontal {
    background: #7B4D32;
    border: 2px solid #FFF8E8;
    width: 16px;
    margin: -6px 0;
    border-radius: 10px;
}

QSlider::handle:horizontal:hover {
    background: #8F5A3A;
}

QSlider::handle:horizontal:pressed {
    background: #5D3825;
}

QPushButton {
    min-width: 78px;
    min-height: 28px;
    border-radius: 8px;
    padding: 5px 14px;
    font-size: 13px;
}

QPushButton#primaryButton {
    background-color: #7B4D32;
    color: #FFF8E8;
    border: 1px solid #5D3825;
    font-weight: 700;
}

QPushButton#primaryButton:hover {
    background-color: #8F5A3A;
}

QPushButton#secondaryButton {
    background-color: #FFEBC7;
    color: #5C3A27;
    border: 1px solid #D8B487;
}

QPushButton#secondaryButton:hover {
    background-color: #F7D9A8;
}

QPushButton#closeButton {
    background-color: #FFEBC7;
    color: #5C3A27;
    border: 1px solid #D8B487;
    min-width: 24px;
    min-height: 24px;
    max-width: 24px;
    max-height: 24px;
    border-radius: 12px;
    padding: 0;
}

QPushButton#closeButton:hover {
    background-color: #F7D9A8;
}
"""


class CharacterSizeDialog(DraggableDialogMixin, QDialog):
    """Themed slider dialog that reports the chosen character scale percentage live."""

    percentChanged = Signal(int)

    def __init__(self, percent: int, parent=None):
        super().__init__(parent)
        self.init_drag_support()
        self.setObjectName("characterSizeDialog")
        self.setWindowTitle("形象大小")
        self.setModal(True)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, False)
        self.setFixedWidth(336)
        self.setStyleSheet(LULU_CHARACTER_SIZE_DIALOG_STYLE)

        title = QLabel("形象大小", self)
        title.setObjectName("titleLabel")

        close_button = QPushButton("×", self)
        close_button.setObjectName("closeButton")
        close_button.setCursor(Qt.PointingHandCursor)
        close_button.clicked.connect(self.reject)

        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(close_button)

        hint = QLabel(f"拖动滑块调节噜噜的大小（{CHARACTER_SCALE_MIN_PERCENT}%–{CHARACTER_SCALE_MAX_PERCENT}%）", self)
        hint.setObjectName("hintLabel")

        initial = clamp_character_scale_percent(percent)
        self.slider = QSlider(Qt.Horizontal, self)
        self.slider.setRange(CHARACTER_SCALE_MIN_PERCENT, CHARACTER_SCALE_MAX_PERCENT)
        self.slider.setSingleStep(5)
        self.slider.setPageStep(25)
        self.slider.setTickPosition(QSlider.NoTicks)
        self.slider.setFocusPolicy(Qt.NoFocus)
        self.slider.setValue(initial)

        self.value_label = QLabel(f"{initial}%", self)
        self.value_label.setObjectName("valueBadge")
        self.value_label.setAlignment(Qt.AlignCenter)
        self.value_label.setMinimumWidth(58)

        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(self.slider, 1)
        row.addWidget(self.value_label)

        min_label = QLabel(f"{CHARACTER_SCALE_MIN_PERCENT}%", self)
        min_label.setObjectName("rangeLabel")
        max_label = QLabel(f"{CHARACTER_SCALE_MAX_PERCENT}%", self)
        max_label.setObjectName("rangeLabel")
        range_row = QHBoxLayout()
        range_row.addWidget(min_label)
        range_row.addStretch(1)
        range_row.addWidget(max_label)

        secondary_button = QPushButton("取消", self)
        secondary_button.setObjectName("secondaryButton")
        secondary_button.setCursor(Qt.PointingHandCursor)
        secondary_button.clicked.connect(self.reject)

        primary_button = QPushButton("确定", self)
        primary_button.setObjectName("primaryButton")
        primary_button.setCursor(Qt.PointingHandCursor)
        primary_button.clicked.connect(self.accept)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(secondary_button)
        buttons.addWidget(primary_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 16)
        layout.setSpacing(10)
        layout.addLayout(header)
        layout.addWidget(hint)
        layout.addLayout(row)
        layout.addLayout(range_row)
        layout.addSpacing(2)
        layout.addLayout(buttons)

        self.slider.valueChanged.connect(self._on_value_changed)
        self.center_on_screen()

    def percent(self) -> int:
        return self.slider.value()

    def _on_value_changed(self, value: int) -> None:
        self.value_label.setText(f"{value}%")
        self.percentChanged.emit(value)


class SettingsDialog(QDialog):
    def __init__(self, settings: PetSettings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("噜噜设置")
        self.setModal(True)

        self.speed = QSpinBox(self)
        self.speed.setRange(40, 220)
        self.speed.setSuffix("%")
        self.speed.setSingleStep(10)
        self.speed.setValue(settings.motion_speed_percent)

        self.speech_interval = QSpinBox(self)
        self.speech_interval.setRange(10, 300)
        self.speech_interval.setSuffix(" 秒")
        self.speech_interval.setSingleStep(5)
        self.speech_interval.setValue(settings.speech_interval_seconds)

        self.always_on_top = QCheckBox(self)
        self.always_on_top.setChecked(settings.always_on_top)

        self.edge_snap = QCheckBox(self)
        self.edge_snap.setChecked(settings.edge_snap)

        form = QFormLayout()
        form.addRow("移动速度", self.speed)
        form.addRow("说话间隔", self.speech_interval)
        form.addRow("保持置顶", self.always_on_top)
        form.addRow("边缘限制", self.edge_snap)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def to_settings(self, current: PetSettings) -> PetSettings:
        return replace(
            current,
            always_on_top=self.always_on_top.isChecked(),
            speech_interval_seconds=self.speech_interval.value(),
            edge_snap=self.edge_snap.isChecked(),
            motion_speed_percent=self.speed.value(),
        )
