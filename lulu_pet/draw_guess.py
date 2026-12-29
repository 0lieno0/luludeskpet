"""你画我猜：可拖动画板、矢量笔迹绘制与看图猜词弹窗。"""
from __future__ import annotations

import random

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .lan_dialogs import _LanDialogBase
from .lan_protocol import (
    DRAW_CANVAS_SIZE,
    DRAW_GUESS_COLORS,
    encode_draw_payload,
)

DRAW_PALETTE = (
    "#3B271C",  # 0 深棕（默认画笔）
    "#E05A5A",  # 1 红
    "#F2A24B",  # 2 橙
    "#F5CF5B",  # 3 黄
    "#5BA8E0",  # 4 蓝
    "#7AC47F",  # 5 绿
    "#FFFDF8",  # 6 橡皮（画纸底色）
)
DRAW_BOARD_SECONDS = 30
MAX_GUESS_TRIES = 3

# (谜底, 干扰项 1, 干扰项 2)
DRAW_WORD_BANK = (
    ("奶茶", "咖啡", "蛋糕"),
    ("小鱼", "小猫", "小狗"),
    ("太阳", "月亮", "星星"),
    ("雨伞", "帽子", "书包"),
    ("西瓜", "苹果", "香蕉"),
    ("雪人", "礼物", "圣诞树"),
    ("气球", "风筝", "风车"),
    ("冰淇淋", "甜甜圈", "棒棒糖"),
    ("水豚", "兔子", "熊猫"),
    ("电脑", "手机", "平板"),
    ("闹钟", "手表", "眼镜"),
    ("火锅", "饺子", "面条"),
)


def random_draw_words() -> tuple[str, list[str]]:
    """随机抽一组词并打乱 3 个选项顺序，返回 (谜底, 选项列表)。"""
    answer, *decoys = random.choice(DRAW_WORD_BANK)
    options = [answer] + list(decoys)
    random.shuffle(options)
    return answer, options


