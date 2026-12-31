"""多人成语接龙界面：选人/模式弹窗、房主房间/对局面板与客人同局面板。"""
from __future__ import annotations

import math
import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .idiom_chain import (
    DEFAULT_HEARTS,
    DEFAULT_MODE,
    DEFAULT_TURN_SECONDS,
    HINTS_PER_GAME,
    MODE_EXACT,
    MODE_HOMOPHONE,
    MODES,
    TURN_SECOND_OPTIONS,
    IdiomGame,
    clean_mode,
    clean_turn_seconds,
    encode_answer,
    encode_cancel,
    encode_invite,
    encode_judge,
    encode_leave,
    encode_sync_state,
    hint_chars,
    lookup_idiom,
    mode_description,
    mode_label,
    new_room_id,
    normalize_answer,
)
from .lan_dialogs import LULU_LAN_DIALOG_STYLE, _LanDialogBase

IDIOM_DIALOG_STYLE = (
    LULU_LAN_DIALOG_STYLE
    + """
QLabel#chainIdiom {
    background-color: #FFF9EC;
    color: #3B271C;
    border: 1px solid #D8B487;
    border-radius: 10px;
    padding: 8px 12px;
    font-size: 26px;
    font-weight: 700;
    letter-spacing: 4px;
}
QLabel#chainTurnLabel {
    color: #5C3A27;
    font-size: 13px;
    font-weight: 700;
}
QLabel#chainEventLabel {
    background-color: #FFF9EC;
    color: #6F4A33;
    border: 1px solid #E6C79E;
    border-radius: 8px;
    padding: 6px 9px;
    font-size: 12px;
}
QLabel#chainInfoLabel {
    color: #6F4A33;
    font-size: 12px;
}
QLabel#chainTimerLabel {
    color: #7B4D32;
    font-size: 14px;
    font-weight: 700;
}
QLabel#chainPlayerText {
    color: #3B271C;
    font-size: 12px;
}
QLabel#chainPlayerMeta {
    color: #6F4A33;
    font-size: 12px;
}
QLabel#chainHintLabel {
    color: #7B4D32;
    font-size: 12px;
}
QPushButton#presetSelected {
    background-color: #7B4D32;
    color: #FFF8E8;
    border: 1px solid #5D3825;
    min-width: 0;
    min-height: 22px;
    padding: 3px 9px;
    font-size: 12px;
    border-radius: 8px;
}
QPushButton#chainJudgeCorrect {
    background-color: #7D9B5A;
    color: #FFF8E8;
    border: 1px solid #5E7940;
    border-radius: 8px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#chainJudgeCorrect:hover { background-color: #6B874C; }
QPushButton#chainJudgeWrong {
    background-color: #C77A5A;
    color: #FFF8E8;
    border: 1px solid #9C5A3E;
    border-radius: 8px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#chainJudgeWrong:hover { background-color: #B3684A; }
"""
)

INVITE_STATUS_TEXT = {
    "waiting": "等待回复…",
    "joined": "已加入",
    "rejected": "拒绝了",
    "timeout": "未回应",
    "unreachable": "未送达",
    "bad_response": "版本较旧",
    "busy": "正在专注",
    "rate_limited": "操作太快",
    "shut_down": "已离开",
    "left": "已离开",
}


