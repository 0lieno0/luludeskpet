import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QDialog

from lulu_pet.dialog_drag import DraggableDialogMixin
from lulu_pet.idiom_chain import (
    DEFAULT_MODE,
    DEFAULT_TURN_SECONDS,
    HINTS_PER_GAME,
    IDIOM_BANK,
    IDIOM_INDEX,
    MAX_SYNC_CHAIN,
    MAX_SYNC_USED,
    MODE_EXACT,
    MODE_HOMOPHONE,
    IdiomGame,
    available_idioms,
    decode_sync_message,
    encode_answer,
    encode_cancel,
    encode_invite,
    encode_judge,
    encode_leave,
    encode_sync_state,
    hint_chars,
    idiom_chains,
    mode_label,
    new_room_id,
    normalize_answer,
    normalize_state,
    parse_invite,
)
from lulu_pet.idiom_chain_dialog import IdiomChainDialog, IdiomChainTargetsDialog
from lulu_pet.lan_controller import AUTO_ACCEPT_ACTIONS, LanController
from lulu_pet.lan_dialogs import LanConsentDialog
from lulu_pet.lan_protocol import (
    LAN_ACTIONS,
    MAX_IDIOM_CHAIN_LENGTH,
    MAX_LINE_BYTES,
    build_request,
    clean_idiom_chain_text,
    encode_line,
    parse_request,
)
from lulu_pet.lan_service import IncomingRequest, LanOutcome
from lulu_pet.lan_store import LanStore

HOST = "a" * 32
GUEST = "b" * 32
GUEST2 = "c" * 32
ROOM = "abcdef0123"


class IdiomBankTests(unittest.TestCase):
    def test_word_bank_format_and_size(self):
        self.assertGreaterEqual(len(IDIOM_BANK), 500)
        words = [entry.word for entry in IDIOM_BANK]
        self.assertEqual(len(words), len(set(words)))
        for entry in IDIOM_BANK:
            self.assertEqual(len(entry.word), 4)
            self.assertTrue(all("\u4e00" <= ch <= "\u9fff" for ch in entry.word))
            self.assertTrue(entry.first_pinyin.isascii() and entry.first_pinyin.isalpha())
            self.assertTrue(entry.last_pinyin.isascii() and entry.last_pinyin.isalpha())
        self.assertIn("一心一意", IDIOM_INDEX)
        self.assertEqual(IDIOM_INDEX["心想事成"].last_pinyin, "cheng")

    def test_homophone_matches_same_or_same_sound_and_exact_requires_same_char(self):
        # 成（cheng）-> 成（成）和 诚（cheng）在默认同音模式都能接；同字模式只认同字
        self.assertTrue(idiom_chains("心想事成", "成千上万", MODE_HOMOPHONE))
        self.assertTrue(idiom_chains("心想事成", "诚心诚意", MODE_HOMOPHONE))
        self.assertTrue(idiom_chains("心想事成", "成千上万", MODE_EXACT))
        self.assertFalse(idiom_chains("心想事成", "诚心诚意", MODE_EXACT))
        self.assertFalse(idiom_chains("心想事成", "一鸣惊人", MODE_HOMOPHONE))

    def test_available_idioms_and_hints_exclude_used_and_are_distinct_chars(self):
        candidates = available_idioms("心想事成", {"心想事成"}, MODE_HOMOPHONE)
        self.assertIn("诚心诚意", candidates)
        self.assertTrue(all(idiom_chains("心想事成", word, MODE_HOMOPHONE) for word in candidates))
        self.assertNotIn("心想事成", candidates)
        chars = hint_chars("心想事成", {"心想事成"}, MODE_HOMOPHONE)
        self.assertLessEqual(len(chars), 3)
        self.assertEqual(len(chars), len(set(chars)))
        for ch in chars:
            self.assertTrue(any(word.startswith(ch) for word in candidates))
        self.assertEqual(available_idioms("心想事成", {"诚心诚意"}, MODE_HOMOPHONE).count("诚心诚意"), 0)

    def test_normalize_answer_removes_spaces_and_punctuation(self):
        self.assertEqual(normalize_answer(" 一 心 一 意 "), "一心一意")
        self.assertEqual(normalize_answer("一心一意！"), "一心一意")
        self.assertNotEqual(new_room_id(), new_room_id())
        self.assertEqual(len(new_room_id()), 10)
        self.assertEqual(DEFAULT_MODE, MODE_HOMOPHONE)
        self.assertEqual(DEFAULT_TURN_SECONDS, 30)
        self.assertEqual(mode_label(MODE_EXACT), "同字模式")


