"""局域网互动的界面桥接：定时收事件、弹同意窗、串门窗口与菜单。"""
from __future__ import annotations

import queue
import re
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu

from . import __version__
from .draw_guess import (
    DrawBoardDialog,
    DrawGuessDialog,
    DrawRevealConsentDialog,
    DrawTargetsDialog,
    random_draw_words,
)
from .idiom_chain import (
    decode_sync_message,
    encode_invite,
    new_room_id,
    parse_invite,
)
from .idiom_chain_dialog import IdiomChainDialog, IdiomChainTargetsDialog
from .lan_dialogs import LanConsentDialog, LanMessageDialog, LanMoodDialog, LanNameDialog
from .lan_guest import LanGuestWindow
from .lan_protocol import (
    LAN_PRANKS,
    LAN_TREATS,
    MAX_CHARACTER_TRANSFER_BYTES,
    PRANK_DURATION_SECONDS,
    clean_draw_word,
    clean_mood,
    clean_name,
    decode_draw_payload,
    version_key,
)
from .lan_service import IncomingRequest, LanOutcome, LanPeer, LanService
from .lan_store import LanIdentity, LanStore
from .menu_style import apply_lulu_menu_style
from .paths import user_characters_dir


PEER_STATUS_TEXT = {
    "online": "在线",
    "focus": "专注中",
    "rest": "休息中",
}
LAN_BUBBLE_DURATION_MS = 10000
POKE_BUBBLE_DURATION_MS = 7000
CAT_TOY_BUBBLE_DURATION_MS = 8000
TREAT_BUBBLE_DURATION_MS = 10000
PRANK_DURATION_MS = int(PRANK_DURATION_SECONDS * 1000)
REMIND_BUBBLE_DURATION_MS = 10000
# 提醒更新走所有版本都支持的 message 动作，旧版客户端也能直接收到并显示；
# 新版识别这个前缀后给出带版本号对比的更具体提示。
REMIND_UPDATE_PREFIX = "【更新提醒】"
REMIND_UPDATE_TEXT = f"{REMIND_UPDATE_PREFIX}我这边是 v{__version__}，右键「检查更新」升级一下吧～"
REMIND_VERSION_PATTERN = re.compile(r"v(\d+(?:\.\d+)+)")
DRAW_GUESS_RESULT_PREFIX = "【你画我猜】"
DRAW_GUESS_RESULT_PATTERN = re.compile(r"^(猜对啦|没猜出来)：(.+)$")
# 猜测者点「揭晓答案」后需经出题方确认：请求 / 同意 / 拒绝都走普通消息，旧版至少能看到文字。
DRAW_GUESS_REVEAL_REQUEST_PREFIX = f"{DRAW_GUESS_RESULT_PREFIX}请求揭晓："
DRAW_GUESS_REVEAL_ACCEPT_PREFIX = f"{DRAW_GUESS_RESULT_PREFIX}同意揭晓："
DRAW_GUESS_REVEAL_DECLINE_PREFIX = f"{DRAW_GUESS_RESULT_PREFIX}拒绝揭晓："
AUTO_ACCEPT_ACTIONS = frozenset(
    {"poke", "message", "cat_toy", "treat", "prank", "draw_guess", "remind_update", "idiom_sync"}
)
OUTCOME_TEXT = {
    "poke": "已戳了戳「{name}」",
    "cat_toy": "已用逗噜棒逗了逗「{name}」",
    "treat": "已投喂「{name}」{detail}",
    "prank": "已对「{name}」恶作剧：{detail}",
    "draw_guess": "已把画作发给「{name}」，等 TA 来猜～",
    "remind_update": "已提醒「{name}」更新版本",
    "message": "消息已发给「{name}」",
    "visit": "「{name}」欢迎你的噜噜去串门，已经出发啦～",
    "idiom_chain": "已邀请「{name}」参加成语接龙",
}