class IdiomChainTargetsDialog(_LanDialogBase):
    """发起房间前：选择小伙伴、同音/同字模式与每回合限时。"""

    def __init__(self, peers: list, parent=None):
        super().__init__("成语接龙 · 发起房间", parent, width=356)
        self.peers = list(peers)
        hint = QLabel("选择要邀请的小伙伴（可多选，含你最多 6 人）：", self)
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        self.body.addWidget(hint)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        host = QWidget(scroll)
        host.setObjectName("idiomTargetsHost")
        host.setStyleSheet("QWidget#idiomTargetsHost { background: transparent; }")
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
        scroll.setFixedHeight(min(180, 32 * len(self.peers) + 12))
        self.body.addWidget(scroll)

        self.mode_checkbox = QCheckBox("开启同字模式（关闭则同音即可）", self)
        self.mode_checkbox.setChecked(False)
        self.mode_checkbox.setStyleSheet("QCheckBox { color: #3B271C; font-size: 13px; spacing: 8px; }")
        self.mode_checkbox.stateChanged.connect(lambda _state: self._update_mode_hint())
        self.mode_hint = QLabel("", self)
        self.mode_hint.setObjectName("hintLabel")
        self.mode_hint.setWordWrap(True)
        self.body.addWidget(self.mode_checkbox)
        self.body.addWidget(self.mode_hint)

        seconds_row = QHBoxLayout()
        seconds_label = QLabel("每回合限时：", self)
        seconds_label.setObjectName("hintLabel")
        seconds_row.addWidget(seconds_label)
        self.second_buttons: list[QPushButton] = []
        self._selected_seconds = DEFAULT_TURN_SECONDS
        for seconds in TURN_SECOND_OPTIONS:
            button = QPushButton(f"{seconds} 秒", self)
            button.setCursor(Qt.PointingHandCursor)
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, value=seconds: self._select_seconds(value))
            seconds_row.addWidget(button)
            self.second_buttons.append(button)
        seconds_row.addStretch(1)
        self.body.addLayout(seconds_row)
        self._select_seconds(DEFAULT_TURN_SECONDS)
        self._update_mode_hint()

        self.tip_label = QLabel("", self)
        self.tip_label.setObjectName("hintLabel")
        self.tip_label.setStyleSheet("color: #B5483A;")
        self.tip_label.setWordWrap(True)
        self.body.addWidget(self.tip_label)

        self.add_buttons("取消", "发出邀请")
        self.center_on_screen()

    def _update_mode_hint(self) -> None:
        if self.mode_checkbox.isChecked():
            self.mode_hint.setText("当前：同字模式（首字必须和上一成语末字相同）")
        else:
            self.mode_hint.setText("当前：同音模式（首字和上一成语末字读音相同即可）")

    def _select_seconds(self, seconds: int) -> None:
        self._selected_seconds = clean_turn_seconds(seconds)
        for button, value in zip(self.second_buttons, TURN_SECOND_OPTIONS):
            button.setObjectName("presetSelected" if value == self._selected_seconds else "presetButton")
            button.setChecked(value == self._selected_seconds)
            button.style().unpolish(button)
            button.style().polish(button)

    def selected_seconds(self) -> int:
        return self._selected_seconds

    def selected_peers(self) -> list:
        return [peer for peer, box in zip(self.peers, self.checkboxes) if box.isChecked()]

    def selected_mode(self) -> str:
        return MODE_EXACT if self.mode_checkbox.isChecked() else MODE_HOMOPHONE

    def accept(self) -> None:  # noqa: D401 - Qt override
        selected = self.selected_peers()
        if not selected:
            self.tip_label.setText("请至少选择一位在线小伙伴")
            return
        if len(selected) > 5:
            self.tip_label.setText("最多选择 5 位小伙伴（含房主共 6 人）")
            return
        self.tip_label.setText("")
        super().accept()

    @classmethod
    def ask(cls, peers: list, parent=None):
        if not peers:
            return None
        dialog = cls(peers, parent)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return None
            selected = dialog.selected_peers()
            if not selected:
                return None
            return selected, dialog.selected_mode(), dialog.selected_seconds()
        finally:
            dialog.deleteLater()


