from __future__ import annotations

import queue
import threading
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from .dialog_drag import DraggableDialogMixin
from .paths import updates_dir
from .update_config import mirror_urls
from .updater import (
    MAX_MANIFEST_BYTES,
    USER_AGENT,
    UpdateCancelled,
    UpdateError,
    UpdateInfo,
    download_update,
    extract_update,
    is_newer_version,
    parse_manifest,
)


UPDATE_DIALOG_STYLE = """
QDialog#updateDialog {
    background-color: #FFF4DA;
    border: 1px solid #8F6346;
    border-radius: 10px;
}
QLabel#titleLabel {
    color: #3B271C;
    font-size: 17px;
    font-weight: 700;
}
QLabel#hintLabel {
    color: #8A6A50;
    font-size: 12px;
}
QLabel#statusLabel {
    color: #4E3121;
    font-size: 14px;
    font-weight: 700;
}
QLabel#notesLabel {
    color: #6F4A33;
    font-size: 12px;
    background-color: #FFF9EC;
    border: 1px solid #E7CFA6;
    border-radius: 8px;
    padding: 8px;
}
QProgressBar#updateProgress {
    background-color: #F2DFC0;
    border: none;
    border-radius: 4px;
    min-height: 8px;
    max-height: 8px;
}
QProgressBar#updateProgress::chunk {
    background-color: #D9853E;
    border-radius: 4px;
}
QPushButton {
    min-width: 78px;
    min-height: 28px;
    border-radius: 8px;
    padding: 5px 14px;
    font-size: 13px;
}
QPushButton#primaryButton {
    background-color: #7B4D32;
    color: #FFF8E8;
    border: 1px solid #5D3825;
    font-weight: 700;
}
QPushButton#primaryButton:hover {
    background-color: #8F5A3A;
}
QPushButton#secondaryButton {
    background-color: #FFEBC7;
    color: #5C3A27;
    border: 1px solid #D8B487;
}
QPushButton#secondaryButton:hover {
    background-color: #F7D9A8;
}
QPushButton#closeButton {
    background-color: #FFEBC7;
    color: #5C3A27;
    border: 1px solid #D8B487;
    border-radius: 12px;
    min-width: 24px;
    min-height: 24px;
    max-width: 24px;
    max-height: 24px;
    padding: 0;
}
QPushButton#closeButton:hover {
    background-color: #F7D9A8;
}
"""


class _FatalCheckError(UpdateError):
    """404 等无需继续尝试镜像的错误。"""


def _valid_http_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc)


def _fetch_manifest_url(url: str, timeout: float = 12.0) -> UpdateInfo:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Cache-Control": "no-cache",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(MAX_MANIFEST_BYTES + 1)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise _FatalCheckError("找不到更新清单（404），可能还没有发布新版本") from exc
        raise UpdateError(f"检查更新失败（服务器返回 {exc.code}）") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(exc, TimeoutError) or isinstance(reason, TimeoutError) or "timed out" in str(reason).lower():
            raise UpdateError("检查更新超时，请检查网络后重试") from exc
        raise UpdateError(f"检查更新失败，请检查网络后重试：{reason}") from exc
    if len(raw) > MAX_MANIFEST_BYTES:
        raise UpdateError("更新清单过大，已拒绝")
    return parse_manifest(raw)


def _format_bytes(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size} B"


