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
    QSlider,
    QSpinBox,
    QVBoxLayout,
)

from .models import (
    CHARACTER_SCALE_MAX_PERCENT,
    CHARACTER_SCALE_MIN_PERCENT,
    PetSettings,
    clamp_character_scale_percent,
)


class CharacterSizeDialog(QDialog):
    """Slider dialog that reports the chosen character scale percentage live."""

    percentChanged = Signal(int)

    def __init__(self, percent: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("形象大小")
        self.setModal(True)
        self.setMinimumWidth(320)

        initial = clamp_character_scale_percent(percent)
        self.slider = QSlider(Qt.Horizontal, self)
        self.slider.setRange(CHARACTER_SCALE_MIN_PERCENT, CHARACTER_SCALE_MAX_PERCENT)
        self.slider.setSingleStep(5)
        self.slider.setPageStep(25)
        self.slider.setTickInterval(50)
        self.slider.setTickPosition(QSlider.TicksBelow)
        self.slider.setValue(initial)

        self.value_label = QLabel(f"{initial}%", self)
        self.value_label.setAlignment(Qt.AlignCenter)
        self.value_label.setMinimumWidth(52)

        hint = QLabel("拖动滑块调节噜噜的大小", self)
        hint.setStyleSheet("color: #8A6A50; font-size: 12px;")

        row = QHBoxLayout()
        row.addWidget(self.slider, 1)
        row.addWidget(self.value_label)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        buttons.button(QDialogButtonBox.Ok).setText("确定")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(hint)
        layout.addLayout(row)
        layout.addWidget(buttons)

        self.slider.valueChanged.connect(self._on_value_changed)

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
