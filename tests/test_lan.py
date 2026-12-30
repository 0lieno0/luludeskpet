import hashlib
import json
import os
import queue
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QDialog, QMenu, QPushButton

from lulu_pet import __version__
from lulu_pet.lan_controller import (
    AUTO_ACCEPT_ACTIONS,
    CAT_TOY_BUBBLE_DURATION_MS,
    DRAW_GUESS_RESULT_PREFIX,
    LAN_BUBBLE_DURATION_MS,
    POKE_BUBBLE_DURATION_MS,
    PRANK_DURATION_MS,
    LanController,
)
import lulu_pet.lan_controller as lan_controller_module
from lulu_pet.lan_dialogs import LanConsentDialog, LanMessageDialog, LanMoodDialog, LanNameDialog
from lulu_pet.draw_guess import (
    DRAW_BRUSH_WIDTHS,
    DRAW_ERASER_INDEX,
    DRAW_PALETTE,
    DRAW_WORD_BANK,
    DrawBoardDialog,
    DrawCanvas,
    DrawGuessDialog,
    DrawTargetsDialog,
    random_draw_words,
)
from lulu_pet.lan_guest import (
    GUEST_DEFAULT_HOLD_MS,
    GUEST_TAG_HEIGHT,
    LanGuestWindow,
    _resolve_guest_gif,
    guest_tag_height,
    guest_window_size,
)
from lulu_pet.lan_protocol import (
    DEFAULT_CHARACTER_FILE,
    DEFAULT_PRANK,
    DEFAULT_TREAT,
    LAN_MAGIC,
    LAN_PRANKS,
    LAN_PROTOCOL_VERSION,
    LAN_TREATS,
    DRAW_BRUSH_DEFAULT_WIDTH,
    DRAW_GUESS_COLORS,
    MAX_DATAGRAM_BYTES,
    MAX_CHARACTER_TRANSFER_BYTES,
    MAX_LINE_BYTES,
    MAX_MESSAGE_LENGTH,
    MAX_MOOD_LENGTH,
    build_beacon,
    build_request,
    build_response,
    clean_character_file,
    clean_character_sha256,
    clean_character_size,
    clean_mood,
    clean_name,
    clean_prank,
    clean_scale_percent,
    clean_text,
    clean_treat,
    clean_version,
    decode_draw_payload,
    decode_json_line,
    encode_draw_payload,
    encode_line,
    clean_request_text,
    MAX_DRAW_GUESS_LENGTH,
    MAX_DRAW_WORD_LENGTH,
    new_peer_id,
    new_request_id,
    parse_beacon,
    parse_request,
    parse_response,
    version_key,
)
from lulu_pet.lan_service import IncomingRequest, LanOutcome, LanPeer, LanService
from lulu_pet.lan_store import LanIdentity, LanStore
from lulu_pet.motion import MotionMode
from lulu_pet.assets import AssetManager
from lulu_pet.controller import PetController
from lulu_pet.pet_window import PetWindow
from lulu_pet.settings import SettingsStore
from tests.test_menus import action_texts, default_settings, submenu_by_text


def wait_until(predicate, timeout: float = 5.0, interval: float = 0.03) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return bool(predicate())


