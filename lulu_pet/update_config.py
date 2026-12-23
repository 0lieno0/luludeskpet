from __future__ import annotations

import os


# 更新源：GitHub Releases 上的 latest.json（由 scripts/publish_update.py 生成）
DEFAULT_MANIFEST_URL = "https://github.com/0lieno0/luludeskpet/releases/latest/download/latest.json"

# GitHub 直连不稳定时按顺序回退的加速镜像（下载内容仍会用 SHA256 严格校验）
MIRROR_PREFIXES = (
    "https://gh-proxy.com/",
    "https://ghfast.top/",
)


def mirror_urls(url: str, *, prefer_mirrors: bool = False) -> list[str]:
    """返回某个 GitHub 地址的候选列表：默认原始地址在前；prefer_mirrors=True 时镜像在前。"""
    url = (url or "").strip()
    if not url:
        return []
    urls = [url]
    mirrors: list[str] = []
    if url.startswith("https://github.com/") or url.startswith("http://github.com/"):
        for prefix in MIRROR_PREFIXES:
            candidate = prefix + url
            if candidate not in urls and candidate not in mirrors:
                mirrors.append(candidate)
    if prefer_mirrors:
        return mirrors + urls
    return urls + mirrors


def manifest_urls() -> list[str]:
    """更新清单候选地址；LULU_UPDATE_MANIFEST_URL 可覆盖（便于本地演练）。"""
    override = os.environ.get("LULU_UPDATE_MANIFEST_URL", "").strip()
    if override:
        return [override]
    return mirror_urls(DEFAULT_MANIFEST_URL)


def manifest_url() -> str:
    """更新清单主地址。"""
    return manifest_urls()[0]