class UpdateDialog(DraggableDialogMixin, QDialog):
    """检查更新 / 下载 / 校验 / 解压；准备完成后 accept()，由调用方启动更新助手。

    网络与解压放在后台线程（Python urllib），通过队列回传事件给 Qt 主线程：
    避免 QtNetwork 在真实 HTTPS 请求后退出时触发底层 SSL 清理崩溃。
    无边框弹窗支持按住标题/空白处拖动。
    """

    def __init__(
        self,
        current_version: str,
        manifest_url: str,
        updates_root: Path | None = None,
        parent=None,
        auto_start: bool = True,
    ):
        super().__init__(parent)
        self.init_drag_support()
        self.current_version = current_version
        self.manifest_url = manifest_url
        self._check_urls: list[str] = []
        self._check_index = 0
        self._download_urls: list[str] = []
        self._download_index = 0
        self.updates_root = Path(updates_root) if updates_root is not None else updates_dir()
        self.state = "idle"
        self.info: UpdateInfo | None = None
        self.staged_dir: Path | None = None
        self.version_dir: Path | None = None

        self._closing = False
        self._token = 0
        self._cancel_event = threading.Event()
        self._events: queue.Queue = queue.Queue()
        self._retry_action = "check"
        self._download_done = 0
        self._download_total = 0

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(40)
        self._poll_timer.timeout.connect(self._drain_events)
        self._poll_timer.start()

        self.setObjectName("updateDialog")
        self.setWindowTitle("检查更新")
        self.setModal(True)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, False)
        self.setFixedWidth(360)
        self.setStyleSheet(UPDATE_DIALOG_STYLE)

        title = QLabel("检查更新", self)
        title.setObjectName("titleLabel")
        close_button = QPushButton("×", self)
        close_button.setObjectName("closeButton")
        close_button.setCursor(Qt.PointingHandCursor)
        close_button.clicked.connect(self.reject)

        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(close_button)

        self.current_label = QLabel(f"当前版本：v{self.current_version}", self)
        self.current_label.setObjectName("hintLabel")

        self.status_label = QLabel("", self)
        self.status_label.setObjectName("statusLabel")
        self.status_label.setWordWrap(True)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setObjectName("updateProgress")
        self.progress_bar.setTextVisible(False)
        self.progress_bar.hide()

        self.notes_label = QLabel("", self)
        self.notes_label.setObjectName("notesLabel")
        self.notes_label.setWordWrap(True)
        self.notes_label.hide()

        self.primary_button = QPushButton("立即更新", self)
        self.primary_button.setObjectName("primaryButton")
        self.primary_button.setCursor(Qt.PointingHandCursor)
        self.primary_button.clicked.connect(self._on_primary)
        self.primary_button.hide()

        self.secondary_button = QPushButton("关闭", self)
        self.secondary_button.setObjectName("secondaryButton")
        self.secondary_button.setCursor(Qt.PointingHandCursor)
        self.secondary_button.clicked.connect(self._on_secondary)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.secondary_button)
        buttons.addWidget(self.primary_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 16)
        layout.setSpacing(10)
        layout.addLayout(header)
        layout.addWidget(self.current_label)
        layout.addWidget(self.status_label)
        layout.addWidget(self.progress_bar)
        layout.addWidget(self.notes_label)
        layout.addLayout(buttons)

        if auto_start:
            QTimer.singleShot(0, self.start_check)

    # ---------- 后台线程 ----------
    def _next_token(self) -> tuple[int, threading.Event]:
        self._cancel_event.set()
        self._cancel_event = threading.Event()
        self._token += 1
        return self._token, self._cancel_event

    def _check_worker(self, token: int, cancelled: threading.Event, urls: list[str]) -> None:
        last_error = "检查更新失败，请检查网络后重试"
        for index, url in enumerate(urls):
            if cancelled.is_set():
                return
            try:
                info = _fetch_manifest_url(url)
            except _FatalCheckError as exc:
                self._events.put(("check_error", token, str(exc)))
                return
            except UpdateError as exc:
                last_error = str(exc)
                continue
            except Exception as exc:  # noqa: BLE001 - 后台线程统一转成用户可读错误
                last_error = f"检查更新失败，请检查网络后重试：{exc}"
                continue
            self._events.put(("check_ok", token, index, info))
            return
        self._events.put(("check_error", token, last_error))

    def _download_worker(
        self,
        token: int,
        cancelled: threading.Event,
        info: UpdateInfo,
        version_dir: Path,
        urls: list[str],
    ) -> None:
        last_error = "下载更新失败，请检查网络后重试"
        zip_path: Path | None = None
        used_index = 0
        for index, url in enumerate(urls):
            if cancelled.is_set():
                self._events.put(("download_cancelled", token))
                return
            if index > 0:
                self._events.put(("download_retry", token, index))
            candidate = replace(info, url=url)

            def progress(done: int, total: int, idx: int = index) -> None:
                self._events.put(("download_progress", token, idx, done, total))

            try:
                zip_path = download_update(
                    candidate,
                    version_dir,
                    progress=progress,
                    cancelled=cancelled,
                    timeout=60.0,
                )
                used_index = index
                break
            except UpdateCancelled:
                self._events.put(("download_cancelled", token))
                return
            except UpdateError as exc:
                last_error = str(exc)
                continue
            except Exception as exc:  # noqa: BLE001
                last_error = f"下载更新失败，请检查网络后重试：{exc}"
                continue

        if cancelled.is_set():
            self._events.put(("download_cancelled", token))
            return
        if zip_path is None:
            self._events.put(("download_error", token, last_error))
            return

        self._events.put(("extract", token, used_index))
        try:
            staged = extract_update(zip_path, version_dir / "extracted")
        except UpdateError as exc:
            self._events.put(("download_error", token, str(exc)))
            return
        except Exception as exc:  # noqa: BLE001
            self._events.put(("download_error", token, f"解压更新包失败：{exc}"))
            return
        self._events.put(("ready", token, staged))

    # ---------- 主线程事件处理 ----------
    def _drain_events(self) -> None:
        while True:
            try:
                event = self._events.get_nowait()
            except queue.Empty:
                break
            kind = event[0]
            token = event[1]
            payload = event[2:]
            if token != self._token or self._closing:
                continue
            if kind == "check_ok":
                self._on_check_ok(payload[0], payload[1])
            elif kind == "check_error":
                self._set_error(payload[0], "check")
            elif kind == "download_retry":
                self._download_index = payload[0]
                version = self.info.version if self.info else ""
                self.progress_bar.setRange(0, 0)
                self.status_label.setText(f"主线路下载失败，正在尝试备用线路下载 v{version}…")
            elif kind == "download_progress":
                self._download_index = payload[0]
                self._on_download_progress(payload[1], payload[2])
            elif kind == "extract":
                self.status_label.setText("正在解压并校验更新…")
                self.progress_bar.setRange(0, 1000)
                self.progress_bar.setValue(1000)
            elif kind == "download_cancelled":
                self._on_download_cancelled()
            elif kind == "download_error":
                self.staged_dir = None
                self._set_error(payload[0], "download")
            elif kind == "ready":
                self.staged_dir = payload[0]
                self.state = "ready"
                self.status_label.setText("更新已准备好，正在重启并安装…")
                self.accept()

    # ---------- 检查更新 ----------
    def start_check(self) -> None:
        if self._closing:
            return
        self.info = None
        self.staged_dir = None
        self.version_dir = None
        self.state = "checking"
        self._retry_action = "check"
        self.status_label.setText("正在检查更新…")
        self.notes_label.hide()
        self.progress_bar.hide()
        self.primary_button.hide()
        self.secondary_button.setText("关闭")
        self.secondary_button.setEnabled(True)

        urls = mirror_urls(self.manifest_url)
        if not urls or not _valid_http_url(urls[0]):
            self._set_error("更新地址无效，请检查网络配置", "check")
            return
        token, cancelled = self._next_token()
        self._check_urls = urls
        self._check_index = 0
        threading.Thread(
            target=self._check_worker,
            args=(token, cancelled, urls),
            daemon=True,
        ).start()

    def _on_check_ok(self, index: int, info: UpdateInfo) -> None:
        self._check_index = index
        if is_newer_version(info.version, self.current_version):
            self.info = info
            self._show_available(info)
        else:
            self.state = "up_to_date"
            self.status_label.setText(f"当前已是最新版本 v{self.current_version}")
            self.primary_button.hide()
            self.notes_label.hide()
            self.progress_bar.hide()
            self.secondary_button.setText("关闭")

    def _show_available(self, info: UpdateInfo) -> None:
        self.state = "available"
        self.status_label.setText(f"发现新版本 v{info.version}（当前 v{self.current_version}）")
        notes = info.notes.strip() or "包含最新修复与改进，更新后形象与契约名会保留。"
        if info.size > 0:
            notes += f"\n安装包大小：{_format_bytes(info.size)}"
        self.notes_label.setText(notes)
        self.notes_label.show()
        self.progress_bar.hide()
        self.primary_button.setText("立即更新")
        self.primary_button.show()
        self.secondary_button.setText("稍后")
        self.secondary_button.setEnabled(True)

    def _set_error(self, message: str, retry_action: str) -> None:
        self.state = "error"
        self._retry_action = retry_action
        self.status_label.setText(message)
        self.progress_bar.hide()
        self.notes_label.hide()
        self.primary_button.setText("重试")
        self.primary_button.show()
        self.secondary_button.setText("关闭")
        self.secondary_button.setEnabled(True)

    def _on_primary(self) -> None:
        if self.state == "available":
            self._start_download()
        elif self.state == "error":
            if self._retry_action == "download" and self.info is not None:
                self._start_download()
            else:
                self.start_check()

    def _on_secondary(self) -> None:
        if self.state == "downloading":
            self.secondary_button.setEnabled(False)
            self.status_label.setText("正在取消下载…")
            self._cancel_event.set()
            return
        self.reject()

    # ---------- 下载 ----------
    def _start_download(self) -> None:
        info = self.info
        if info is None or self.state == "downloading":
            return
        self.version_dir = self.updates_root / f"v{info.version}"
        try:
            self.version_dir.mkdir(parents=True, exist_ok=True)
            name = Path(urllib.parse.urlparse(info.url).path).name or f"LuluDesktopPet-{info.version}.zip"
            if not name.lower().endswith(".zip"):
                name += ".zip"
            final_path = self.version_dir / name
            part_path = self.version_dir / (name + ".part")
            if part_path.exists():
                part_path.unlink()
            if final_path.exists():
                final_path.unlink()
        except OSError as exc:
            self._set_error(f"无法创建更新文件：{exc}", "download")
            return

        # 清单已由受信任的主地址取得，安装包优先走镜像加速（内容仍会强制 SHA256 校验，直连兜底）
        urls = mirror_urls(info.url, prefer_mirrors=True) or [info.url]
        self._download_urls = urls
        self._download_index = 0
        self._retry_action = "download"
        self._download_done = 0
        self._download_total = info.size
        self.staged_dir = None
        self.state = "downloading"
        self.notes_label.hide()
        self.primary_button.hide()
        self.secondary_button.setText("取消下载")
        self.secondary_button.setEnabled(True)
        self.progress_bar.setRange(0, 0)
        self.progress_bar.show()
        self.status_label.setText(f"正在下载更新 v{info.version}…")

        token, cancelled = self._next_token()
        threading.Thread(
            target=self._download_worker,
            args=(token, cancelled, info, self.version_dir, urls),
            daemon=True,
        ).start()

    def _on_download_progress(self, received: int, total: int) -> None:
        self._download_done = received
        total = total if total > 0 else (self.info.size if self.info else 0)
        if total > 0:
            self._download_total = total
            self.progress_bar.setRange(0, 1000)
            self.progress_bar.setValue(max(0, min(1000, int(received * 1000 / total))))
            percent = max(0, min(100, int(received * 100 / total)))
            version = self.info.version if self.info else ""
            prefix = "主线路下载失败，正在尝试备用线路下载" if self._download_index > 0 else "正在下载更新"
            self.status_label.setText(
                f"{prefix} v{version}… {percent}%（{_format_bytes(received)} / {_format_bytes(total)}）"
            )
        else:
            self.progress_bar.setRange(0, 0)

    def _on_download_cancelled(self) -> None:
        self.state = "available"
        self.secondary_button.setEnabled(True)
        self.status_label.setText("已取消下载，可随时重新更新")
        self.primary_button.setText("立即更新")
        self.primary_button.show()
        self.secondary_button.setText("稍后")
        self.progress_bar.hide()
        self._download_done = 0

    # ---------- 关闭/清理 ----------
    def reject(self) -> None:  # noqa: D401 - Qt override
        self._closing = True
        self._token += 1
        self._cancel_event.set()
        self._poll_timer.stop()
        super().reject()

    def closeEvent(self, event):  # noqa: N802 - Qt override
        self.reject()
        event.accept()
