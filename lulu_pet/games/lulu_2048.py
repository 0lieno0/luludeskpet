from __future__ import annotations

import json
import random
from enum import Enum
from pathlib import Path
from typing import Any

from PySide6.QtCore import QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeyEvent, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QPushButton, QWidget

from ..dialog_drag import DraggableDialogMixin
from ..paths import resource_path


BOARD_SIZE = 4
DEFAULT_WINDOW_SIZE = (420, 552)


class Direction(Enum):
    UP = "up"
    DOWN = "down"
    LEFT = "left"
    RIGHT = "right"


class Lulu2048Window(DraggableDialogMixin, QWidget):
    finished = Signal()

    def __init__(
        self,
        *,
        play_area: QRect | None = None,
        record_path: Path | None = None,
        seed: int | None = None,
    ):
        super().__init__()
        self.init_drag_support()
        self.record_path = record_path or resource_path("config", "lulu_2048_records.json")
        self._play_area = QRect(play_area) if play_area else None
        self._rng = random.Random(seed)
        self.board = self._empty_board()
        self.score = 0
        self.high_score = self._load_high_score()
        self.won = False
        self.results_visible = False
        self._closed_signal_emitted = False

        self.setWindowTitle("2048噜")
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)

        self._minimize_button = QPushButton("\u2014", self)
        self._minimize_button.setObjectName("lulu2048TitleButton")
        self._minimize_button.setToolTip("最小化到任务栏")
        self._minimize_button.clicked.connect(lambda: self.showMinimized())
        self._window_close_button = QPushButton("\u00d7", self)
        self._window_close_button.setObjectName("lulu2048TitleButton")
        self._window_close_button.setToolTip("关闭游戏")
        self._window_close_button.clicked.connect(self.close)
        self._style_title_button(self._minimize_button)
        self._style_title_button(self._window_close_button)

        self._restart_button = QPushButton("重新开始", self)
        self._restart_button.setObjectName("lulu2048RestartButton")
        self._restart_button.setToolTip("重新开始本局")
        self._restart_button.clicked.connect(self.restart_game)
        self._style_restart_button(self._restart_button)

        for button in (self._minimize_button, self._window_close_button, self._restart_button):
            button.setFocusPolicy(Qt.NoFocus)
            button.setCursor(Qt.PointingHandCursor)

        self._again_button = QPushButton("再来一局", self)
        self._again_button.clicked.connect(self.restart_game)
        self._close_button = QPushButton("关闭", self)
        self._close_button.clicked.connect(self.close)
        self._style_result_button(self._again_button, primary=True)
        self._style_result_button(self._close_button, primary=False)
        for button in (self._again_button, self._close_button):
            button.setFocusPolicy(Qt.NoFocus)
            button.setCursor(Qt.PointingHandCursor)
        self._set_result_buttons_visible(False)

        if self._play_area:
            self.setGeometry(self._play_area)
        else:
            self.resize(*DEFAULT_WINDOW_SIZE)
        self._position_controls()
        self._position_result_buttons()

    @property
    def max_tile(self) -> int:
        return max(max(row) for row in self.board)

    def restart_game(self) -> None:
        self.board = self._empty_board()
        self.score = 0
        self.won = False
        self.results_visible = False
        self._closed_signal_emitted = False
        self._set_result_buttons_visible(False)
        self._spawn_tile()
        self._spawn_tile()
        self.setFocus()
        self.update()

    def move_tiles(self, direction: Direction, *, spawn_tile: bool = True) -> bool:
        if self.results_visible:
            return False
        original = [row[:] for row in self.board]
        score_gain = 0
        if direction in (Direction.LEFT, Direction.RIGHT):
            new_rows = []
            for row in self.board:
                merged, gain = self._merge_line(row, reverse=direction == Direction.RIGHT)
                new_rows.append(merged)
                score_gain += gain
            self.board = new_rows
        else:
            columns = [[self.board[row][col] for row in range(BOARD_SIZE)] for col in range(BOARD_SIZE)]
            new_columns = []
            for column in columns:
                merged, gain = self._merge_line(column, reverse=direction == Direction.DOWN)
                new_columns.append(merged)
                score_gain += gain
            self.board = [
                [new_columns[col][row] for col in range(BOARD_SIZE)]
                for row in range(BOARD_SIZE)
            ]

        moved = self.board != original
        if not moved:
            if not self._can_move():
                self.finish_game()
            return False

        self.score += score_gain
        if self.max_tile >= 2048:
            self.won = True
        if spawn_tile:
            self._spawn_tile()
        if not self._can_move():
            self.finish_game()
        self.update()
        return True

    def finish_game(self) -> None:
        if self.results_visible:
            return
        self._save_high_score_if_needed()
        self.results_visible = True
        self._set_result_buttons_visible(True)
        self._position_result_buttons()
        self.update()

    def showEvent(self, event):  # noqa: N802 - Qt override
        super().showEvent(event)
        if not self.results_visible and self.board == self._empty_board():
            self.restart_game()

    def resizeEvent(self, event):  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._position_controls()
        self._position_result_buttons()

    def closeEvent(self, event):  # noqa: N802 - Qt override
        if not self._closed_signal_emitted:
            self._closed_signal_emitted = True
            self.finished.emit()
        event.accept()

    def keyPressEvent(self, event: QKeyEvent):  # noqa: N802 - Qt override
        if event.key() == Qt.Key_Escape:
            self.finish_game()
            event.accept()
            return
        direction = self._direction_for_key(event.key())
        if direction:
            self.move_tiles(direction)
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event):  # noqa: N802 - Qt override
        if event.button() == Qt.LeftButton:
            self.setFocus()
            layout = self._layout_metrics()
            header_drag_bottom = layout["card"].top() + 58
            if event.position().y() <= header_drag_bottom:
                super().mousePressEvent(event)
                return
            self._drag_offset = None
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, event):  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        layout = self._layout_metrics()
        self._paint_card(painter, layout)
        self._paint_header(painter, layout)
        self._paint_scores(painter, layout)
        self._paint_board(painter, layout)
        self._paint_footer_text(painter, layout)
        if self.results_visible:
            self._paint_results(painter, layout)

    def _merge_line(self, line: list[int], *, reverse: bool = False) -> tuple[list[int], int]:
        values = [value for value in (reversed(line) if reverse else line) if value]
        merged: list[int] = []
        score_gain = 0
        index = 0
        while index < len(values):
            value = values[index]
            if index + 1 < len(values) and values[index + 1] == value:
                value *= 2
                score_gain += value
                index += 2
            else:
                index += 1
            merged.append(value)
        merged.extend([0] * (BOARD_SIZE - len(merged)))
        if reverse:
            merged.reverse()
        return merged, score_gain

    def _spawn_tile(self) -> bool:
        empty_cells = [
            (row, col)
            for row in range(BOARD_SIZE)
            for col in range(BOARD_SIZE)
            if self.board[row][col] == 0
        ]
        if not empty_cells:
            return False
        row, col = self._rng.choice(empty_cells)
        self.board[row][col] = 4 if self._rng.random() < 0.1 else 2
        return True

    def _can_move(self) -> bool:
        if any(value == 0 for row in self.board for value in row):
            return True
        for row in range(BOARD_SIZE):
            for col in range(BOARD_SIZE):
                value = self.board[row][col]
                if col + 1 < BOARD_SIZE and self.board[row][col + 1] == value:
                    return True
                if row + 1 < BOARD_SIZE and self.board[row + 1][col] == value:
                    return True
        return False

    def _direction_for_key(self, key: int) -> Direction | None:
        return {
            Qt.Key_Up: Direction.UP,
            Qt.Key_W: Direction.UP,
            Qt.Key_Down: Direction.DOWN,
            Qt.Key_S: Direction.DOWN,
            Qt.Key_Left: Direction.LEFT,
            Qt.Key_A: Direction.LEFT,
            Qt.Key_Right: Direction.RIGHT,
            Qt.Key_D: Direction.RIGHT,
        }.get(key)

    def _layout_metrics(self) -> dict[str, Any]:
        rect = self.rect()
        if rect.width() < 240 or rect.height() < 300:
            rect = QRect(0, 0, *DEFAULT_WINDOW_SIZE)
        card = rect.adjusted(8, 8, -8, -8)
        margin = 22 if card.width() >= 390 else 16
        col_w = min(360, max(220, card.width() - margin * 2))
        left = card.left() + (card.width() - col_w) // 2
        top = card.top() + 16
        header_h = 42
        gap_header_score = 12
        score_h = 38
        gap_score_board = 12
        gap_board_footer = 10
        footer_h = 34
        bottom_pad = 12
        available_for_board = card.height() - (
            16 + header_h + gap_header_score + score_h + gap_score_board + gap_board_footer + footer_h + bottom_pad
        )
        board_size = min(col_w, 360, max(180, available_for_board))
        board_left = left + (col_w - board_size) // 2
        score_rect = QRect(left, top + header_h + gap_header_score, col_w, score_h)
        board_rect = QRect(board_left, score_rect.bottom() + 1 + gap_score_board, board_size, board_size)
        footer_rect = QRect(left, board_rect.bottom() + 1 + gap_board_footer, col_w, footer_h)
        return {
            "card": card,
            "left": left,
            "top": top,
            "col_w": col_w,
            "header_h": header_h,
            "score": score_rect,
            "board": board_rect,
            "footer": footer_rect,
        }

    def _result_panel_rect(self) -> QRect:
        card = self._layout_metrics()["card"]
        width = min(300, max(240, card.width() - 44))
        height = min(252, max(210, card.height() - 60))
        panel = QRect(0, 0, width, height)
        panel.moveCenter(card.center())
        return panel

    def _set_result_buttons_visible(self, visible: bool) -> None:
        self._again_button.setVisible(visible)
        self._close_button.setVisible(visible)

    def _position_controls(self) -> None:
        layout = self._layout_metrics()
        left = layout["left"]
        top = layout["top"]
        col_w = layout["col_w"]
        footer = layout["footer"]
        button_size = 28
        self._window_close_button.setGeometry(left + col_w - button_size, top + 7, button_size, button_size)
        self._minimize_button.setGeometry(
            left + col_w - button_size * 2 - 6, top + 7, button_size, button_size
        )
        self._restart_button.setGeometry(footer.left(), footer.top(), 104, 34)
        self._restart_button.raise_()
        self._minimize_button.raise_()
        self._window_close_button.raise_()

    def _position_result_buttons(self) -> None:
        panel = self._result_panel_rect()
        button_w = 110
        button_h = 36
        gap = 12
        total_w = button_w * 2 + gap
        left = panel.center().x() - total_w // 2
        y = panel.bottom() - button_h - 20
        self._again_button.setGeometry(left, y, button_w, button_h)
        self._close_button.setGeometry(left + button_w + gap, y, button_w, button_h)
        self._again_button.raise_()
        self._close_button.raise_()

    def _style_title_button(self, button: QPushButton) -> None:
        button.setFixedSize(28, 28)
        button.setStyleSheet(
            "QPushButton#lulu2048TitleButton {"
            " background: #FFF8E8; color: #6B4A35; border: 1px solid #C9A176;"
            " border-radius: 14px; font-size: 16px; font-weight: 700; padding: 0 0 2px 0;"
            "}"
            "QPushButton#lulu2048TitleButton:hover { background: #F5D39B; border-color: #B07A4F; }"
            "QPushButton#lulu2048TitleButton:pressed { background: #E8D2AE; }"
        )

    def _style_restart_button(self, button: QPushButton) -> None:
        button.setStyleSheet(
            "QPushButton#lulu2048RestartButton {"
            " background: #C78652; color: #FFF8E8; border: 1px solid #8F6346;"
            " border-radius: 12px; font-size: 12px; font-weight: 600; padding: 4px 12px;"
            "}"
            "QPushButton#lulu2048RestartButton:hover { background: #A96B3F; }"
            "QPushButton#lulu2048RestartButton:pressed { background: #8F5A35; }"
        )

    def _style_result_button(self, button: QPushButton, *, primary: bool) -> None:
        if primary:
            button.setStyleSheet(
                "QPushButton { background: #C78652; color: #FFF8E8; border: 1px solid #8F6346; "
                "border-radius: 12px; padding: 6px 16px; font-size: 13px; font-weight: 600; }"
                "QPushButton:hover { background: #A96B3F; }"
                "QPushButton:pressed { background: #8F5A35; }"
            )
        else:
            button.setStyleSheet(
                "QPushButton { background: #FFF8E8; color: #3B271C; border: 1px solid #8F6346; "
                "border-radius: 12px; padding: 6px 16px; font-size: 13px; }"
                "QPushButton:hover { background: #F5D39B; }"
            )

    def _paint_card(self, painter: QPainter, layout: dict[str, Any]) -> None:
        card = layout["card"]
        for spread, alpha in ((4, 14), (2, 20)):
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(59, 39, 28, alpha))
            painter.drawRoundedRect(card.adjusted(-spread, -spread, spread, spread), 22 + spread, 22 + spread)
        gradient = QLinearGradient(card.topLeft(), card.bottomLeft())
        gradient.setColorAt(0.0, QColor("#FFF8E8"))
        gradient.setColorAt(1.0, QColor("#F7E8CE"))
        painter.setPen(QPen(QColor("#8F6346"), 2))
        painter.setBrush(gradient)
        painter.drawRoundedRect(card, 20, 20)

    def _paint_header(self, painter: QPainter, layout: dict[str, Any]) -> None:
        left = layout["left"]
        top = layout["top"]
        col_w = layout["col_w"]
        header_h = layout["header_h"]
        logo = QRect(left, top, header_h, header_h)
        painter.setPen(QPen(QColor("#8F6346"), 1.5))
        painter.setBrush(QColor("#D98A4A"))
        painter.drawRoundedRect(logo, 12, 12)
        painter.setPen(QColor("#FFF8E8"))
        painter.setFont(QFont("Microsoft YaHei UI", 17, QFont.Bold))
        painter.drawText(logo, Qt.AlignCenter, "噜")

        text_left = left + 52
        text_width = max(80, col_w - 52 - 72)
        title_rect = QRect(text_left, top - 3, text_width, 28)
        painter.setPen(QColor("#3B271C"))
        painter.setFont(QFont("Microsoft YaHei UI", 19, QFont.Bold))
        painter.drawText(title_rect, Qt.AlignLeft | Qt.AlignVCenter, "2048噜")

        subtitle_rect = QRect(text_left, top + 22, text_width, 18)
        if self.won and not self.results_visible:
            painter.setPen(QColor("#5BA84B"))
            subtitle = "已合成 2048，继续挑战更高分"
        else:
            painter.setPen(QColor("#8A6A55"))
            subtitle = "合成更大的快乐"
        painter.setFont(QFont("Microsoft YaHei UI", 9))
        painter.drawText(subtitle_rect, Qt.AlignLeft | Qt.AlignVCenter, subtitle)

    def _paint_scores(self, painter: QPainter, layout: dict[str, Any]) -> None:
        score_rect = layout["score"]
        gap = 10
        chip_w = (score_rect.width() - gap) // 2
        chips = (
            (QRect(score_rect.left(), score_rect.top(), chip_w, score_rect.height()), "分数", str(self.score)),
            (
                QRect(score_rect.left() + chip_w + gap, score_rect.top(), chip_w, score_rect.height()),
                "最高纪录",
                str(self.high_score),
            ),
        )
        for chip, label, value in chips:
            painter.setPen(QPen(QColor("#D7B48A"), 1.5))
            painter.setBrush(QColor("#FFFBF2"))
            painter.drawRoundedRect(chip, 14, 14)
            painter.setPen(QColor("#8A6A55"))
            painter.setFont(QFont("Microsoft YaHei UI", 9))
            painter.drawText(chip.adjusted(12, 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, label)
            painter.setPen(QColor("#3B271C"))
            painter.setFont(QFont("Microsoft YaHei UI", 17, QFont.Bold))
            painter.drawText(chip.adjusted(0, 0, -12, 0), Qt.AlignRight | Qt.AlignVCenter, value)

    def _paint_board(self, painter: QPainter, layout: dict[str, Any]) -> None:
        board = layout["board"]
        painter.setPen(QPen(QColor("#8F6346"), 2))
        painter.setBrush(QColor("#C9A176"))
        painter.drawRoundedRect(board, 16, 16)
        padding = 10
        gap = 8
        cell_size = (board.width() - padding * 2 - gap * (BOARD_SIZE - 1)) // BOARD_SIZE
        for row in range(BOARD_SIZE):
            for col in range(BOARD_SIZE):
                x = board.left() + padding + col * (cell_size + gap)
                y = board.top() + padding + row * (cell_size + gap)
                self._paint_tile(painter, QRect(x, y, cell_size, cell_size), self.board[row][col])

    def _paint_tile(self, painter: QPainter, rect: QRect, value: int) -> None:
        painter.setPen(Qt.NoPen)
        painter.setBrush(self._tile_color(value))
        painter.drawRoundedRect(rect, 10, 10)
        if value == 0:
            return
        if value >= 2048:
            painter.setPen(QPen(QColor("#5BA84B"), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect.adjusted(4, 4, -4, -4), 8, 8)
        painter.setPen(QColor("#3B271C") if value < 128 else QColor("#FFF8E8"))
        digits = len(str(value))
        if digits <= 2:
            point_size = 24
        elif digits == 3:
            point_size = 22
        elif digits == 4:
            point_size = 18
        else:
            point_size = 15
        painter.setFont(QFont("Microsoft YaHei UI", point_size, QFont.Bold))
        painter.drawText(rect, Qt.AlignCenter, str(value))

    def _paint_footer_text(self, painter: QPainter, layout: dict[str, Any]) -> None:
        footer = layout["footer"]
        max_rect = QRect(footer.left() + 116, footer.top(), 112, footer.height())
        painter.setPen(QColor("#7B5A45"))
        painter.setFont(QFont("Microsoft YaHei UI", 9))
        painter.drawText(max_rect, Qt.AlignLeft | Qt.AlignVCenter, f"最大方块 {self.max_tile}")
        hint_rect = QRect(footer.right() - 120, footer.top(), 120, footer.height())
        painter.setPen(QColor("#A38772"))
        painter.drawText(hint_rect, Qt.AlignRight | Qt.AlignVCenter, "方向键 / WASD")

    def _paint_results(self, painter: QPainter, layout: dict[str, Any]) -> None:
        card = layout["card"]
        clip_path = QPainterPath()
        clip_path.addRoundedRect(QRectF(card), 20, 20)
        painter.save()
        painter.setClipPath(clip_path)
        painter.fillRect(card, QColor(59, 39, 28, 120))
        painter.restore()

        panel = self._result_panel_rect()
        painter.setPen(QPen(QColor("#8F6346"), 2))
        painter.setBrush(QColor("#FFF4DA"))
        painter.drawRoundedRect(panel, 16, 16)
        painter.setPen(QColor("#3B271C"))
        painter.setFont(QFont("Microsoft YaHei UI", 20, QFont.Bold))
        painter.drawText(panel.adjusted(0, 18, 0, 0), Qt.AlignHCenter | Qt.AlignTop, "2048噜结算")

        rows = (
            ("分数", str(self.score)),
            ("最大方块", str(self.max_tile)),
            ("最高纪录", str(self.high_score)),
        )
        label_font = QFont("Microsoft YaHei UI", 11)
        value_font = QFont("Microsoft YaHei UI", 12, QFont.Bold)
        row_top = panel.top() + 72
        for index, (label, value) in enumerate(rows):
            y = row_top + index * 32
            row_rect = QRect(panel.left() + 44, y, panel.width() - 88, 26)
            painter.setPen(QColor("#8A6A55"))
            painter.setFont(label_font)
            painter.drawText(row_rect, Qt.AlignLeft | Qt.AlignVCenter, label)
            painter.setPen(QColor("#3B271C"))
            painter.setFont(value_font)
            painter.drawText(row_rect, Qt.AlignRight | Qt.AlignVCenter, value)

    def _tile_color(self, value: int) -> QColor:
        colors = {
            0: "#E8CFA8",
            2: "#FFF4DA",
            4: "#F5D39B",
            8: "#E8A05B",
            16: "#D88B47",
            32: "#C9783E",
            64: "#B85D35",
            128: "#A96B3F",
            256: "#9B5E38",
            512: "#8C5232",
            1024: "#7B4D32",
            2048: "#5BA84B",
        }
        return QColor(colors.get(value, "#4D3B2D"))

    def _load_high_score(self) -> int:
        try:
            if not self.record_path.exists():
                return 0
            data: Any = json.loads(self.record_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return 0
        if not isinstance(data, dict):
            return 0
        try:
            return max(0, int(data.get("high_score", 0)))
        except (TypeError, ValueError):
            return 0

    def _save_high_score_if_needed(self) -> None:
        if self.score <= self.high_score:
            return
        self.high_score = self.score
        self.record_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"high_score": self.high_score}
        self.record_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    def _empty_board(self) -> list[list[int]]:
        return [[0 for _ in range(BOARD_SIZE)] for _ in range(BOARD_SIZE)]