class IdiomGameTests(unittest.TestCase):
    def _start(self, players=2, mode=MODE_HOMOPHONE, start_idiom="心想事成"):
        participants = [(chr(ord("a") + i) * 32, f"玩家{i}") for i in range(players)]
        return IdiomGame.start(
            ROOM,
            HOST,
            participants,
            mode=mode,
            turn_seconds=30,
            start_idiom=start_idiom,
        )

    def test_valid_submit_scores_combo_and_advances_turn(self):
        game = self._start(2)
        self.assertEqual(game.current_player.peer_id, HOST)
        result = game.submit(HOST, "成千上万")
        self.assertTrue(result["ok"])
        self.assertEqual(result["reason"], "pending")
        self.assertEqual(result["gain"], 0)
        self.assertEqual(game.players[0].score, 0)
        self.assertEqual(game.current_idiom, "心想事成")
        self.assertEqual(game.current_player.peer_id, GUEST)
        self.assertEqual(game.pending["word"], "成千上万")
        self.assertEqual(game.pending["judge_id"], GUEST)

        judged = game.judge(GUEST, True)
        self.assertTrue(judged["handled"])
        self.assertTrue(judged["ok"])
        self.assertEqual(judged["gain"], 1)
        self.assertEqual(game.players[0].score, 1)
        self.assertEqual(game.players[0].combo, 1)
        self.assertEqual(game.players[0].max_combo, 1)
        self.assertEqual(game.players[0].correct_count, 1)
        self.assertEqual(game.current_idiom, "成千上万")
        self.assertEqual(game.current_player.peer_id, GUEST)
        self.assertIsNone(game.pending)
        self.assertIn("成千上万", game.used_order)
        self.assertIn("成千上万", game.chain[-1]["word"])

        result = game.submit(GUEST, "万紫千红")
        self.assertTrue(result["ok"])
        self.assertEqual(game.pending["judge_id"], HOST)
        judged = game.judge(HOST, True)
        self.assertTrue(judged["ok"])
        self.assertEqual(game.players[1].score, 1)
        self.assertEqual(game.current_player.peer_id, HOST)

        result = game.submit(HOST, "红红火火")
        self.assertTrue(result["ok"])
        judged = game.judge(GUEST, True)
        self.assertTrue(judged["ok"])
        self.assertEqual(judged["gain"], 2)
        self.assertEqual(game.players[0].score, 3)
        self.assertEqual(game.players[0].max_combo, 2)
        self.assertIn("连击加分", judged["message"])
        self.assertIn("红红火火", game.used_order)
        self.assertEqual(game.players[0].correct_count, 2)

    def test_wrong_judgement_loses_heart_resets_combo_and_passes_turn(self):
        game = self._start(2)
        result = game.submit(HOST, "万紫千红")
        self.assertTrue(result["ok"])
        self.assertTrue(result["counted"])
        self.assertEqual(game.pending["word"], "万紫千红")
        judged = game.judge(GUEST, False)
        self.assertTrue(judged["handled"])
        self.assertFalse(judged["ok"])
        self.assertIn("扣 1 心", judged["message"])
        self.assertEqual(game.players[0].hearts, 2)
        self.assertTrue(game.players[0].alive)
        self.assertEqual(game.players[0].combo, 0)
        self.assertEqual(game.players[0].score, 0)
        self.assertEqual(game.current_player.peer_id, GUEST)
        self.assertEqual(game.current_idiom, "心想事成")
        self.assertIsNone(game.pending)
        self.assertNotIn("万紫千红", game.used)
        result = game.submit(HOST, "成千上万")
        self.assertFalse(result["counted"])
        self.assertEqual(result["reason"], "not_your_turn")
        result = game.submit(GUEST, "四个汉字")
        self.assertTrue(result["ok"])
        judged = game.judge(HOST, False)
        self.assertFalse(judged["ok"])
        self.assertEqual(game.players[1].hearts, 2)
        self.assertEqual(game.current_player.peer_id, HOST)

    def test_repeated_idiom_is_left_for_next_player_to_judge(self):
        game = self._start(2)
        game.submit(HOST, "成千上万")
        game.judge(GUEST, True)
        # 自动不再因重复词直接扣心；下一位玩家判定错误后才扣心
        result = game.submit(GUEST, "心想事成")
        self.assertTrue(result["ok"])
        judged = game.judge(HOST, False)
        self.assertFalse(judged["ok"])
        self.assertIn("接错了", judged["message"])
        self.assertEqual(game.players[1].hearts, 2)
        self.assertEqual(game.current_player.peer_id, HOST)
        self.assertEqual(game.current_idiom, "成千上万")

    def test_exact_mode_is_judged_by_next_player(self):
        game = self._start(2, mode=MODE_EXACT)
        result = game.submit(HOST, "诚心诚意")
        self.assertTrue(result["ok"])
        judged = game.judge(GUEST, False)
        self.assertFalse(judged["ok"])
        self.assertEqual(game.players[0].hearts, 2)
        self.assertEqual(game.current_player.peer_id, GUEST)
        self.assertEqual(game.current_idiom, "心想事成")
        result = game.submit(GUEST, "成千上万")
        self.assertTrue(result["ok"])
        judged = game.judge(HOST, True)
        self.assertTrue(judged["ok"])
        self.assertEqual(game.current_idiom, "成千上万")
        self.assertEqual(game.current_player.peer_id, HOST)

    def test_invalid_format_does_not_consume_turn(self):
        game = self._start(2)
        for bad in ("三个字", "abc", "一二三四五"):
            result = game.submit(HOST, bad)
            self.assertFalse(result["ok"])
            self.assertFalse(result["counted"])
            self.assertEqual(result["reason"], "invalid")
            self.assertEqual(game.players[0].hearts, 3)
            self.assertEqual(game.current_player.peer_id, HOST)
            self.assertIsNone(game.pending)

    def test_not_judge_cannot_resolve_pending_answer(self):
        game = self._start(2)
        game.submit(HOST, "成千上万")
        result = game.judge(HOST, True)
        self.assertFalse(result["handled"])
        self.assertEqual(result["reason"], "not_judge")
        self.assertIsNotNone(game.pending)
        result = game.judge(GUEST, True)
        self.assertTrue(result["handled"])

    def test_pending_judge_timeout_defaults_to_correct(self):
        game = self._start(2)
        game.submit(HOST, "甲乙丙丁")
        result = game.handle_timeout()
        self.assertTrue(result["handled"])
        self.assertTrue(result["correct"])
        self.assertIn("判断超时", result["message"])
        self.assertEqual(game.players[0].score, 1)
        self.assertEqual(game.current_idiom, "甲乙丙丁")
        self.assertIsNone(game.pending)
        self.assertEqual(game.current_player.peer_id, GUEST)

    def test_pending_leave_reassigns_judge_or_voids_answer(self):
        game = self._start(3)
        game.submit(HOST, "甲乙丙丁")
        result = game.player_leave(GUEST)
        self.assertTrue(result["handled"])
        self.assertFalse(result["ended"])
        self.assertEqual(game.pending["judge_id"], GUEST2)
        self.assertEqual(game.current_player.peer_id, GUEST2)
        self.assertIn("改由", result["message"])

        other = self._start(3)
        other.submit(HOST, "甲乙丙丁")
        result = other.player_leave(HOST)
        self.assertTrue(result["handled"])
        self.assertFalse(result["ended"])
        self.assertIsNone(other.pending)
        self.assertEqual(other.current_player.peer_id, GUEST)
        self.assertIn("作废", result["message"])

        last_two = self._start(2)
        last_two.submit(HOST, "甲乙丙丁")
        result = last_two.player_leave(GUEST)
        self.assertTrue(result["ended"])
        self.assertIsNone(last_two.pending)
        self.assertEqual(last_two.winner_id, HOST)

    def test_timeout_eliminates_until_one_survivor_and_ends(self):
        game = self._start(2)
        ended = False
        for _ in range(10):
            result = game.handle_timeout()
            self.assertTrue(result["handled"])
            if result["ended"]:
                ended = True
                break
        self.assertTrue(ended)
        self.assertEqual(game.status, "ended")
        self.assertEqual(game.end_reason, "last_alive")
        self.assertEqual(game.winner_id, GUEST)
        self.assertFalse(game.players[0].alive)
        self.assertEqual(game.players[0].hearts, 0)
        self.assertTrue(game.players[1].alive)
        self.assertEqual(game.alive_count, 1)
        self.assertIn("坚持到最后", game.last_event)

    def test_host_end_settles_by_score(self):
        game = self._start(3)
        game.submit(HOST, "成千上万")
        game.judge(GUEST, True)
        result = game.host_end()
        self.assertTrue(result["handled"])
        self.assertEqual(game.status, "ended")
        self.assertEqual(game.end_reason, "host_end")
        self.assertEqual(game.winner_id, HOST)
        self.assertEqual(game.ranking()[0].peer_id, HOST)
        self.assertIn("房主结束了本局", game.last_event)

    def test_no_auto_swap_for_arbitrary_four_char_answer(self):
        game = self._start(2)
        self.assertNotIn("甲乙丙丁", IDIOM_INDEX)
        result = game.submit(HOST, "甲乙丙丁")
        self.assertTrue(result["ok"])
        self.assertEqual(result["auto_swap"], "")
        judged = game.judge(GUEST, True)
        self.assertTrue(judged["ok"])
        self.assertEqual(game.current_idiom, "甲乙丙丁")
        self.assertIn("甲乙丙丁", game.used)
        self.assertEqual(game.current_player.peer_id, GUEST)

    def test_player_leave_advances_and_can_end_game(self):
        game = self._start(3)
        result = game.player_leave(GUEST2)
        self.assertTrue(result["handled"])
        self.assertFalse(result["ended"])
        self.assertEqual(game.alive_count, 2)
        self.assertEqual(game.current_player.peer_id, HOST)
        result = game.player_leave(GUEST)
        self.assertTrue(result["handled"])
        self.assertTrue(result["ended"])
        self.assertEqual(game.winner_id, HOST)
        self.assertEqual(game.end_reason, "last_alive")

    def test_state_round_trip_and_wire_encoding(self):
        game = self._start(3)
        game.submit(HOST, "成千上万")
        state = game.to_state_dict()
        restored = IdiomGame.from_state_dict(state)
        self.assertIsNotNone(restored)
        self.assertEqual(restored.current_idiom, game.current_idiom)
        self.assertEqual(restored.turn_index, game.turn_index)
        self.assertEqual(restored.used_order, game.used_order)
        self.assertEqual(restored.players[0].score, game.players[0].score)
        self.assertEqual(restored.pending, game.pending)
        raw = encode_sync_state(game)
        decoded = decode_sync_message(raw)
        self.assertEqual(decoded, normalize_state(state))
        self.assertLessEqual(len(raw.encode("utf-8")), MAX_IDIOM_CHAIN_LENGTH)
        self.assertLess(len(encode_line(build_request("req-" + "1" * 8, HOST, "房主", "idiom_sync", raw))), MAX_LINE_BYTES)
        self.assertIsNone(normalize_state({"kind": "state", "room": "bad"}))
        self.assertEqual(decode_sync_message(encode_answer(ROOM, " 万紫千红 ")), {"kind": "answer", "room": ROOM, "text": "万紫千红"})
        self.assertEqual(decode_sync_message(encode_judge(ROOM, True)), {"kind": "judge", "room": ROOM, "correct": True})
        self.assertIsNone(decode_sync_message(json.dumps({"kind": "judge", "room": ROOM, "correct": "yes"})))
        self.assertEqual(decode_sync_message(encode_leave(ROOM)), {"kind": "leave", "room": ROOM})
        self.assertEqual(decode_sync_message(encode_cancel(ROOM)), {"kind": "cancel", "room": ROOM})
        self.assertIsNone(decode_sync_message("not-json"))

    def test_invite_encode_parse_and_payload_limit(self):
        invite_text = encode_invite(ROOM, MODE_EXACT, 20)
        self.assertEqual(parse_invite(invite_text), {"room": ROOM, "mode": MODE_EXACT, "sec": 20})
        self.assertIsNone(parse_invite("bad"))
        self.assertIsNone(parse_invite(json.dumps({"room": "zz", "mode": "x", "sec": 1})))
        long_text = "一" * (MAX_IDIOM_CHAIN_LENGTH + 100)
        cleaned = clean_idiom_chain_text(long_text)
        self.assertLessEqual(len(cleaned.encode("utf-8")), MAX_IDIOM_CHAIN_LENGTH)
        self.assertNotIn("\n", clean_idiom_chain_text("a\nb"))

    def test_protocol_new_actions_and_validation(self):
        self.assertIn("idiom_chain", LAN_ACTIONS)
        self.assertIn("idiom_sync", LAN_ACTIONS)
        invite = encode_invite(ROOM, MODE_HOMOPHONE, 30)
        request = build_request("req-" + "2" * 8, HOST, "房主", "idiom_chain", invite)
        parsed = parse_request(request)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["action"], "idiom_chain")
        self.assertEqual(parse_invite(parsed["text"]), {"room": ROOM, "mode": MODE_HOMOPHONE, "sec": 30})
        sync_request = build_request("req-" + "3" * 8, GUEST, "小红", "idiom_sync", encode_answer(ROOM, "心想事成"))
        parsed_sync = parse_request(sync_request)
        self.assertEqual(parsed_sync["action"], "idiom_sync")
        self.assertEqual(decode_sync_message(parsed_sync["text"])["kind"], "answer")
        self.assertIsNone(parse_request(build_request("req-" + "4" * 8, HOST, "房主", "idiom_chain", "")))
        self.assertIsNone(parse_request(build_request("req-" + "5" * 8, HOST, "房主", "idiom_sync", "")))
        self.assertIn("idiom_sync", AUTO_ACCEPT_ACTIONS)
        self.assertNotIn("idiom_chain", AUTO_ACCEPT_ACTIONS)

    def test_consent_dialog_shows_idiom_summary(self):
        dialog = LanConsentDialog("小明", "idiom_chain", encode_invite(ROOM, MODE_EXACT, 20))
        self.assertIn("邀请你一起玩成语接龙", dialog.hint_label.text())
        self.assertIsNotNone(dialog.quote_label)
        self.assertIn("同字模式", dialog.quote_label.text())
        self.assertIn("20 秒", dialog.quote_label.text())

    def test_rejects_stale_and_malformed_state_payloads(self):
        self.assertIsNone(normalize_state({"kind": "state", "room": ROOM, "players": []}))
        self.assertIsNone(normalize_state(None))
        cleaned = normalize_state(
            {
                "kind": "state",
                "room": ROOM,
                "mode": "weird",
                "seconds": 999,
                "turn": 99,
                "idiom": "太长太长太长",
                "players": [{"id": GUEST, "name": "小红", "score": "2", "hearts": 3, "alive": True}],
            }
        )
        self.assertIsNotNone(cleaned)
        self.assertEqual(cleaned["mode"], MODE_HOMOPHONE)
        self.assertEqual(cleaned["seconds"], 30)
        self.assertEqual(cleaned["turn"], 0)
        self.assertEqual(cleaned["idiom"], "")
        self.assertEqual(cleaned["players"][0]["score"], 2)


class IdiomChainDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _targets(self, count=2):
        peers = [SimpleNamespace(peer_id=str(i) * 32, name=f"小伙伴{i}") for i in range(1, count + 1)]
        return peers

    def test_targets_dialog_defaults_to_homophone_and_validates_selection(self):
        peers = self._targets(2)
        dialog = IdiomChainTargetsDialog(peers)
        try:
            self.assertIsInstance(dialog, DraggableDialogMixin)
            self.assertEqual(dialog.objectName(), "lanDialog")
            self.assertIn("#FFF4DA", dialog.styleSheet())
            self.assertEqual(dialog.selected_mode(), MODE_HOMOPHONE)
            self.assertEqual(dialog.selected_seconds(), 30)
            self.assertEqual(len(dialog.selected_peers()), 2)
            dialog.mode_checkbox.setChecked(True)
            self.assertEqual(dialog.selected_mode(), MODE_EXACT)
            self.assertIn("同字模式", dialog.mode_hint.text())
            dialog._select_seconds(20)
            self.assertEqual(dialog.selected_seconds(), 20)
            for box in dialog.checkboxes:
                box.setChecked(False)
            dialog.accept()
            self.assertNotEqual(dialog.result(), QDialog.DialogCode.Accepted)
            self.assertIn("至少选择一位", dialog.tip_label.text())
            dialog.checkboxes[0].setChecked(True)
            dialog.accept()
            self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
        finally:
            dialog.deleteLater()

    def test_targets_dialog_rejects_more_than_five_peers(self):
        peers = self._targets(6)
        dialog = IdiomChainTargetsDialog(peers)
        try:
            dialog.accept()
            self.assertNotEqual(dialog.result(), QDialog.DialogCode.Accepted)
            self.assertIn("最多选择 5 位", dialog.tip_label.text())
        finally:
            dialog.deleteLater()

    def test_host_game_flow_guest_sync_answer_end_replay(self):
        host = IdiomChainDialog(
            role="host",
            local_id=HOST,
            local_name="房主噜",
            room_id=ROOM,
            mode=MODE_HOMOPHONE,
            turn_seconds=30,
        )
        guest = IdiomChainDialog(
            role="guest",
            local_id=GUEST,
            local_name="小红",
            room_id=ROOM,
            host_id=HOST,
            host_name="房主噜",
        )
        sent: list[tuple[str, str]] = []
        guest_sent: list[tuple[str, str]] = []
        host.sync_requested.connect(lambda pid, payload: sent.append((pid, payload)))
        guest.sync_requested.connect(lambda pid, payload: guest_sent.append((pid, payload)))
        try:
            self.assertIsInstance(host, DraggableDialogMixin)
            self.assertIsInstance(guest, DraggableDialogMixin)
            host.add_invite_target(GUEST, "小红")
            self.assertFalse(host.start_button.isEnabled())
            host.handle_invite_outcome(GUEST, True, "accepted")
            self.assertTrue(host.start_button.isEnabled())
            host.start_button.click()
            self.assertIsNotNone(host.game)
            self.assertEqual(len(sent), 1)
            self.assertEqual(sent[0][0], GUEST)
            first_state = decode_sync_message(sent[0][1])
            self.assertEqual(first_state["status"], "playing")
            guest.handle_sync_message(first_state)
            self.assertFalse(guest.input.isEnabled())

            # 房主第一手提交后进入待判断，下一位客人判断
            host.input.setText("成千上万")
            host.submit_button.click()
            self.assertEqual(host.state["turn"], 1)
            self.assertEqual(host.state["players"][0]["score"], 0)
            self.assertEqual(host.state["pending"]["word"], "成千上万")
            self.assertTrue(host.judge_row.isHidden())
            sent_count_after_host = len(sent)
            self.assertGreater(sent_count_after_host, 1)

            guest.handle_sync_message(decode_sync_message(sent[-1][1]))
            self.assertFalse(guest.input_row.isVisible())
            self.assertFalse(guest.judge_row.isHidden())
            self.assertTrue(guest.judge_correct_button.isEnabled())
            self.assertEqual(guest.state["turn"], 1)
            guest.judge_correct_button.click()
            self.assertEqual(len(guest_sent), 1)
            judge_payload = decode_sync_message(guest_sent[0][1])
            self.assertEqual(judge_payload, {"kind": "judge", "room": ROOM, "correct": True})
            host.handle_guest_message(GUEST, judge_payload)
            self.assertEqual(host.state["players"][0]["score"], 1)
            self.assertIsNone(host.state["pending"])
            self.assertGreater(len(sent), sent_count_after_host)

            guest.handle_sync_message(decode_sync_message(sent[-1][1]))
            self.assertTrue(guest.input.isEnabled())
            self.assertEqual(guest.state["turn"], 1)
            # 提示按钮扣次数并显示可接开头字
            guest.hint_button.click()
            self.assertEqual(guest._hints_left, HINTS_PER_GAME - 1)
            self.assertIn("可接的开头字", guest.hint_label.text())
            guest.input.setText("万紫千红")
            guest.submit_button.click()
            self.assertFalse(guest.input.isEnabled())
            self.assertEqual(len(guest_sent), 2)
            answer_payload = decode_sync_message(guest_sent[1][1])
            self.assertEqual(answer_payload["kind"], "answer")
            host.handle_guest_message(GUEST, answer_payload)
            self.assertEqual(host.state["pending"]["judge_id"], HOST)
            self.assertFalse(host.judge_row.isHidden())
            host.judge_correct_button.click()
            self.assertEqual(host.state["players"][1]["score"], 1)
            self.assertIsNone(host.state["pending"])
            self.assertGreater(len(sent), sent_count_after_host + 1)

            # 房主结束：结算并可再来一局
            host.end_button.click()
            self.assertEqual(host.state["status"], "ended")
            self.assertEqual(host.state["end_reason"], "host_end")
            self.assertFalse(host.replay_button.isHidden())
            self.assertTrue(host.replay_button.isEnabled())
            guest.handle_sync_message(decode_sync_message(sent[-1][1]))
            self.assertEqual(guest.state["status"], "ended")
            self.assertFalse(guest.input_row.isVisible())
            host.replay_button.click()
            self.assertEqual(host.state["status"], "playing")
            self.assertEqual(host.state["turn_no"], 0)
            self.assertEqual(host.state["players"][0]["score"], 0)
        finally:
            host.reject()
            guest.reject()
            host.deleteLater()
            guest.deleteLater()

    def test_guest_hint_limit_and_close_sends_leave(self):
        guest = IdiomChainDialog(
            role="guest",
            local_id=GUEST,
            local_name="小红",
            room_id=ROOM,
            host_id=HOST,
            host_name="房主噜",
        )
        sent: list[tuple[str, str]] = []
        guest.sync_requested.connect(lambda pid, payload: sent.append((pid, payload)))
        try:
            game = IdiomGame.start(ROOM, HOST, [(HOST, "房主噜"), (GUEST, "小红")], start_idiom="心想事成")
            game.submit(HOST, "成千上万")
            game.judge(GUEST, True)
            guest.handle_sync_message(decode_sync_message(encode_sync_state(game)))
            self.assertTrue(guest.input.isEnabled())
            for _ in range(HINTS_PER_GAME):
                guest.hint_button.click()
            self.assertEqual(guest._hints_left, 0)
            self.assertFalse(guest.hint_button.isEnabled())
            guest.reject()
            self.assertEqual(len(sent), 1)
            self.assertEqual(sent[0][0], HOST)
            leave_payload = decode_sync_message(sent[0][1])
            self.assertEqual(leave_payload, {"kind": "leave", "room": ROOM})
        finally:
            guest.deleteLater()

    def test_guest_cancel_and_host_events_from_guests(self):
        host = IdiomChainDialog(
            role="host", local_id=HOST, local_name="房主", room_id=ROOM, mode=MODE_HOMOPHONE
        )
        guest = IdiomChainDialog(
            role="guest", local_id=GUEST, local_name="小红", room_id=ROOM, host_id=HOST, host_name="房主"
        )
        host_sent: list[tuple[str, str]] = []
        host.sync_requested.connect(lambda pid, payload: host_sent.append((pid, payload)))
        try:
            host.add_invite_target(GUEST, "小红")
            host.handle_invite_outcome(GUEST, True, "accepted")
            host.start_button.click()
            host.handle_guest_message(GUEST, {"kind": "leave", "room": ROOM})
            self.assertEqual(host.state["status"], "ended")
            self.assertEqual(host.state["winner"], HOST)
            # 客人在大厅直接关窗：收到房主取消消息后关闭，且不会回发离开消息
            guest_sent: list[tuple[str, str]] = []
            guest.sync_requested.connect(lambda pid, payload: guest_sent.append((pid, payload)))
            guest.handle_sync_message({"kind": "cancel", "room": ROOM})
            self.assertTrue(guest._remote_closed)
            self.assertEqual(guest_sent, [])
        finally:
            host.reject()
            guest.deleteLater()
            host.deleteLater()


class LanControllerIdiomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from tests.test_lan import FakeService, _peer, default_settings
        from lulu_pet.assets import AssetManager
        from lulu_pet.controller import PetController
        from lulu_pet.pet_window import PetWindow
        from lulu_pet.settings import SettingsStore

        self.tmp = tempfile.TemporaryDirectory()
        self.store = LanStore(Path(self.tmp.name) / "lan.json")
        self.fake = FakeService([_peer(GUEST, "小红"), _peer(GUEST2, "小蓝")])
        settings = default_settings()
        controller = PetController(AssetManager(None), settings.speech_interval_seconds, settings.contract_name)
        self.window = PetWindow(controller, settings, SettingsStore(Path(self.tmp.name) / "settings.json"))
        self.lan = LanController(self.window, store=self.store, service=self.fake, poll_interval_ms=10 ** 9)
        self.window.lan_controller = self.lan
        self.window.show()
        self.original_ask = mock.patch("lulu_pet.lan_controller.LanConsentDialog.ask", return_value=True)
        self.ask_patch = self.original_ask.start()

    def tearDown(self):
        self.ask_patch.stop()
        self.lan.stop()
        self.window.close()
        self.tmp.cleanup()

    def test_lan_menu_contains_idiom_chain_entry(self):
        from tests.test_menus import action_texts, submenu_by_text

        lan_menu = submenu_by_text(self.window.context_menu(), "局域网小伙伴")
        self.assertIn("成语接龙（多人）", action_texts(lan_menu))
        peer_menu = submenu_by_text(lan_menu, "小红（在线）")
        self.assertNotIn("成语接龙", action_texts(peer_menu))

    def test_idiom_chain_multi_invites_selected_peers_and_tracks_consent(self):
        from lulu_pet.idiom_chain import parse_invite

        peers = self.fake.peers()
        with mock.patch(
            "lulu_pet.lan_controller.IdiomChainTargetsDialog.ask",
            return_value=(peers, MODE_EXACT, 20),
        ):
            self.lan.idiom_chain_multi()
        dialog = self.lan._active_idiom_chain
        self.assertIsNotNone(dialog)
        self.assertEqual(dialog.role, "host")
        self.assertEqual(dialog.room_id.__len__(), 10)
        self.assertTrue(
            self._wait(lambda: len(self.fake.sent) >= 2)
        )
        actions = [action for _pid, action, _text in self.fake.sent]
        self.assertEqual(actions, ["idiom_chain", "idiom_chain"])
        invites = [parse_invite(text) for _pid, _action, text in self.fake.sent]
        self.assertEqual({invite["mode"] for invite in invites}, {MODE_EXACT})
        self.assertEqual({invite["sec"] for invite in invites}, {20})
        self.assertEqual({invite["room"] for invite in invites}, {dialog.room_id})
        self.assertFalse(dialog.start_button.isEnabled())
        self.lan._handle_outcome(LanOutcome("idiom_chain", "小红", True, "accepted", peer_id=GUEST))
        self.assertTrue(dialog.start_button.isEnabled())
        dialog.reject()

    def test_incoming_idiom_invite_opens_guest_room_after_consent(self):
        from lulu_pet.idiom_chain import encode_invite

        invite = encode_invite(ROOM, MODE_HOMOPHONE, 30)
        self.fake.events.put(
            ("incoming", IncomingRequest("req-idiom01", self.fake.peers()[0], "idiom_chain", invite))
        )
        self.lan._poll()
        self.assertEqual(self.fake.responded[-1][1:], (True, "accepted"))
        dialog = self.lan._active_idiom_chain
        self.assertIsNotNone(dialog)
        self.assertEqual(dialog.role, "guest")
        self.assertEqual(dialog.room_id, ROOM)
        self.assertEqual(dialog.host_id, GUEST)
        dialog.reject()

    def test_incoming_idiom_invite_rejected_when_invalid_or_busy(self):
        from lulu_pet.idiom_chain import encode_invite

        self.fake.events.put(
            ("incoming", IncomingRequest("req-idiom02", self.fake.peers()[0], "idiom_chain", "bad-json"))
        )
        self.lan._poll()
        self.assertEqual(self.fake.responded[-1][1:], (False, "invalid"))
        invite = encode_invite(ROOM, MODE_HOMOPHONE, 30)
        self.fake.events.put(
            ("incoming", IncomingRequest("req-idiom03", self.fake.peers()[0], "idiom_chain", invite))
        )
        self.lan._poll()
        self.assertIsNotNone(self.lan._active_idiom_chain)
        self.fake.events.put(
            ("incoming", IncomingRequest("req-idiom04", self.fake.peers()[1], "idiom_chain", invite))
        )
        self.lan._poll()
        self.assertEqual(self.fake.responded[-1][1:], (False, "busy"))
        self.lan._active_idiom_chain.reject()

    def test_incoming_idiom_sync_routes_state_to_guest_dialog(self):
        from lulu_pet.idiom_chain import decode_sync_message, encode_invite

        invite = encode_invite(ROOM, MODE_HOMOPHONE, 30)
        self.fake.events.put(
            ("incoming", IncomingRequest("req-idiom05", self.fake.peers()[0], "idiom_chain", invite))
        )
        self.lan._poll()
        game = IdiomGame.start(ROOM, GUEST, [(GUEST, "小红"), (self.lan.identity.peer_id, "Win202599")], start_idiom="心想事成")
        self.fake.events.put(
            ("incoming", IncomingRequest("req-idiom06", self.fake.peers()[0], "idiom_sync", encode_sync_state(game)))
        )
        self.lan._poll()
        dialog = self.lan._active_idiom_chain
        self.assertEqual(dialog.state["idiom"], "心想事成")
        self.assertEqual(dialog.state["status"], "playing")
        dialog.reject()

    def test_idiom_sync_outcome_does_not_bubble(self):
        self.lan._handle_outcome(LanOutcome("idiom_sync", "小红", True, "accepted", "idiom_sync", GUEST))
        self.assertFalse(self.window._bubble.isVisible())
        self.lan._handle_outcome(LanOutcome("idiom_chain", "小红", True, "accepted", "", GUEST))

    @staticmethod
    def _wait(predicate, timeout=3.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            time.sleep(0.02)
        return predicate()


if __name__ == "__main__":
    unittest.main()
