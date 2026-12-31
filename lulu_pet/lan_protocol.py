"""局域网互动协议的纯数据处理：只做校验与序列化，不碰网络和界面。"""
from __future__ import annotations

import json
import math
import re
import uuid
from typing import Any

from .models import (
    DEFAULT_CHARACTER_SCALE_PERCENT,
    clamp_character_scale_percent,
    is_supported_character_file,
)


LAN_MAGIC = "lulu-lan-pet"
LAN_PROTOCOL_VERSION = 1
DEFAULT_DISCOVERY_PORT = 45811
MAX_DATAGRAM_BYTES = 2048
# 整行 JSON 上限；你画我猜的矢量画作可达 MAX_DRAW_GUESS_LENGTH 字节，整行需留足余量。
MAX_LINE_BYTES = 16384
MAX_NAME_LENGTH = 16
MAX_MOOD_LENGTH = 12
MAX_MESSAGE_LENGTH = 60
MAX_DRAW_GUESS_LENGTH = 12000
MAX_DRAW_WORD_LENGTH = 12
MAX_IDIOM_CHAIN_LENGTH = 12000
MAX_DRAW_STROKES = 300
MAX_DRAW_POINTS_PER_STROKE = 512
# 画作超长时逐档增大容差做折线简化（0 表示不简化、原样保留）；只简化形状，不丢笔画、不截尾。
DRAW_SIMPLIFY_TOLERANCES = (0.0, 0.5, 0.8, 1.2, 1.8, 2.5, 3.5, 5.0, 7.0, 10.0, 14.0, 20.0, 28.0, 40.0, 64.0, 96.0, 128.0)
DRAW_CANVAS_SIZE = 256
DRAW_GUESS_COLORS = 13  # 12 种颜色（0–11）+ 橡皮（12）
DRAW_BRUSH_MIN_WIDTH = 2
DRAW_BRUSH_DEFAULT_WIDTH = 6
DRAW_BRUSH_MAX_WIDTH = 12
MAX_CHARACTER_TRANSFER_BYTES = 25 * 1024 * 1024
PROMPT_RATE_LIMIT = 4
PROMPT_RATE_WINDOW_SECONDS = 30.0
CONSENT_TIMEOUT_SECONDS = 35.0
REQUEST_TIMEOUT_SECONDS = 40.0

LAN_ACTIONS = ("poke", "message", "visit", "cat_toy", "treat", "prank", "draw_guess", "remind_update", "idiom_chain", "idiom_sync")
LAN_STATUSES = ("online", "focus", "rest")
LAN_TREATS = {
    "milk_tea": "奶茶",
    "fish_snack": "小鱼干",
    "cake": "小蛋糕",
    "ice_cream": "冰淇淋",
    "coffee": "咖啡",
}
DEFAULT_TREAT = "milk_tea"
LAN_PRANKS = {
    "sunglasses": "墨镜",
    "santa_hat": "圣诞帽",
    "note": "纸条",
}
DEFAULT_PRANK = "sunglasses"
PRANK_DURATION_SECONDS = 15.0
DEFAULT_DISPLAY_NAME = "噜噜小伙伴"
DEFAULT_CHARACTER_FILE = "qq_lulu_12.gif"

_PEER_ID_PATTERN = re.compile(r"^[0-9a-f]{8,64}$")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_VERSION_PATTERN = re.compile(r"^\d{1,3}(?:\.\d{1,3}){0,2}$")


def new_peer_id() -> str:
    return uuid.uuid4().hex


def new_request_id() -> str:
    return uuid.uuid4().hex


def clean_name(value: Any, fallback: str = DEFAULT_DISPLAY_NAME) -> str:
    if not isinstance(value, str):
        return fallback
    text = " ".join(_CONTROL_CHARS.sub(" ", value).split())
    text = text[:MAX_NAME_LENGTH].strip()
    return text or fallback


