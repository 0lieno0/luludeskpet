"""局域网互动的界面桥接：定时收事件、弹同意窗、串门窗口与菜单。"""
from __future__ import annotations

import queue
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu

from .lan_dialogs import LanConsentDialog, LanMessageDialog, LanNameDialog
from .lan_guest import LanGuestWindow
from .lan_protocol import MAX_CHARACTER_TRANSFER_BYTES, clean_name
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
AUTO_ACCEPT_ACTIONS = frozenset({"poke", "message", "cat_toy"})
OUTCOME_TEXT = {
    "poke": "已戳了戳「{name}」",
    "cat_toy": "已用逗噜棒逗了逗「{name}」",
    "message": "消息已发给「{name}」",
    "visit": "「{name}」欢迎你的噜噜去串门，已经出发啦～",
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
        elif request.action == "message":
            self._notify(f"「{name}」对你说：{request.text}")
        elif request.action == "visit":
            self._notify(f"「{name}」的噜噜来串门啦～")
            self._spawn_guest(request.peer, request.character_data)

    def _handle_outcome(self, outcome: LanOutcome) -> None:
        name = outcome.peer_name
        if outcome.accepted:
            text = OUTCOME_TEXT.get(outcome.action, "已送达").format(name=name)
        elif outcome.reason == "busy":
            text = f"「{name}」正在专注，晚一点再找 TA 吧"
        elif outcome.reason == "rejected":
            text = f"「{name}」拒绝了这次互动"
        elif outcome.reason == "timeout":
            text = f"「{name}」没有回应"
        elif outcome.reason == "rate_limited":
            text = f"戳得太快啦，「{name}」需要缓一缓"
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

    def invite_visit(self, peer: LanPeer) -> None:
        # 出发前同步一次当前形象；自定义形象把图片字节一起带给对方。
        self._sync_service_character(force=True)
        self._send_async(peer, "visit", "", character_data=self._current_character_payload())

    def send_message(self, peer: LanPeer) -> None:
        text = LanMessageDialog.get_text(peer.name, self.pet_window)
        if text:
            self._send_async(peer, "message", text)

    def _send_async(self, peer: LanPeer, action: str, text: str, character_data: bytes | None = None) -> None:
        if self.service is None:
            return
        service = self.service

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
            )
            service.events.put(("outcome", outcome))

        threading.Thread(target=worker, name="lulu-lan-send", daemon=True).start()

    def edit_display_name(self) -> None:
        name = LanNameDialog.get_name(self.identity.display_name, self.pet_window)
        name = clean_name(name, "") if name else ""
        if not name or name == self.identity.display_name:
            return
        self.identity = LanIdentity(peer_id=self.identity.peer_id, display_name=name)
        try:
            self.store.save(self.identity)
        except OSError:
            pass
        if self.service is not None:
            self.service.set_identity(self.identity)
        self._notify(f"小伙伴以后会看到你叫「{name}」")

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
                    peer_menu = apply_lulu_menu_style(QMenu(f"{peer.name}（{status_text}）", lan_menu))
                    poke = QAction("戳一戳", peer_menu)
                    poke.triggered.connect(lambda checked=False, p=peer: self.poke(p))
                    peer_menu.addAction(poke)
                    cat_toy = QAction("逗噜棒", peer_menu)
                    cat_toy.triggered.connect(lambda checked=False, p=peer: self.cat_toy(p))
                    peer_menu.addAction(cat_toy)
                    message = QAction("发消息…", peer_menu)
                    message.triggered.connect(lambda checked=False, p=peer: self.send_message(p))
                    peer_menu.addAction(message)
                    visit = QAction("过去串门", peer_menu)
                    visit.triggered.connect(lambda checked=False, p=peer: self.invite_visit(p))
                    peer_menu.addAction(visit)
                    lan_menu.addMenu(peer_menu)
            lan_menu.addSeparator()
            lan_menu.addAction("刷新小伙伴", self.refresh)
        lan_menu.addAction(f"我的昵称：{self.identity.display_name}…", self.edit_display_name)
        menu.addMenu(lan_menu)
        return lan_menu

    def stop(self) -> None:
        self._timer.stop()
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