class LanController(QObject):
    def __init__(
        self,
        pet_window,
        *,
        store: LanStore | None = None,
        service: LanService | None = None,
        poll_interval_ms: int = 100,
    ):
        super().__init__(pet_window)
        self.pet_window = pet_window
        self.store = store or LanStore()
        self.identity = self.store.load()
        self.service: LanService | None = service
        self._owns_service = service is None
        self._available = False
        self._error = ""
        self._busy = False
        self._guests: list[LanGuestWindow] = []
        self._last_character = ""
        self._last_scale: int | None = None
        self._active_draw_guess = None
        self._active_idiom_chain = None
        self._active_idiom_peers: dict[str, LanPeer] = {}
        self._dismissed_idiom_rooms: set[str] = set()

        if self._owns_service:
            self._start_service()
        else:
            self._available = True
            self._sync_service_character(force=True)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._poll)
        self._timer.start(max(30, int(poll_interval_ms)))

    # ------------------------------------------------------------------ setup
    def _start_service(self) -> bool:
        try:
            service = LanService(self.identity, status_provider=self._current_status)
            service.start()
            self.service = service
            self._available = True
            self._error = ""
            self._sync_service_character(force=True)
            return True
        except OSError as exc:
            self.service = None
            self._available = False
            self._error = str(exc)
            return False

    def _notify(self, text: str) -> None:
        self.pet_window._bubble.show_message(
            text,
            self.pet_window,
            duration_ms=LAN_BUBBLE_DURATION_MS,
            closable=True,
        )

    def retry_start(self) -> None:
        if self._available:
            return
        if self._start_service():
            self._notify("局域网小伙伴服务已启动")
        else:
            self._notify("局域网启动失败，请检查网络或防火墙")

    def _current_status(self) -> str:
        if getattr(self.pet_window, "focus_mode_active", False):
            return "focus"
        if getattr(self.pet_window, "_resting", False):
            return "rest"
        return "online"

    def _current_character(self) -> str:
        try:
            return self.pet_window._character_assets["body"].name
        except (AttributeError, KeyError):
            return "qq_lulu_12.gif"

    def _current_scale_percent(self) -> int:
        try:
            return int(self.pet_window.settings.character_scale_percent)
        except (AttributeError, TypeError, ValueError):
            return 100

    def _current_character_payload(self) -> bytes | None:
        """当前形象是自定义图片时读出字节，让串门时对方也能看到；内置形象不带。"""
        try:
            path = Path(self.pet_window._character_assets["body"])
        except (AttributeError, KeyError, TypeError):
            return None
        try:
            resolved = path.resolve()
            if not resolved.is_file() or not resolved.is_relative_to(user_characters_dir().resolve()):
                return None
            if resolved.stat().st_size > MAX_CHARACTER_TRANSFER_BYTES:
                return None
            return resolved.read_bytes()
        except OSError:
            return None

    def _sync_service_character(self, force: bool = False) -> None:
        if self.service is None:
            return
        name = self._current_character()
        if force or name != self._last_character:
            self._last_character = name
            try:
                self.service.set_character_file(name)
            except Exception:  # noqa: BLE001
                pass
        scale = self._current_scale_percent()
        if force or scale != self._last_scale:
            self._last_scale = scale
            setter = getattr(self.service, "set_character_scale_percent", None)
            if callable(setter):
                try:
                    setter(scale)
                except Exception:  # noqa: BLE001
                    pass

    # ------------------------------------------------------------------ polling
    def _poll(self) -> None:
        if self.service is None:
            return
        self._sync_service_character()
        if self._busy:
            return
        try:
            kind, payload = self.service.events.get_nowait()
        except queue.Empty:
            return
        if kind == "incoming" and isinstance(payload, IncomingRequest):
            self._handle_incoming(payload)
        elif kind == "outcome" and isinstance(payload, LanOutcome):
            self._handle_outcome(payload)

    def _handle_incoming(self, request: IncomingRequest) -> None:
        assert self.service is not None
        if getattr(self.pet_window, "focus_mode_active", False):
            self.service.respond(request.request_id, False, "busy")
            return
        if request.action in AUTO_ACCEPT_ACTIONS:
            # 戳一戳和消息不需要确认，直接收下并在形象上方冒泡。
            self.service.respond(request.request_id, True, "accepted")
            self._apply_incoming(request)
            return
        if request.action == "idiom_chain":
            invite = parse_invite(request.text)
            if invite is None:
                self.service.respond(request.request_id, False, "invalid")
                return
            if self._active_idiom_chain is not None:
                self.service.respond(request.request_id, False, "busy")
                return
        self._busy = True
        try:
            accepted = LanConsentDialog.ask(
                request.peer.name,
                request.action,
                request.text,
                self.pet_window,
            )
        finally:
            self._busy = False
        self.service.respond(request.request_id, accepted, "accepted" if accepted else "rejected")
        if accepted:
            self._apply_incoming(request)

    def _apply_incoming(self, request: IncomingRequest) -> None:
        name = request.peer.name
        if request.action == "poke":
            # 戳一戳：先弹气泡 7 秒，气泡消失后保持当前形象在全屏乱飞约 10 秒。
            self.pet_window.trigger_poked(
                f"「{name}」戳了戳你～",
                bubble_duration_ms=POKE_BUBBLE_DURATION_MS,
                bubble_closable=True,
            )
        elif request.action == "cat_toy":
            # 逗噜棒：对方桌宠保持当前形象和大小，追着红点跑约 8 秒。
            self.pet_window.trigger_cat_toy(
                f"「{name}」拿着逗噜棒逗你玩～",
                bubble_duration_ms=CAT_TOY_BUBBLE_DURATION_MS,
                bubble_closable=True,
            )
        elif request.action == "treat":
            snack = LAN_TREATS.get(request.text, "小零食")
            self.pet_window.trigger_treat(
                f"「{name}」投喂了你一份{snack}～",
                bubble_duration_ms=TREAT_BUBBLE_DURATION_MS,
                bubble_closable=True,
            )
        elif request.action == "prank":
            label = LAN_PRANKS.get(request.text, "恶作剧")
            self.pet_window.trigger_prank(
                request.text,
                f"「{name}」对你恶作剧：{label}（{int(PRANK_DURATION_SECONDS)} 秒后消失）",
                duration_ms=PRANK_DURATION_MS,
                bubble_duration_ms=LAN_BUBBLE_DURATION_MS,
                bubble_closable=True,
            )
        elif request.action == "draw_guess":
            drawing = decode_draw_payload(request.text)
            if drawing is None:
                return
            self._open_draw_guess(request.peer, name, drawing)
        elif request.action == "idiom_chain":
            invite = parse_invite(request.text)
            if invite is not None:
                self._open_idiom_chain_guest(request.peer, name, invite)
        elif request.action == "idiom_sync":
            self._handle_idiom_sync(request.peer, request.text)
        elif request.action == "remind_update":
            self._show_update_reminder(name, request.text)
        elif request.action == "message":
            if request.text.startswith(DRAW_GUESS_REVEAL_REQUEST_PREFIX):
                answer = clean_draw_word(request.text[len(DRAW_GUESS_REVEAL_REQUEST_PREFIX):])
                if answer:
                    self._confirm_draw_reveal(request.peer, name, answer)
            elif request.text.startswith(DRAW_GUESS_REVEAL_ACCEPT_PREFIX):
                self._handle_draw_reveal_reply(request.peer.peer_id, True)
            elif request.text.startswith(DRAW_GUESS_REVEAL_DECLINE_PREFIX):
                self._handle_draw_reveal_reply(request.peer.peer_id, False)
            elif request.text.startswith(REMIND_UPDATE_PREFIX):
                match = REMIND_VERSION_PATTERN.search(request.text)
                self._show_update_reminder(name, match.group(1) if match else "")
            elif request.text.startswith(DRAW_GUESS_RESULT_PREFIX):
                match = DRAW_GUESS_RESULT_PATTERN.match(request.text[len(DRAW_GUESS_RESULT_PREFIX):])
                if match and match.group(2):
                    status, answer = match.group(1), match.group(2)
                    if status == "猜对啦":
                        self.pet_window.trigger_treat(
                            f"「{name}」猜对啦！答案是「{answer}」～",
                            bubble_duration_ms=LAN_BUBBLE_DURATION_MS,
                            bubble_closable=True,
                        )
                    else:
                        self._notify(f"「{name}」没猜出来，答案是「{answer}」～")
                else:
                    self._notify(f"「{name}」对你说：{request.text}")
            else:
                self._notify(f"「{name}」对你说：{request.text}")
        elif request.action == "visit":
            self._notify(f"「{name}」的噜噜来串门啦～")
            self._spawn_guest(request.peer, request.character_data)

    def _confirm_draw_reveal(self, peer: LanPeer, name: str, answer: str) -> None:
        """出题方收到揭晓请求：弹确认窗，同意才把答案公布给猜测者。"""
        accepted = False
        self._busy = True
        try:
            accepted = DrawRevealConsentDialog.ask(name, answer, self.pet_window)
        finally:
            self._busy = False
        prefix = DRAW_GUESS_REVEAL_ACCEPT_PREFIX if accepted else DRAW_GUESS_REVEAL_DECLINE_PREFIX
        self._send_async(peer, "message", f"{prefix}{answer}", detail="draw_guess_reveal_reply")
        if accepted:
            self._notify(f"已同意公布「{answer}」的答案～")
        else:
            self._notify(f"已让「{name}」继续猜～")

    def _handle_draw_reveal_reply(self, peer_id: str, agreed: bool) -> None:
        dialog = self._active_draw_guess
        if dialog is None:
            return
        peer = getattr(dialog, "_lan_peer", None)
        if peer is None or peer.peer_id != peer_id:
            return
        if getattr(dialog, "is_awaiting_reveal", False):
            dialog.on_reveal_reply(agreed)

    def _open_draw_guess(self, peer: LanPeer, name: str, drawing: dict) -> None:
        """非模态打开猜词窗，避免阻塞事件循环：等待出题方确认揭晓时还要继续收消息。"""
        previous = self._active_draw_guess
        if previous is not None:
            self._active_draw_guess = None
            try:
                previous.reject()
            except RuntimeError:
                pass

        def request_reveal(answer_text: str) -> None:
            # 揭晓答案需出题方确认：先用普通消息发请求，等对方同意/拒绝后再结束作答。
            self._send_async(
                peer,
                "message",
                f"{DRAW_GUESS_REVEAL_REQUEST_PREFIX}{answer_text}",
                detail="draw_guess_reveal_request",
            )

        dialog = DrawGuessDialog(name, drawing, self.pet_window, on_reveal_request=request_reveal)
        dialog.setModal(False)
        dialog._lan_peer = peer
        dialog._lan_peer_name = name
        dialog.finished.connect(lambda _code=0, d=dialog: self._finish_draw_guess(d))
        self._active_draw_guess = dialog
        dialog.show()

    def _finish_draw_guess(self, dialog) -> None:
        if self._active_draw_guess is dialog:
            self._active_draw_guess = None
        peer = getattr(dialog, "_lan_peer", None)
        solved, answer, _choice = dialog.result()
        dialog.deleteLater()
        if peer is None:
            return
        if solved:
            self.pet_window.trigger_treat(
                f"猜对啦！答案是「{answer}」～",
                bubble_duration_ms=LAN_BUBBLE_DURATION_MS,
                bubble_closable=True,
            )
        else:
            self._notify(f"答案是「{answer}」～")
        result_text = (
            f"{DRAW_GUESS_RESULT_PREFIX}猜对啦：{answer}"
            if solved
            else f"{DRAW_GUESS_RESULT_PREFIX}没猜出来：{answer}"
        )
        self._send_async(peer, "message", result_text, detail="draw_guess_result")

    def _show_update_reminder(self, name: str, peer_version: str) -> None:
        """收到小伙伴的更新提醒：按双方版本号给出更具体的提示。"""
        local = __version__
        peer_key = version_key(peer_version)
        local_key = version_key(local)
        if not peer_key:
            text = f"「{name}」提醒你更新版本，右键「检查更新」即可～"
        elif peer_key > local_key:
            text = (
                f"「{name}」提醒你更新版本：对方 v{peer_version}，你 v{local}，"
                "右键「检查更新」即可～"
            )
        else:
            text = f"「{name}」提醒你更新版本，你的 v{local} 已不低于对方的 v{peer_version}～"
        self._notify(text)

    def _handle_outcome(self, outcome: LanOutcome) -> None:
        name = outcome.peer_name
        detail = outcome.detail or ""
        if outcome.action == "idiom_sync":
            # 对局状态同步不冒泡提示，避免每一手都刷屏。
            return
        if outcome.action == "idiom_chain":
            dialog = self._active_idiom_chain
            if (
                dialog is not None
                and getattr(dialog, "role", "") == "host"
                and outcome.peer_id
            ):
                dialog.handle_invite_outcome(outcome.peer_id, outcome.accepted, outcome.reason)
            return
        if outcome.accepted:
            if outcome.action == "message" and outcome.detail in (
                "draw_guess_result",
                "draw_guess_reveal_reply",
            ):
                # 猜词结果/揭晓回复已经有专门的气泡，不再叠加「消息已发给」提示。
                return
            if outcome.action == "treat":
                detail = LAN_TREATS.get(detail, "小零食")
            elif outcome.action == "prank":
                detail = LAN_PRANKS.get(detail, "恶作剧")
            outcome_action = (
                "remind_update"
                if outcome.action == "message" and detail == "remind_update"
                else outcome.action
            )
            text = OUTCOME_TEXT.get(outcome_action, "已送达").format(name=name, detail=detail)
        elif outcome.reason in ("bad_response", "invalid"):
            # 对端旧版不认识这个动作，会直接断开连接。
            text = f"「{name}」的版本较旧，还不支持这个互动，提醒 TA 更新一下吧"
        elif outcome.reason == "busy":
            text = f"「{name}」正在专注，晚一点再找 TA 吧"
        elif outcome.reason == "rejected":
            text = f"「{name}」拒绝了这次互动"
        elif outcome.reason == "timeout":
            text = f"「{name}」没有回应"
        elif outcome.reason == "rate_limited":
            if outcome.action == "poke":
                text = f"戳得太快啦，「{name}」需要缓一缓"
            else:
                text = f"操作太快啦，「{name}」需要缓一缓"
        elif outcome.reason == "shutdown":
            text = "局域网服务已停止"
        else:
            text = f"「{name}」好像不在线了"
        self._notify(text)

    # ------------------------------------------------------------------ guest visit
    def _spawn_guest(self, peer: LanPeer, character_data: bytes = b"") -> None:
        side = "left" if len(self._guests) % 2 == 0 else "right"
        guest = LanGuestWindow(
            peer.name,
            peer.character_file,
            start_side=side,
            scale_percent=peer.character_scale_percent,
            character_data=character_data,
        )
        guest.visitFinished.connect(lambda g=guest: self._release_guest(g))
        self._guests.append(guest)
        guest.show()
        self._remove_native_artifacts(guest)

    def _release_guest(self, guest: LanGuestWindow) -> None:
        if guest in self._guests:
            self._guests.remove(guest)
        guest.deleteLater()

    @staticmethod
    def _remove_native_artifacts(widget) -> None:
        try:
            from .native_window import remove_windows_frame_artifacts

            remove_windows_frame_artifacts(int(widget.winId()))
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------------ outgoing actions
    def peers(self) -> list[LanPeer]:
        if self.service is None:
            return []
        try:
            return list(self.service.peers())
        except Exception:  # noqa: BLE001
            return []

    def refresh(self) -> None:
        announce = getattr(self.service, "announce", None)
        if callable(announce):
            announce()

    def poke(self, peer: LanPeer) -> None:
        self._send_async(peer, "poke", "")

    def cat_toy(self, peer: LanPeer) -> None:
        self._send_async(peer, "cat_toy", "")

    def treat(self, peer: LanPeer, snack: str = "milk_tea") -> None:
        self._send_async(peer, "treat", snack)

    def prank(self, peer: LanPeer, kind: str = "sunglasses") -> None:
        self._send_async(peer, "prank", kind)

    def draw_guess(self, peer: LanPeer) -> None:
        """弹出画板让本地作画（系统随机出题或自己出题），画完把谜底与笔迹一起发给好友。"""
        answer, options = random_draw_words()
        payload = DrawBoardDialog.get_drawing(answer, options, self.pet_window)
        if payload:
            drawing = decode_draw_payload(payload)
            detail = drawing["answer"] if drawing else answer
            self._send_async(peer, "draw_guess", payload, detail=detail)

    def draw_guess_multi(self) -> None:
        """让多位在线小伙伴一起猜同一幅画：先勾选对象，画完同一份载荷发给每个人。"""
        peers = self.peers()
        if not peers:
            self._notify("附近暂无小伙伴，等 TA 们来了再出题吧～")
            return
        targets = DrawTargetsDialog.ask(peers, self.pet_window)
        if not targets:
            return
        answer, options = random_draw_words()
        payload = DrawBoardDialog.get_drawing(answer, options, self.pet_window)
        if not payload:
            return
        drawing = decode_draw_payload(payload)
        detail = drawing["answer"] if drawing else answer
        for target in targets:
            self._send_async(target, "draw_guess", payload, detail=detail)

    def idiom_chain_multi(self) -> None:
        """发起多人成语接龙：邀请多位在线小伙伴，房主本地权威计分和同步回合。"""
        if self._active_idiom_chain is not None:
            self._notify("已经有一个成语接龙房间在进行中啦～")
            return
        peers = self.peers()
        if not peers:
            self._notify("附近暂无小伙伴，等 TA 们来了再开局吧～")
            return
        choice = IdiomChainTargetsDialog.ask(peers, self.pet_window)
        if not choice:
            return
        targets, mode, seconds = choice
        if not targets:
            return
        room_id = new_room_id()
        dialog = IdiomChainDialog(
            role="host",
            local_id=self.identity.peer_id,
            local_name=self.identity.display_name,
            room_id=room_id,
            mode=mode,
            turn_seconds=seconds,
            parent=self.pet_window,
        )
        dialog.setModal(False)
        self._active_idiom_chain = dialog
        self._active_idiom_peers = {peer.peer_id: peer for peer in targets}
        dialog.sync_requested.connect(self._send_idiom_sync)
        dialog.finished.connect(lambda _code=0, d=dialog: self._finish_idiom_chain(d))
        for peer in targets:
            dialog.add_invite_target(peer.peer_id, peer.name)
        dialog.show()
        self._remove_native_artifacts(dialog)
        payload = encode_invite(room_id, mode, seconds)
        for peer in targets:
            self._send_async(peer, "idiom_chain", payload, detail="")

    def _send_idiom_sync(self, peer_id: str, payload: str) -> None:
        peer = self._active_idiom_peers.get(peer_id)
        if peer is None and self.service is not None:
            for candidate in self.peers():
                if candidate.peer_id == peer_id:
                    peer = candidate
                    break
        if peer is None:
            return
        self._send_async(peer, "idiom_sync", payload, detail="idiom_sync")

    def _open_idiom_chain_guest(self, host_peer: LanPeer, name: str, invite: dict) -> None:
        if invite["room"] in self._dismissed_idiom_rooms:
            self._dismissed_idiom_rooms.discard(invite["room"])
            self._notify(f"「{name}」已经解散了这局成语接龙，邀请已失效")
            return
        previous = self._active_idiom_chain
        if previous is not None:
            return
        dialog = IdiomChainDialog(
            role="guest",
            local_id=self.identity.peer_id,
            local_name=self.identity.display_name,
            room_id=invite["room"],
            mode=invite["mode"],
            turn_seconds=invite["sec"],
            host_id=host_peer.peer_id,
            host_name=name,
            parent=self.pet_window,
        )
        dialog.setModal(False)
        self._active_idiom_chain = dialog
        self._active_idiom_peers = {host_peer.peer_id: host_peer}
        dialog.sync_requested.connect(self._send_idiom_sync)
        dialog.finished.connect(lambda _code=0, d=dialog: self._finish_idiom_chain(d))
        dialog.show()
        self._remove_native_artifacts(dialog)
        self._notify(f"已加入「{name}」的成语接龙房间，等房主开始～")

    def _handle_idiom_sync(self, peer: LanPeer, text: str) -> None:
        dialog = self._active_idiom_chain
        payload = decode_sync_message(text)
        if payload is None:
            return
        if dialog is None:
            if payload.get("kind") == "cancel":
                # 房主在邀请还没被点同意前就解散了房间：先记下，稍后同意邀请时直接拒绝打开房间。
                room = payload.get("room")
                if isinstance(room, str) and room:
                    self._dismissed_idiom_rooms.add(room)
                    if len(self._dismissed_idiom_rooms) > 64:
                        self._dismissed_idiom_rooms.clear()
            return
        if getattr(dialog, "role", "") == "guest":
            if peer.peer_id == dialog.host_id:
                dialog.handle_sync_message(payload)
        elif peer.peer_id in self._active_idiom_peers:
            dialog.handle_guest_message(peer.peer_id, payload)

    def _finish_idiom_chain(self, dialog) -> None:
        if self._active_idiom_chain is dialog:
            self._active_idiom_chain = None
            self._active_idiom_peers = {}
        try:
            dialog.deleteLater()
        except RuntimeError:
            pass

    def remind_update(self, peer: LanPeer) -> None:
        # 用旧版也原生支持的 message 动作发送，确保对方无需更新即可收到提醒。
        self._send_async(peer, "message", REMIND_UPDATE_TEXT, detail="remind_update")

    def invite_visit(self, peer: LanPeer) -> None:
        # 出发前同步一次当前形象；自定义形象把图片字节一起带给对方。
        self._sync_service_character(force=True)
        self._send_async(peer, "visit", "", character_data=self._current_character_payload())

    def send_message(self, peer: LanPeer) -> None:
        text = LanMessageDialog.get_text(peer.name, self.pet_window)
        if text:
            self._send_async(peer, "message", text)

    def _send_async(
        self,
        peer: LanPeer,
        action: str,
        text: str,
        character_data: bytes | None = None,
        detail: str | None = None,
    ) -> None:
        if self.service is None:
            return
        service = self.service
        outcome_detail = text if detail is None else detail

        def worker() -> None:
            try:
                accepted, reason = service.send_request(
                    peer, action, text, character_data=character_data
                )
            except Exception:  # noqa: BLE001
                accepted, reason = False, "unreachable"
            outcome = LanOutcome(
                action=action,
                peer_name=peer.name,
                accepted=bool(accepted),
                reason=str(reason or ""),
                detail=outcome_detail,
                peer_id=peer.peer_id,
            )
            service.events.put(("outcome", outcome))

        threading.Thread(target=worker, name="lulu-lan-send", daemon=True).start()

    def edit_display_name(self) -> None:
        name = LanNameDialog.get_name(self.identity.display_name, self.pet_window)
        name = clean_name(name, "") if name else ""
        if not name or name == self.identity.display_name:
            return
        self.identity = LanIdentity(
            peer_id=self.identity.peer_id,
            display_name=name,
            mood=self.identity.mood,
        )
        try:
            self.store.save(self.identity)
        except OSError:
            pass
        if self.service is not None:
            self.service.set_identity(self.identity)
        self._notify(f"小伙伴以后会看到你叫「{name}」")

    def edit_mood(self) -> None:
        mood = LanMoodDialog.get_mood(self.identity.mood, self.pet_window)
        if mood is None:
            return
        mood = clean_mood(mood)
        if mood == self.identity.mood:
            return
        self.identity = LanIdentity(
            peer_id=self.identity.peer_id,
            display_name=self.identity.display_name,
            mood=mood,
        )
        try:
            self.store.save(self.identity)
        except OSError:
            pass
        if self.service is not None:
            self.service.set_identity(self.identity)
            announce = getattr(self.service, "announce", None)
            if callable(announce):
                try:
                    announce()
                except Exception:  # noqa: BLE001
                    pass
        if mood:
            self._notify(f"小伙伴以后会看到你的心情：{mood}")
        else:
            self._notify("已清除心情签名")

    # ------------------------------------------------------------------ menu
    def add_menu(self, menu: QMenu) -> QMenu:
        lan_menu = apply_lulu_menu_style(QMenu("局域网小伙伴", menu))
        if not self._available:
            blocked = QAction("局域网不可用（可尝试重试）", lan_menu)
            blocked.setEnabled(False)
            lan_menu.addAction(blocked)
            lan_menu.addAction("重试启动", self.retry_start)
        else:
            peers = self.peers()
            if not peers:
                empty = QAction("附近暂无小伙伴（同一 Wi-Fi 会自动出现）", lan_menu)
                empty.setEnabled(False)
                lan_menu.addAction(empty)
            else:
                for peer in peers:
                    status_text = PEER_STATUS_TEXT.get(peer.status, "在线")
                    mood_suffix = f" · {peer.mood}" if peer.mood else ""
                    peer_menu = apply_lulu_menu_style(
                        QMenu(f"{peer.name}（{status_text}{mood_suffix}）", lan_menu)
                    )
                    poke = QAction("戳一戳", peer_menu)
                    poke.triggered.connect(lambda checked=False, p=peer: self.poke(p))
                    peer_menu.addAction(poke)
                    cat_toy = QAction("逗噜棒", peer_menu)
                    cat_toy.triggered.connect(lambda checked=False, p=peer: self.cat_toy(p))
                    peer_menu.addAction(cat_toy)
                    draw_guess = QAction("你画我猜", peer_menu)
                    draw_guess.triggered.connect(lambda checked=False, p=peer: self.draw_guess(p))
                    peer_menu.addAction(draw_guess)
                    treat_menu = apply_lulu_menu_style(QMenu("投喂", peer_menu))
                    for snack, snack_label in LAN_TREATS.items():
                        snack_action = QAction(snack_label, treat_menu)
                        snack_action.triggered.connect(
                            lambda checked=False, p=peer, s=snack: self.treat(p, s)
                        )
                        treat_menu.addAction(snack_action)
                    peer_menu.addMenu(treat_menu)
                    prank_menu = apply_lulu_menu_style(QMenu("恶作剧", peer_menu))
                    for kind, prank_label in LAN_PRANKS.items():
                        prank_action = QAction(prank_label, prank_menu)
                        prank_action.triggered.connect(
                            lambda checked=False, p=peer, k=kind: self.prank(p, k)
                        )
                        prank_menu.addAction(prank_action)
                    peer_menu.addMenu(prank_menu)
                    message = QAction("发消息…", peer_menu)
                    message.triggered.connect(lambda checked=False, p=peer: self.send_message(p))
                    peer_menu.addAction(message)
                    visit = QAction("过去串门", peer_menu)
                    visit.triggered.connect(lambda checked=False, p=peer: self.invite_visit(p))
                    peer_menu.addAction(visit)
                    remind = QAction("提醒更新", peer_menu)
                    remind.triggered.connect(lambda checked=False, p=peer: self.remind_update(p))
                    peer_menu.addAction(remind)
                    lan_menu.addMenu(peer_menu)
                multi_draw = QAction("你画我猜（多人）", lan_menu)
                multi_draw.triggered.connect(lambda checked=False: self.draw_guess_multi())
                lan_menu.addAction(multi_draw)
                idiom_chain = QAction("成语接龙（多人）", lan_menu)
                idiom_chain.triggered.connect(lambda checked=False: self.idiom_chain_multi())
                lan_menu.addAction(idiom_chain)
            lan_menu.addSeparator()
            lan_menu.addAction("刷新小伙伴", self.refresh)
        lan_menu.addAction(f"我的昵称：{self.identity.display_name}…", self.edit_display_name)
        lan_menu.addAction(f"我的心情：{self.identity.mood or '未设置'}…", self.edit_mood)
        menu.addMenu(lan_menu)
        return lan_menu

    def stop(self) -> None:
        self._timer.stop()
        idiom_dialog = self._active_idiom_chain
        self._active_idiom_chain = None
        self._active_idiom_peers = {}
        if idiom_dialog is not None:
            try:
                idiom_dialog._timer.stop()
                idiom_dialog.deleteLater()
            except Exception:  # noqa: BLE001
                pass
        for guest in list(self._guests):
            try:
                guest.close()
            except Exception:  # noqa: BLE001
                pass
        self._guests.clear()
        if self.service is not None:
            try:
                self.service.stop()
            except Exception:  # noqa: BLE001
                pass
