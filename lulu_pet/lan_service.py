"""局域网发现与点对点请求服务（纯标准库，不依赖 Qt，方便测试）。"""
from __future__ import annotations

import hashlib
import queue
import socket
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable, Iterable

from .lan_protocol import (
    CONSENT_TIMEOUT_SECONDS,
    DEFAULT_DISCOVERY_PORT,
    MAX_CHARACTER_TRANSFER_BYTES,
    MAX_DATAGRAM_BYTES,
    MAX_LINE_BYTES,
    PROMPT_RATE_LIMIT,
    PROMPT_RATE_WINDOW_SECONDS,
    REQUEST_TIMEOUT_SECONDS,
    build_beacon,
    build_request,
    build_response,
    clean_action,
    clean_request_text,
    clean_scale_percent,
    decode_json_line,
    encode_line,
    new_request_id,
    parse_beacon,
    parse_request,
    parse_response,
)
from .lan_store import LanIdentity
from .models import DEFAULT_CHARACTER_SCALE_PERCENT


@dataclass(frozen=True)
class LanPeer:
    peer_id: str
    name: str
    host: str
    tcp_port: int
    character_file: str
    status: str
    last_seen: float
    character_scale_percent: int = DEFAULT_CHARACTER_SCALE_PERCENT
    mood: str = ""


@dataclass(frozen=True)
class IncomingRequest:
    request_id: str
    peer: LanPeer
    action: str
    text: str
    character_data: bytes = b""


@dataclass(frozen=True)
class LanOutcome:
    action: str
    peer_name: str
    accepted: bool
    reason: str
    detail: str = ""
    peer_id: str = ""


class _PendingResponse:
    def __init__(self) -> None:
        self.event = threading.Event()
        self.accepted = False
        self.reason = "timeout"