class DrawCanvas(QWidget):
    """按 0..256 逻辑坐标记录矢量笔迹的画板；可只读展示好友的画作。"""

    def __init__(self, strokes: list[dict] | None = None, *, read_only: bool = False, parent=None):
        super().__init__(parent)
        self.setMinimumSize(280, 280)
        self.setObjectName("drawCanvas")
        self.setStyleSheet("QWidget#drawCanvas { background: #FFFDF8; border: 1px solid #D8B487; border-radius: 8px; }")
        self.read_only = read_only
        self.color = 0
        self.strokes: list[dict] = [dict(s, points=list(s["points"])) for s in (strokes or [])]
        self._drawing = False

    def set_strokes(self, strokes: list[dict]) -> None:
        self.strokes = [dict(s, points=list(s["points"])) for s in strokes]
        self.update()

    def clear(self) -> None:
        self.strokes.clear()
        self._drawing = False
        self.update()

    @property
    def is_empty(self) -> bool:
        return not self.strokes

    def _map_point(self, pos) -> tuple[int, int]:
        x = max(0, min(DRAW_CANVAS_SIZE, int(round(pos.x() * DRAW_CANVAS_SIZE / max(1, self.width())))))
        y = max(0, min(DRAW_CANVAS_SIZE, int(round(pos.y() * DRAW_CANVAS_SIZE / max(1, self.height())))))
        return x, y

    def mousePressEvent(self, event):  # noqa: N802 - Qt override
        if self.read_only or event.button() != Qt.LeftButton:
            return
        point = self._map_point(event.position())
        self.strokes.append({"color": self.color, "points": [point]})
        self._drawing = True
        self.update()
        event.accept()

    def mouseMoveEvent(self, event):  # noqa: N802 - Qt override
        if self.read_only or not self._drawing or not (event.buttons() & Qt.LeftButton):
            return
        point = self._map_point(event.position())
        if self.strokes and point != self.strokes[-1]["points"][-1]:
            self.strokes[-1]["points"].append(point)
            self.update()
        event.accept()

    def mouseReleaseEvent(self, event):  # noqa: N802 - Qt override
        if self._drawing:
            self._drawing = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        sx = self.width() / float(DRAW_CANVAS_SIZE)
        sy = self.height() / float(DRAW_CANVAS_SIZE)
        painter.fillRect(self.rect(), QColor("#FFFDF8"))
        for stroke in self.strokes:
            color = stroke.get("color", 0)
            if not isinstance(color, int) or not 0 <= color < DRAW_GUESS_COLORS:
                color = 0
            pen = QPen(QColor(DRAW_PALETTE[color]), 4.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            painter.setPen(pen)
            points = [QPointF(x * sx, y * sy) for x, y in stroke.get("points", []) if isinstance(x, (int, float)) and isinstance(y, (int, float))]
            if len(points) == 1:
                painter.drawEllipse(points[0], 2.2, 2.2)
            elif len(points) > 1:
                painter.drawPolyline(QPolygonF(points))
        painter.end()


class DrawBoardDialog(_LanDialogBase):
    """发起方画板：选词、6 色画笔 + 橡皮、清空、30 秒倒计时后自动发送。"""

    def __init__(self, answer: str, options: list[str], parent=None):
        super().__init__("你画我猜 · 画一画", parent, width=372)
        self.answer = answer
        self.options = list(options)
        self._expired = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._remaining = DRAW_BOARD_SECONDS

        self.word_label = QLabel(f"你要画：{answer}", self)
        self.word_label.setObjectName("titleLabel")
        self.timer_label = QLabel(f"剩余 {self._remaining} 秒", self)
        self.timer_label.setObjectName("hintLabel")

        top = QHBoxLayout()
        top.addWidget(self.word_label)
        top.addStretch(1)
        top.addWidget(self.timer_label)
        self.body.addLayout(top)

        self.canvas = DrawCanvas(parent=self)
        self.body.addWidget(self.canvas)

        palette_row = QHBoxLayout()
        self.color_buttons: list[QPushButton] = []
        for index, hex_color in enumerate(DRAW_PALETTE):
            button = QPushButton("橡" if index == DRAW_GUESS_COLORS - 1 else "", self)
            button.setObjectName("drawColorButton")
            button.setFixedSize(28, 28)
            button.setCursor(Qt.PointingHandCursor)
            button.setStyleSheet(
                f"QPushButton#drawColorButton {{ background: {hex_color}; color: #5C3A27; "
                "border: 2px solid #8F6346; border-radius: 14px; font-size: 11px; }"
            )
            button.clicked.connect(lambda checked=False, i=index: self._select_color(i))
            palette_row.addWidget(button)
            self.color_buttons.append(button)
        palette_row.addStretch(1)
        clear_button = QPushButton("清空", self)
        clear_button.setObjectName("presetButton")
        clear_button.clicked.connect(self.canvas.clear)
        palette_row.addWidget(clear_button)
        self.body.addLayout(palette_row)
        self._select_color(0)

        send_row = QHBoxLayout()
        swap_button = QPushButton("换一个词", self)
        swap_button.setObjectName("secondaryButton")
        swap_button.clicked.connect(self._swap_words)
        send_button = QPushButton("发出去", self)
        send_button.setObjectName("primaryButton")
        send_button.clicked.connect(self.accept)
        send_row.addWidget(swap_button)
        send_row.addStretch(1)
        send_row.addWidget(send_button)
        self.body.addLayout(send_row)

        self.center_on_screen()
        self._timer.start(1000)

    def _select_color(self, index: int) -> None:
        self.canvas.color = index
        for i, button in enumerate(self.color_buttons):
            button.setStyleSheet(
                f"QPushButton#drawColorButton {{ background: {DRAW_PALETTE[i]}; "
                f"color: {'#5C3A27' if i == DRAW_GUESS_COLORS - 1 else '#FFF8E8'}; "
                f"border: {'3px solid #3B271C' if i == index else '2px solid #8F6346'}; "
                "border-radius: 14px; font-size: 11px; }"
            )

    def _swap_words(self) -> None:
        self.answer, self.options = random_draw_words()
        self.word_label.setText(f"你要画：{self.answer}")
        self.canvas.clear()

    def _tick(self) -> None:
        self._remaining = max(0, self._remaining - 1)
        self.timer_label.setText(f"剩余 {self._remaining} 秒")
        if self._remaining <= 0:
            self._expired = True
            self.accept()

    def payload(self) -> str:
        return encode_draw_payload(self.answer, self.options, self.canvas.strokes)

    def closeEvent(self, event):  # noqa: N802 - Qt override
        self._timer.stop()
        super().closeEvent(event)

    @classmethod
    def get_drawing(cls, answer: str, options: list[str], parent=None) -> str:
        dialog = cls(answer, options, parent)
        result = dialog.exec()
        payload = dialog.payload() if result == QDialog.DialogCode.Accepted else ""
        dialog._timer.stop()
        dialog.deleteLater()
        return payload


class DrawGuessDialog(_LanDialogBase):
    """接收方看图猜词：缩略画作 + 3 个选项 + 最多 3 次机会。"""

    def __init__(self, peer_name: str, drawing: dict, parent=None):
        super().__init__("你画我猜 · 猜一猜", parent, width=340)
        self.answer = drawing["answer"]
        self.options = list(drawing["options"])
        self._tries_left = MAX_GUESS_TRIES
        self._result = (False, self.answer, "")

        hint = QLabel(f"「{peer_name}」画了一幅画，猜猜是什么？（{MAX_GUESS_TRIES} 次机会）", self)
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        self.body.addWidget(hint)

        self.canvas = DrawCanvas(drawing["strokes"], read_only=True, parent=self)
        self.canvas.setMinimumSize(260, 220)
        self.body.addWidget(self.canvas)

        self.status_label = QLabel("点一个答案吧～", self)
        self.status_label.setObjectName("hintLabel")
        self.body.addWidget(self.status_label)

        self.option_buttons: list[QPushButton] = []
        for option in self.options:
            button = QPushButton(option, self)
            button.setObjectName("secondaryButton")
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda checked=False, o=option, b=button: self._guess(o, b))
            self.body.addWidget(button)
            self.option_buttons.append(button)

        reveal = QPushButton("揭晓答案", self)
        reveal.setObjectName("presetButton")
        reveal.clicked.connect(self._reveal)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(reveal)
        self.body.addLayout(bottom)
        self.center_on_screen()

    def _guess(self, choice: str, button: QPushButton) -> None:
        if choice == self.answer:
            self._result = (True, self.answer, choice)
            self.accept()
            return
        self._tries_left -= 1
        button.setEnabled(False)
        if self._tries_left <= 0:
            self._result = (False, self.answer, "")
            self.accept()
        else:
            self.status_label.setText(f"不对哦，还有 {self._tries_left} 次机会～")

    def _reveal(self) -> None:
        self._result = (False, self.answer, "")
        self.accept()

    def result(self) -> tuple[bool, str, str]:
        return self._result

    @classmethod
    def ask(cls, peer_name: str, drawing: dict, parent=None) -> tuple[bool, str, str]:
        dialog = cls(peer_name, drawing, parent)
        dialog.exec()
        result = dialog.result()
        dialog.deleteLater()
        return result
