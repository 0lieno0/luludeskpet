"""你画我猜：可拖动画板、矢量笔迹绘制与看图猜词弹窗。"""
from __future__ import annotations

import random

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .lan_dialogs import _LanDialogBase
from .lan_protocol import (
    DRAW_BRUSH_DEFAULT_WIDTH,
    DRAW_BRUSH_MAX_WIDTH,
    DRAW_BRUSH_MIN_WIDTH,
    DRAW_CANVAS_SIZE,
    DRAW_GUESS_COLORS,
    MAX_DRAW_WORD_LENGTH,
    clean_draw_word,
    encode_draw_payload,
)

DRAW_PALETTE = (
    "#3B271C",  # 0 深棕（默认画笔）
    "#E05A5A",  # 1 红
    "#F2A24B",  # 2 橙
    "#F5CF5B",  # 3 黄
    "#5BA8E0",  # 4 蓝
    "#7AC47F",  # 5 绿
    "#F49AC1",  # 6 粉
    "#9B7EDE",  # 7 紫
    "#4FC3C0",  # 8 青
    "#C68B59",  # 9 浅棕
    "#8A8F98",  # 10 灰
    "#355C9A",  # 11 深蓝
    "#FFFDF8",  # 12 橡皮（画纸底色）
)
DRAW_ERASER_INDEX = len(DRAW_PALETTE) - 1
DRAW_PALETTE_COLUMNS = 7
# 画笔粗细档位：(按钮文字, 逻辑宽度)
DRAW_BRUSH_WIDTHS = (("细", 3), ("中", DRAW_BRUSH_DEFAULT_WIDTH), ("粗", 10))
DRAW_BOARD_SECONDS = 60
MAX_GUESS_TRIES = 3
REVEAL_TIMEOUT_MS = 15000