class LanService:
    def __init__(
        self,
        identity: LanIdentity,
        *,
        bind_host: str = "0.0.0.0",
        discovery_port: int = DEFAULT_DISCOVERY_PORT,
        tcp_port: int = 0,
        beacon_targets: Iterable[tuple[str, int]] | None = None,
        beacon_interval: float = 2.0,
        peer_timeout: float = 8.0,
        consent_timeout: float = CONSENT_TIMEOUT_SECONDS,
        request_timeout: float = REQUEST_TIMEOUT_SECONDS,
        prompt_rate_limit: int = PROMPT_RATE_LIMIT,
        prompt_rate_window: float = PROMPT_RATE_WINDOW_SECONDS,
        status_provider: Callable[[], str] | None = None,
    ) -> None:
        self.identity = identity
        self.bind_host = bind_host
        self.discovery_port = discovery_port
        self.tcp_port = tcp_port
        if beacon_targets is None:
            beacon_targets = [
                ("255.255.255.255", discovery_port),
                ("127.0.0.1", discovery_port),
            ]
        self.beacon_targets = list(beacon_targets)
        self.beacon_interval = max(0.2, float(beacon_interval))
        self.peer_timeout = max(1.0, float(peer_timeout))
        self.consent_timeout = max(0.5, float(consent_timeout))
        self.request_timeout = max(0.5, float(request_timeout))
        self.prompt_rate_limit = max(1, int(prompt_rate_limit))
        self.prompt_rate_window = max(1.0, float(prompt_rate_window))
        self.status_provider = status_provider
        self.status = "online"
        self.character_file = ""
        self.character_scale_percent = DEFAULT_CHARACTER_SCALE_PERCENT

        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self._peers: dict[str, LanPeer] = {}
        self._waiters: dict[str, _PendingResponse] = {}
        self._prompt_history: dict[str, deque[float]] = {}
        self._last_unicast_reply: dict[str, float] = {}
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._udp: socket.socket | None = None
        self._tcp: socket.socket | None = None
        self._threads: list[threading.Thread] = []
        self._started = False

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        if self._started:
            return
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        udp.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        try:
            udp.bind((self.bind_host, self.discovery_port))
        except OSError:
            udp.close()
            raise
        udp.settimeout(0.4)
        self.discovery_port = udp.getsockname()[1]

        tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            tcp.bind((self.bind_host, self.tcp_port))
            tcp.listen(8)
        except OSError:
            tcp.close()
            udp.close()
            raise
        tcp.settimeout(0.4)
        self.tcp_port = tcp.getsockname()[1]
        self._udp = udp
        self._tcp = tcp
        self._started = True
        self._stop.clear()

        self._threads = [
            threading.Thread(target=self._discovery_loop, name="lulu-lan-discovery", daemon=True),
            threading.Thread(target=self._accept_loop, name="lulu-lan-requests", daemon=True),
        ]
        for thread in self._threads:
            thread.start()

    def stop(self) -> None:
        self._stop.set()
        for sock in (self._udp, self._tcp):
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
        with self._lock:
            waiters = list(self._waiters.values())
            self._waiters.clear()
        for waiter in waiters:
            waiter.accepted = False
            waiter.reason = "shutdown"
            waiter.event.set()
        for thread in self._threads:
            if thread.is_alive() and thread is not threading.current_thread():
                thread.join(timeout=1.5)
        self._threads = []
        self._started = False
        self._udp = None
        self._tcp = None

    @property
    def running(self) -> bool:
        return self._started

    # ------------------------------------------------------------------ identity / peers
    def set_identity(self, identity: LanIdentity) -> None:
        with self._lock:
            self.identity = identity

    def set_character_file(self, file_name: str) -> None:
        with self._lock:
            self.character_file = file_name or ""

    def set_character_scale_percent(self, percent: int) -> None:
        with self._lock:
            self.character_scale_percent = clean_scale_percent(percent)

    def peers(self) -> list[LanPeer]:
        now = time.monotonic()
        with self._lock:
            fresh = [peer for peer in self._peers.values() if now - peer.last_seen <= self.peer_timeout]
            fresh.sort(key=lambda peer: (peer.name.lower(), peer.host))
            return fresh

    def _current_status(self) -> str:
        if self.status_provider is not None:
            try:
                return self.status_provider()
            except Exception:  # noqa: BLE001 - 状态回调出错不能拖垮网络线程
                return "online"
        return self.status

    def _beacon_payload(self) -> bytes:
        with self._lock:
            identity = self.identity
            status = self._current_status()
            tcp_port = self.tcp_port
            character_file = self.character_file
            scale_percent = self.character_scale_percent
            mood = getattr(identity, "mood", "")
        beacon = build_beacon(
            identity.peer_id,
            identity.display_name,
            character_file,
            tcp_port,
            status,
            scale_percent,
            mood,
        )
        return encode_line(beacon)

    # ------------------------------------------------------------------ discovery
    def _discovery_loop(self) -> None:
        next_beacon = 0.0
        while not self._stop.is_set():
            now = time.monotonic()
            if now >= next_beacon:
                self._send_beacon_all()
                next_beacon = now + self.beacon_interval
            sock = self._udp
            if sock is None:
                break
            try:
                data, addr = sock.recvfrom(MAX_DATAGRAM_BYTES)
            except socket.timeout:
                self._prune_peers()
                continue
            except OSError:
                break
            self._handle_beacon(data, addr)
        self._prune_peers()

    def announce(self) -> None:
        """Send an immediate beacon without waiting for the next interval."""
        self._send_beacon_all()

    def _send_beacon_all(self) -> None:
        payload = self._beacon_payload()
        sock = self._udp
        if sock is None:
            return
        for host, port in list(self.beacon_targets):
            try:
                sock.sendto(payload, (host, port))
            except OSError:
                continue

    def _send_beacon_to(self, host: str, port: int) -> None:
        sock = self._udp
        if sock is None:
            return
        try:
            sock.sendto(self._beacon_payload(), (host, port))
        except OSError:
            pass

    def _handle_beacon(self, data: bytes, addr: tuple[str, int]) -> None:
        info = parse_beacon(data)
        if info is None:
            return
        with self._lock:
            own_id = self.identity.peer_id
        if info["peer_id"] == own_id:
            return
        now = time.monotonic()
        with self._lock:
            previous = self._peers.get(info["peer_id"])
            peer = LanPeer(
                peer_id=info["peer_id"],
                name=info["name"],
                host=addr[0],
                tcp_port=info["tcp_port"],
                character_file=info["character_file"],
                status=info["status"],
                last_seen=now,
                character_scale_percent=info["scale_percent"],
                mood=info["mood"],
            )
            self._peers[info["peer_id"]] = peer
            last_reply = self._last_unicast_reply.get(info["peer_id"], 0.0)
            should_reply = previous is None or previous.host != peer.host or now - last_reply >= 2.0
            if should_reply:
                self._last_unicast_reply[info["peer_id"]] = now
        if should_reply:
            # 单播回一份自己的信标，广播被路由丢弃时也能靠回礼完成双向发现。
            self._send_beacon_to(addr[0], addr[1])

    def _prune_peers(self) -> None:
        now = time.monotonic()
        with self._lock:
            stale = [peer_id for peer_id, peer in self._peers.items() if now - peer.last_seen > self.peer_timeout]
            for peer_id in stale:
                self._peers.pop(peer_id, None)
                self._last_unicast_reply.pop(peer_id, None)

    # ------------------------------------------------------------------ incoming requests
    def _accept_loop(self) -> None:
        while not self._stop.is_set():
            sock = self._tcp
            if sock is None:
                break
            try:
                conn, addr = sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(
                target=self._handle_connection,
                args=(conn, addr),
                name="lulu-lan-conn",
                daemon=True,
            ).start()

    def _read_line_parts(self, conn: socket.socket) -> tuple[bytes, bytes]:
        """读一行 JSON，返回 (含换行的行, 同一批 recv 里多读到的后续字节)。"""
        chunks = bytearray()
        while True:
            chunk = conn.recv(4096)
            if not chunk:
                break
            chunks.extend(chunk)
            newline = chunks.find(b"\n")
            if newline != -1:
                return bytes(chunks[: newline + 1]), bytes(chunks[newline + 1 :])
            if len(chunks) > MAX_LINE_BYTES:
                return b"", b""
        return bytes(chunks), b""

    def _read_line(self, conn: socket.socket) -> bytes:
        line, _rest = self._read_line_parts(conn)
        return line

    def _read_character_data(self, conn: socket.socket, size: int, initial: bytes) -> bytes | None:
        """读取请求行之后附带的形象图片字节；超时或长度不足返回 None。"""
        if size <= 0 or size > MAX_CHARACTER_TRANSFER_BYTES:
            return None
        try:
            conn.settimeout(max(5.0, min(30.0, size / (256 * 1024))))
        except OSError:
            return None
        buffer = bytearray(initial[:size])
        try:
            while len(buffer) < size:
                chunk = conn.recv(min(65536, size - len(buffer)))
                if not chunk:
                    return None
                buffer.extend(chunk)
        except OSError:
            return None
        return bytes(buffer)

    def _allow_prompt(self, peer_id: str, now: float) -> bool:
        with self._lock:
            history = self._prompt_history.setdefault(peer_id, deque())
            while history and now - history[0] > self.prompt_rate_window:
                history.popleft()
            if len(history) >= self.prompt_rate_limit:
                return False
            history.append(now)
            return True

    def _handle_connection(self, conn: socket.socket, addr: tuple[str, int]) -> None:
        try:
            conn.settimeout(3.0)
            line, leftover = self._read_line_parts(conn)
            request = parse_request(decode_json_line(line)) if line else None
            if request is None:
                return
            character_data = b""
            size = request["character_size"]
            if size:
                raw = self._read_character_data(conn, size, leftover)
                if raw is not None and hashlib.sha256(raw).hexdigest() == request["character_sha256"]:
                    character_data = raw
            request_id = request["request_id"]
            peer_id = request["peer_id"]
            now = time.monotonic()
            # 成语接龙房间状态同步是自动收下的对局消息，回合频繁时不能按普通互动 4 次/30 秒限流。
            if request["action"] != "idiom_sync" and not self._allow_prompt(peer_id, now):
                conn.sendall(encode_line(build_response(request_id, False, "rate_limited")))
                return
            with self._lock:
                known = self._peers.get(peer_id)
            peer = LanPeer(
                peer_id=peer_id,
                name=request["name"],
                host=addr[0],
                tcp_port=known.tcp_port if known else 0,
                character_file=request["character_file"],
                status=known.status if known else "online",
                last_seen=now,
                character_scale_percent=request["scale_percent"],
                mood=known.mood if known else "",
            )
            waiter = _PendingResponse()
            with self._lock:
                self._waiters[request_id] = waiter
            self.events.put(
                (
                    "incoming",
                    IncomingRequest(request_id, peer, request["action"], request["text"], character_data),
                )
            )
            waiter.event.wait(self.consent_timeout)
            with self._lock:
                self._waiters.pop(request_id, None)
            accepted, reason = waiter.accepted, waiter.reason
            if not waiter.event.is_set():
                accepted, reason = False, "timeout"
            try:
                conn.sendall(encode_line(build_response(request_id, accepted, reason)))
            except OSError:
                pass
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def respond(self, request_id: str, accepted: bool, reason: str = "") -> None:
        with self._lock:
            waiter = self._waiters.get(request_id)
        if waiter is None:
            return
        waiter.accepted = bool(accepted)
        waiter.reason = reason or ("accepted" if accepted else "rejected")
        waiter.event.set()

    # ------------------------------------------------------------------ outgoing requests
    def send_request(
        self,
        peer: LanPeer,
        action: str,
        text: str = "",
        character_data: bytes | None = None,
    ) -> tuple[bool, str]:
        action = clean_action(action)
        if not action:
            return False, "invalid"
        if not peer.host or not peer.tcp_port:
            return False, "unreachable"
        request_id = new_request_id()
        with self._lock:
            identity = self.identity
            character_file = self.character_file
            scale_percent = self.character_scale_percent
        payload_data = b""
        if action == "visit" and isinstance(character_data, (bytes, bytearray)):
            candidate = bytes(character_data)
            if 0 < len(candidate) <= MAX_CHARACTER_TRANSFER_BYTES:
                payload_data = candidate
        payload = build_request(
            request_id,
            identity.peer_id,
            identity.display_name,
            action,
            clean_request_text(action, text),
            character_file,
            scale_percent,
            len(payload_data),
            hashlib.sha256(payload_data).hexdigest() if payload_data else "",
        )
        try:
            with socket.create_connection((peer.host, peer.tcp_port), timeout=3.0) as conn:
                conn.settimeout(self.request_timeout)
                conn.sendall(encode_line(payload))
                if payload_data:
                    # 给旧版对端一点时间先读完 JSON 行，避免附带字节被合并在同一批 recv 里。
                    time.sleep(0.05)
                    conn.sendall(payload_data)
                line = self._read_line(conn)
        except socket.timeout:
            return False, "timeout"
        except OSError:
            return False, "unreachable"
        response = parse_response(decode_json_line(line)) if line else None
        if response is None or response["request_id"] != request_id:
            return False, "bad_response"
        if response["accepted"]:
            return True, "accepted"
        return False, response["reason"] or "rejected"