class LanProtocolTests(unittest.TestCase):
    def test_beacon_round_trip_and_validation(self):
        raw = build_beacon("a" * 32, "  小明\n ", "640 (1).gif", 50001, "focus", 180)
        data = encode_line(raw)
        parsed = parse_beacon(data)
        self.assertEqual(
            parsed,
            {
                "peer_id": "a" * 32,
                "name": "小明",
                "mood": "",
                "character_file": "640 (1).gif",
                "scale_percent": 180,
                "tcp_port": 50001,
                "status": "focus",
            },
        )

    def test_beacon_rejects_bad_payloads(self):
        good = build_beacon("a" * 32, "小明", "qq_lulu_12.gif", 50001)
        cases = [
            b"",
            b"not json",
            (b"x" * (MAX_DATAGRAM_BYTES + 1)),
            encode_line(dict(good, magic="other")),
            encode_line(dict(good, v=LAN_PROTOCOL_VERSION + 1)),
            encode_line(dict(good, kind="request")),
            encode_line(dict(good, peer_id="../../etc")),
            encode_line(dict(good, tcp_port=0)),
            encode_line(dict(good, tcp_port="99999")),
        ]
        for data in cases:
            with self.subTest(data=data[:40]):
                self.assertIsNone(parse_beacon(data))

    def test_name_and_text_are_cleaned(self):
        self.assertEqual(clean_name("  小\n明  "), "小 明")
        self.assertEqual(clean_name(""), "噜噜小伙伴")
        self.assertEqual(clean_name("x" * 40), "x" * 16)
        self.assertEqual(clean_text("  你好\x00呀  " + "啊" * 80), ("你好 呀 " + "啊" * 80)[:MAX_MESSAGE_LENGTH].strip())

    def test_character_file_blocks_paths(self):
        for value in ("../evil.gif", "sub/a.gif", "a\\b.gif", "a.exe", "", None, "a..b.gif"):
            with self.subTest(value=value):
                self.assertEqual(clean_character_file(value), "")
        self.assertEqual(clean_character_file("640 (1).gif"), "640 (1).gif")

    def test_request_round_trip_and_message_rules(self):
        raw = build_request("req-" + "1" * 8, "b" * 32, "小红", "message", "  晚上\n好  ")
        parsed = parse_request(raw)
        self.assertEqual(parsed["action"], "message")
        self.assertEqual(parsed["text"], "晚上 好")
        self.assertEqual(parsed["name"], "小红")

        self.assertIsNone(parse_request(build_request("req-12345678", "b" * 32, "小红", "message", "   ")))
        self.assertIsNone(parse_request(build_request("req-12345678", "b" * 32, "小红", "dance", "hi")))
        self.assertIsNone(parse_request(build_request("bad", "b" * 32, "小红", "poke")))
        self.assertIsNone(parse_request(build_request("req-12345678", "坏id", "小红", "poke")))
        self.assertIsNone(parse_request(dict(raw, magic="other")))

        poke = parse_request(build_request("req-12345678", "b" * 32, "小红", "poke", "ignored"))
        self.assertEqual(poke["text"], "")

        cat_toy = parse_request(build_request("req-" + "a" * 8, "b" * 32, "小红", "cat_toy"))
        self.assertEqual(cat_toy["action"], "cat_toy")
        self.assertEqual(cat_toy["text"], "")

    def test_request_carries_and_sanitizes_character_file(self):
        visit = parse_request(
            build_request("req-" + "2" * 8, "b" * 32, "小红", "visit", character_file="640 (1).gif")
        )
        self.assertEqual(visit["character_file"], "640 (1).gif")

        bad = parse_request(
            build_request("req-" + "3" * 8, "b" * 32, "小红", "visit", character_file="../evil.gif")
        )
        self.assertEqual(bad["character_file"], DEFAULT_CHARACTER_FILE)
        missing = parse_request(build_request("req-" + "4" * 8, "b" * 32, "小红", "visit"))
        self.assertEqual(missing["character_file"], DEFAULT_CHARACTER_FILE)

    def test_scale_percent_is_carried_and_sanitized(self):
        visit = parse_request(
            build_request(
                "req-" + "5" * 8,
                "b" * 32,
                "小红",
                "visit",
                character_file="640 (1).gif",
                scale_percent=175,
            )
        )
        self.assertEqual(visit["scale_percent"], 175)

        legacy = parse_request(build_request("req-" + "6" * 8, "b" * 32, "小红", "visit"))
        self.assertEqual(legacy["scale_percent"], 100)

    def test_visit_can_carry_custom_character_transfer_metadata(self):
        data = b"fake-gif-bytes" * 30
        digest = hashlib.sha256(data).hexdigest()
        parsed = parse_request(
            build_request(
                "req-" + "7" * 8,
                "b" * 32,
                "小红",
                "visit",
                character_file="mine.gif",
                character_size=len(data),
                character_sha256=digest,
            )
        )
        self.assertEqual(parsed["character_size"], len(data))
        self.assertEqual(parsed["character_sha256"], digest)

        # 非串门请求不携带形象数据
        poke = parse_request(
            build_request(
                "req-" + "7" * 8,
                "b" * 32,
                "小红",
                "poke",
                character_size=len(data),
                character_sha256=digest,
            )
        )
        self.assertEqual(poke["character_size"], 0)
        self.assertEqual(poke["character_sha256"], "")

        # 旧请求没有新字段时按「不带」处理
        legacy = parse_request(build_request("req-" + "8" * 8, "b" * 32, "小红", "visit"))
        self.assertEqual((legacy["character_size"], legacy["character_sha256"]), (0, ""))

        # 非法大小或摘要会被丢弃
        no_digest = build_request(
            "req-" + "9" * 8, "b" * 32, "小红", "visit", character_size=10, character_sha256="bad"
        )
        self.assertNotIn("character_size", no_digest)
        for bad in (0, -1, MAX_CHARACTER_TRANSFER_BYTES + 1, "big", True, 1.5, None):
            with self.subTest(bad=bad):
                self.assertEqual(clean_character_size(bad), 0)
        self.assertEqual(clean_character_size(len(data)), len(data))
        self.assertEqual(clean_character_sha256("xy"), "")
        self.assertEqual(clean_character_sha256(digest.upper()), digest)

        for raw, expected in (
            (None, 100),
            ("big", 100),
            (True, 100),
            (10, 50),
            (999, 500),
            (140.5, 100),
            ("140", 140),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(clean_scale_percent(raw), expected)

        beacon = parse_beacon(
            encode_line(dict(build_beacon("a" * 32, "小明", "640 (1).gif", 50001), scale_percent=999))
        )
        self.assertEqual(beacon["scale_percent"], 500)

    def test_response_round_trip(self):
        request_id = "req-" + "1" * 8
        accepted = parse_response(build_response(request_id, True, "accepted"))
        self.assertEqual(accepted, {"request_id": request_id, "accepted": True, "reason": "accepted"})
        rejected = parse_response(build_response(request_id, False, "busy"))
        self.assertFalse(rejected["accepted"])
        self.assertEqual(rejected["reason"], "busy")
        self.assertIsNone(parse_response({"kind": "response"}))

    def test_decode_line_rejects_oversized_and_non_object(self):
        self.assertIsNone(decode_json_line(b"x" * (MAX_LINE_BYTES + 1)))
        self.assertIsNone(decode_json_line(b"[1,2,3]"))
        self.assertIsNone(decode_json_line(b"\xff\xfe"))
        self.assertEqual(decode_json_line(b'{"a":1}'), {"a": 1})

    def test_ids(self):
        self.assertRegex(new_peer_id(), r"^[0-9a-f]{32}$")
        self.assertRegex(new_request_id(), r"^[0-9a-f]{32}$")

    def test_mood_signature_round_trip_and_clamping(self):
        self.assertEqual(clean_mood("  摸\n鱼中  "), "摸 鱼中")
        self.assertEqual(clean_mood("噜" * 30), "噜" * MAX_MOOD_LENGTH)
        self.assertEqual(clean_mood(None), "")
        self.assertEqual(clean_mood("   "), "")

        raw = build_beacon("a" * 32, "小明", "qq_lulu_12.gif", 50001, mood="  干饭中 ")
        self.assertEqual(parse_beacon(encode_line(raw))["mood"], "干饭中")
        # 旧版信标不带 mood 字段时按空心情处理
        legacy = {k: v for k, v in raw.items() if k != "mood"}
        self.assertEqual(parse_beacon(encode_line(legacy))["mood"], "")

    def test_treat_prank_and_remind_update_requests(self):
        treat = parse_request(build_request("req-" + "1" * 8, "b" * 32, "小红", "treat", "fish_snack"))
        self.assertEqual((treat["action"], treat["text"]), ("treat", "fish_snack"))
        default_treat = parse_request(build_request("req-" + "2" * 8, "b" * 32, "小红", "treat", "poison"))
        self.assertEqual(default_treat["text"], DEFAULT_TREAT)
        self.assertEqual(clean_treat("cake"), "cake")
        self.assertEqual(clean_treat("poison"), "")

        prank = parse_request(build_request("req-" + "3" * 8, "b" * 32, "小红", "prank", "santa_hat"))
        self.assertEqual((prank["action"], prank["text"]), ("prank", "santa_hat"))
        default_prank = parse_request(build_request("req-" + "4" * 8, "b" * 32, "小红", "prank", "bomb"))
        self.assertEqual(default_prank["text"], DEFAULT_PRANK)
        self.assertEqual(clean_prank("note"), "note")
        self.assertEqual(clean_prank("bomb"), "")
        self.assertIn("milk_tea", LAN_TREATS)
        self.assertIn("sunglasses", LAN_PRANKS)

        remind = parse_request(build_request("req-" + "5" * 8, "b" * 32, "小红", "remind_update", "v1.24"))
        self.assertEqual((remind["action"], remind["text"]), ("remind_update", "1.24"))
        empty_remind = parse_request(build_request("req-" + "6" * 8, "b" * 32, "小红", "remind_update", "bad"))
        self.assertEqual(empty_remind["text"], "")
        self.assertEqual(clean_version(" V1.24 "), "1.24")
        self.assertEqual(clean_version("1.24.0"), "1.24.0")
        for bad in ("", "v", "abc", "1.2.3.4", "9999.0", "1.x", None, 123):
            with self.subTest(bad=bad):
                self.assertEqual(clean_version(bad), "")
        self.assertEqual(version_key("1.24"), (1, 24, 0))
        self.assertEqual(version_key("v1.9"), (1, 9, 0))
        self.assertLess(version_key("1.9"), version_key("1.10"))
        self.assertEqual(version_key("bad"), ())


class LanStoreTests(unittest.TestCase):
    def test_missing_file_creates_stable_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lan.json"
            store = LanStore(path)
            first = store.load()
            self.assertRegex(first.peer_id, r"^[0-9a-f]{32}$")
            self.assertTrue(first.display_name)
            self.assertTrue(path.is_file())

            second = LanStore(path).load()
            self.assertEqual(second.peer_id, first.peer_id)
            self.assertEqual(second.display_name, first.display_name)

    def test_display_name_round_trips_and_is_clamped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lan.json"
            store = LanStore(path)
            identity = LanIdentity(peer_id=new_peer_id(), display_name="  " + "噜" * 30)
            store.save(identity)
            loaded = store.load()
            self.assertEqual(loaded.peer_id, identity.peer_id)
            self.assertEqual(loaded.display_name, "噜" * 16)

    def test_mood_round_trips_and_is_clamped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lan.json"
            store = LanStore(path)
            identity = LanIdentity(peer_id=new_peer_id(), display_name="小红", mood="  " + "摸" * 20)
            store.save(identity)
            loaded = store.load()
            self.assertEqual(loaded.mood, "摸" * MAX_MOOD_LENGTH)
            self.assertEqual(loaded.display_name, "小红")

            # 旧版 lan.json 没有 mood 字段时按未设置处理
            path.write_text(json.dumps({"peer_id": identity.peer_id, "display_name": "小红"}), encoding="utf-8")
            self.assertEqual(LanStore(path).load().mood, "")

    def test_corrupt_file_is_recovered(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lan.json"
            path.write_text("{broken", encoding="utf-8")
            identity = LanStore(path).load()
            self.assertRegex(identity.peer_id, r"^[0-9a-f]{32}$")
            self.assertTrue(path.is_file())
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["peer_id"], identity.peer_id)


class LanServiceLoopbackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.services: list[LanService] = []

    def tearDown(self):
        for service in self.services:
            service.stop()
        self.tmp.cleanup()

    def _service(self, name: str, **kwargs) -> LanService:
        identity = LanIdentity(peer_id=new_peer_id(), display_name=name)
        service = LanService(
            identity,
            bind_host="127.0.0.1",
            discovery_port=0,
            beacon_interval=0.15,
            peer_timeout=4.0,
            consent_timeout=2.0,
            request_timeout=4.0,
            prompt_rate_limit=10,
            **kwargs,
        )
        self.services.append(service)
        return service

    def _start_pair(self) -> tuple[LanService, LanService]:
        alpha = self._service("阿噜")
        alpha.beacon_targets = []
        alpha.set_character_file("640 (1).gif")
        alpha.start()

        beta = self._service("小蓝", beacon_targets=[("127.0.0.1", alpha.discovery_port)])
        beta.start()

        self.assertTrue(wait_until(lambda: alpha.peers() and beta.peers(), timeout=5.0))
        return alpha, beta

    def test_discovery_is_bidirectional_via_unicast_reply(self):
        alpha, beta = self._start_pair()
        alpha_peer = alpha.peers()[0]
        beta_peer = beta.peers()[0]
        self.assertEqual(alpha_peer.name, "小蓝")
        self.assertEqual(beta_peer.name, "阿噜")
        self.assertEqual(alpha_peer.character_file, "qq_lulu_12.gif")
        self.assertEqual(beta_peer.character_file, "640 (1).gif")
        self.assertEqual(beta_peer.tcp_port, alpha.tcp_port)

    def test_beacon_advertises_current_scale_percent(self):
        alpha, beta = self._start_pair()
        alpha.set_character_scale_percent(160)
        self.assertTrue(
            wait_until(lambda: beta.peers() and beta.peers()[0].character_scale_percent == 160, timeout=4.0)
        )
        self.assertEqual(beta.peers()[0].character_scale_percent, 160)

    def test_beacon_advertises_mood_signature(self):
        alpha, beta = self._start_pair()
        alpha.set_identity(
            LanIdentity(
                peer_id=alpha.identity.peer_id,
                display_name=alpha.identity.display_name,
                mood="摸鱼中",
            )
        )
        alpha.announce()
        self.assertTrue(
            wait_until(lambda: beta.peers() and beta.peers()[0].mood == "摸鱼中", timeout=4.0)
        )
        self.assertEqual(beta.peers()[0].mood, "摸鱼中")

    def test_poke_request_waits_for_consent_and_returns_accepted(self):
        alpha, beta = self._start_pair()
        peer_beta = alpha.peers()[0]
        result: dict[str, tuple[bool, str]] = {}

        def send():
            result["value"] = alpha.send_request(peer_beta, "poke")

        thread = threading.Thread(target=send)
        thread.start()
        kind, event = beta.events.get(timeout=3.0)
        self.assertEqual(kind, "incoming")
        self.assertIsInstance(event, IncomingRequest)
        self.assertEqual(event.action, "poke")
        self.assertEqual(event.peer.name, "阿噜")
        self.assertTrue(thread.is_alive())  # 还在等对方同意
        beta.respond(event.request_id, True)
        thread.join(timeout=3.0)
        self.assertEqual(result["value"], (True, "accepted"))

    def test_message_rejection_and_text_delivery(self):
        alpha, beta = self._start_pair()
        peer_beta = alpha.peers()[0]

        results: list[tuple[bool, str]] = []
        thread = threading.Thread(
            target=lambda: results.append(alpha.send_request(peer_beta, "message", "晚上好呀"))
        )
        thread.start()
        kind, event = beta.events.get(timeout=3.0)
        self.assertEqual(kind, "incoming")
        self.assertEqual(event.text, "晚上好呀")
        beta.respond(event.request_id, False, "rejected")
        thread.join(timeout=3.0)
        self.assertEqual(results, [(False, "rejected")])

    def test_rate_limit_rejects_extra_requests_without_prompt(self):
        alpha, beta = self._start_pair()
        beta.prompt_rate_limit = 1
        peer_beta = alpha.peers()[0]

        def round_trip() -> tuple[bool, str]:
            holder: list[tuple[bool, str]] = []
            thread = threading.Thread(target=lambda: holder.append(alpha.send_request(peer_beta, "poke")))
            thread.start()
            kind, event = beta.events.get(timeout=3.0)
            self.assertEqual(kind, "incoming")
            beta.respond(event.request_id, True)
            thread.join(timeout=3.0)
            return holder[0]

        self.assertEqual(round_trip(), (True, "accepted"))
        self.assertEqual(alpha.send_request(peer_beta, "poke"), (False, "rate_limited"))
        self.assertTrue(beta.events.empty())

    def test_visit_request_carries_sender_current_character(self):
        alpha, beta = self._start_pair()
        peer_beta = alpha.peers()[0]
        alpha.beacon_targets = []
        alpha.set_character_file("lulu_transparent_01.gif")
        alpha.set_character_scale_percent(180)
        result: list[tuple[bool, str]] = []
        thread = threading.Thread(
            target=lambda: result.append(alpha.send_request(peer_beta, "visit"))
        )
        thread.start()
        kind, event = beta.events.get(timeout=3.0)
        self.assertEqual(kind, "incoming")
        self.assertEqual(event.action, "visit")
        self.assertEqual(event.peer.character_file, "lulu_transparent_01.gif")
        self.assertEqual(event.peer.character_scale_percent, 180)
        self.assertEqual(event.character_data, b"")
        beta.respond(event.request_id, True)
        thread.join(timeout=3.0)
        self.assertEqual(result, [(True, "accepted")])

    def test_visit_transfers_custom_character_bytes(self):
        alpha, beta = self._start_pair()
        peer_beta = alpha.peers()[0]
        alpha.beacon_targets = []
        alpha.set_character_file("my_lulu.gif")
        payload = b"GIF89a" + bytes(range(256)) * 80
        result: list[tuple[bool, str]] = []
        thread = threading.Thread(
            target=lambda: result.append(
                alpha.send_request(peer_beta, "visit", character_data=payload)
            )
        )
        thread.start()
        kind, event = beta.events.get(timeout=3.0)
        self.assertEqual(kind, "incoming")
        self.assertEqual(event.action, "visit")
        self.assertEqual(event.peer.character_file, "my_lulu.gif")
        self.assertEqual(event.character_data, payload)
        beta.respond(event.request_id, True)
        thread.join(timeout=3.0)
        self.assertEqual(result, [(True, "accepted")])

    def test_visit_with_mismatched_character_checksum_drops_blob(self):
        alpha, beta = self._start_pair()
        beta.beacon_targets = []
        payload = b"expected-custom-bytes" * 10
        request = build_request(
            "req-" + "9" * 8,
            "d" * 32,
            "小红",
            "visit",
            character_file="my_lulu.gif",
            character_size=len(payload),
            character_sha256=hashlib.sha256(payload).hexdigest(),
        )
        with socket.create_connection(("127.0.0.1", beta.tcp_port), timeout=2.0) as conn:
            conn.sendall(encode_line(request))
            conn.sendall(b"X" * len(payload))
            kind, event = beta.events.get(timeout=3.0)
            self.assertEqual(kind, "incoming")
            self.assertEqual(event.action, "visit")
            self.assertEqual(event.character_data, b"")
            beta.respond(event.request_id, False, "rejected")

    def test_unreachable_peer_returns_error(self):
        alpha = self._service("阿噜")
        alpha.start()
        dead = LanPeer("c" * 32, "幽灵", "127.0.0.1", 9, "qq_lulu_12.gif", "online", time.monotonic())
        self.assertEqual(alpha.send_request(dead, "poke"), (False, "unreachable"))

    def test_invalid_tcp_payload_is_ignored(self):
        alpha = self._service("阿噜")
        alpha.start()
        with socket.create_connection(("127.0.0.1", alpha.tcp_port), timeout=2.0) as conn:
            conn.sendall(b"not a json line\n")
        time.sleep(0.2)
        self.assertTrue(alpha.events.empty())

    def test_announce_does_not_raise_without_targets(self):
        alpha = self._service("阿噜")
        alpha.beacon_targets = []
        alpha.start()
        alpha.announce()
        self.assertTrue(alpha.running)
        alpha.stop()
        self.assertFalse(alpha.running)


class FakeService:
    def __init__(self, peers: list[LanPeer] | None = None):
        self.events: queue.Queue = queue.Queue()
        self.peer_list = list(peers or [])
        self.responded: list[tuple[str, bool, str]] = []
        self.sent: list[tuple[str, str, str]] = []
        self.sent_data: list[bytes | None] = []
        self.character = ""
        self.scale = 100
        self.identity = None
        self.announced = 0
        self.stopped = False

    def set_character_file(self, name: str) -> None:
        self.character = name

    def set_character_scale_percent(self, percent: int) -> None:
        self.scale = percent

    def set_identity(self, identity) -> None:
        self.identity = identity

    def peers(self) -> list[LanPeer]:
        return list(self.peer_list)

    def respond(self, request_id: str, accepted: bool, reason: str = "") -> None:
        self.responded.append((request_id, accepted, reason))

    def send_request(
        self,
        peer: LanPeer,
        action: str,
        text: str = "",
        character_data: bytes | None = None,
    ) -> tuple[bool, str]:
        self.sent.append((peer.peer_id, action, text))
        self.sent_data.append(character_data)
        return True, "accepted"

    def announce(self) -> None:
        self.announced += 1

    def stop(self) -> None:
        self.stopped = True


def _peer(
    peer_id: str = "b" * 32,
    name: str = "小红",
    status: str = "online",
    character: str = "640 (1).gif",
    scale: int = 100,
    mood: str = "",
) -> LanPeer:
    return LanPeer(peer_id, name, "127.0.0.1", 50001, character, status, time.monotonic(), scale, mood)


class LanControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = LanStore(Path(self.tmp.name) / "lan.json")
        self.fake = FakeService()
        settings = default_settings()
        controller = PetController(AssetManager(None), settings.speech_interval_seconds, settings.contract_name)
        self.window = PetWindow(controller, settings, SettingsStore(Path(self.tmp.name) / "settings.json"))
        self.lan = LanController(self.window, store=self.store, service=self.fake, poll_interval_ms=10 ** 9)
        self.window.lan_controller = self.lan
        self.window.show()
        self.original_ask = lan_controller_module.LanConsentDialog.ask

    def tearDown(self):
        lan_controller_module.LanConsentDialog.ask = self.original_ask
        self.lan.stop()
        self.window.close()
        self.tmp.cleanup()

    def _ask_returning(self, value: bool):
        calls = []

        def fake_ask(peer_name, action, text="", parent=None):
            calls.append((peer_name, action, text))
            return value

        lan_controller_module.LanConsentDialog.ask = staticmethod(fake_ask)
        return calls

    def test_poke_is_auto_accepted_shows_bubble_then_bounces_after_bubble_gone(self):
        calls = self._ask_returning(False)
        self.fake.events.put(("incoming", IncomingRequest("req-11111111", _peer(), "poke", "")))
        self.lan._poll()

        self.assertEqual(calls, [])
        self.assertEqual(self.fake.responded, [("req-11111111", True, "accepted")])
        # 先弹气泡：气泡还在时先不弹跳，避免飞行中气泡看不清
        self.assertIn("戳了戳你", self.window._bubble.label.text())
        self.assertTrue(self.window._bubble.isVisible())
        self.assertLess(self.window._bubble.y(), self.window.y())
        self.assertEqual(POKE_BUBBLE_DURATION_MS, 7000)
        self.assertEqual(self.window._bubble._timer.interval(), POKE_BUBBLE_DURATION_MS)
        self.assertTrue(self.window._bubble.close_button.isVisible())
        self.assertFalse(self.window._poke_flying_active)
        self.assertNotEqual(self.window.motion.mode, MotionMode.FLYING)
        # 气泡消失（关闭或超时）后才开始弹跳
        self.window._bubble.close_button.click()
        self.assertTrue(self.window._poke_flying_active)
        self.assertEqual(self.window.motion.mode, MotionMode.FLYING)
        # 戳一戳只乱飞，不切换成表情/其他形象
        self.assertFalse(self.window._sticker_active)
        for _ in range(400):
            if not self.window._poke_flying_active:
                break
            self.window._on_tick()
        self.assertFalse(self.window._poke_flying_active)

    def test_poke_flight_ends_by_wall_clock_after_ten_seconds(self):
        with mock.patch("lulu_pet.pet_window.time.monotonic", return_value=100.0):
            self.window.trigger_poked()
        self.assertEqual(self.window.motion.mode, MotionMode.FLYING)
        # 模拟定时器被拖慢：即使还没跑够 tick，过了 10 秒真实时间也要结束乱飞
        with mock.patch("lulu_pet.pet_window.time.monotonic", return_value=110.0):
            self.window._on_tick()
        self.assertNotEqual(self.window.motion.mode, MotionMode.FLYING)
        for _ in range(200):
            if not self.window._poke_flying_active:
                break
            self.window._on_tick()
        self.assertFalse(self.window._poke_flying_active)
        self.assertEqual(self.window.motion.mode, MotionMode.IDLE)
        self.assertEqual(self.window.motion.y, self.window.motion.floor_y)

    def test_poke_keeps_current_character_while_flying_and_falling(self):
        self.window._set_body_character(self.window._character_assets["body"], save=False)
        self.window.trigger_poked()
        current = self.window._character_assets["body"]
        current_key = self.window._character_key
        self.assertFalse(self.window._sticker_active)
        modes = set()
        for _ in range(400):
            self.window._on_tick()
            modes.add(self.window.motion.mode)
            self.assertEqual(self.window._character_assets["body"], current)
            self.assertEqual(self.window._character_key, current_key)
            self.assertFalse(self.window._sticker_active)
            if not self.window._poke_flying_active:
                break
        self.assertIn(MotionMode.FLYING, modes)
        self.assertIn(MotionMode.IDLE, modes)

    def test_poke_launches_pet_flying_around_screen(self):
        self._ask_returning(False)
        start_y = self.window.y()
        self.fake.events.put(("incoming", IncomingRequest("req-11111112", _peer(), "poke", "")))
        self.lan._poll()

        self.assertEqual(self.fake.responded, [("req-11111112", True, "accepted")])
        # 气泡先显示，消失后才开始乱飞
        self.assertTrue(self.window._bubble.isVisible())
        self.assertFalse(self.window._poke_flying_active)
        self.window._bubble.hide()
        self.assertEqual(self.window.motion.mode, MotionMode.FLYING)
        self.assertTrue(self.window._poke_flying_active)
        # 飞行期间由 _on_tick 推进，会离开原来的地面位置
        for _ in range(20):
            self.window._on_tick()
        self.assertEqual(self.window.motion.mode, MotionMode.FLYING)
        self.assertTrue(self.window._poke_flying_active)
        self.assertLessEqual(self.window.y(), self.window.motion.floor_y)
        self.assertGreaterEqual(self.window.x(), self.window.motion.bounds.left)
        self.assertNotEqual(self.window.y(), start_y)

    def test_poke_wakes_resting_pet_and_flies(self):
        self._ask_returning(False)
        self.window.trigger_rest()
        self.assertTrue(self.window._resting)
        self.fake.events.put(("incoming", IncomingRequest("req-11111113", _peer(), "poke", "")))
        self.lan._poll()

        self.assertFalse(self.window._resting)
        self.assertTrue(self.window._bubble.isVisible())
        self.window._bubble.hide()
        self.assertEqual(self.window.motion.mode, MotionMode.FLYING)
        self.assertTrue(self.window._poke_flying_active)

    def test_cat_toy_is_auto_accepted_and_pet_chases_keeping_character_and_size(self):
        calls = self._ask_returning(False)
        self.window.set_character_scale_percent(125, save=False)
        body = self.window._character_assets["body"]
        self.window._set_body_character(body, save=False)
        character_key_before = self.window._character_key
        size_before = (self.window.width(), self.window.height())
        self.fake.events.put(("incoming", IncomingRequest("req-55555551", _peer(), "cat_toy", "")))
        self.lan._poll()

        self.assertEqual(calls, [])
        self.assertEqual(self.fake.responded, [("req-55555551", True, "accepted")])
        self.assertTrue(self.window._chase_active)
        self.assertEqual(self.window.motion.mode, MotionMode.CHASING)
        self.assertTrue(self.window._laser_dot.isVisible())
        self.assertIn("逗噜棒", self.window._bubble.label.text())
        self.assertEqual(self.window._bubble._timer.interval(), CAT_TOY_BUBBLE_DURATION_MS)
        self.assertFalse(self.window._sticker_active)
        self.assertEqual((self.window.width(), self.window.height()), size_before)
        self.assertEqual(self.window._character_assets["body"], body)
        self.assertEqual(self.window._character_key, character_key_before)

        for _ in range(30):
            self.window._on_tick()
        self.assertEqual(self.window.motion.mode, MotionMode.CHASING)
        self.assertEqual((self.window.width(), self.window.height()), size_before)
        self.assertEqual(self.window._character_assets["body"], body)
        self.assertEqual(self.window._character_key, character_key_before)

        for _ in range(400):
            if not self.window._chase_active:
                break
            self.window._on_tick()
        self.assertFalse(self.window._chase_active)
        self.assertEqual(self.window.motion.mode, MotionMode.IDLE)
        self.assertFalse(self.window._laser_dot.isVisible())
        self.assertEqual(self.window.motion.y, self.window.motion.floor_y)
        self.assertEqual((self.window.width(), self.window.height()), size_before)

    def test_cat_toy_ends_by_wall_clock_after_eight_seconds(self):
        with mock.patch("lulu_pet.pet_window.time.monotonic", return_value=50.0):
            self.window.trigger_cat_toy()
        self.assertEqual(self.window.motion.mode, MotionMode.CHASING)
        with mock.patch("lulu_pet.pet_window.time.monotonic", return_value=58.5):
            self.window._on_tick()
        self.assertEqual(self.window.motion.mode, MotionMode.IDLE)
        self.assertFalse(self.window._chase_active)
        self.assertFalse(self.window._laser_dot.isVisible())
        self.assertEqual(self.window.motion.y, self.window.motion.floor_y)

    def test_poke_interrupts_cat_toy_chase(self):
        self.window.trigger_cat_toy()
        self.assertTrue(self.window._chase_active)
        self.window.trigger_poked()
        self.assertFalse(self.window._chase_active)
        self.assertFalse(self.window._laser_dot.isVisible())
        self.assertEqual(self.window.motion.mode, MotionMode.FLYING)

    def test_treat_is_auto_accepted_and_pet_hops_happily_keeping_character(self):
        calls = self._ask_returning(False)
        self.window.set_character_scale_percent(125, save=False)
        body = self.window._character_assets["body"]
        self.window._set_body_character(body, save=False)
        character_key_before = self.window._character_key
        size_before = (self.window.width(), self.window.height())
        with mock.patch("lulu_pet.pet_window.time.monotonic", return_value=10.0):
            self.fake.events.put(
                ("incoming", IncomingRequest("req-66666661", _peer(), "treat", "milk_tea"))
            )
            self.lan._poll()

        self.assertEqual(calls, [])
        self.assertEqual(self.fake.responded, [("req-66666661", True, "accepted")])
        self.assertIn("投喂了你一份奶茶", self.window._bubble.label.text())
        self.assertEqual(self.window._bubble._timer.interval(), LAN_BUBBLE_DURATION_MS)
        self.assertTrue(self.window._hop_active)
        self.assertEqual((self.window.width(), self.window.height()), size_before)
        self.assertEqual(self.window._character_assets["body"], body)
        self.assertEqual(self.window._character_key, character_key_before)
        # 开心跳两下：中途窗口被抬高，结束后回到地面且不残留偏移
        with mock.patch("lulu_pet.pet_window.time.monotonic", return_value=10.3):
            self.window._on_tick()
        self.assertGreater(self.window._hop_offset, 0)
        self.assertEqual(self.window.y(), self.window.motion.y - self.window._hop_offset)
        with mock.patch("lulu_pet.pet_window.time.monotonic", return_value=11.4):
            self.window._on_tick()
        self.assertFalse(self.window._hop_active)
        self.assertEqual(self.window._hop_offset, 0)
        self.assertEqual(self.window._hop_applied, 0)
        self.assertEqual(self.window.y(), self.window.motion.y)
        self.assertEqual((self.window.width(), self.window.height()), size_before)

    def test_treat_uses_default_snack_and_wakes_resting_pet(self):
        self.window.trigger_rest()
        self.assertTrue(self.window._resting)
        self.fake.events.put(("incoming", IncomingRequest("req-66666662", _peer(), "treat", "")))
        self.lan._poll()
        self.assertFalse(self.window._resting)
        self.assertIn("小零食", self.window._bubble.label.text())
        self.assertTrue(self.window._hop_active)

    def test_prank_is_auto_accepted_and_clears_after_fifteen_seconds(self):
        calls = self._ask_returning(False)
        size_before = (self.window.width(), self.window.height())
        with mock.patch("lulu_pet.pet_window.time.monotonic", return_value=100.0):
            self.fake.events.put(
                ("incoming", IncomingRequest("req-77777771", _peer(), "prank", "santa_hat"))
            )
            self.lan._poll()

        self.assertEqual(calls, [])
        self.assertEqual(self.fake.responded, [("req-77777771", True, "accepted")])
        self.assertEqual(self.window._prank_kind, "santa_hat")
        self.assertEqual(PRANK_DURATION_MS, 15000)
        self.assertTrue(self.window._prank_timer.isActive())
        self.assertEqual(self.window._prank_timer.interval(), PRANK_DURATION_MS)
        self.assertIn("恶作剧", self.window._bubble.label.text())
        self.assertIn("圣诞帽", self.window._bubble.label.text())
        self.assertIn("15 秒", self.window._bubble.label.text())
        self.assertEqual((self.window.width(), self.window.height()), size_before)
        # 覆盖层绘制不报错
        for kind in ("sunglasses", "santa_hat", "note"):
            self.window.trigger_prank(kind)
            self.window.grab()
        with mock.patch("lulu_pet.pet_window.time.monotonic", return_value=100.0):
            self.window.trigger_prank("santa_hat")
        with mock.patch("lulu_pet.pet_window.time.monotonic", return_value=115.5):
            self.window._on_tick()
        self.assertEqual(self.window._prank_kind, "")
        self.assertFalse(self.window._prank_timer.isActive())
        self.assertEqual((self.window.width(), self.window.height()), size_before)

    def test_prank_invalid_kind_falls_back_and_is_cleared_by_rest_or_focus(self):
        self.window.trigger_prank("bomb")
        self.assertEqual(self.window._prank_kind, "sunglasses")
        self.window.trigger_rest()
        self.assertEqual(self.window._prank_kind, "")
        self.window.trigger_prank("note")
        self.window.trigger_focus_mode()
        self.assertEqual(self.window._prank_kind, "")
        self.window.end_focus_mode()
        self.window.trigger_prank("sunglasses")
        self.window.hide()
        self.assertEqual(self.window._prank_kind, "")
        self.window.show()

    def test_remind_update_bubbles_with_version_comparison(self):
        calls = self._ask_returning(False)
        self.fake.events.put(
            ("incoming", IncomingRequest("req-88888881", _peer(), "remind_update", "99.0"))
        )
        self.lan._poll()
        self.assertEqual(calls, [])
        self.assertEqual(self.fake.responded, [("req-88888881", True, "accepted")])
        bubble_text = self.window._bubble.label.text()
        self.assertIn("提醒你更新版本", bubble_text)
        self.assertIn("v99.0", bubble_text)
        self.assertIn(f"v{__version__}", bubble_text)
        self.assertIn("检查更新", bubble_text)

        self.fake.events.put(
            ("incoming", IncomingRequest("req-88888882", _peer(), "remind_update", "1.0"))
        )
        self.lan._poll()
        self.assertIn("已不低于", self.window._bubble.label.text())

        self.fake.events.put(
            ("incoming", IncomingRequest("req-88888883", _peer(), "remind_update", ""))
        )
        self.lan._poll()
        self.assertIn("检查更新", self.window._bubble.label.text())
        self.assertNotIn("v", self.window._bubble.label.text().replace("「小红」", ""))

    def test_remind_update_message_compatible_with_old_clients(self):
        calls = self._ask_returning(False)
        prefix = lan_controller_module.REMIND_UPDATE_PREFIX
        text = f"{prefix}我这边是 v99.0，右键「检查更新」升级一下吧～"
        self.assertLessEqual(len(text), 60)
        self.fake.events.put(
            ("incoming", IncomingRequest("req-88888884", _peer(), "message", text))
        )
        self.lan._poll()
        self.assertEqual(calls, [])
        self.assertEqual(self.fake.responded, [("req-88888884", True, "accepted")])
        bubble_text = self.window._bubble.label.text()
        self.assertIn("提醒你更新版本", bubble_text)
        self.assertIn("v99.0", bubble_text)
        self.assertIn("检查更新", bubble_text)
        # 普通消息保持原样，不会被误判成更新提醒
        self.fake.events.put(
            ("incoming", IncomingRequest("req-88888885", _peer(), "message", "晚上一起摸鱼呀"))
        )
        self.lan._poll()
        self.assertEqual(self.window._bubble.label.text(), "「小红」对你说：晚上一起摸鱼呀")

    def test_draw_guess_incoming_auto_accept_and_reports_result(self):
        calls = self._ask_returning(False)
        payload = encode_draw_payload(
            "奶茶",
            ["咖啡", "奶茶", "蛋糕"],
            [{"color": 1, "points": [(10, 20), (40, 60)]}],
        )
        self.assertIn("draw_guess", AUTO_ACCEPT_ACTIONS)
        with mock.patch.object(lan_controller_module.DrawGuessDialog, "show"):
            self.fake.events.put(
                ("incoming", IncomingRequest("req-dg000001", _peer(), "draw_guess", payload))
            )
            self.lan._poll()
            self.assertEqual(calls, [])
            self.assertEqual(self.fake.responded, [("req-dg000001", True, "accepted")])
            dialog = self.lan._active_draw_guess
            self.assertIsNotNone(dialog)
            self.assertEqual(dialog.answer, "奶茶")
            buttons = {b.text(): b for b in dialog.option_buttons}
            self.assertEqual(sorted(buttons), ["咖啡", "奶茶", "蛋糕"])
            buttons["奶茶"].click()
        self.assertIsNone(self.lan._active_draw_guess)
        self.assertIn("猜对啦", self.window._bubble.label.text())
        self.assertIn("奶茶", self.window._bubble.label.text())
        self.assertTrue(self.window._hop_active)
        self.assertTrue(wait_until(lambda: len(self.fake.sent) >= 1, timeout=2.0))
        self.assertEqual(
            self.fake.sent[0],
            ("b" * 32, "message", f"{DRAW_GUESS_RESULT_PREFIX}猜对啦：奶茶"),
        )
        # 结果消息的发送回执不再覆盖庆祝气泡
        self.lan._handle_outcome(
            LanOutcome("message", "小红", True, "accepted", "draw_guess_result")
        )
        self.assertIn("猜对啦", self.window._bubble.label.text())

    def test_draw_guess_result_message_celebrates_or_reveals(self):
        self.fake.events.put(
            (
                "incoming",
                IncomingRequest(
                    "req-dg000002", _peer(), "message", f"{DRAW_GUESS_RESULT_PREFIX}猜对啦：奶茶"
                ),
            )
        )
        self.lan._poll()
        self.assertIn("「小红」猜对啦", self.window._bubble.label.text())
        self.assertIn("奶茶", self.window._bubble.label.text())
        self.assertTrue(self.window._hop_active)
        self.fake.events.put(
            (
                "incoming",
                IncomingRequest(
                    "req-dg000003", _peer(), "message", f"{DRAW_GUESS_RESULT_PREFIX}没猜出来：咖啡"
                ),
            )
        )
        self.lan._poll()
        self.assertIn("没猜出来", self.window._bubble.label.text())
        self.assertIn("咖啡", self.window._bubble.label.text())

    def test_draw_guess_reveal_request_needs_author_confirmation(self):
        # 猜测者请求揭晓：出题方弹确认窗，同意才发「同意揭晓」
        with mock.patch.object(
            lan_controller_module.DrawRevealConsentDialog, "ask", return_value=True
        ) as ask:
            self.fake.events.put(
                (
                    "incoming",
                    IncomingRequest(
                        "req-dg-reveal1", _peer(), "message", "【你画我猜】请求揭晓：水豚"
                    ),
                )
            )
            self.lan._poll()
        self.assertEqual(ask.call_count, 1)
        self.assertEqual(ask.call_args.args[:2], ("小红", "水豚"))
        self.assertIn("已同意公布", self.window._bubble.label.text())
        self.assertTrue(wait_until(lambda: self.fake.sent, timeout=2.0))
        self.assertEqual(self.fake.sent[-1], ("b" * 32, "message", "【你画我猜】同意揭晓：水豚"))
        # 排空上一轮的发送回执（否则会占用下一次 _poll 的事件队列）
        self.assertTrue(wait_until(lambda: not self.fake.events.empty(), timeout=2.0))
        while not self.fake.events.empty():
            self.lan._poll()

        # 出题方不同意
        with mock.patch.object(
            lan_controller_module.DrawRevealConsentDialog, "ask", return_value=False
        ):
            self.fake.events.put(
                (
                    "incoming",
                    IncomingRequest(
                        "req-dg-reveal2", _peer(), "message", "【你画我猜】请求揭晓：水豚"
                    ),
                )
            )
            self.lan._poll()
        self.assertIn("继续猜", self.window._bubble.label.text())
        self.assertTrue(wait_until(lambda: len(self.fake.sent) >= 2, timeout=2.0))
        self.assertEqual(self.fake.sent[-1], ("b" * 32, "message", "【你画我猜】拒绝揭晓：水豚"))

    def test_draw_guess_reveal_reply_applies_to_active_dialog(self):
        requested = []
        dialog = DrawGuessDialog(
            "小红",
            {"answer": "水豚", "options": [], "strokes": [{"color": 1, "points": [(10, 10)]}]},
            on_reveal_request=requested.append,
        )
        dialog._request_reveal()
        self.assertTrue(dialog.is_awaiting_reveal)
        self.assertEqual(requested, ["水豚"])
        dialog._lan_peer = _peer()
        self.lan._active_draw_guess = dialog
        try:
            self.fake.events.put(
                (
                    "incoming",
                    IncomingRequest(
                        "req-dg-reveal3", _peer(), "message", "【你画我猜】同意揭晓：水豚"
                    ),
                )
            )
            self.lan._poll()
            self.assertFalse(dialog.is_awaiting_reveal)
            self.assertEqual(dialog.result(), (False, "水豚", ""))
        finally:
            self.lan._active_draw_guess = None
            dialog._reveal_timer.stop()
            dialog.close()

        # 没有等待中的弹窗时收到回复，不应出错也不应打扰用户
        bubble_before = self.window._bubble.label.text()
        self.fake.events.put(
            (
                "incoming",
                IncomingRequest("req-dg-reveal4", _peer(), "message", "【你画我猜】拒绝揭晓：水豚"),
            )
        )
        self.lan._poll()
        self.assertEqual(self.window._bubble.label.text(), bubble_before)

    def test_draw_guess_multi_sends_same_payload_to_selected_peers(self):
        red = _peer("b" * 32, "小红")
        blue = _peer("c" * 32, "小蓝")
        green = _peer("d" * 32, "小绿")
        self.fake.peer_list = [red, blue, green]
        payload = encode_draw_payload("水豚", [], [{"color": 1, "points": [(10, 10), (60, 40)]}])
        with mock.patch.object(
            lan_controller_module.DrawTargetsDialog, "ask", return_value=[red, green]
        ) as ask_targets, mock.patch.object(
            lan_controller_module.DrawBoardDialog, "get_drawing", return_value=payload
        ) as get_drawing:
            self.lan.draw_guess_multi()
        self.assertEqual(ask_targets.call_count, 1)
        self.assertEqual(get_drawing.call_count, 1)
        self.assertTrue(wait_until(lambda: len(self.fake.sent) >= 2, timeout=2.0))
        self.assertEqual(
            sorted(self.fake.sent),
            sorted([("b" * 32, "draw_guess", payload), ("d" * 32, "draw_guess", payload)]),
        )

        # 没有在线小伙伴时不弹选人窗
        self.fake.peer_list = []
        with mock.patch.object(lan_controller_module.DrawTargetsDialog, "ask") as ask_targets:
            self.lan.draw_guess_multi()
        self.assertEqual(ask_targets.call_count, 0)
        self.assertIn("暂无小伙伴", self.window._bubble.label.text())

    def test_draw_guess_menu_opens_board_and_sends_payload(self):
        payload = encode_draw_payload(
            "小鱼",
            ["小鱼", "小猫", "小狗"],
            [{"color": 4, "points": [(12, 12), (120, 80)]}],
        )
        self.fake.peer_list = [_peer(mood="摸鱼中")]
        menu = self.window.context_menu()
        lan_menu = submenu_by_text(menu, "局域网小伙伴")
        peer_menu = submenu_by_text(lan_menu, "小红（在线 · 摸鱼中）")
        with mock.patch.object(
            lan_controller_module.DrawBoardDialog, "get_drawing", return_value=payload
        ) as get_drawing:
            next(action for action in peer_menu.actions() if action.text() == "你画我猜").trigger()
            self.assertTrue(wait_until(lambda: self.fake.sent, timeout=2.0))
        self.assertEqual(get_drawing.call_count, 1)
        self.assertEqual(self.fake.sent[0], ("b" * 32, "draw_guess", payload))
        self.assertTrue(wait_until(lambda: not self.fake.events.empty(), timeout=2.0))
        self.lan._poll()
        self.assertIn("已把画作发给「小红」", self.window._bubble.label.text())

    def test_new_action_outcomes_bubble_texts(self):
        self.lan._handle_outcome(LanOutcome("treat", "小红", True, "accepted", "fish_snack"))
        self.assertIn("已投喂「小红」小鱼干", self.window._bubble.label.text())
        self.lan._handle_outcome(LanOutcome("prank", "小红", True, "accepted", "note"))
        self.assertIn("已对「小红」恶作剧：纸条", self.window._bubble.label.text())
        self.lan._handle_outcome(LanOutcome("remind_update", "小红", True, "accepted", __version__))
        self.assertIn("已提醒「小红」更新版本", self.window._bubble.label.text())
        self.lan._handle_outcome(
            LanOutcome("message", "小红", True, "accepted", "remind_update")
        )
        self.assertIn("已提醒「小红」更新版本", self.window._bubble.label.text())
        # 对端版本较旧不认识新动作
        self.lan._handle_outcome(LanOutcome("cat_toy", "小红", False, "bad_response"))
        self.assertIn("版本较旧", self.window._bubble.label.text())
        self.lan._handle_outcome(LanOutcome("treat", "小红", False, "rate_limited", "milk_tea"))
        self.assertIn("操作太快", self.window._bubble.label.text())

    def test_send_treat_prank_and_remind_update_in_background(self):
        peer = _peer()
        self.lan.treat(peer, "cake")
        self.assertTrue(wait_until(lambda: self.fake.sent, timeout=2.0))
        self.assertEqual(self.fake.sent[0], (peer.peer_id, "treat", "cake"))
        self.assertTrue(wait_until(lambda: not self.fake.events.empty(), timeout=2.0))
        self.lan._poll()
        self.assertIn("已投喂「小红」小蛋糕", self.window._bubble.label.text())

        self.lan.prank(peer, "sunglasses")
        self.assertTrue(wait_until(lambda: len(self.fake.sent) >= 2, timeout=2.0))
        self.assertEqual(self.fake.sent[1], (peer.peer_id, "prank", "sunglasses"))
        self.assertTrue(wait_until(lambda: not self.fake.events.empty(), timeout=2.0))
        self.lan._poll()
        self.assertIn("已对「小红」恶作剧：墨镜", self.window._bubble.label.text())

        self.lan.remind_update(peer)
        self.assertTrue(wait_until(lambda: len(self.fake.sent) >= 3, timeout=2.0))
        self.assertEqual(
            self.fake.sent[2],
            (peer.peer_id, "message", lan_controller_module.REMIND_UPDATE_TEXT),
        )
        self.assertTrue(wait_until(lambda: not self.fake.events.empty(), timeout=2.0))
        self.lan._poll()
        self.assertIn("已提醒「小红」更新版本", self.window._bubble.label.text())

    def test_message_is_auto_accepted_without_consent_dialog(self):
        calls = self._ask_returning(False)
        self.fake.events.put(("incoming", IncomingRequest("req-22222222", _peer(), "message", "你好")))
        self.lan._poll()

        self.assertEqual(calls, [])
        self.assertEqual(self.fake.responded, [("req-22222222", True, "accepted")])
        self.assertIn("你好", self.window._bubble.label.text())
        self.assertLess(self.window._bubble.y(), self.window.y())
        bubble = self.window._bubble
        self.assertEqual(LAN_BUBBLE_DURATION_MS, 10000)
        self.assertEqual(bubble._timer.interval(), 10000)
        self.assertTrue(bubble._timer.isActive())
        self.assertTrue(bubble.close_button.isVisible())
        bubble.close_button.click()
        self.assertFalse(bubble.isVisible())

    def test_message_with_text_shows_sender_and_content(self):
        calls = self._ask_returning(False)
        self.fake.events.put(("incoming", IncomingRequest("req-33333333", _peer(), "message", "晚上好呀")))
        self.lan._poll()

        self.assertEqual(calls, [])
        self.assertEqual(self.window._bubble.label.text(), "「小红」对你说：晚上好呀")

    def test_visit_still_asks_consent_and_spawns_guest_only_when_accepted(self):
        calls = self._ask_returning(True)
        self.fake.events.put(("incoming", IncomingRequest("req-44444444", _peer(), "visit", "")))
        self.lan._poll()

        self.assertEqual(calls, [("小红", "visit", "")])
        self.assertEqual(self.fake.responded, [("req-44444444", True, "accepted")])
        self.assertEqual(len(self.lan._guests), 1)
        guest = self.lan._guests[0]
        self.assertTrue(guest.isVisible())
        self.assertEqual(guest.peer_name, "小红")
        self.assertEqual(guest.target_character_file, "640 (1).gif")
        self.assertEqual(guest.current_character_file, DEFAULT_CHARACTER_FILE)
        guest.close()
        self.app.processEvents()
        self.assertEqual(self.lan._guests, [])

    def test_visit_spawns_guest_with_sender_scale(self):
        calls = self._ask_returning(True)
        self.fake.events.put(("incoming", IncomingRequest("req-44444446", _peer(scale=200), "visit", "")))
        self.lan._poll()

        self.assertEqual(calls, [("小红", "visit", "")])
        self.assertEqual(len(self.lan._guests), 1)
        guest = self.lan._guests[0]
        bounds = QApplication.primaryScreen().availableGeometry()
        self.assertEqual(guest.scale_percent, 200)
        self.assertEqual((guest.width(), guest.height()), guest_window_size(200, bounds))
        self.assertEqual(guest.width(), 368)
        self.assertEqual(guest.height(), 302 + guest_tag_height(200))
        guest.close()
        self.app.processEvents()
        self.assertEqual(self.lan._guests, [])

    def test_visit_spawns_guest_with_custom_character_bytes(self):
        calls = self._ask_returning(True)
        payload = b"custom-gif-bytes"
        self.fake.events.put(
            (
                "incoming",
                IncomingRequest("req-44444448", _peer(character="my_lulu.gif"), "visit", "", payload),
            )
        )
        self.lan._poll()

        self.assertEqual(calls, [("小红", "visit", "")])
        self.assertEqual(len(self.lan._guests), 1)
        guest = self.lan._guests[0]
        self.assertEqual(guest.target_character_file, "my_lulu.gif")
        self.assertEqual(guest._target_character_data, payload)
        guest.close()
        self.app.processEvents()
        self.assertEqual(self.lan._guests, [])

    def test_invite_visit_sends_custom_character_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "characters"
            custom.mkdir()
            image = custom / "my_lulu.gif"
            image.write_bytes(b"GIF89a-custom-character")
            peer = _peer(character="my_lulu.gif")
            with mock.patch.object(
                lan_controller_module, "user_characters_dir", return_value=custom
            ):
                self.window._character_assets["body"] = image
                self.lan.invite_visit(peer)
            self.assertTrue(wait_until(lambda: self.fake.sent, timeout=2.0))
            self.assertEqual(self.fake.sent[0], (peer.peer_id, "visit", ""))
            self.assertEqual(self.fake.sent_data[0], b"GIF89a-custom-character")
            self.assertEqual(self.fake.character, "my_lulu.gif")

    def test_invite_visit_with_builtin_character_sends_no_bytes(self):
        peer = _peer()
        builtin = self.window._resolve_character_asset("qq_lulu_12.gif")
        self.window._set_body_character(builtin, save=False)
        self.lan.invite_visit(peer)
        self.assertTrue(wait_until(lambda: self.fake.sent, timeout=2.0))
        self.assertEqual(self.fake.sent_data[0], None)

    def test_rejected_visit_does_not_spawn_guest(self):
        calls = self._ask_returning(False)
        self.fake.events.put(("incoming", IncomingRequest("req-44444445", _peer(), "visit", "")))
        self.lan._poll()

        self.assertEqual(calls, [("小红", "visit", "")])
        self.assertEqual(self.fake.responded, [("req-44444445", False, "rejected")])
        self.assertEqual(self.lan._guests, [])

    def test_focus_mode_rejects_poke_without_bubble_or_dialog(self):
        calls = self._ask_returning(True)
        self.window._focus_active = True
        self.fake.events.put(("incoming", IncomingRequest("req-55555556", _peer(), "poke", "")))
        self.lan._poll()

        self.assertEqual(calls, [])
        self.assertEqual(self.fake.responded, [("req-55555556", False, "busy")])
        self.assertEqual(self.window._bubble.label.text(), "")

    def test_focus_mode_rejects_without_prompt(self):
        calls = self._ask_returning(True)
        self.window._focus_active = True
        self.fake.events.put(("incoming", IncomingRequest("req-55555555", _peer(), "visit", "")))
        self.lan._poll()

        self.assertEqual(calls, [])
        self.assertEqual(self.fake.responded, [("req-55555555", False, "busy")])
        self.assertEqual(self.lan._guests, [])

    def test_poke_outcome_bubbles_accepted(self):
        self.lan._handle_outcome(LanOutcome("poke", "小红", True, "accepted"))
        self.assertIn("已戳了戳「小红」", self.window._bubble.label.text())
        self.lan._handle_outcome(LanOutcome("poke", "小红", False, "busy"))
        self.assertIn("正在专注", self.window._bubble.label.text())
        self.lan._handle_outcome(LanOutcome("visit", "小红", False, "rejected"))
        self.assertIn("拒绝了", self.window._bubble.label.text())
        self.lan._handle_outcome(LanOutcome("message", "小红", False, "timeout"))
        self.assertIn("没有回应", self.window._bubble.label.text())
        self.lan._handle_outcome(LanOutcome("poke", "小红", False, "rate_limited"))
        self.assertIn("戳得太快", self.window._bubble.label.text())
        self.lan._handle_outcome(LanOutcome("poke", "小红", False, "unreachable"))
        self.assertIn("不在线", self.window._bubble.label.text())

    def test_poke_sends_in_background_and_reports_back(self):
        peer = _peer()
        self.lan.poke(peer)
        self.assertTrue(wait_until(lambda: self.fake.sent, timeout=2.0))
        self.assertEqual(self.fake.sent[0], (peer.peer_id, "poke", ""))
        self.assertTrue(wait_until(lambda: not self.fake.events.empty(), timeout=2.0))
        self.lan._poll()
        self.assertIn("已戳了戳", self.window._bubble.label.text())

    def test_visit_syncs_current_scale_before_sending(self):
        self.window.set_character_scale_percent(180, save=False)
        peer = _peer()
        self.lan.invite_visit(peer)
        self.assertTrue(wait_until(lambda: self.fake.sent, timeout=2.0))
        self.assertEqual(self.fake.sent[0], (peer.peer_id, "visit", ""))
        self.assertEqual(self.fake.scale, 180)
        self.assertEqual(self.fake.character, self.window._character_assets["body"].name)

    def test_send_message_uses_dialog_text(self):
        peer = _peer()
        original = lan_controller_module.LanMessageDialog.get_text
        lan_controller_module.LanMessageDialog.get_text = classmethod(lambda cls, name, parent=None: "晚安")
        try:
            self.lan.send_message(peer)
            self.assertTrue(wait_until(lambda: self.fake.sent, timeout=2.0))
            self.assertEqual(self.fake.sent[0], (peer.peer_id, "message", "晚安"))
        finally:
            lan_controller_module.LanMessageDialog.get_text = original

    def test_lan_menu_lists_peers_and_triggers_actions(self):
        self.fake.peer_list = [
            _peer("b" * 32, "小红", "online", mood="摸鱼中"),
            _peer("c" * 32, "小蓝", "focus"),
        ]
        menu = self.window.context_menu()
        lan_menu = submenu_by_text(menu, "局域网小伙伴")

        texts = action_texts(lan_menu)
        self.assertIn("小红（在线 · 摸鱼中）", texts)
        self.assertIn("小蓝（专注中）", texts)
        self.assertIn("你画我猜（多人）", texts)
        self.assertIn("刷新小伙伴", texts)
        self.assertTrue(any(text.startswith("我的昵称：") for text in texts))
        self.assertTrue(any(text.startswith("我的心情：") for text in texts))

        red_menu = submenu_by_text(lan_menu, "小红（在线 · 摸鱼中）")
        self.assertEqual(
            action_texts(red_menu),
            ["戳一戳", "逗噜棒", "你画我猜", "投喂", "恶作剧", "发消息…", "过去串门", "提醒更新"],
        )
        next(action for action in red_menu.actions() if action.text() == "过去串门").trigger()
        self.assertTrue(wait_until(lambda: self.fake.sent, timeout=2.0))
        self.assertEqual(self.fake.sent[0][1], "visit")
        self.assertEqual(self.fake.character, self.window._character_assets["body"].name)
        self.assertEqual(self.fake.scale, self.window.settings.character_scale_percent)
        next(action for action in red_menu.actions() if action.text() == "逗噜棒").trigger()
        self.assertTrue(wait_until(lambda: len(self.fake.sent) >= 2, timeout=2.0))
        self.assertEqual(self.fake.sent[1][1], "cat_toy")

        treat_menu = submenu_by_text(red_menu, "投喂")
        self.assertEqual(action_texts(treat_menu), ["奶茶", "小鱼干", "小蛋糕", "冰淇淋", "咖啡"])
        next(action for action in treat_menu.actions() if action.text() == "奶茶").trigger()
        self.assertTrue(wait_until(lambda: len(self.fake.sent) >= 3, timeout=2.0))
        self.assertEqual(self.fake.sent[2], ("b" * 32, "treat", "milk_tea"))

        prank_menu = submenu_by_text(red_menu, "恶作剧")
        self.assertEqual(action_texts(prank_menu), ["墨镜", "圣诞帽", "纸条"])
        next(action for action in prank_menu.actions() if action.text() == "纸条").trigger()
        self.assertTrue(wait_until(lambda: len(self.fake.sent) >= 4, timeout=2.0))
        self.assertEqual(self.fake.sent[3], ("b" * 32, "prank", "note"))

        next(action for action in red_menu.actions() if action.text() == "提醒更新").trigger()
        self.assertTrue(wait_until(lambda: len(self.fake.sent) >= 5, timeout=2.0))
        self.assertEqual(
            self.fake.sent[4], ("b" * 32, "message", lan_controller_module.REMIND_UPDATE_TEXT)
        )

    def test_edit_mood_persists_broadcasts_and_keeps_name(self):
        original = lan_controller_module.LanMoodDialog.get_mood
        lan_controller_module.LanMoodDialog.get_mood = classmethod(
            lambda cls, current, parent=None: "  干饭中 "
        )
        try:
            self.lan.edit_mood()
        finally:
            lan_controller_module.LanMoodDialog.get_mood = original

        self.assertEqual(self.lan.identity.mood, "干饭中")
        self.assertEqual(self.fake.identity.mood, "干饭中")
        self.assertEqual(self.fake.announced, 1)
        self.assertEqual(self.store.load().mood, "干饭中")
        self.assertIn("干饭中", self.window._bubble.label.text())
        lan_menu = submenu_by_text(self.window.context_menu(), "局域网小伙伴")
        self.assertIn("我的心情：干饭中…", action_texts(lan_menu))

        # 改昵称不会把心情弄丢
        original_name = lan_controller_module.LanNameDialog.get_name
        lan_controller_module.LanNameDialog.get_name = classmethod(
            lambda cls, current, parent=None: "小噜"
        )
        try:
            self.lan.edit_display_name()
        finally:
            lan_controller_module.LanNameDialog.get_name = original_name
        self.assertEqual(self.lan.identity.display_name, "小噜")
        self.assertEqual(self.lan.identity.mood, "干饭中")
        self.assertEqual(self.store.load().mood, "干饭中")

        # 取消编辑不改变心情；留空保存表示清除
        lan_controller_module.LanMoodDialog.get_mood = classmethod(
            lambda cls, current, parent=None: None
        )
        try:
            self.lan.edit_mood()
        finally:
            lan_controller_module.LanMoodDialog.get_mood = original
        self.assertEqual(self.lan.identity.mood, "干饭中")

        lan_controller_module.LanMoodDialog.get_mood = classmethod(
            lambda cls, current, parent=None: ""
        )
        try:
            self.lan.edit_mood()
        finally:
            lan_controller_module.LanMoodDialog.get_mood = original
        self.assertEqual(self.lan.identity.mood, "")
        self.assertEqual(self.store.load().mood, "")
        self.assertIn("已清除心情签名", self.window._bubble.label.text())

    def test_empty_peer_list_shows_hint(self):
        menu = self.window.context_menu()
        lan_menu = submenu_by_text(menu, "局域网小伙伴")
        texts = action_texts(lan_menu)
        self.assertTrue(any("附近暂无小伙伴" in text for text in texts))
        self.assertTrue(any(text.startswith("我的昵称：") for text in texts))

    def test_menu_absent_without_lan_controller(self):
        self.window.lan_controller = None
        texts = action_texts(self.window.context_menu())
        self.assertNotIn("局域网小伙伴", texts)

    def test_edit_display_name_persists_and_updates_service(self):
        original = lan_controller_module.LanNameDialog.get_name
        lan_controller_module.LanNameDialog.get_name = classmethod(lambda cls, current, parent=None: "小噜")
        try:
            self.lan.edit_display_name()
        finally:
            lan_controller_module.LanNameDialog.get_name = original

        self.assertEqual(self.lan.identity.display_name, "小噜")
        self.assertEqual(self.fake.identity.display_name, "小噜")
        self.assertEqual(self.store.load().display_name, "小噜")
        self.assertIn("小噜", self.window._bubble.label.text())

    def test_stop_stops_service(self):
        self.lan.stop()
        self.assertTrue(self.fake.stopped)

    def test_unavailable_service_shows_retry(self):
        self.lan._available = False
        menu = self.window.context_menu()
        lan_menu = submenu_by_text(menu, "局域网小伙伴")
        texts = action_texts(lan_menu)
        self.assertIn("局域网不可用（可尝试重试）", texts)
        self.assertIn("重试启动", texts)

        with mock.patch.object(lan_controller_module, "LanService", side_effect=OSError("busy")):
            self.lan.retry_start()
        self.assertFalse(self.lan._available)
        self.assertIn("启动失败", self.window._bubble.label.text())


class LanDialogAndGuestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_consent_dialog_texts_and_theme(self):
        dialog = LanConsentDialog("小明", "message", "今晚一起学习吗")
        self.assertEqual(dialog.objectName(), "lanDialog")
        self.assertIn("#FFF4DA", dialog.styleSheet())
        self.assertIn("「小明」想对你说句话", dialog.hint_label.text())
        self.assertEqual(dialog.quote_label.text(), "今晚一起学习吗")
        buttons = {button.objectName(): button.text() for button in dialog.findChildren(QPushButton)}
        self.assertEqual(buttons.get("primaryButton"), "接受")
        self.assertEqual(buttons.get("secondaryButton"), "拒绝")
        self.assertEqual(buttons.get("closeButton"), "×")

    def test_consent_dialog_action_variants(self):
        poke = LanConsentDialog("小明", "poke")
        self.assertEqual(poke.hint_label.text(), "「小明」想戳一戳你")
        visit = LanConsentDialog("小明", "visit")
        self.assertIn("来你的桌面串门", visit.hint_label.text())
        cat_toy = LanConsentDialog("小明", "cat_toy")
        self.assertIn("逗噜棒", cat_toy.hint_label.text())
        self.assertIsNone(visit.quote_label)
        self.assertIsNone(poke.quote_label)

    def test_message_dialog_input_limit(self):
        dialog = LanMessageDialog("小明")
        self.assertEqual(dialog.input.maxLength(), MAX_MESSAGE_LENGTH)
        self.assertEqual(dialog.windowTitle(), "发消息")
        buttons = {button.objectName(): button.text() for button in dialog.findChildren(QPushButton)}
        self.assertEqual(buttons.get("primaryButton"), "发送")
        self.assertEqual(buttons.get("secondaryButton"), "取消")

    def test_name_dialog_limit_and_value(self):
        dialog = LanNameDialog("旧名字")
        self.assertEqual(dialog.input.maxLength(), 16)
        self.assertEqual(dialog.input.text(), "旧名字")
        buttons = {button.objectName(): button.text() for button in dialog.findChildren(QPushButton)}
        self.assertEqual(buttons.get("primaryButton"), "保存")

    def test_mood_dialog_limit_presets_and_cleaning(self):
        dialog = LanMoodDialog("摸鱼中")
        self.assertEqual(dialog.input.maxLength(), MAX_MOOD_LENGTH)
        self.assertEqual(dialog.input.text(), "摸鱼中")
        self.assertEqual(dialog.mood(), "摸鱼中")
        presets = [b for b in dialog.findChildren(QPushButton) if b.objectName() == "presetButton"]
        self.assertEqual([b.text() for b in presets], ["摸鱼中", "干饭中", "别烦我"])
        next(b for b in presets if b.text() == "别烦我").click()
        self.assertEqual(dialog.mood(), "别烦我")
        dialog.input.setText("  干\n饭中  ")
        self.assertEqual(dialog.mood(), "干 饭中")
        dialog.input.setText("   ")
        self.assertEqual(dialog.mood(), "")
        buttons = {button.objectName(): button.text() for button in dialog.findChildren(QPushButton)}
        self.assertEqual(buttons.get("primaryButton"), "保存")
        self.assertEqual(buttons.get("secondaryButton"), "取消")

    def _drag(self, dialog, delta=QPoint(36, 24)):
        dialog.show()
        self.app.processEvents()
        start = dialog.pos()
        local = QPoint(24, 16)
        global_start = QPointF(dialog.mapToGlobal(local))
        press = QMouseEvent(
            QEvent.MouseButtonPress,
            QPointF(local),
            global_start,
            Qt.LeftButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        QApplication.sendEvent(dialog, press)
        global_end = QPointF(global_start.x() + delta.x(), global_start.y() + delta.y())
        move = QMouseEvent(
            QEvent.MouseMove,
            QPointF(local.x() + delta.x(), local.y() + delta.y()),
            global_end,
            Qt.NoButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        QApplication.sendEvent(dialog, move)
        release = QMouseEvent(
            QEvent.MouseButtonRelease,
            QPointF(local.x() + delta.x(), local.y() + delta.y()),
            global_end,
            Qt.LeftButton,
            Qt.NoButton,
            Qt.NoModifier,
        )
        QApplication.sendEvent(dialog, release)
        self.app.processEvents()
        return start, dialog.pos()

    def test_name_dialog_starts_centered_on_screen_and_can_be_dragged(self):
        dialog = LanNameDialog("小明")
        screen = QApplication.primaryScreen().availableGeometry()
        center = dialog.frameGeometry().center()
        self.assertLessEqual(abs(center.x() - screen.center().x()), 12)
        self.assertLessEqual(abs(center.y() - screen.center().y()), 12)

        start, end = self._drag(dialog)
        self.assertEqual(end - start, QPoint(36, 24))
        dialog.close()

    def test_consent_and_message_dialogs_can_be_dragged(self):
        for dialog in (LanConsentDialog("小明", "visit"), LanMessageDialog("小明")):
            with self.subTest(type=dialog.__class__.__name__):
                start, end = self._drag(dialog, delta=QPoint(-20, 15))
                self.assertEqual(end - start, QPoint(-20, 15))
                dialog.close()

    def test_guest_window_size_follows_sender_scale(self):
        self.assertEqual(guest_window_size(100), (184, 176))
        self.assertEqual(guest_tag_height(100), GUEST_TAG_HEIGHT)
        self.assertEqual(guest_window_size(50), (92, 94))
        self.assertEqual(guest_window_size(500), (920, 805))

        screen_bounds = QRect(0, 0, 1280, 720)
        width, height = guest_window_size(500, screen_bounds)
        self.assertEqual(width, 768)
        self.assertEqual(height, 672)
        self.assertLessEqual(width, screen_bounds.width())
        self.assertLessEqual(height, screen_bounds.height())

    def test_guest_window_uses_sender_scale_and_speed(self):
        guest = LanGuestWindow("小明", "640 (1).gif", duration_ms=10 ** 6, scale_percent=200)
        try:
            bounds = QApplication.primaryScreen().availableGeometry()
            self.assertEqual(guest.scale_percent, 200)
            self.assertEqual((guest.width(), guest.height()), guest_window_size(200, bounds))
            self.assertEqual(guest._speed, 4)
            self.assertEqual(
                guest._character_rect(),
                QRect(0, guest_tag_height(200), guest.width(), guest.height() - guest_tag_height(200)),
            )
        finally:
            guest.close()
            self.app.processEvents()

        clamped = LanGuestWindow("小明", "640 (1).gif", duration_ms=10 ** 6, scale_percent=999)
        try:
            self.assertEqual(clamped.scale_percent, 500)
            self.assertEqual(clamped.width(), guest_window_size(500, clamped._bounds)[0])
        finally:
            clamped.close()
            self.app.processEvents()

    def test_guest_window_emits_when_closed(self):
        guest = LanGuestWindow("小明", "640 (1).gif", duration_ms=10 ** 6)
        finished = []
        guest.visitFinished.connect(lambda: finished.append(True))
        guest.show()
        self.app.processEvents()
        self.assertEqual(guest.peer_name, "小明")
        guest.close()
        self.app.processEvents()
        self.assertEqual(finished, [True])

    def test_guest_shows_126_for_two_seconds_then_switches_to_sender_character(self):
        self.assertEqual(GUEST_DEFAULT_HOLD_MS, 2000)
        guest = LanGuestWindow("小明", "640 (1).gif", duration_ms=10 ** 6)
        try:
            self.assertEqual(guest.current_character_file, DEFAULT_CHARACTER_FILE)
            self.assertEqual(guest.target_character_file, "640 (1).gif")
            self.assertEqual(guest._switch_timer.interval(), 2000)
            guest.show()
            self.app.processEvents()
            self.assertEqual(guest.current_character_file, DEFAULT_CHARACTER_FILE)
        finally:
            guest.close()
            self.app.processEvents()

        fast = LanGuestWindow("小明", "640 (1).gif", duration_ms=10 ** 6, default_hold_ms=60)
        try:
            self.assertEqual(fast.current_character_file, DEFAULT_CHARACTER_FILE)
            fast.show()
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline and fast.current_character_file != "640 (1).gif":
                self.app.processEvents()
                time.sleep(0.02)
            self.assertEqual(fast.current_character_file, "640 (1).gif")
        finally:
            fast.close()
            self.app.processEvents()

    def test_guest_window_invalid_character_falls_back(self):
        self.assertEqual(_resolve_guest_gif("../evil.gif").name, DEFAULT_CHARACTER_FILE)
        self.assertEqual(_resolve_guest_gif("missing.gif").name, DEFAULT_CHARACTER_FILE)
        guest = LanGuestWindow("小明", "../evil.gif", duration_ms=10 ** 6)
        guest.close()

    def test_guest_plays_custom_character_bytes_without_local_file(self):
        gif_bytes = _resolve_guest_gif("640 (1).gif").read_bytes()
        guest = LanGuestWindow(
            "小明",
            "my_custom.gif",
            duration_ms=10 ** 6,
            default_hold_ms=40,
            character_data=gif_bytes,
        )
        try:
            self.assertEqual(guest.current_character_file, DEFAULT_CHARACTER_FILE)
            self.assertEqual(guest.target_character_file, "my_custom.gif")
            guest.show()
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline and guest.current_character_file != "my_custom.gif":
                self.app.processEvents()
                time.sleep(0.02)
            self.assertEqual(guest.current_character_file, "my_custom.gif")
            self.assertIsNotNone(guest._movie)
            self.assertTrue(guest._movie.isValid())
        finally:
            guest.close()
            self.app.processEvents()

    def test_guest_with_invalid_custom_bytes_falls_back_to_default(self):
        guest = LanGuestWindow(
            "小明",
            "my_custom.gif",
            duration_ms=10 ** 6,
            default_hold_ms=30,
            character_data=b"not-an-image",
        )
        try:
            guest.show()
            deadline = time.monotonic() + 0.25
            while time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(0.02)
            self.assertEqual(guest.current_character_file, DEFAULT_CHARACTER_FILE)
        finally:
            guest.close()
            self.app.processEvents()

    def test_guest_window_leaves_after_duration(self):
        from PySide6.QtCore import QEventLoop, QTimer

        guest = LanGuestWindow("小明", "640 (1).gif", duration_ms=60)
        guest.show()
        finished = []
        guest.visitFinished.connect(lambda: finished.append(True))
        loop = QEventLoop()
        QTimer.singleShot(500, loop.quit)
        loop.exec()
        self.assertTrue(finished)
        self.assertFalse(guest.isVisible())


class DrawGuessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_draw_payload_round_trip_request_and_limits(self):
        strokes = [
            {"color": 1, "points": [(10, 20), (40, 60), (240, 250)]},
            {"color": 6, "points": [(100, 100)]},
        ]
        payload = encode_draw_payload("奶茶", ["咖啡", "奶茶", "蛋糕"], strokes)
        decoded = decode_draw_payload(payload)
        self.assertEqual(decoded["answer"], "奶茶")
        self.assertEqual(decoded["options"], ["咖啡", "奶茶", "蛋糕"])
        self.assertEqual(decoded["strokes"], strokes)
        self.assertLess(len(encode_line(payload)), MAX_LINE_BYTES)

        request = build_request(new_request_id(), "a" * 32, "小明", "draw_guess", payload)
        parsed = parse_request(request)
        self.assertEqual(parsed["text"], payload)
        self.assertEqual(clean_request_text("draw_guess", payload), payload)
        self.assertEqual(clean_request_text("poke", "x" * 5000), "x" * 60)
        self.assertEqual(clean_request_text("draw_guess", "x" * (MAX_DRAW_GUESS_LENGTH + 500)), "x" * MAX_DRAW_GUESS_LENGTH)

        # 超长笔迹自动截断，不影响解码
        huge = [{"color": 2, "points": [(i % 256, (i // 256) % 256) for i in range(500)]} for _ in range(30)]
        limited = encode_draw_payload("奶茶", ["咖啡", "奶茶", "蛋糕"], huge)
        self.assertLessEqual(len(limited.encode("utf-8")), MAX_DRAW_GUESS_LENGTH)
        self.assertIsNotNone(decode_draw_payload(limited))
        self.assertGreater(len(decode_draw_payload(limited)["strokes"]), 0)
        # 非法载荷
        for bad in (
            "",
            "奶茶|咖啡/奶茶",
            "奶茶|咖啡/奶茶/蛋糕|xx;1,2",
            "奶茶|咖啡/咖啡/蛋糕|",
            "奶茶|咖啡/奶茶/蛋糕|c13;1,2",
            "奶茶|咖啡/奶茶/蛋糕|c99;1,2",
            "奶茶|咖啡/奶茶/蛋糕|c0w1;1,2",
            "奶茶|咖啡/奶茶/蛋糕|c0w13;1,2",
            "奶茶|咖啡/奶茶/蛋糕|c0w;1,2",
            "奶茶|咖啡/奶茶/蛋糕|c0;999,1",
            "||",
            "|咖啡/奶茶/蛋糕|",
            "小猫|咖啡/奶茶/",
            "小猫|咖啡/奶茶",
        ):
            self.assertIsNone(decode_draw_payload(bad))
        self.assertIsNone(parse_request(build_request(new_request_id(), "a" * 32, "小明", "draw_guess", "bad")))

        # 新增颜色（0–11）与画笔粗细（默认粗细沿用旧格式，非默认带 w 后缀）
        self.assertEqual(DRAW_GUESS_COLORS, len(DRAW_PALETTE))
        self.assertEqual(len(DRAW_PALETTE), 13)
        self.assertEqual(DRAW_ERASER_INDEX, 12)
        wide = encode_draw_payload("小猫", [], [{"color": 11, "width": 10, "points": [(10, 20), (30, 40)]}])
        self.assertEqual(wide, "小猫||c11w10;10,20,30,40|")
        self.assertEqual(
            decode_draw_payload(wide)["strokes"],
            [{"color": 11, "width": 10, "points": [(10, 20), (30, 40)]}],
        )
        default_width = encode_draw_payload("小猫", [], [{"color": 7, "width": DRAW_BRUSH_DEFAULT_WIDTH, "points": [(1, 2)]}])
        self.assertEqual(default_width, "小猫||c7;1,2|")
        # 旧格式（无 w）解码后不额外写入 width 字段，保证旧画作数据完全一致
        self.assertEqual(decode_draw_payload(default_width)["strokes"], [{"color": 7, "points": [(1, 2)]}])
        self.assertEqual(decode_draw_payload("小猫||c12;1,2|")["strokes"], [{"color": 12, "points": [(1, 2)]}])
        # 非法粗细回退为默认粗细，不丢笔迹
        fallback = encode_draw_payload("小猫", [], [{"color": 1, "width": 99, "points": [(5, 6)]}])
        self.assertEqual(fallback, "小猫||c1;5,6|")
        self.assertEqual(decode_draw_payload(fallback)["strokes"], [{"color": 1, "points": [(5, 6)]}])

        # 自定义出题：不带选项，由接收方输入答案
        custom = encode_draw_payload("小猫", [], strokes)
        self.assertEqual(custom, "小猫||c1;10,20,40,60,240,250|c6;100,100|")
        custom_decoded = decode_draw_payload(custom)
        self.assertEqual(custom_decoded["answer"], "小猫")
        self.assertEqual(custom_decoded["options"], [])
        self.assertEqual(custom_decoded["strokes"], strokes)
        parsed_custom = parse_request(
            build_request(new_request_id(), "a" * 32, "小明", "draw_guess", custom)
        )
        self.assertEqual(parsed_custom["text"], custom)
        # 自定义出题也可以不带任何笔迹（空画布），但不能没有谜底
        self.assertEqual(decode_draw_payload("水豚||")["options"], [])
        self.assertIsNone(decode_draw_payload("||"))

    def test_draw_payload_keeps_long_strokes_many_strokes_and_shape(self):
        # 1) 一条长笔画（鼠标一路拖出来的几百个点）不再被截成前 36 个点，原样完整送达
        import math

        long_points = [(128 + int(90 * math.cos(i / 40)), 128 + int(90 * math.sin(i / 40))) for i in range(240)]
        payload = encode_draw_payload("小猫", [], [{"color": 4, "width": 10, "points": long_points}])
        decoded = decode_draw_payload(payload)
        self.assertEqual(len(decoded["strokes"]), 1)
        self.assertEqual(decoded["strokes"][0]["points"], long_points)
        self.assertLess(len(encode_line(payload)), MAX_LINE_BYTES)

        # 2) 超过旧上限 60 笔的画作也全部保留，不丢后面的笔画
        many = [{"color": i % 12, "points": [(i * 2, 20), (i * 2 + 1, 40), (i * 2 + 2, 60)]} for i in range(120)]
        many_payload = encode_draw_payload("水豚", [], many)
        many_decoded = decode_draw_payload(many_payload)
        self.assertEqual(len(many_decoded["strokes"]), 120)
        self.assertEqual(many_decoded["strokes"][0]["points"], many[0]["points"])
        self.assertEqual(many_decoded["strokes"][-1]["points"], many[-1]["points"])
        self.assertLess(len(encode_line(many_payload)), MAX_LINE_BYTES)

        # 3) 极复杂画作超预算时用折线简化压缩：每一笔都在、首尾点不丢、总长不超限
        detailed = [
            {"color": i % 12, "width": 10, "points": [(x, (i * 7 + x * 3) % 256) for x in range(0, 256, 2)]}
            for i in range(40)
        ]
        packed = encode_draw_payload("奶茶", ["咖啡", "奶茶", "蛋糕"], detailed)
        self.assertLessEqual(len(packed.encode("utf-8")), MAX_DRAW_GUESS_LENGTH)
        self.assertLess(len(encode_line(packed)), MAX_LINE_BYTES)
        packed_decoded = decode_draw_payload(packed)
        self.assertIsNotNone(packed_decoded)
        self.assertEqual(len(packed_decoded["strokes"]), len(detailed))
        for original, restored in zip(detailed, packed_decoded["strokes"]):
            self.assertEqual(restored["color"], original["color"])
            self.assertEqual(restored["width"], original["width"])
            self.assertGreaterEqual(len(restored["points"]), 2)
            self.assertEqual(restored["points"][0], original["points"][0])
            self.assertEqual(restored["points"][-1], original["points"][-1])
            self.assertLessEqual(len(restored["points"]), len(original["points"]))

        # 4) 文字/选项字段不受简化影响
        self.assertEqual(packed_decoded["answer"], "奶茶")
        self.assertEqual(packed_decoded["options"], ["咖啡", "奶茶", "蛋糕"])

    def test_draw_word_bank_has_100_unique_groups(self):
        self.assertEqual(len(DRAW_WORD_BANK), 100)
        words = [word for group in DRAW_WORD_BANK for word in group]
        self.assertEqual(len(words), 300)
        self.assertEqual(len(set(words)), 300)
        for group in DRAW_WORD_BANK:
            self.assertEqual(len(group), 3)
            self.assertTrue(all(0 < len(word) <= MAX_DRAW_WORD_LENGTH for word in group))
        for _ in range(20):
            answer, options = random_draw_words()
            self.assertIn(answer, options)
            self.assertEqual(len(set(options)), 3)

    def test_draw_canvas_records_strokes_and_read_only(self):
        canvas = DrawCanvas()
        canvas.resize(280, 280)
        canvas.show()
        QApplication.processEvents()
        try:
            def send(kind, point, button, buttons):
                local = QPointF(*point)
                global_pos = QPointF(canvas.mapToGlobal(QPoint(int(point[0]), int(point[1]))))
                event = QMouseEvent(kind, local, global_pos, button, buttons, Qt.NoModifier)
                QApplication.sendEvent(canvas, event)

            send(QEvent.MouseButtonPress, (20, 30), Qt.LeftButton, Qt.LeftButton)
            send(QEvent.MouseMove, (60, 90), Qt.NoButton, Qt.LeftButton)
            send(QEvent.MouseButtonRelease, (60, 90), Qt.LeftButton, Qt.NoButton)
            self.assertEqual(len(canvas.strokes), 1)
            self.assertEqual(canvas.strokes[0]["color"], 0)
            self.assertEqual(canvas.strokes[0]["width"], DRAW_BRUSH_DEFAULT_WIDTH)
            canvas.brush_width = 10
            send(QEvent.MouseButtonPress, (100, 120), Qt.LeftButton, Qt.LeftButton)
            send(QEvent.MouseButtonRelease, (100, 120), Qt.LeftButton, Qt.NoButton)
            self.assertEqual(canvas.strokes[1]["width"], 10)
            self.assertGreaterEqual(len(canvas.strokes[0]["points"]), 2)
            self.assertFalse(canvas.is_empty)
            canvas.grab()
            canvas.clear()
            self.assertTrue(canvas.is_empty)
        finally:
            canvas.close()

        readonly = DrawCanvas([{"color": 3, "points": [(1, 1), (5, 5)]}], read_only=True)
        readonly.show()
        QApplication.processEvents()
        try:
            send_ro = QMouseEvent(
                QEvent.MouseButtonPress,
                QPointF(10, 10),
                QPointF(readonly.mapToGlobal(QPoint(10, 10))),
                Qt.LeftButton,
                Qt.LeftButton,
                Qt.NoModifier,
            )
            QApplication.sendEvent(readonly, send_ro)
            self.assertEqual(len(readonly.strokes), 1)
        finally:
            readonly.close()

    def test_draw_board_dialog_payload_and_word_swap(self):
        dialog = DrawBoardDialog("奶茶", ["咖啡", "奶茶", "蛋糕"])
        try:
            self.assertEqual(dialog.word_label.text(), "你要画：奶茶")
            self.assertEqual(dialog.timer_label.text(), "剩余 60 秒")
            dialog.canvas.strokes = [{"color": 2, "points": [(10, 10), (80, 80)]}]
            decoded = decode_draw_payload(dialog.payload())
            self.assertEqual(decoded["answer"], "奶茶")
            self.assertEqual(decoded["strokes"], dialog.canvas.strokes)
            dialog._select_color(DRAW_ERASER_INDEX)
            self.assertEqual(dialog.canvas.color, DRAW_ERASER_INDEX)
            dialog._select_color(11)
            self.assertEqual(dialog.canvas.color, 11)
            for _ in range(12):
                dialog._swap_words()
                if dialog.answer != "奶茶":
                    break
            self.assertNotEqual(dialog.word_label.text(), "你要画：奶茶")
            self.assertTrue(dialog.canvas.is_empty)
            dialog._tick()
            self.assertEqual(dialog.timer_label.text(), "剩余 59 秒")
        finally:
            dialog._timer.stop()
            dialog.close()

    def test_draw_board_palette_colors_brush_width_and_layout(self):
        dialog = DrawBoardDialog("奶茶", ["咖啡", "奶茶", "蛋糕"])
        dialog.show()
        QApplication.processEvents()
        try:
            # 12 种颜色 + 橡皮：13 个色块全部 28×28，同行不重叠、不超出窗口
            self.assertEqual(len(dialog.color_buttons), 13)
            rects = [button.geometry() for button in dialog.color_buttons]
            for rect in rects:
                self.assertEqual((rect.width(), rect.height()), (28, 28))
                self.assertGreaterEqual(rect.left(), 0)
                self.assertLessEqual(rect.right(), dialog.width())
            for i, first in enumerate(rects):
                for second in rects[i + 1:]:
                    self.assertFalse(first.intersects(second), f"{first} 与 {second} 重叠")
            # 「清空」按钮不再被挤压：宽度足够显示文字，且整行控件互不重叠
            self.assertGreaterEqual(dialog.clear_button.width(), 40)
            self.assertTrue(dialog.clear_button.isVisible())
            for button in dialog.width_buttons:
                self.assertTrue(button.isVisible())
                self.assertGreaterEqual(button.width(), 40)
                self.assertFalse(button.geometry().intersects(dialog.clear_button.geometry()))
            # 画笔粗细默认「中」= 协议默认粗细，点「细」「粗」切换并写入笔迹
            self.assertEqual(dialog.canvas.brush_width, DRAW_BRUSH_DEFAULT_WIDTH)
            self.assertEqual([width for _label, width in DRAW_BRUSH_WIDTHS], [3, DRAW_BRUSH_DEFAULT_WIDTH, 10])
            width_by_label = {button.text(): button for button in dialog.width_buttons}
            self.assertEqual(set(width_by_label), {"细", "中", "粗"})
            width_by_label["粗"].click()
            self.assertEqual(dialog.canvas.brush_width, 10)
            width_by_label["细"].click()
            self.assertEqual(dialog.canvas.brush_width, 3)
            dialog.canvas.strokes = [{"color": 8, "width": 10, "points": [(20, 20), (80, 80)]}]
            decoded = decode_draw_payload(dialog.payload())
            self.assertEqual(decoded["strokes"], [{"color": 8, "width": 10, "points": [(20, 20), (80, 80)]}])
            # 橡皮是最后一个色块，白色底写「擦」
            eraser_button = dialog.color_buttons[DRAW_ERASER_INDEX]
            self.assertEqual(eraser_button.text(), "擦")
            eraser_button.click()
            self.assertEqual(dialog.canvas.color, DRAW_ERASER_INDEX)
            dialog._timer.stop()
        finally:
            dialog._timer.stop()
            dialog.close()

    def test_draw_board_dialog_custom_question_mode(self):
        dialog = DrawBoardDialog("奶茶", ["咖啡", "奶茶", "蛋糕"])
        try:
            self.assertEqual(dialog.mode, "choice")
            dialog.canvas.strokes = [{"color": 3, "points": [(10, 10), (90, 70)]}]
            dialog._toggle_custom()
            self.assertEqual(dialog.mode, "custom")
            self.assertEqual(dialog.mode_button.text(), "随机出题")
            self.assertFalse(dialog.swap_button.isEnabled())
            # 自己出题不限时间：计时器停掉，标签显示不限时
            self.assertFalse(dialog._timer.isActive())
            self.assertEqual(dialog.timer_label.text(), "不限时")
            self.assertTrue(dialog.canvas.is_empty)
            # 没填谜底不能发送
            dialog._on_send()
            self.assertNotEqual(dialog.result(), QDialog.DialogCode.Accepted)
            self.assertIn("谜底", dialog.tip_label.text())
            # 填了谜底后发送：载荷不带选项，答案就是自定义谜底
            dialog.word_input.setText("水豚")
            dialog.canvas.strokes = [{"color": 4, "points": [(30, 40), (120, 100)]}]
            dialog._on_send()
            self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
            payload = dialog.payload()
            decoded = decode_draw_payload(payload)
            self.assertEqual(decoded["answer"], "水豚")
            self.assertEqual(decoded["options"], [])
            self.assertEqual(decoded["strokes"], dialog.canvas.strokes)
            self.assertIsNotNone(parse_request(build_request(new_request_id(), "a" * 32, "小明", "draw_guess", payload)))
            # 切回随机出题：重新抽词并清空画板，60 秒倒计时恢复
            dialog._toggle_custom()
            self.assertEqual(dialog.mode, "choice")
            self.assertEqual(dialog.mode_button.text(), "自己出题")
            self.assertTrue(dialog.swap_button.isEnabled())
            self.assertTrue(dialog.canvas.is_empty)
            self.assertTrue(dialog._timer.isActive())
            self.assertEqual(dialog.timer_label.text(), "剩余 60 秒")
        finally:
            dialog._timer.stop()
            dialog.close()

        # 自己出题不限时：即使剩余秒数归零，计时回调也不会自动发送
        timeout_dialog = DrawBoardDialog("奶茶", ["咖啡", "奶茶", "蛋糕"])
        try:
            timeout_dialog._toggle_custom()
            timeout_dialog._remaining = 0
            timeout_dialog._tick()
            self.assertNotEqual(timeout_dialog.result(), QDialog.DialogCode.Accepted)
            self.assertEqual(timeout_dialog.timer_label.text(), "不限时")
        finally:
            timeout_dialog._timer.stop()
            timeout_dialog.close()

    def test_draw_guess_dialog_correct_wrong_and_reveal(self):
        drawing = {
            "answer": "奶茶",
            "options": ["咖啡", "奶茶", "蛋糕"],
            "strokes": [{"color": 1, "points": [(10, 10), (80, 80)]}],
        }
        dialog = DrawGuessDialog("小红", drawing)
        try:
            buttons = {b.text(): b for b in dialog.option_buttons}
            buttons["咖啡"].click()
            self.assertEqual(dialog.result(), (False, "奶茶", ""))
            self.assertFalse(buttons["咖啡"].isEnabled())
            self.assertIn("还有 2 次机会", dialog.status_label.text())
            buttons["奶茶"].click()
            self.assertEqual(dialog.result(), (True, "奶茶", "奶茶"))
        finally:
            dialog.close()

        dialog2 = DrawGuessDialog("小红", drawing)
        try:
            buttons = {b.text(): b for b in dialog2.option_buttons}
            buttons["蛋糕"].click()
            buttons["咖啡"].click()
            self.assertEqual(dialog2.result(), (False, "奶茶", ""))
        finally:
            dialog2.close()

    def test_draw_guess_dialog_custom_question_input_answer(self):
        drawing = {
            "answer": "水豚",
            "options": [],
            "strokes": [{"color": 2, "points": [(20, 20), (120, 120)]}],
        }
        dialog = DrawGuessDialog("小红", drawing)
        try:
            self.assertTrue(dialog.input_mode)
            self.assertEqual(dialog.option_buttons, [])
            self.assertIsNotNone(dialog.input_edit)
            self.assertIsNotNone(dialog.submit_button)
            # 空输入不扣次数
            dialog._submit_input()
            self.assertIn("先输入", dialog.status_label.text())
            # 错误答案扣一次并清空输入框
            dialog.input_edit.setText("小猪")
            dialog.submit_button.click()
            self.assertEqual(dialog.input_edit.text(), "")
            self.assertIn("还有 2 次机会", dialog.status_label.text())
            # 前后空格忽略，答对结束
            dialog.input_edit.setText(" 水豚 ")
            dialog.submit_button.click()
            self.assertEqual(dialog.result(), (True, "水豚", "水豚"))
        finally:
            dialog.close()

        dialog2 = DrawGuessDialog("小红", drawing)
        try:
            for wrong in ("小猪", "袋鼠", "松鼠"):
                dialog2.input_edit.setText(wrong)
                dialog2._submit_input()
            self.assertEqual(dialog2.result(), (False, "水豚", ""))
        finally:
            dialog2.close()

        dialog3 = DrawGuessDialog("小红", drawing)
        try:
            dialog3.reveal_button.click()
            self.assertEqual(dialog3.result(), (False, "水豚", ""))
        finally:
            dialog3.close()

    def test_draw_guess_reveal_requires_author_confirmation(self):
        drawing = {
            "answer": "水豚",
            "options": [],
            "strokes": [{"color": 1, "points": [(10, 10), (40, 40)]}],
        }
        requests = []
        dialog = DrawGuessDialog("小红", drawing, on_reveal_request=requests.append)
        try:
            dialog._request_reveal()
            self.assertTrue(dialog.is_awaiting_reveal)
            self.assertEqual(requests, ["水豚"])
            self.assertFalse(dialog.reveal_button.isEnabled())
            self.assertEqual(dialog.reveal_button.text(), "等待出题方确认…")
            self.assertFalse(dialog.input_edit.isEnabled())
            self.assertIn("等 TA 确认", dialog.status_label.text())
            # 等待期间不能提交答案、也不会重复发请求
            dialog._submit_input()
            dialog._request_reveal()
            self.assertEqual(requests, ["水豚"])
            # 出题方不同意：恢复作答
            dialog.on_reveal_reply(False)
            self.assertFalse(dialog.is_awaiting_reveal)
            self.assertTrue(dialog.reveal_button.isEnabled())
            self.assertEqual(dialog.reveal_button.text(), "揭晓答案")
            self.assertTrue(dialog.input_edit.isEnabled())
            self.assertIn("不同意", dialog.status_label.text())
            self.assertEqual(dialog.result(), (False, "水豚", ""))
            # 再次请求后超时：恢复作答
            dialog._request_reveal()
            self.assertEqual(requests, ["水豚", "水豚"])
            dialog._on_reveal_timeout()
            self.assertFalse(dialog.is_awaiting_reveal)
            self.assertTrue(dialog.reveal_button.isEnabled())
            self.assertIn("还没回应", dialog.status_label.text())
            # 再次请求后出题方同意：按揭晓结束
            dialog._request_reveal()
            self.assertIn("等 TA 确认", dialog.status_label.text())
            dialog.on_reveal_reply(True)
            self.assertFalse(dialog.is_awaiting_reveal)
            self.assertEqual(dialog.result(), (False, "水豚", ""))
            self.assertEqual(requests, ["水豚", "水豚", "水豚"])
        finally:
            dialog._reveal_timer.stop()
            dialog.close()

        # 选项模式下，已点错的选项在拒绝揭晓后仍保持禁用
        dialog4 = DrawGuessDialog(
            "小红",
            {"answer": "奶茶", "options": ["咖啡", "奶茶", "蛋糕"], "strokes": []},
            on_reveal_request=lambda _answer: None,
        )
        try:
            buttons = {b.text(): b for b in dialog4.option_buttons}
            buttons["咖啡"].click()
            self.assertFalse(buttons["咖啡"].isEnabled())
            dialog4._request_reveal()
            self.assertFalse(buttons["奶茶"].isEnabled())
            dialog4.on_reveal_reply(False)
            self.assertFalse(buttons["咖啡"].isEnabled())
            self.assertTrue(buttons["奶茶"].isEnabled())
            self.assertTrue(buttons["蛋糕"].isEnabled())
        finally:
            dialog4._reveal_timer.stop()
            dialog4.close()

    def test_draw_targets_dialog_defaults_and_selection(self):
        peers = [_peer("b" * 32, "小红"), _peer("c" * 32, "小蓝"), _peer("d" * 32, "小绿")]
        dialog = DrawTargetsDialog(peers)
        try:
            self.assertEqual([b.text() for b in dialog.checkboxes], ["小红", "小蓝", "小绿"])
            self.assertTrue(all(b.isChecked() for b in dialog.checkboxes))
            self.assertEqual([p.name for p in dialog.selected_peers()], ["小红", "小蓝", "小绿"])
            dialog._set_all(False)
            self.assertEqual(dialog.selected_peers(), [])
            dialog.checkboxes[0].setChecked(True)
            dialog.checkboxes[2].setChecked(True)
            self.assertEqual([p.name for p in dialog.selected_peers()], ["小红", "小绿"])
        finally:
            dialog.close()
        self.assertEqual(DrawTargetsDialog.ask([]), [])


if __name__ == "__main__":
    unittest.main()
