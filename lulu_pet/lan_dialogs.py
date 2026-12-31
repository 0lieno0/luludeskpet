"""局域网互动的暖棕色主题弹窗：同意请求、发消息、改昵称。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .dialog_drag import DraggableDialogMixin
from .idiom_chain import invite_summary, parse_invite
from .lan_protocol import MAX_MESSAGE_LENGTH, MAX_MOOD_LENGTH, MAX_NAME_LENGTH, clean_mood, clean_text


LULU_LAN_DIALOG_STYLE = """
QDialog#lanDialog {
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

QLabel#quoteLabel {
    background-color: #FFF9EC;
    color: #3B271C;
    border: 1px solid #D8B487;
    border-radius: 8px;
    padding: 8px 10px;
    font-size: 13px;
}

QLineEdit#lanInput {
    background-color: #FFF9EC;
    color: #3B271C;
    border: 1px solid #D8B487;
    border-radius: 8px;
    padding: 7px 10px;
    selection-background-color: #C78652;
    selection-color: #FFF8E8;
    font-size: 14px;
}

QLineEdit#lanInput:focus {
    border: 2px solid #C78652;
    padding: 6px 9px;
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

QPushButton#presetButton {
    background-color: #FFEBC7;
    color: #5C3A27;
    border: 1px solid #D8B487;
    min-width: 0;
    min-height: 22px;
    padding: 3px 9px;
    font-size: 12px;
}

