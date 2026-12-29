"""局域网互动本地身份：只保存本机随机 peer_id 和可修改的昵称。"""
from __future__ import annotations

import json
import socket
from dataclasses import dataclass
from pathlib import Path

from .lan_protocol import DEFAULT_DISPLAY_NAME, clean_mood, clean_name, clean_peer_id, new_peer_id
from .paths import user_lan_store_path


@dataclass(frozen=True)
class LanIdentity:
    peer_id: str
    display_name: str
    mood: str = ""


def default_display_name() -> str:
    try:
        hostname = socket.gethostname()
    except OSError:
        hostname = ""
    name = clean_name(hostname, DEFAULT_DISPLAY_NAME)
    if name == DEFAULT_DISPLAY_NAME:
        return name
    return name[:16]


class LanStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path is not None else user_lan_store_path()

    def load(self) -> LanIdentity:
        peer_id = ""
        display_name = default_display_name()
        mood = ""
        try:
            if self.path.exists():
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    peer_id = clean_peer_id(data.get("peer_id")) or ""
                    if isinstance(data.get("display_name"), str):
                        display_name = clean_name(data.get("display_name"), display_name)
                    mood = clean_mood(data.get("mood"))
        except (OSError, ValueError):
            pass
        if not peer_id:
            peer_id = new_peer_id()
            identity = LanIdentity(peer_id=peer_id, display_name=display_name, mood=mood)
            self.save(identity)
            return identity
        return LanIdentity(peer_id=peer_id, display_name=display_name, mood=mood)

    def save(self, identity: LanIdentity) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "peer_id": identity.peer_id,
            "display_name": clean_name(identity.display_name),
            "mood": clean_mood(getattr(identity, "mood", "")),
        }
        temp_path = self.path.with_name(self.path.name + ".tmp")
        temp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        temp_path.replace(self.path)