class IdiomChainDialog(_LanDialogBase):
    """一局成语接龙的面板：房主在本地权威校验并广播状态，客人只负责展示和提交。"""

    sync_requested = Signal(str, str)

    def __init__(
        self,
        *,
        role: str,
        local_id: str,
        local_name: str,
        room_id: str,
        mode: str = DEFAULT_MODE,
        turn_seconds: int = DEFAULT_TURN_SECONDS,
        host_id: str = "",
        host_name: str = "",
        parent=None,
    ):
        if role not in ("host", "guest"):
            raise ValueError("role 必须是 host 或 guest")
        title = "成语接龙 · 我的房间" if role == "host" else "成语接龙 · 房间"
        super().__init__(title, parent, width=420)
        self.setStyleSheet(IDIOM_DIALOG_STYLE)
        self.role = role
        self.local_id = local_id
        self.local_name = local_name
        self.room_id = room_id
        self.mode = clean_mode(mode)
        self.turn_seconds = clean_turn_seconds(turn_seconds)
        self.host_id = local_id if role == "host" else (host_id or "")
        self.host_name = local_name if role == "host" else (host_name or "房主")

        self.game: IdiomGame | None = None
        self.state: dict | None = None
        self._deadline: float | None = None
        self._hints_left = HINTS_PER_GAME
        self._awaiting_host = False
        self._last_turn_no = -1
        self._last_status = ""
        self._remote_closed = False
        self._room_close_notified = False
        self._invites: dict[str, dict] = {}
        self._joined: list[tuple[str, str]] = []
        self._departed: set[str] = set()
        self._shown_turn_no = -1

        self._build_ui()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(250)
        if self.role == "host":
            self._show_host_lobby()
        else:
            self._show_guest_lobby()
        self.center_on_screen()

    # ------------------------------------------------------------------ layout
    def _build_ui(self) -> None:
        meta_row = QHBoxLayout()
        self.meta_label = QLabel("", self)
        self.meta_label.setObjectName("chainInfoLabel")
        self.timer_label = QLabel("--", self)
        self.timer_label.setObjectName("chainTimerLabel")
        meta_row.addWidget(self.meta_label)
        meta_row.addStretch(1)
        meta_row.addWidget(self.timer_label)
        self.body.addLayout(meta_row)

        self.idiom_label = QLabel("成语接龙", self)
        self.idiom_label.setObjectName("chainIdiom")
        self.idiom_label.setAlignment(Qt.AlignCenter)
        self.idiom_label.setWordWrap(True)
        self.body.addWidget(self.idiom_label)

        self.status_label = QLabel("", self)
        self.status_label.setObjectName("chainTurnLabel")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setWordWrap(True)
        self.body.addWidget(self.status_label)

        self.event_label = QLabel("", self)
        self.event_label.setObjectName("chainEventLabel")
        self.event_label.setWordWrap(True)
        self.event_label.setMinimumHeight(34)
        self.body.addWidget(self.event_label)

        self.players_host = QWidget(self)
        self.players_host.setObjectName("chainPlayersHost")
        self.players_layout = QVBoxLayout(self.players_host)
        self.players_layout.setContentsMargins(0, 0, 0, 0)
        self.players_layout.setSpacing(4)
        self.body.addWidget(self.players_host)

        self.chain_label = QLabel("", self)
        self.chain_label.setObjectName("chainInfoLabel")
        self.chain_label.setWordWrap(True)
        self.chain_label.setMaximumHeight(54)
        self.body.addWidget(self.chain_label)

        self.hint_label = QLabel("", self)
        self.hint_label.setObjectName("chainHintLabel")
        self.hint_label.setWordWrap(True)
        self.hint_label.setVisible(False)
        self.body.addWidget(self.hint_label)

        self.input_row = QWidget(self)
        input_layout = QHBoxLayout(self.input_row)
        input_layout.setContentsMargins(0, 0, 0, 0)
        input_layout.setSpacing(8)
        self.input = QLineEdit(self.input_row)
        self.input.setObjectName("lanInput")
        self.input.setMaxLength(16)
        self.input.setPlaceholderText("输入四字成语…")
        self.input.returnPressed.connect(self._submit_local)
        self.submit_button = QPushButton("接龙", self.input_row)
        self.submit_button.setObjectName("primaryButton")
        self.submit_button.setCursor(Qt.PointingHandCursor)
        self.submit_button.clicked.connect(self._submit_local)
        input_layout.addWidget(self.input, 1)
        input_layout.addWidget(self.submit_button)
        self.body.addWidget(self.input_row)

        self.judge_row = QWidget(self)
        judge_layout = QHBoxLayout(self.judge_row)
        judge_layout.setContentsMargins(0, 0, 0, 0)
        judge_layout.setSpacing(8)
        self.judge_correct_button = QPushButton("正确", self.judge_row)
        self.judge_correct_button.setObjectName("chainJudgeCorrect")
        self.judge_correct_button.setCursor(Qt.PointingHandCursor)
        self.judge_correct_button.clicked.connect(lambda: self._send_judge(True))
        self.judge_wrong_button = QPushButton("错误", self.judge_row)
        self.judge_wrong_button.setObjectName("chainJudgeWrong")
        self.judge_wrong_button.setCursor(Qt.PointingHandCursor)
        self.judge_wrong_button.clicked.connect(lambda: self._send_judge(False))
        judge_layout.addWidget(self.judge_correct_button)
        judge_layout.addWidget(self.judge_wrong_button)
        judge_layout.addStretch(1)
        self.judge_row.setVisible(False)
        self.body.addWidget(self.judge_row)

        self.tool_row = QWidget(self)
        tool_layout = QHBoxLayout(self.tool_row)
        tool_layout.setContentsMargins(0, 0, 0, 0)
        tool_layout.setSpacing(8)
        self.hint_button = QPushButton(f"提示（剩 {HINTS_PER_GAME} 次）", self.tool_row)
        self.hint_button.setObjectName("secondaryButton")
        self.hint_button.setCursor(Qt.PointingHandCursor)
        self.hint_button.clicked.connect(self._use_hint)
        self.start_button = QPushButton("开始游戏", self.tool_row)
        self.start_button.setObjectName("primaryButton")
        self.start_button.setCursor(Qt.PointingHandCursor)
        self.start_button.clicked.connect(self._start_game)
        self.end_button = QPushButton("解散房间", self.tool_row)
        self.end_button.setObjectName("secondaryButton")
        self.end_button.setCursor(Qt.PointingHandCursor)
        self.end_button.clicked.connect(self._on_end_button)
        self.replay_button = QPushButton("再来一局", self.tool_row)
        self.replay_button.setObjectName("primaryButton")
        self.replay_button.setCursor(Qt.PointingHandCursor)
        self.replay_button.clicked.connect(self._replay)
        tool_layout.addWidget(self.hint_button)
        tool_layout.addWidget(self.start_button)
        tool_layout.addWidget(self.end_button)
        tool_layout.addStretch(1)
        tool_layout.addWidget(self.replay_button)
        self.body.addWidget(self.tool_row)

    def _clear_players(self) -> None:
        while self.players_layout.count():
            item = self.players_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _make_row(self, current: bool = False) -> tuple[QWidget, QHBoxLayout]:
        row = QWidget(self.players_host)
        row.setObjectName("chainPlayerRow")
        if current:
            row.setStyleSheet(
                "QWidget#chainPlayerRow { background-color: #FFE8B8; "
                "border: 2px solid #C78652; border-radius: 8px; }"
            )
        else:
            row.setStyleSheet(
                "QWidget#chainPlayerRow { background-color: #FFF9EC; "
                "border: 1px solid #E6C79E; border-radius: 8px; }"
            )
        layout = QHBoxLayout(row)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(8)
        return row, layout

    def _tag_name(self, name: str, peer_id: str) -> str:
        tags = []
        if peer_id == self.host_id:
            tags.append("房主")
        if peer_id == self.local_id:
            tags.append("我")
        return name + (f"（{'·'.join(tags)}）" if tags else "")

    def _render_lobby_rows(self) -> None:
        self._clear_players()
        if self.role == "host":
            entries = [
                (self.local_id, self.local_name, "房主·我", "joined"),
            ]
            for peer_id, info in self._invites.items():
                entries.append((peer_id, info["name"], "", info["status"]))
        else:
            entries = [
                (self.host_id, self.host_name, "房主", "joined"),
                (self.local_id, self.local_name, "我", "joined"),
            ]
        for peer_id, name, tag, status in entries:
            row, layout = self._make_row(False)
            tags = "·".join(part for part in (tag, "我" if peer_id == self.local_id and "我" not in tag else "") if part)
            name_text = name + (f"（{tags}）" if tags else "")
            name_label = QLabel(name_text, row)
            name_label.setObjectName("chainPlayerText")
            status_label = QLabel(INVITE_STATUS_TEXT.get(status, status), row)
            status_label.setObjectName("chainPlayerMeta")
            layout.addWidget(name_label, 1)
            layout.addWidget(status_label)
            self.players_layout.addWidget(row)

    def _show_host_lobby(self) -> None:
        self.state = None
        self._shown_turn_no = -1
        self.meta_label.setText(f"{mode_label(self.mode)} · 每回合 {self.turn_seconds} 秒 · 等待邀请回复")
        self.timer_label.setText("--")
        self.idiom_label.setText("成语接龙")
        self.status_label.setText("等待小伙伴接受邀请…")
        self.event_label.setText("接受邀请的小伙伴会出现在这里，至少 1 人接受即可开始。")
        self.chain_label.setText("")
        self.hint_label.setVisible(False)
        self.input_row.setVisible(False)
        self.judge_row.setVisible(False)
        self.hint_button.setVisible(False)
        self.start_button.setVisible(True)
        self.start_button.setEnabled(bool(self._joined))
        self.end_button.setVisible(True)
        self.end_button.setText("解散房间")
        self.replay_button.setVisible(False)
        self._render_lobby_rows()

    def _show_guest_lobby(self) -> None:
        self.state = None
        self._shown_turn_no = -1
        self.meta_label.setText(f"{mode_label(self.mode)} · 每回合 {self.turn_seconds} 秒")
        self.timer_label.setText("--")
        self.idiom_label.setText("成语接龙")
        self.status_label.setText(f"已加入「{self.host_name}」的房间，等待房主开始…")
        self.event_label.setText("房主开始后会自动同步题目和倒计时")
        self.chain_label.setText("")
        self.hint_label.setVisible(False)
        self.input_row.setVisible(False)
        self.judge_row.setVisible(False)
        self.start_button.setVisible(False)
        self.hint_button.setVisible(False)
        self.end_button.setVisible(False)
        self.replay_button.setVisible(False)
        self._render_lobby_rows()

    # ------------------------------------------------------------------ host lobby
    def add_invite_target(self, peer_id: str, name: str) -> None:
        self._invites[peer_id] = {"name": name or "小伙伴", "status": "waiting"}
        if self.role == "host" and self.game is None:
            self._show_host_lobby()

    def _render_lobby_after_invite_change(self) -> None:
        if self.role != "host" or self.game is not None:
            return
        joined_count = len(self._joined)
        if joined_count:
            self.status_label.setText(f"{joined_count} 位小伙伴已加入，可以开始游戏啦～")
        else:
            self.status_label.setText("等待小伙伴接受邀请…")
        self.start_button.setEnabled(joined_count >= 1)
        self._render_lobby_rows()

    def handle_invite_outcome(self, peer_id: str, accepted: bool, reason: str = "") -> None:
        info = self._invites.get(peer_id)
        if info is None:
            return
        if self.game is not None:
            # 房间已经开局后才同意邀请的人：礼貌取消，避免对方一直停在等待界面。
            if accepted:
                self.sync_requested.emit(peer_id, encode_cancel(self.room_id))
                info["status"] = "shut_down"
            return
        if accepted:
            info["status"] = "joined"
            if all(pid != peer_id for pid, _name in self._joined):
                self._joined.append((peer_id, info["name"]))
        else:
            info["status"] = reason if reason in INVITE_STATUS_TEXT else "rejected"
        self._render_lobby_after_invite_change()

    # ------------------------------------------------------------------ host actions
    def _start_game(self) -> None:
        if self.role != "host" or self.game is not None:
            return
        participants = [(self.local_id, self.local_name)] + list(self._joined)
        if len(participants) < 2:
            self.status_label.setText("至少需要 1 位小伙伴接受邀请才能开始哦")
            return
        self.game = IdiomGame.start(
            self.room_id,
            self.local_id,
            participants,
            mode=self.mode,
            turn_seconds=self.turn_seconds,
        )
        self._hints_left = HINTS_PER_GAME
        self._deadline = time.monotonic() + self.game.turn_seconds
        self._awaiting_host = False
        self._last_status = "playing"
        self.hint_label.setText("")
        self.input.clear()
        self._refresh_ui()
        self._broadcast_state()

    def _reset_deadline(self) -> None:
        if self.game is not None and self.game.status == "playing":
            self._deadline = time.monotonic() + self.game.turn_seconds
        else:
            self._deadline = None

    def _broadcast_state(self) -> None:
        if self.role != "host" or self.game is None:
            return
        payload = encode_sync_state(self.game)
        for peer_id, _name in self._joined:
            if peer_id in self._departed:
                continue
            self.sync_requested.emit(peer_id, payload)

    def handle_guest_message(self, peer_id: str, payload: dict) -> None:
        if self.role != "host" or not isinstance(payload, dict):
            return
        if payload.get("room") != self.room_id:
            return
        kind = payload.get("kind")
        if kind == "leave":
            if self.game is None:
                self._joined = [(pid, name) for pid, name in self._joined if pid != peer_id]
                if peer_id in self._invites:
                    self._invites[peer_id]["status"] = "left"
                self._render_lobby_after_invite_change()
                return
            self._departed.add(peer_id)
            result = self.game.player_leave(peer_id)
            if result.get("handled"):
                self._reset_deadline()
                self._refresh_ui()
                self._broadcast_state()
        elif kind == "answer":
            if self.game is None or self.game.status != "playing":
                return
            self.game.submit(peer_id, payload.get("text", ""))
            self._reset_deadline()
            self._refresh_ui()
            self._broadcast_state()
        elif kind == "judge":
            if self.game is None or self.game.status != "playing":
                return
            result = self.game.judge(peer_id, payload.get("correct") is True)
            if result.get("handled"):
                self._reset_deadline()
                self._refresh_ui()
                self._broadcast_state()

    def _on_end_button(self) -> None:
        if self.role != "host":
            return
        if self.game is None:
            self.reject()
            return
        result = self.game.host_end()
        if result.get("handled"):
            self._deadline = None
            self._refresh_ui()
            self._broadcast_state()

    def _replay(self) -> None:
        if self.role != "host" or self.game is None or self.game.status != "ended":
            return
        participants = [
            (p.peer_id, p.name)
            for p in self.game.players
            if p.peer_id not in self._departed and not p.left
        ]
        if len(participants) < 2:
            self.replay_button.setEnabled(False)
            self.status_label.setText("人数不足 2 人，无法再来一局")
            return
        old_mode = self.game.mode
        old_seconds = self.game.turn_seconds
        self.game = IdiomGame.start(
            self.room_id,
            self.local_id,
            participants,
            mode=old_mode,
            turn_seconds=old_seconds,
        )
        self._hints_left = HINTS_PER_GAME
        self.hint_label.setText("")
        self._deadline = time.monotonic() + self.game.turn_seconds
        self._last_status = "playing"
        self.input.clear()
        self._refresh_ui()
        self._broadcast_state()

    def _submit_local(self) -> None:
        if self.state is None or self.state.get("status") != "playing":
            return
        if isinstance(self.state.get("pending"), dict) and self.state.get("pending"):
            return
        players = self.state.get("players", [])
        turn = self.state.get("turn", 0)
        if not isinstance(turn, int) or not (0 <= turn < len(players)):
            return
        if players[turn].get("id") != self.local_id:
            return
        answer = normalize_answer(self.input.text())
        if not answer:
            self.event_label.setText("先输入一个四字成语吧～")
            return
        if len(answer) != 4 or not all("\u4e00" <= ch <= "\u9fff" for ch in answer):
            self.event_label.setText("请输入四字成语（4 个汉字）")
            return
        if self.role == "host":
            if self.game is None or self.game.status != "playing":
                return
            result = self.game.submit(self.local_id, answer)
            if result.get("counted"):
                self.input.clear()
                self._reset_deadline()
                self._refresh_ui()
                self._broadcast_state()
            else:
                self.event_label.setText(result.get("message", "还没轮到你接龙哦"))
            return
        if self._awaiting_host:
            return
        self._awaiting_host = True
        self.input.clear()
        self.input.setEnabled(False)
        self.submit_button.setEnabled(False)
        self.status_label.setText("已提交，等待房主同步…")
        self.sync_requested.emit(self.host_id, encode_answer(self.room_id, answer))

    def _send_judge(self, correct: bool) -> None:
        if self.state is None or self.state.get("status") != "playing":
            return
        pending = self.state.get("pending")
        if not isinstance(pending, dict) or pending.get("judge_id") != self.local_id:
            return
        if self.role == "host":
            if self.game is None or self.game.status != "playing":
                return
            result = self.game.judge(self.local_id, correct)
            if result.get("handled"):
                self._reset_deadline()
                self._refresh_ui()
                self._broadcast_state()
            else:
                self.event_label.setText(result.get("message", "现在无法判断哦"))
            return
        if self._awaiting_host:
            return
        self._awaiting_host = True
        self.judge_correct_button.setEnabled(False)
        self.judge_wrong_button.setEnabled(False)
        self.status_label.setText("已判断，等待房主同步…")
        self.sync_requested.emit(self.host_id, encode_judge(self.room_id, correct))

    def _use_hint(self) -> None:
        if self.state is None or self.state.get("status") != "playing":
            return
        players = self.state.get("players", [])
        turn = self.state.get("turn", 0)
        if not isinstance(turn, int) or not (0 <= turn < len(players)):
            return
        if players[turn].get("id") != self.local_id:
            self.event_label.setText("轮到你接龙时才能用提示哦")
            return
        if self._hints_left <= 0:
            self.hint_label.setText("本局提示次数用完啦")
            self.hint_button.setEnabled(False)
            return
        chars = hint_chars(
            self.state.get("idiom", ""),
            self.state.get("used", []),
            self.state.get("mode", DEFAULT_MODE),
        )
        if not chars:
            last_char = (self.state.get("idiom") or "")[-1:]
            self.hint_label.setText(
                f"词库里暂无可用提示，请按末字「{last_char or '？'}」自由接龙"
            )
            self.hint_label.setVisible(True)
            return
        self._hints_left -= 1
        self.hint_label.setText(
            "可接的开头字：" + "、".join(chars) + f"（还剩 {self._hints_left} 次提示）"
        )
        self.hint_label.setVisible(True)
        self.hint_button.setText(f"提示（剩 {self._hints_left} 次）")
        if self._hints_left <= 0:
            self.hint_button.setEnabled(False)

    # ------------------------------------------------------------------ guest sync
    def handle_sync_message(self, payload: dict) -> None:
        if self.role != "guest" or not isinstance(payload, dict):
            return
        kind = payload.get("kind")
        if kind == "cancel":
            if payload.get("room") == self.room_id:
                self._close_remote()
            return
        if kind == "state" and payload.get("room") == self.room_id:
            self._apply_remote_state(payload)

    def _apply_remote_state(self, state: dict) -> None:
        old_status = self._last_status
        old_turn_no = self._last_turn_no
        self.state = state
        self.mode = clean_mode(state.get("mode"))
        self.turn_seconds = clean_turn_seconds(state.get("seconds"))
        if state.get("status") == "playing":
            turn_no = state.get("turn_no", 0)
            if old_status != "playing" or turn_no < old_turn_no:
                self._hints_left = HINTS_PER_GAME
                self.hint_label.setText("")
                self.hint_label.setVisible(False)
                self.input.clear()
            elif turn_no != old_turn_no:
                self.hint_label.setText("")
                self.hint_label.setVisible(False)
                self.input.clear()
            self._awaiting_host = False
            self._deadline = time.monotonic() + self.turn_seconds
            self._last_turn_no = turn_no
            self._last_status = "playing"
        else:
            self._deadline = None
            self._last_status = "ended"
        self._refresh_ui()

    # ------------------------------------------------------------------ rendering
    def _current_state(self) -> dict | None:
        if self.role == "host":
            if self.game is None:
                return None
            self.state = self.game.to_state_dict()
        return self.state

    def _refresh_ui(self) -> None:
        state = self._current_state()
        if state is None:
            if self.role == "host":
                self._show_host_lobby()
            else:
                self._show_guest_lobby()
            return
        self.mode = clean_mode(state.get("mode"))
        self.turn_seconds = clean_turn_seconds(state.get("seconds"))
        timer_prefix = f"{mode_label(self.mode)} · 每回合 {self.turn_seconds} 秒"
        players = state.get("players", [])
        turn = state.get("turn", 0)
        status = state.get("status")
        is_playing = status == "playing"
        current_player = players[turn] if is_playing and isinstance(turn, int) and 0 <= turn < len(players) else None
        local_turn = bool(current_player and current_player.get("id") == self.local_id)

        if is_playing:
            turn_no = state.get("turn_no", 0)
            if self.role == "host" and turn_no != self._shown_turn_no:
                self._shown_turn_no = turn_no
                self.hint_label.setText("")
                self.hint_label.setVisible(False)
                self.input.clear()
            pending = state.get("pending")
            is_judging = isinstance(pending, dict) and bool(pending)
            self.meta_label.setText(timer_prefix)
            self.chain_label.setText(self._chain_text(state))
            self._render_game_players(state)
            self.start_button.setVisible(False)
            self.end_button.setVisible(self.role == "host")
            self.end_button.setText("结束本局")
            self.replay_button.setVisible(False)
            if is_judging:
                judge_id = pending.get("judge_id", "")
                local_is_judge = judge_id == self.local_id
                word = pending.get("word", "") or "—"
                submitter_name = pending.get("name") or "小伙伴"
                judge_name = pending.get("judge_name") or "小伙伴"
                previous_word = state.get("idiom", "") or "—"
                entry = lookup_idiom(state.get("idiom", ""))
                last_char = state.get("idiom", "")[-1] if state.get("idiom") else "？"
                if self.mode == MODE_EXACT:
                    rule = f"同字模式：首字须为「{last_char}」"
                else:
                    pinyin = entry.last_pinyin if entry else ""
                    rule = f"同音模式：首字需与「{last_char}」同音或同字" + (
                        f"（{pinyin}）" if pinyin else ""
                    )
                self.idiom_label.setText(word)
                if local_is_judge and not self._awaiting_host:
                    self.status_label.setText(f"请你判断「{submitter_name}」的答案是否正确")
                    self.event_label.setText(
                        f"「{submitter_name}」提交「{word}」，接在「{previous_word}」后（{rule}）"
                    )
                elif local_is_judge:
                    self.status_label.setText("已判断，等待房主同步…")
                    self.event_label.setText(f"你已判断「{submitter_name}」提交的「{word}」")
                else:
                    self.status_label.setText(f"等待「{judge_name}」判断「{submitter_name}」的答案…")
                    self.event_label.setText(
                        f"「{submitter_name}」提交「{word}」，接在「{previous_word}」后，"
                        f"等待「{judge_name}」判断（{rule}）"
                    )
                self.input_row.setVisible(False)
                self.judge_row.setVisible(local_is_judge)
                can_judge = local_is_judge and not self._awaiting_host
                self.judge_correct_button.setEnabled(can_judge)
                self.judge_wrong_button.setEnabled(can_judge)
                self.hint_button.setVisible(True)
                self.hint_button.setEnabled(False)
                self._update_timer_label()
                return
            self.judge_row.setVisible(False)
            entry = lookup_idiom(state.get("idiom", ""))
            last_char = state.get("idiom", "")[-1] if state.get("idiom") else "？"
            if self.mode == MODE_EXACT:
                prompt = f"用「{last_char}」字开头接龙"
            else:
                pinyin = entry.last_pinyin if entry else ""
                prompt = f"用和「{last_char}」同音的字开头接龙" + (f"（{pinyin}）" if pinyin else "")
            self.idiom_label.setText(state.get("idiom") or "—")
            if local_turn:
                self.status_label.setText(f"轮到你啦！{prompt}")
            elif current_player is not None:
                self.status_label.setText(f"等待「{current_player.get('name', '小伙伴')}」接龙：{prompt}")
            self.event_label.setText(state.get("event", ""))
            self.input_row.setVisible(True)
            can_input = local_turn and not (self.role == "guest" and self._awaiting_host)
            self.input.setEnabled(can_input)
            self.submit_button.setEnabled(can_input)
            if self.role == "guest" and self._awaiting_host:
                self.input.setPlaceholderText("已提交，等待房主同步…")
            elif local_turn:
                self.input.setPlaceholderText("输入四字成语，按回车提交")
            else:
                self.input.setPlaceholderText("等待其他玩家接龙…")
            self.hint_button.setVisible(True)
            self.hint_button.setEnabled(local_turn and self._hints_left > 0)
            self.hint_button.setText(f"提示（剩 {self._hints_left} 次）")
            self._update_timer_label()
        else:
            self._shown_turn_no = -1
            winner_id = state.get("winner", "")
            winner = next((p for p in players if p.get("id") == winner_id), None)
            reason_text = "只剩一人存活" if state.get("end_reason") == "last_alive" else "房主结束了本局"
            self.meta_label.setText(timer_prefix)
            self.timer_label.setText("已结束")
            self.idiom_label.setText("本局结算")
            if winner is not None:
                self.status_label.setText(f"🏆 冠军：{winner.get('name', '小伙伴')}（{reason_text}）")
            else:
                self.status_label.setText(f"本局结束（{reason_text}）")
            self.event_label.setText(state.get("event", ""))
            self.chain_label.setText(self._chain_text(state))
            self._render_game_players(state)
            self.hint_label.setVisible(False)
            self.input_row.setVisible(False)
            self.judge_row.setVisible(False)
            self.hint_button.setVisible(False)
            self.start_button.setVisible(False)
            self.end_button.setVisible(False)
            if self.role == "host":
                remaining = [
                    p for p in players if p.get("id") not in self._departed and not p.get("left")
                ]
                self.replay_button.setVisible(True)
                self.replay_button.setEnabled(len(remaining) >= 2)

    def _chain_text(self, state: dict) -> str:
        chain = state.get("chain", [])
        if not chain:
            return ""
        words = [entry.get("word", "") for entry in chain[-8:]]
        return "接龙：" + " → ".join(words)

    def _sorted_players(self, state: dict) -> list[dict]:
        players = state.get("players", [])
        indexed = list(enumerate(players))
        if state.get("status") == "ended":
            winner = state.get("winner", "")

            def key(item):
                index, p = item
                return (
                    -int(p.get("score", 0)),
                    -int(p.get("hearts", 0)),
                    0 if p.get("alive") and not p.get("left") else 1,
                    index,
                )

            ordered = [p for _i, p in sorted(indexed, key=key)]
            if winner:
                ordered.sort(key=lambda p: 0 if p.get("id") == winner else 1)
            return ordered
        turn = state.get("turn", 0)
        if isinstance(turn, int) and 0 <= turn < len(players):
            rotated = indexed[turn:] + indexed[:turn]
            return [player for _index, player in rotated]
        return list(players)

    def _render_game_players(self, state: dict) -> None:
        self._clear_players()
        ended = state.get("status") == "ended"
        current = None
        players = state.get("players", [])
        turn = state.get("turn", 0)
        if not ended and isinstance(turn, int) and 0 <= turn < len(players):
            current = players[turn].get("id")
        for rank, player in enumerate(self._sorted_players(state), start=1):
            peer_id = player.get("id", "")
            row, layout = self._make_row(peer_id == current)
            name_label = QLabel(
                (f"{rank}. " if ended else "") + self._tag_name(player.get("name", "小伙伴"), peer_id),
                row,
            )
            name_label.setObjectName("chainPlayerText")
            row.setToolTip(
                f"最高连击 {int(player.get('max_combo', 0))} · 答对 {int(player.get('correct', 0))} 题"
            )
            hearts = int(player.get("hearts", 0))
            hearts = max(0, min(DEFAULT_HEARTS, hearts))
            if player.get("left"):
                state_text = "已退出"
            elif not player.get("alive"):
                state_text = "出局"
            else:
                state_text = "♥" * hearts + "♡" * (DEFAULT_HEARTS - hearts)
            state_label = QLabel(state_text, row)
            state_label.setObjectName("chainPlayerMeta")
            score_label = QLabel(f"{int(player.get('score', 0))} 分", row)
            score_label.setObjectName("chainPlayerMeta")
            layout.addWidget(name_label, 1)
            layout.addWidget(state_label)
            layout.addWidget(score_label)
            self.players_layout.addWidget(row)

    # ------------------------------------------------------------------ timer / close
    def _update_timer_label(self) -> None:
        state = self.state
        if state is None or state.get("status") != "playing" or self._deadline is None:
            return
        remaining = max(0, math.ceil(self._deadline - time.monotonic()))
        self.timer_label.setText(f"⏱ {remaining} 秒")
        if self.role == "guest" and remaining <= 0:
            self.status_label.setText("时间到了，等待房主判定…")

    def _tick(self) -> None:
        state = self.state
        if state is None or state.get("status") != "playing":
            return
        self._update_timer_label()
        if self.role != "host" or self.game is None or self.game.status != "playing":
            return
        if self._deadline is not None and time.monotonic() >= self._deadline:
            result = self.game.handle_timeout()
            if result.get("handled"):
                self._reset_deadline()
                self._refresh_ui()
                self._broadcast_state()

    def _close_remote(self) -> None:
        self._remote_closed = True
        super().reject()

    def reject(self) -> None:  # noqa: D401 - Qt override
        if not self._remote_closed and not self._room_close_notified:
            self._room_close_notified = True
            if self.role == "host":
                payload = encode_cancel(self.room_id)
                # 包括仍在等待回复的邀请对象：提前发取消，对方稍后同意也会直接失效。
                for peer_id in self._invites:
                    self.sync_requested.emit(peer_id, payload)
            elif self.role == "guest":
                self.sync_requested.emit(self.host_id, encode_leave(self.room_id))
        self._timer.stop()
        super().reject()