# (谜底, 干扰项 1, 干扰项 2)；共 100 组、300 个互不重复的词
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
    ("汉堡", "薯条", "披萨"),
    ("包子", "馒头", "粽子"),
    ("煎蛋", "面包", "三明治"),
    ("草莓", "葡萄", "菠萝"),
    ("桃子", "梨子", "橘子"),
    ("玉米", "胡萝卜", "番茄"),
    ("寿司", "饭团", "烤串"),
    ("棒冰", "刨冰", "果汁"),
    ("煎饼", "油条", "豆浆"),
    ("烤鸭", "炸鸡", "香肠"),
    ("爆米花", "棉花糖", "巧克力"),
    ("南瓜", "茄子", "辣椒"),
    ("蘑菇", "白菜", "土豆"),
    ("老虎", "狮子", "大象"),
    ("长颈鹿", "斑马", "河马"),
    ("猴子", "狐狸", "松鼠"),
    ("企鹅", "海豹", "鲸鱼"),
    ("蝴蝶", "蜜蜂", "蚂蚁"),
    ("青蛙", "乌龟", "螃蟹"),
    ("鸭子", "公鸡", "大鹅"),
    ("鹦鹉", "猫头鹰", "孔雀"),
    ("奶牛", "绵羊", "小猪"),
    ("刺猬", "浣熊", "袋鼠"),
    ("金鱼", "海豚", "章鱼"),
    ("恐龙", "鳄鱼", "蜥蜴"),
    ("彩虹", "白云", "闪电"),
    ("雪花", "雨滴", "冰柱"),
    ("火山", "雪山", "瀑布"),
    ("大树", "花朵", "小草"),
    ("荷花", "向日葵", "仙人掌"),
    ("枫叶", "竹子", "松树"),
    ("篝火", "火苗", "蜡烛"),
    ("山谷", "小河", "小桥"),
    ("台灯", "灯泡", "手电筒"),
    ("沙发", "椅子", "床"),
    ("冰箱", "洗衣机", "电视"),
    ("钥匙", "锁头", "信箱"),
    ("铅笔", "橡皮", "尺子"),
    ("书本", "笔记本", "画笔"),
    ("剪刀", "胶水", "图钉"),
    ("杯子", "茶壶", "碗"),
    ("勺子", "叉子", "筷子"),
    ("平底锅", "菜刀", "砧板"),
    ("扫把", "拖把", "垃圾桶"),
    ("牙刷", "毛巾", "肥皂"),
    ("镜子", "梳子", "吹风机"),
    ("雨衣", "雨靴", "口罩"),
    ("围巾", "手套", "袜子"),
    ("裙子", "衬衫", "裤子"),
    ("运动鞋", "拖鞋", "皮鞋"),
    ("背包", "行李箱", "购物袋"),
    ("自行车", "汽车", "火车"),
    ("飞机", "轮船", "火箭"),
    ("公交车", "出租车", "地铁"),
    ("红绿灯", "路牌", "斑马线"),
    ("帐篷", "睡袋", "指南针"),
    ("相机", "耳机", "麦克风"),
    ("键盘", "鼠标", "显示器"),
    ("电池", "插头", "插座"),
    ("积木", "拼图", "魔方"),
    ("骰子", "扑克牌", "棋子"),
    ("吉他", "钢琴", "小提琴"),
    ("鼓", "铃铛", "笛子"),
    ("篮球", "足球", "羽毛球"),
    ("乒乓球", "网球", "排球"),
    ("滑板", "轮滑鞋", "跳绳"),
    ("奖杯", "奖牌", "红旗"),
    ("信封", "邮票", "快递盒"),
    ("日历", "地图", "门票"),
    ("存钱罐", "钱包", "硬币"),
    ("红包", "灯笼", "鞭炮"),
    ("烟花", "花灯", "春联"),
    ("皇冠", "戒指", "项链"),
    ("沙漏", "地球仪", "望远镜"),
    ("温度计", "听诊器", "创可贴"),
    ("灯塔", "小木屋", "城堡"),
    ("梯子", "锤子", "扳手"),
    ("水桶", "水管", "水龙头"),
    ("石头", "贝壳", "海星"),
    ("蜗牛", "瓢虫", "萤火虫"),
    ("蒲公英", "四叶草", "玫瑰"),
    ("樱桃", "柠檬", "椰子"),
    ("花生", "瓜子", "核桃"),
    ("秋千", "滑梯", "跷跷板"),
    ("摩天轮", "旋转木马", "过山车"),
    ("小木船", "帆船", "潜水艇"),
    ("路灯", "邮筒", "长椅"),
    ("雪橇", "溜冰鞋", "雪球"),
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
        self.brush_width = DRAW_BRUSH_DEFAULT_WIDTH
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
        self.strokes.append({"color": self.color, "width": self.brush_width, "points": [point]})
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
            if not isinstance(color, int) or isinstance(color, bool) or not 0 <= color < DRAW_GUESS_COLORS:
                color = 0
            width = stroke.get("width", DRAW_BRUSH_DEFAULT_WIDTH)
            if not isinstance(width, int) or isinstance(width, bool) or not DRAW_BRUSH_MIN_WIDTH <= width <= DRAW_BRUSH_MAX_WIDTH:
                width = DRAW_BRUSH_DEFAULT_WIDTH
            pen_width = max(1.0, width * sx)
            pen = QPen(QColor(DRAW_PALETTE[color]), pen_width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            painter.setPen(pen)
            points = [QPointF(x * sx, y * sy) for x, y in stroke.get("points", []) if isinstance(x, (int, float)) and isinstance(y, (int, float))]
            if len(points) == 1:
                painter.setBrush(QColor(DRAW_PALETTE[color]))
                painter.drawEllipse(points[0], pen_width / 2, pen_width / 2)
            elif len(points) > 1:
                painter.drawPolyline(QPolygonF(points))
        painter.end()


class DrawBoardDialog(_LanDialogBase):
    """发起方画板：系统随机出题或自己出题，6 色画笔 + 橡皮、清空、60 秒倒计时后自动发送。

    - mode == "choice"：系统随机给 3 个选项，60 秒倒计时，超时自动发送；
    - mode == "custom"：自己输入谜底，不限时间，画完手动发送，对方输入答案作答。
    """

    def __init__(self, answer: str, options: list[str], parent=None):
        super().__init__("你画我猜 · 画一画", parent, width=372)
        self.answer = answer
        self.options = list(options)
        self.mode = "choice"
        self._expired = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._remaining = DRAW_BOARD_SECONDS

        self.word_label = QLabel(f"你要画：{answer}", self)
        self.word_label.setObjectName("titleLabel")
        self.word_input = QLineEdit(self)
        self.word_input.setPlaceholderText(f"输入你的谜底（最多 {MAX_DRAW_WORD_LENGTH} 字）")
        self.word_input.setMaxLength(MAX_DRAW_WORD_LENGTH)
        self.word_input.setObjectName("lanInput")
        self.word_input.setVisible(False)
        self.word_input.textChanged.connect(lambda _text: self.tip_label.setText(""))
        self.timer_label = QLabel(f"剩余 {self._remaining} 秒", self)
        self.timer_label.setObjectName("hintLabel")

        top = QHBoxLayout()
        top.addWidget(self.word_label)
        top.addWidget(self.word_input)
        top.addStretch(1)
        top.addWidget(self.timer_label)
        self.body.addLayout(top)

        self.canvas = DrawCanvas(parent=self)
        self.body.addWidget(self.canvas)

        palette_grid = QGridLayout()
        palette_grid.setHorizontalSpacing(6)
        palette_grid.setVerticalSpacing(6)
        self.color_buttons: list[QToolButton] = []
        for index in range(len(DRAW_PALETTE)):
            button = QToolButton(self)
            button.setText("擦" if index == DRAW_ERASER_INDEX else "")
            button.setObjectName("drawColorButton")
            button.setFixedSize(28, 28)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda checked=False, i=index: self._select_color(i))
            palette_grid.addWidget(button, index // DRAW_PALETTE_COLUMNS, index % DRAW_PALETTE_COLUMNS)
            self.color_buttons.append(button)
        palette_row = QHBoxLayout()
        palette_row.addStretch(1)
        palette_row.addLayout(palette_grid)
        palette_row.addStretch(1)
        self.body.addLayout(palette_row)
        self._select_color(0)

        self.tip_label = QLabel("", self)
        self.tip_label.setObjectName("hintLabel")
        self.body.addWidget(self.tip_label)

        tool_row = QHBoxLayout()
        tool_label = QLabel("画笔粗细", self)
        tool_label.setObjectName("hintLabel")
        tool_row.addWidget(tool_label)
        self.width_buttons: list[QToolButton] = []
        for label, width in DRAW_BRUSH_WIDTHS:
            button = QToolButton(self)
            button.setText(label)
            button.setObjectName("drawWidthButton")
            button.setProperty("brushWidth", width)
            button.setFixedSize(44, 28)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda checked=False, w=width: self._select_width(w))
            tool_row.addWidget(button)
            self.width_buttons.append(button)
        tool_row.addStretch(1)
        self.clear_button = QPushButton("清空", self)
        self.clear_button.setObjectName("presetButton")
        self.clear_button.setCursor(Qt.PointingHandCursor)
        self.clear_button.clicked.connect(self.canvas.clear)
        tool_row.addWidget(self.clear_button)
        self.body.addLayout(tool_row)
        self._select_width(DRAW_BRUSH_DEFAULT_WIDTH)

        send_row = QHBoxLayout()
        self.swap_button = QPushButton("换一个词", self)
        self.swap_button.setObjectName("secondaryButton")
        self.swap_button.clicked.connect(self._swap_words)
        self.mode_button = QPushButton("自己出题", self)
        self.mode_button.setObjectName("secondaryButton")
        self.mode_button.clicked.connect(self._toggle_custom)
        self.send_button = QPushButton("发出去", self)
        self.send_button.setObjectName("primaryButton")
        self.send_button.clicked.connect(self._on_send)
        send_row.addWidget(self.swap_button)
        send_row.addWidget(self.mode_button)
        send_row.addStretch(1)
        send_row.addWidget(self.send_button)
        self.body.addLayout(send_row)

        self.center_on_screen()
        self._timer.start(1000)

    def _select_color(self, index: int) -> None:
        self.canvas.color = index
        for i, button in enumerate(self.color_buttons):
            eraser = i == DRAW_ERASER_INDEX
            button.setStyleSheet(
                f"QToolButton#drawColorButton {{ background: {DRAW_PALETTE[i]}; "
                f"color: {'#5C3A27' if eraser else '#FFF8E8'}; "
                f"border: {'3px solid #3B271C' if i == index else '2px solid #8F6346'}; "
                "border-radius: 14px; font-size: 11px; padding: 0; }"
            )

    def _select_width(self, width: int) -> None:
        """切换画笔粗细档位，当前档位用深棕底高亮。"""
        self.canvas.brush_width = width
        for button in self.width_buttons:
            selected = button.property("brushWidth") == width
            button.setStyleSheet(
                "QToolButton#drawWidthButton { "
                f"background: {'#7B4D32' if selected else '#FFEBC7'}; "
                f"color: {'#FFF8E8' if selected else '#5C3A27'}; "
                f"border: 1px solid {'#5D3825' if selected else '#D8B487'}; "
                "border-radius: 8px; font-size: 12px; padding: 0; "
                f"font-weight: {'700' if selected else '400'}; }}"
            )

    def _swap_words(self) -> None:
        if self.mode != "choice":
            return
        self.answer, self.options = random_draw_words()
        self.word_label.setText(f"你要画：{self.answer}")
        self.canvas.clear()
        self.tip_label.setText("")

    def _toggle_custom(self) -> None:
        """在「系统随机出题」与「自己出题」之间切换；自己出题不限时间。"""
        if self.mode == "choice":
            self.mode = "custom"
            self._timer.stop()
            self.timer_label.setText("不限时")
            self.word_label.setVisible(False)
            self.word_input.setVisible(True)
            self.word_input.setFocus()
            self.swap_button.setEnabled(False)
            self.mode_button.setText("随机出题")
            self.canvas.clear()
            self.tip_label.setText("")
        else:
            self.mode = "choice"
            self._remaining = DRAW_BOARD_SECONDS
            self.timer_label.setText(f"剩余 {self._remaining} 秒")
            self._timer.start(1000)
            self.word_input.setVisible(False)
            self.word_label.setVisible(True)
            self.swap_button.setEnabled(True)
            self.mode_button.setText("自己出题")
            self._swap_words()

    def _on_send(self) -> None:
        if self.mode == "custom":
            word = clean_draw_word(self.word_input.text())
            if not word:
                self.tip_label.setText("先输入你的谜底再发出去哦～")
                self.word_input.setFocus()
                return
            self.answer = word
            self.options = []
            self.word_input.setText(word)
        self.accept()

    def _tick(self) -> None:
        if self.mode == "custom":
            return
        self._remaining = max(0, self._remaining - 1)
        self.timer_label.setText(f"剩余 {self._remaining} 秒")
        if self._remaining <= 0:
            self._expired = True
            self._on_send()

    def payload(self) -> str:
        if self.mode == "custom":
            word = clean_draw_word(self.word_input.text())
            return encode_draw_payload(word, [], self.canvas.strokes) if word else ""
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
    """接收方看图猜词：缩略画作 + 3 个选项（或自定义出题的输入框）+ 最多 3 次机会。"""

    def __init__(self, peer_name: str, drawing: dict, parent=None, *, on_reveal_request=None):
        super().__init__("你画我猜 · 猜一猜", parent, width=340)
        self.answer = drawing["answer"]
        self.options = list(drawing["options"])
        self.input_mode = not self.options
        self.on_reveal_request = on_reveal_request
        self._tries_left = MAX_GUESS_TRIES
        self._result = (False, self.answer, "")
        self._awaiting_reveal = False
        self._used_buttons: list[QPushButton] = []
        self._reveal_timer = QTimer(self)
        self._reveal_timer.setSingleShot(True)
        self._reveal_timer.timeout.connect(self._on_reveal_timeout)

        if self.input_mode:
            hint_text = f"「{peer_name}」出了一道题，猜猜 TA 画的是什么？（{MAX_GUESS_TRIES} 次机会）"
        else:
            hint_text = f"「{peer_name}」画了一幅画，猜猜是什么？（{MAX_GUESS_TRIES} 次机会）"
        hint = QLabel(hint_text, self)
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        self.body.addWidget(hint)

        self.canvas = DrawCanvas(drawing["strokes"], read_only=True, parent=self)
        self.canvas.setMinimumSize(260, 220)
        self.body.addWidget(self.canvas)

        self.status_label = QLabel("输入答案后点「猜一下」～" if self.input_mode else "点一个答案吧～", self)
        self.status_label.setObjectName("hintLabel")
        self.body.addWidget(self.status_label)

        self.option_buttons: list[QPushButton] = []
        self.input_edit: QLineEdit | None = None
        self.submit_button: QPushButton | None = None
        if self.input_mode:
            self.input_edit = QLineEdit(self)
            self.input_edit.setObjectName("lanInput")
            self.input_edit.setPlaceholderText("输入你猜的答案")
            self.input_edit.setMaxLength(MAX_DRAW_WORD_LENGTH)
            self.input_edit.returnPressed.connect(self._submit_input)
            self.submit_button = QPushButton("猜一下", self)
            self.submit_button.setObjectName("primaryButton")
            self.submit_button.clicked.connect(self._submit_input)
            input_row = QHBoxLayout()
            input_row.addWidget(self.input_edit)
            input_row.addWidget(self.submit_button)
            self.body.addLayout(input_row)
        else:
            for option in self.options:
                button = QPushButton(option, self)
                button.setObjectName("secondaryButton")
                button.setCursor(Qt.PointingHandCursor)
                button.clicked.connect(lambda checked=False, o=option, b=button: self._guess(o, b))
                self.body.addWidget(button)
                self.option_buttons.append(button)

        self.reveal_button = QPushButton("揭晓答案", self)
        self.reveal_button.setObjectName("presetButton")
        self.reveal_button.clicked.connect(self._request_reveal)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(self.reveal_button)
        self.body.addLayout(bottom)
        self.center_on_screen()

    @property
    def is_awaiting_reveal(self) -> bool:
        return self._awaiting_reveal

    def _guess(self, choice: str, button: QPushButton) -> None:
        if self._awaiting_reveal:
            return
        if choice == self.answer:
            self._result = (True, self.answer, choice)
            self.accept()
            return
        self._tries_left -= 1
        button.setEnabled(False)
        self._used_buttons.append(button)
        if self._tries_left <= 0:
            self._result = (False, self.answer, "")
            self.accept()
        else:
            self.status_label.setText(f"不对哦，还有 {self._tries_left} 次机会～")

    def _submit_input(self) -> None:
        """自定义出题模式：接收方输入文字答案提交。"""
        if self.input_edit is None or self._awaiting_reveal:
            return
        guess = clean_draw_word(self.input_edit.text())
        if not guess:
            self.status_label.setText("先输入你的答案哦～")
            self.input_edit.setFocus()
            return
        if guess.casefold() == self.answer.casefold():
            self._result = (True, self.answer, guess)
            self.accept()
            return
        self._tries_left -= 1
        self.input_edit.clear()
        if self._tries_left <= 0:
            self._result = (False, self.answer, "")
            self.accept()
        else:
            self.status_label.setText(f"不对哦，还有 {self._tries_left} 次机会～")
            self.input_edit.setFocus()

    def _set_inputs_enabled(self, enabled: bool) -> None:
        for button in self.option_buttons:
            button.setEnabled(enabled and button not in self._used_buttons)
        if self.input_edit is not None:
            self.input_edit.setEnabled(enabled)
        if self.submit_button is not None:
            self.submit_button.setEnabled(enabled)

    def _request_reveal(self) -> None:
        """点「揭晓答案」：需要出题方确认；未接入确认通道时保持直接揭晓。"""
        if self._awaiting_reveal:
            return
        if self.on_reveal_request is None:
            self._reveal()
            return
        self._awaiting_reveal = True
        self._set_inputs_enabled(False)
        self.reveal_button.setEnabled(False)
        self.reveal_button.setText("等待出题方确认…")
        self.status_label.setText("已向出题方请求揭晓，等 TA 确认…")
        self._reveal_timer.start(REVEAL_TIMEOUT_MS)
        self.on_reveal_request(self.answer)

    def on_reveal_reply(self, agreed: bool) -> None:
        """收到出题方对揭晓请求的回应；不在等待状态时忽略。"""
        if not self._awaiting_reveal:
            return
        self._reveal_timer.stop()
        self._awaiting_reveal = False
        if agreed:
            self._reveal()
            return
        self._set_inputs_enabled(True)
        self.reveal_button.setEnabled(True)
        self.reveal_button.setText("揭晓答案")
        self.status_label.setText("出题方暂时不同意揭晓，继续猜猜看吧～")

    def _on_reveal_timeout(self) -> None:
        if not self._awaiting_reveal:
            return
        self._awaiting_reveal = False
        self._set_inputs_enabled(True)
        self.reveal_button.setEnabled(True)
        self.reveal_button.setText("揭晓答案")
        self.status_label.setText("出题方还没回应，可以再点一次「揭晓答案」～")

    def _reveal(self) -> None:
        self._reveal_timer.stop()
        self._awaiting_reveal = False
        self._result = (False, self.answer, "")
        self.accept()

    def result(self) -> tuple[bool, str, str]:
        return self._result

    def closeEvent(self, event):  # noqa: N802 - Qt override
        self._reveal_timer.stop()
        super().closeEvent(event)

    @classmethod
    def ask(cls, peer_name: str, drawing: dict, parent=None, *, on_reveal_request=None) -> tuple[bool, str, str]:
        dialog = cls(peer_name, drawing, parent, on_reveal_request=on_reveal_request)
        dialog.exec()
        result = dialog.result()
        dialog.deleteLater()
        return result


