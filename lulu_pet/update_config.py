from __future__ import annotations

import os


# 发布到 GitHub Releases 后，把 OWNER/REPO 替换成实际仓库，例如：
# https://github.com/your-name/lulu-desktop-pet/releases/latest/download/latest.json
DEFAULT_MANIFEST_URL = "https://github.com/OWNER/REPO/releases/latest/download/latest.json"


def manifest_url() -> str:
    """更新清单地址；可用 LULU_UPDATE_MANIFEST_URL 覆盖（便于本地演练/镜像）。"""
    override = os.environ.get("LULU_UPDATE_MANIFEST_URL", "").strip()
    return override or DEFAULT_MANIFEST_URL