def clean_peer_id(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip().lower()
    return text if _PEER_ID_PATTERN.fullmatch(text) else None


def clean_character_file(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    name = value.strip()
    if not is_supported_character_file(name):
        return ""
    return name


def clean_character_size(value: Any) -> int:
    """串门时附带的形象图片字节数：0 表示不带，超过上限视为不带。"""
    if isinstance(value, bool):
        return 0
    if isinstance(value, float):
        if not value.is_integer():
            return 0
        value = int(value)
    elif not isinstance(value, (int, str)):
        return 0
    try:
        size = int(value)
    except (TypeError, ValueError):
        return 0
    return size if 0 < size <= MAX_CHARACTER_TRANSFER_BYTES else 0


def clean_character_sha256(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    text = value.strip().lower()
    if len(text) != 64 or any(ch not in "0123456789abcdef" for ch in text):
        return ""
    return text


def clean_scale_percent(value: Any) -> int:
    """形象大小百分比：非法值回退 100%，数值越界按 50%–500% 夹取。"""
    if isinstance(value, bool):
        return DEFAULT_CHARACTER_SCALE_PERCENT
    if isinstance(value, float):
        if not value.is_integer():
            return DEFAULT_CHARACTER_SCALE_PERCENT
        value = int(value)
    elif not isinstance(value, (int, str)):
        return DEFAULT_CHARACTER_SCALE_PERCENT
    return clamp_character_scale_percent(value)


def clean_text(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    text = " ".join(_CONTROL_CHARS.sub(" ", value).split())
    return text[:MAX_MESSAGE_LENGTH].strip()


def clean_mood(value: Any) -> str:
    """心情签名：短文本，允许为空（不展示）。"""
    if not isinstance(value, str):
        return ""
    text = " ".join(_CONTROL_CHARS.sub(" ", value).split())
    return text[:MAX_MOOD_LENGTH].strip()


def clean_treat(value: Any) -> str:
    return value if isinstance(value, str) and value in LAN_TREATS else ""


def clean_prank(value: Any) -> str:
    return value if isinstance(value, str) and value in LAN_PRANKS else ""


def clean_version(value: Any) -> str:
    """版本号清洗：允许 v1.24 或 1.24.0，返回不带 v 的规范形式；非法返回空串。"""
    if not isinstance(value, str):
        return ""
    text = value.strip().lower()
    if text.startswith("v"):
        text = text[1:]
    return text if _VERSION_PATTERN.fullmatch(text) else ""


def clean_draw_word(value: Any) -> str:
    """你画我猜的词条：短文本且不含协议分隔符。"""
    if not isinstance(value, str):
        return ""
    text = " ".join(_CONTROL_CHARS.sub(" ", value).split())
    for ch in "|/;,":
        text = text.replace(ch, "")
    return text[:MAX_DRAW_WORD_LENGTH].strip()


def clean_draw_guess_text(value: Any) -> str:
    """你画我猜载荷：按 UTF-8 字节安全截断，确保整行不超过 MAX_LINE_BYTES。"""
    if not isinstance(value, str):
        return ""
    text = _CONTROL_CHARS.sub(" ", value)
    return text.encode("utf-8")[:MAX_DRAW_GUESS_LENGTH].decode("utf-8", "ignore").strip()


def clean_idiom_chain_text(value: Any) -> str:
    """成语接龙载荷（邀请设置或房间状态 JSON）：按 UTF-8 字节截断，保证整行不超限。"""
    if not isinstance(value, str):
        return ""
    text = _CONTROL_CHARS.sub(" ", value)
    return text.encode("utf-8")[:MAX_IDIOM_CHAIN_LENGTH].decode("utf-8", "ignore").strip()


def _clean_stroke_points(stroke: dict) -> list[tuple[int, int]]:
    """把一笔的点位收敛成 0..DRAW_CANVAS_SIZE 的整数点，去掉非法点和紧挨着的重复点。"""
    points: list[tuple[int, int]] = []
    for point in stroke.get("points", []) or []:
        if not (isinstance(point, (tuple, list)) and len(point) == 2):
            continue
        try:
            x, y = int(point[0]), int(point[1])
        except (TypeError, ValueError):
            continue
        if 0 <= x <= DRAW_CANVAS_SIZE and 0 <= y <= DRAW_CANVAS_SIZE:
            if not points or points[-1] != (x, y):
                points.append((x, y))
    return points


def _rdp(points: list[tuple[int, int]], epsilon: float) -> list[tuple[int, int]]:
    """Ramer–Douglas–Peucker 折线简化（迭代实现，首尾点一定保留）。"""
    if len(points) < 3 or epsilon <= 0:
        return list(points)
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        start, end = stack.pop()
        if end <= start + 1:
            continue
        x1, y1 = points[start]
        x2, y2 = points[end]
        dx, dy = x2 - x1, y2 - y1
        seg_len_sq = dx * dx + dy * dy
        seg_len = math.sqrt(seg_len_sq)
        max_dist = -1.0
        index = -1
        for i in range(start + 1, end):
            px, py = points[i]
            if seg_len_sq == 0:
                dist = math.hypot(px - x1, py - y1)
            else:
                dist = abs(dy * px - dx * py + x2 * y1 - y2 * x1) / seg_len
            if dist > max_dist:
                max_dist = dist
                index = i
        if max_dist > epsilon and index != -1:
            keep[index] = True
            stack.append((start, index))
            stack.append((index, end))
    return [point for point, kept in zip(points, keep) if kept]


def _simplify_stroke_points(points: list[tuple[int, int]], tolerance: float, max_points: int) -> list[tuple[int, int]]:
    """按容差简化一笔；容差为 0 且点数没超限时原样返回。"""
    if len(points) <= 2:
        return list(points)
    simplified = list(points) if tolerance <= 0 else _rdp(points, tolerance)
    limit = tolerance
    while len(simplified) > max_points:
        limit = max(limit * 2, 1.0)
        simplified = _rdp(points, limit)
    return simplified


def _stroke_prefix(color: int, width: int) -> str:
    return f"c{color}" if width == DRAW_BRUSH_DEFAULT_WIDTH else f"c{color}w{width}"


def _encode_stroke_segments(prepared: list[tuple[int, int, list[tuple[int, int]]]], tolerance: float) -> str:
    segments: list[str] = []
    for color, width, points in prepared:
        simplified = _simplify_stroke_points(points, tolerance, MAX_DRAW_POINTS_PER_STROKE)
        coords = ",".join(f"{x},{y}" for x, y in simplified)
        segments.append(f"{_stroke_prefix(color, width)};{coords}|")
    return "".join(segments)


def encode_draw_payload(answer: str, options: list[str], strokes: list[dict]) -> str:
    """把谜底、3 个选项（或空列表表示自定义出题的输入作答）与矢量笔迹编码为紧凑文本。

    画作超出 MAX_DRAW_GUESS_LENGTH 时不会截断或丢弃笔画：先逐档提高折线简化容差（RDP）
    压缩点数，尽量保住整幅画的形状与每一笔；容差为 0 且大小未超限时原样编码。
    """
    word = clean_draw_word(answer)
    opts: list[str] = []
    if options:
        for option in options[:3]:
            cleaned = clean_draw_word(option)
            if cleaned and cleaned not in opts:
                opts.append(cleaned)
        if not word or word not in opts or len(opts) != 3:
            return ""
    elif not word:
        return ""
    header = f"{word}|{'/'.join(opts)}|"

    prepared: list[tuple[int, int, list[tuple[int, int]]]] = []
    for stroke in list(strokes)[:MAX_DRAW_STROKES]:
        if not isinstance(stroke, dict):
            continue
        color = stroke.get("color", 0)
        if not isinstance(color, int) or isinstance(color, bool) or not 0 <= color < DRAW_GUESS_COLORS:
            continue
        width = stroke.get("width", DRAW_BRUSH_DEFAULT_WIDTH)
        if (
            not isinstance(width, int)
            or isinstance(width, bool)
            or not DRAW_BRUSH_MIN_WIDTH <= width <= DRAW_BRUSH_MAX_WIDTH
        ):
            width = DRAW_BRUSH_DEFAULT_WIDTH
        points = _clean_stroke_points(stroke)
        if points:
            prepared.append((color, width, points))
    if not prepared:
        return header

    budget = MAX_DRAW_GUESS_LENGTH
    for tolerance in DRAW_SIMPLIFY_TOLERANCES:
        candidate = header + _encode_stroke_segments(prepared, tolerance)
        if len(candidate.encode("utf-8")) <= budget:
            return candidate
    # 极端兜底：每笔只保留首尾两点（笔画数量与顺序仍完整，正常画作走不到这里）
    endpoints = [(color, width, [points[0]] if len(points) == 1 else [points[0], points[-1]]) for color, width, points in prepared]
    return header + _encode_stroke_segments(endpoints, 0.0)


def decode_draw_payload(value: Any) -> dict[str, Any] | None:
    """解析你画我猜载荷；非法或字段缺失返回 None。"""
    if not isinstance(value, str):
        return None
    raw = clean_draw_guess_text(value)
    parts = raw.split("|")
    if len(parts) < 3:
        return None
    answer = clean_draw_word(parts[0])
    if not answer:
        return None
    options_text = parts[1].strip()
    if options_text:
        options = [clean_draw_word(part) for part in options_text.split("/")]
        if len(options) != 3 or any(not item for item in options) or len(set(options)) != 3:
            return None
        if answer not in options:
            return None
    else:
        # 自定义出题：不带选项，由接收方输入答案猜测
        options = []
    strokes: list[dict] = []
    for segment in parts[2:]:
        if not segment:
            continue
        if ";" not in segment:
            return None
        color_text, points_text = segment.split(";", 1)
        match = re.fullmatch(r"c(\d{1,2})(?:w(\d{1,2}))?", color_text)
        if not match:
            return None
        color = int(match.group(1))
        if not 0 <= color < DRAW_GUESS_COLORS:
            return None
        width_text = match.group(2)
        if width_text is not None:
            width = int(width_text)
            if not DRAW_BRUSH_MIN_WIDTH <= width <= DRAW_BRUSH_MAX_WIDTH:
                return None
        coords = points_text.split(",")
        if len(coords) % 2 or len(coords) // 2 > MAX_DRAW_POINTS_PER_STROKE:
            return None
        points: list[tuple[int, int]] = []
        for index in range(0, len(coords), 2):
            if not (coords[index].isdigit() and coords[index + 1].isdigit()):
                return None
            x, y = int(coords[index]), int(coords[index + 1])
            if x > DRAW_CANVAS_SIZE or y > DRAW_CANVAS_SIZE:
                return None
            points.append((x, y))
        if points:
            stroke: dict[str, Any] = {"color": color, "points": points}
            # 默认粗细沿用旧格式，不写 width 字段，保证老画作数据完全一致
            if width_text is not None:
                stroke["width"] = int(width_text)
            strokes.append(stroke)
    if len(strokes) > MAX_DRAW_STROKES:
        return None
    return {"answer": answer, "options": options, "strokes": strokes}


def version_key(value: Any) -> tuple[int, ...]:
    """把版本号转成可比较的元组；非法版本号返回空元组。"""
    text = clean_version(value)
    if not text:
        return ()
    parts = [int(part) for part in text.split(".")]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def _action_text(action: str, value: Any) -> str:
    """按动作类型清洗请求里附带的 text 字段。"""
    if action == "message":
        return clean_text(value)
    if action == "treat":
        return clean_treat(value) or DEFAULT_TREAT
    if action == "prank":
        return clean_prank(value) or DEFAULT_PRANK
    if action == "remind_update":
        return clean_version(value)
    if action == "draw_guess":
        return clean_draw_guess_text(value)
    if action in ("idiom_chain", "idiom_sync"):
        return clean_idiom_chain_text(value)
    return ""


def clean_request_text(action: str, value: Any) -> str:
    """按动作选择请求 text 的清洗规则（普通消息最多 60 字，画作/成语接龙可达对应上限字节）。"""
    if action == "draw_guess":
        return clean_draw_guess_text(value)
    if action in ("idiom_chain", "idiom_sync"):
        return clean_idiom_chain_text(value)
    return clean_text(value)


def clean_status(value: Any) -> str:
    return value if value in LAN_STATUSES else "online"


def clean_action(value: Any) -> str:
    return value if value in LAN_ACTIONS else ""


def clean_port(value: Any) -> int:
    try:
        port = int(value)
    except (TypeError, ValueError):
        return 0
    return port if 1 <= port <= 65535 else 0


def clean_request_id(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip().lower()
    if len(text) < 8 or len(text) > 64:
        return None
    allowed = "abcdefghijklmnopqrstuvwxyz0123456789_-"
    return text if all(ch in allowed for ch in text) else None


def _valid_magic(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    if payload.get("magic") != LAN_MAGIC:
        return False
    if payload.get("v") != LAN_PROTOCOL_VERSION:
        return False
    return True


def encode_line(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"


def decode_json_line(line: bytes) -> dict[str, Any] | None:
    if not isinstance(line, (bytes, bytearray)) or len(line) > MAX_LINE_BYTES:
        return None
    try:
        payload = json.loads(bytes(line).decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def build_beacon(
    peer_id: str,
    name: str,
    character_file: str,
    tcp_port: int,
    status: str = "online",
    scale_percent: int = DEFAULT_CHARACTER_SCALE_PERCENT,
    mood: str = "",
) -> dict[str, Any]:
    return {
        "magic": LAN_MAGIC,
        "v": LAN_PROTOCOL_VERSION,
        "kind": "beacon",
        "peer_id": peer_id,
        "name": clean_name(name),
        "mood": clean_mood(mood),
        "character_file": clean_character_file(character_file) or DEFAULT_CHARACTER_FILE,
        "scale_percent": clean_scale_percent(scale_percent),
        "tcp_port": clean_port(tcp_port),
        "status": clean_status(status),
    }


def parse_beacon(data: bytes) -> dict[str, Any] | None:
    if not isinstance(data, (bytes, bytearray)) or len(data) > MAX_DATAGRAM_BYTES:
        return None
    try:
        payload = json.loads(bytes(data).decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not _valid_magic(payload) or payload.get("kind") != "beacon":
        return None
    peer_id = clean_peer_id(payload.get("peer_id"))
    tcp_port = clean_port(payload.get("tcp_port"))
    if peer_id is None or tcp_port == 0:
        return None
    return {
        "peer_id": peer_id,
        "name": clean_name(payload.get("name")),
        "mood": clean_mood(payload.get("mood")),
        "character_file": clean_character_file(payload.get("character_file")) or DEFAULT_CHARACTER_FILE,
        "scale_percent": clean_scale_percent(payload.get("scale_percent")),
        "tcp_port": tcp_port,
        "status": clean_status(payload.get("status")),
    }


def build_request(
    request_id: str,
    peer_id: str,
    name: str,
    action: str,
    text: str = "",
    character_file: str = "",
    scale_percent: int = DEFAULT_CHARACTER_SCALE_PERCENT,
    character_size: int = 0,
    character_sha256: str = "",
) -> dict[str, Any]:
    payload = {
        "magic": LAN_MAGIC,
        "v": LAN_PROTOCOL_VERSION,
        "kind": "request",
        "request_id": request_id,
        "peer_id": peer_id,
        "name": clean_name(name),
        "character_file": clean_character_file(character_file) or DEFAULT_CHARACTER_FILE,
        "scale_percent": clean_scale_percent(scale_percent),
        "action": clean_action(action),
        "text": _action_text(action, text),
    }
    # 自定义形象只在「过去串门」时随请求附带原始图片字节（紧跟在 JSON 行之后发送）。
    size = clean_character_size(character_size) if action == "visit" else 0
    digest = clean_character_sha256(character_sha256) if size else ""
    if size and digest:
        payload["character_size"] = size
        payload["character_sha256"] = digest
    return payload


def parse_request(payload: Any) -> dict[str, Any] | None:
    if not _valid_magic(payload) or payload.get("kind") != "request":
        return None
    request_id = clean_request_id(payload.get("request_id"))
    peer_id = clean_peer_id(payload.get("peer_id"))
    action = clean_action(payload.get("action"))
    if request_id is None or peer_id is None or not action:
        return None
    text = _action_text(action, payload.get("text"))
    if action == "message" and not text:
        return None
    if action == "draw_guess" and decode_draw_payload(text) is None:
        return None
    if action in ("idiom_chain", "idiom_sync") and not text:
        return None
    size = clean_character_size(payload.get("character_size")) if action == "visit" else 0
    digest = clean_character_sha256(payload.get("character_sha256")) if size else ""
    if not digest:
        size = 0
    return {
        "request_id": request_id,
        "peer_id": peer_id,
        "name": clean_name(payload.get("name")),
        "character_file": clean_character_file(payload.get("character_file")) or DEFAULT_CHARACTER_FILE,
        "scale_percent": clean_scale_percent(payload.get("scale_percent")),
        "action": action,
        "text": text,
        "character_size": size,
        "character_sha256": digest,
    }


def build_response(request_id: str, accepted: bool, reason: str = "") -> dict[str, Any]:
    return {
        "magic": LAN_MAGIC,
        "v": LAN_PROTOCOL_VERSION,
        "kind": "response",
        "request_id": request_id,
        "accepted": bool(accepted),
        "reason": clean_reason(reason),
    }


def parse_response(payload: Any) -> dict[str, Any] | None:
    if not _valid_magic(payload) or payload.get("kind") != "response":
        return None
    request_id = clean_request_id(payload.get("request_id"))
    if request_id is None:
        return None
    return {
        "request_id": request_id,
        "accepted": bool(payload.get("accepted", False)),
        "reason": clean_reason(payload.get("reason")),
    }


def clean_reason(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    text = _CONTROL_CHARS.sub("", value).strip().lower()
    return text[:32]