class DrawTargetsDialog(_LanDialogBase):
    """多人出题：选择要让哪些在线小伙伴来猜同一幅画。"""

    def __init__(self, peers: list, parent=None):
        super().__init__("你画我猜 · 选小伙伴", parent, width=336)
        self.peers = list(peers)
        hint = QLabel("选择要让谁来猜这幅画（可多选）：", self)
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        self.body.addWidget(hint)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        host = QWidget(scroll)
        host.setObjectName("targetsHost")
        host.setStyleSheet("QWidget#targetsHost { background: transparent; }")
        rows = QVBoxLayout(host)
        rows.setContentsMargins(4, 4, 4, 4)
        rows.setSpacing(6)
        self.checkboxes: list[QCheckBox] = []
        for peer in self.peers:
            box = QCheckBox(peer.name, host)
            box.setChecked(True)
            box.setStyleSheet("QCheckBox { color: #3B271C; font-size: 13px; spacing: 8px; }")
            rows.addWidget(box)
            self.checkboxes.append(box)
        rows.addStretch(1)
        scroll.setWidget(host)
        scroll.setFixedHeight(min(200, 34 * len(self.peers) + 12))
        self.body.addWidget(scroll)

        tools = QHBoxLayout()
        select_all = QPushButton("全选", self)
        select_all.setObjectName("presetButton")
        select_all.clicked.connect(lambda: self._set_all(True))
        select_none = QPushButton("全不选", self)
        select_none.setObjectName("presetButton")
        select_none.clicked.connect(lambda: self._set_all(False))
        tools.addWidget(select_all)
        tools.addWidget(select_none)
        tools.addStretch(1)
        self.body.addLayout(tools)

        self.add_buttons("取消", "下一步")

    def _set_all(self, checked: bool) -> None:
        for box in self.checkboxes:
            box.setChecked(checked)

    def selected_peers(self) -> list:
        return [peer for peer, box in zip(self.peers, self.checkboxes) if box.isChecked()]

    @classmethod
    def ask(cls, peers: list, parent=None) -> list:
        if not peers:
            return []
        dialog = cls(peers, parent)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return []
            return dialog.selected_peers()
        finally:
            dialog.deleteLater()


class DrawRevealConsentDialog(_LanDialogBase):
    """出题方收到的「猜测者想揭晓答案」确认窗：同意才公布答案。"""

    def __init__(self, peer_name: str, answer: str, parent=None):
        super().__init__("你画我猜 · 请求揭晓", parent, width=336)
        hint = QLabel(f"「{peer_name}」想揭晓你出的题，同意公布答案吗？", self)
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        self.body.addWidget(hint)
        quote = QLabel(f"谜底：{answer}", self)
        quote.setObjectName("quoteLabel")
        quote.setTextFormat(Qt.PlainText)
        quote.setWordWrap(True)
        self.body.addWidget(quote)
        self.add_buttons("继续猜", "同意揭晓")

    @classmethod
    def ask(cls, peer_name: str, answer: str, parent=None) -> bool:
        dialog = cls(peer_name, answer, parent)
        try:
            return dialog.exec() == QDialog.DialogCode.Accepted
        finally:
            dialog.deleteLater()