QPushButton#presetButton:hover {
    background-color: #F7D9A8;
}
"""


CONSENT_TEXT = {
    "poke": "「{name}」想戳一戳你",
    "cat_toy": "「{name}」想拿逗噜棒逗逗你",
    "message": "「{name}」想对你说句话：",
    "visit": "「{name}」的噜噜想来你的桌面串门一会儿",
    "treat": "「{name}」想投喂你一份小零食",
    "prank": "「{name}」想对你恶作剧一下",
    "remind_update": "「{name}」提醒你更新版本",
    "idiom_chain": "「{name}」邀请你一起玩成语接龙",
    "idiom_sync": "「{name}」发来了成语接龙对局消息",
}

MOOD_PRESETS = ("摸鱼中", "干饭中", "别烦我")


class _LanDialogBase(DraggableDialogMixin, QDialog):
    def __init__(self, title: str, parent: QWidget | None = None, width: int = 336):
        super().__init__(parent)
        self.init_drag_support()
        self.setObjectName("lanDialog")
        self.setWindowTitle(title)
        self.setModal(True)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, False)
        self.setFixedWidth(width)
        self.setStyleSheet(LULU_LAN_DIALOG_STYLE)

        self.title_label = QLabel(title, self)
        self.title_label.setObjectName("titleLabel")
        close_button = QPushButton("×", self)
        close_button.setObjectName("closeButton")
        close_button.setCursor(Qt.PointingHandCursor)
        close_button.clicked.connect(self.reject)

        header = QHBoxLayout()
        header.addWidget(self.title_label)
        header.addStretch(1)
        header.addWidget(close_button)

        self.body = QVBoxLayout()
        self.body.setContentsMargins(18, 14, 18, 16)
        self.body.setSpacing(10)
        self.body.addLayout(header)
        self.setLayout(self.body)

    def add_buttons(self, secondary_text: str, primary_text: str) -> None:
        secondary = QPushButton(secondary_text, self)
        secondary.setObjectName("secondaryButton")
        secondary.setCursor(Qt.PointingHandCursor)
        secondary.clicked.connect(self.reject)

        primary = QPushButton(primary_text, self)
        primary.setObjectName("primaryButton")
        primary.setCursor(Qt.PointingHandCursor)
        primary.clicked.connect(self.accept)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(secondary)
        buttons.addWidget(primary)
        self.body.addSpacing(2)
        self.body.addLayout(buttons)


class LanConsentDialog(_LanDialogBase):
    def __init__(self, peer_name: str, action: str, text: str = "", parent: QWidget | None = None):
        super().__init__("局域网小伙伴", parent)
        self.action = action if action in CONSENT_TEXT else "poke"
        self.peer_name = peer_name or "小伙伴"

        self.hint_label = QLabel(CONSENT_TEXT[self.action].format(name=self.peer_name), self)
        self.hint_label.setObjectName("hintLabel")
        self.hint_label.setWordWrap(True)

        self.quote_label: QLabel | None = None
        self.body.addWidget(self.hint_label)
        quote_text = clean_text(text) if self.action == "message" else ""
        if self.action == "idiom_chain":
            invite = parse_invite(text)
            quote_text = invite_summary(invite) if invite else ""
        if quote_text:
            self.quote_label = QLabel(quote_text, self)
            self.quote_label.setObjectName("quoteLabel")
            self.quote_label.setWordWrap(True)
            self.body.addWidget(self.quote_label)
        self.add_buttons("拒绝", "接受")
        self.center_on_screen()

    @classmethod
    def ask(cls, peer_name: str, action: str, text: str = "", parent: QWidget | None = None) -> bool:
        dialog = cls(peer_name, action, text, parent)
        return dialog.exec() == QDialog.DialogCode.Accepted


class LanMessageDialog(_LanDialogBase):
    def __init__(self, peer_name: str, parent: QWidget | None = None):
        super().__init__("发消息", parent)
        self.peer_name = peer_name or "小伙伴"
        hint = QLabel(f"对「{self.peer_name}」说一句话（最多 {MAX_MESSAGE_LENGTH} 字）", self)
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)

        self.input = QLineEdit(self)
        self.input.setObjectName("lanInput")
        self.input.setMaxLength(MAX_MESSAGE_LENGTH)
        self.input.setPlaceholderText("例如：今天也要开心呀")
        self.input.returnPressed.connect(self._accept_if_text)

        self.body.addWidget(hint)
        self.body.addWidget(self.input)
        self.add_buttons("取消", "发送")
        self.center_on_screen()

    def _accept_if_text(self) -> None:
        if clean_text(self.input.text()):
            self.accept()

    def text(self) -> str:
        return clean_text(self.input.text())

    @classmethod
    def get_text(cls, peer_name: str, parent: QWidget | None = None) -> str:
        dialog = cls(peer_name, parent)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return ""
        return dialog.text()


class LanNameDialog(_LanDialogBase):
    def __init__(self, current_name: str, parent: QWidget | None = None):
        super().__init__("我的昵称", parent)
        hint = QLabel("局域网小伙伴会看到这个名字", self)
        hint.setObjectName("hintLabel")

        self.input = QLineEdit(self)
        self.input.setObjectName("lanInput")
        self.input.setMaxLength(MAX_NAME_LENGTH)
        self.input.setText(current_name)
        self.input.selectAll()
        self.input.returnPressed.connect(self._accept_if_text)

        self.body.addWidget(hint)
        self.body.addWidget(self.input)
        self.add_buttons("取消", "保存")
        self.center_on_screen()

    def _accept_if_text(self) -> None:
        if self.input.text().strip():
            self.accept()

    def name(self) -> str:
        return clean_text(self.input.text())

    @classmethod
    def get_name(cls, current_name: str, parent: QWidget | None = None) -> str:
        dialog = cls(current_name, parent)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return ""
        return dialog.name()


class LanMoodDialog(_LanDialogBase):
    """设置心情签名：留空保存表示清除，取消返回 None。"""

    def __init__(self, current_mood: str = "", parent: QWidget | None = None):
        super().__init__("我的心情", parent)
        hint = QLabel(
            f"局域网小伙伴会在列表里看到你的心情（最多 {MAX_MOOD_LENGTH} 字，留空则不显示）",
            self,
        )
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)

        self.input = QLineEdit(self)
        self.input.setObjectName("lanInput")
        self.input.setMaxLength(MAX_MOOD_LENGTH)
        self.input.setPlaceholderText("例如：摸鱼中 / 干饭中 / 别烦我")
        self.input.setText(current_mood or "")
        self.input.returnPressed.connect(self.accept)

        presets = QHBoxLayout()
        presets.setSpacing(6)
        for preset in MOOD_PRESETS:
            chip = QPushButton(preset, self)
            chip.setObjectName("presetButton")
            chip.setCursor(Qt.PointingHandCursor)
            chip.clicked.connect(lambda checked=False, text=preset: self.input.setText(text))
            presets.addWidget(chip)

        self.body.addWidget(hint)
        self.body.addWidget(self.input)
        self.body.addLayout(presets)
        self.add_buttons("取消", "保存")
        self.center_on_screen()

    def mood(self) -> str:
        return clean_mood(self.input.text())

    @classmethod
    def get_mood(cls, current_mood: str, parent: QWidget | None = None) -> str | None:
        dialog = cls(current_mood, parent)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return dialog.mood()
