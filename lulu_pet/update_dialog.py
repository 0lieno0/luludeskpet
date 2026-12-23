from __future__ import annotations

import hashlib
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from .paths import updates_dir
from .update_config import mirror_urls
from .updater import (
    UpdateError,
    UpdateInfo,
    USER_AGENT,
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


_NETWORK_MANAGER: QNetworkAccessManager | None = None


def _shared_manager() -> QNetworkAccessManager:
    """Reuse one QNetworkAccessManager; destroying it per dialog can hang Qt network cleanup."""
    global _NETWORK_MANAGER
    if _NETWORK_MANAGER is None:
        _NETWORK_MANAGER = QNetworkAccessManager()
    return _NETWORK_MANAGER


def _format_bytes(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size} B"


class UpdateDialog(QDialog):
    """检查更新 / 下载 / 校验 / 解压；准备完成后 accept()，由调用方启动更新助手。"""

    def __init__(
        self,
        current_version: str,
        manifest_url: str,
        updates_root: Path | None = None,
        parent=None,
        auto_start: bool = True,
    ):
        super().__init__(parent)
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
        self._timed_out = False
        self._cancel_requested = False
        self._retry_action = "check"
        self._reply: QNetworkReply | None = None
        self._download_file = None
        self._download_hasher = None
        self._download_done = 0
        self._download_total = 0
        self._download_final_path: Path | None = None
        self._download_part_path: Path | None = None

        self._manager = _shared_manager()
        self._check_timer = QTimer(self)
        self._check_timer.setSingleShot(True)
        self._check_timer.timeout.connect(self._on_check_timeout)
        self._download_timer = QTimer(self)
        self._download_timer.setSingleShot(True)
        self._download_timer.timeout.connect(self._on_download_timeout)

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

    # ---------- 检查更新 ----------
    def start_check(self) -> None:
        if self._closing:
            return
        self._abort_reply()
        self.info = None
        self.staged_dir = None
        self.version_dir = None
        self.state = "checking"
        self._retry_action = "check"
        self._timed_out = False
        self._cancel_requested = False
        self.status_label.setText("正在检查更新…")
        self.notes_label.hide()
        self.progress_bar.hide()
        self.primary_button.hide()
        self.secondary_button.setText("关闭")
        self.secondary_button.setEnabled(True)

        urls = mirror_urls(self.manifest_url)
        url = QUrl(urls[0]) if urls else QUrl()
        if not urls or not url.isValid() or url.scheme().lower() not in ("http", "https"):
            self._set_error("更新地址无效，请检查网络配置", "check")
            return
        self._check_urls = urls
        self._check_index = 0
        self._start_check_request()

    def _start_check_request(self) -> None:
        self._timed_out = False
        url = QUrl(self._check_urls[self._check_index])
        if self._check_index > 0:
            self.status_label.setText("正在尝试备用线路检查更新…")
        request = QNetworkRequest(url)
        request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, USER_AGENT)
        request.setRawHeader(b"Accept", b"application/json")
        request.setRawHeader(b"Cache-Control", b"no-cache")
        request.setTransferTimeout(12000)
        reply = self._manager.get(request)
        self._reply = reply
        reply.finished.connect(lambda r=reply: self._on_check_finished(r))
        self._check_timer.start(13000)

    def _try_next_check_url(self) -> bool:
        if self._check_index + 1 >= len(self._check_urls):
            return False
        self._check_index += 1
        self._start_check_request()
        return True

    def _on_check_timeout(self) -> None:
        if self._reply is None:
            return
        self._timed_out = True
        self._reply.abort()

    def _on_check_finished(self, reply: QNetworkReply) -> None:
        if reply is not self._reply:
            reply.deleteLater()
            return
        self._reply = None
        self._check_timer.stop()
        error = reply.error()
        status_code = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        error_string = reply.errorString()
        payload = bytes(reply.readAll()) if error == QNetworkReply.NetworkError.NoError else b""
        reply.deleteLater()
        if self._closing:
            return
        if self._timed_out:
            if not self._try_next_check_url():
                self._set_error("检查更新超时，请检查网络后重试", "check")
            return
        if error != QNetworkReply.NetworkError.NoError:
            if status_code == 404 or error == QNetworkReply.NetworkError.ContentNotFoundError:
                self._set_error("找不到更新清单（404），可能还没有发布新版本", "check")
            elif not self._try_next_check_url():
                self._set_error(f"检查更新失败，请检查网络后重试：{error_string}", "check")
            return
        try:
            info = parse_manifest(payload)
        except UpdateError as exc:
            if not self._try_next_check_url():
                self._set_error(str(exc), "check")
            return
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
        if self.state == "downloading" and self._reply is not None:
            self._cancel_requested = True
            self.secondary_button.setEnabled(False)
            self.status_label.setText("正在取消下载…")
            self._reply.abort()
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
            name = Path(QUrl(info.url).path()).name or f"LuluDesktopPet-{info.version}.zip"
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

        self._download_final_path = final_path
        self._download_part_path = part_path
        self._download_urls = mirror_urls(info.url) or [info.url]
        self._download_index = 0
        self._retry_action = "download"
        self._cancel_requested = False
        self._timed_out = False
        self.state = "downloading"
        self.notes_label.hide()
        self.primary_button.hide()
        self.secondary_button.setText("取消下载")
        self.secondary_button.setEnabled(True)
        self.progress_bar.setRange(0, 0)
        self.progress_bar.show()
        self._begin_download_request()

    def _begin_download_request(self) -> None:
        info = self.info
        if info is None or self._download_part_path is None:
            return
        self._close_download_file()
        try:
            if self._download_part_path.exists():
                self._download_part_path.unlink()
            self._download_file = self._download_part_path.open("wb")
        except OSError as exc:
            self._cleanup_partial()
            self._set_error(f"无法创建更新文件：{exc}", "download")
            return
        self._download_hasher = hashlib.sha256()
        self._download_done = 0
        self._download_total = info.size
        self._timed_out = False
        self.progress_bar.setRange(0, 0)
        if self._download_index > 0:
            self.status_label.setText(f"主线路下载失败，正在尝试备用线路下载 v{info.version}…")
        else:
            self.status_label.setText(f"正在下载更新 v{info.version}…")

        url = self._download_urls[self._download_index]
        request = QNetworkRequest(QUrl(url))
        request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, USER_AGENT)
        request.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy,
        )
        request.setTransferTimeout(600000)
        reply = self._manager.get(request)
        self._reply = reply
        reply.downloadProgress.connect(lambda received, total, r=reply: self._on_download_progress(r, received, total))
        reply.readyRead.connect(lambda r=reply: self._on_download_ready(r))
        reply.finished.connect(lambda r=reply: self._on_download_finished(r))
        self._download_timer.start(601000)

    def _try_next_download_url(self) -> bool:
        if self.state != "downloading" or self._download_index + 1 >= len(self._download_urls):
            return False
        self._download_index += 1
        self._close_download_file()
        if self._download_part_path is not None:
            try:
                self._download_part_path.unlink(missing_ok=True)
            except OSError:
                pass
        self._begin_download_request()
        return True

    def _on_download_timeout(self) -> None:
        if self._reply is None:
            return
        self._timed_out = True
        self._reply.abort()

    def _on_download_progress(self, reply: QNetworkReply, received: int, total: int) -> None:
        if reply is not self._reply:
            return
        total = total if total > 0 else self.info.size if self.info else 0
        self._update_download_ui(received, total)

    def _on_download_ready(self, reply: QNetworkReply) -> None:
        if reply is not self._reply or self._download_file is None or self._download_hasher is None:
            return
        chunk = bytes(reply.readAll())
        if chunk:
            self._download_file.write(chunk)
            self._download_hasher.update(chunk)
            self._download_done += len(chunk)

    def _update_download_ui(self, received: int, total: int) -> None:
        if total > 0:
            self.progress_bar.setRange(0, 1000)
            self.progress_bar.setValue(max(0, min(1000, int(received * 1000 / total))))
            percent = max(0, min(100, int(received * 100 / total)))
            version = self.info.version if self.info else ""
            self.status_label.setText(
                f"正在下载更新 v{version}… {percent}%（{_format_bytes(received)} / {_format_bytes(total)}）"
            )
        else:
            self.progress_bar.setRange(0, 0)

    def _close_download_file(self) -> None:
        if self._download_file is not None:
            try:
                self._download_file.close()
            except OSError:
                pass
            self._download_file = None

    def _cleanup_partial(self) -> None:
        self._close_download_file()
        if self._download_part_path is not None:
            try:
                self._download_part_path.unlink(missing_ok=True)
            except OSError:
                pass
        self._download_part_path = None

    def _on_download_finished(self, reply: QNetworkReply) -> None:
        if reply is not self._reply:
            reply.deleteLater()
            return
        self._reply = None
        self._download_timer.stop()
        error = reply.error()
        error_string = reply.errorString()
        if error == QNetworkReply.NetworkError.NoError and self._download_file is not None:
            chunk = bytes(reply.readAll())
            if chunk and self._download_hasher is not None:
                self._download_file.write(chunk)
                self._download_hasher.update(chunk)
                self._download_done += len(chunk)
        self._close_download_file()
        reply.deleteLater()

        if self._closing:
            self._cleanup_partial()
            return
        if self._cancel_requested:
            self._cancel_requested = False
            self._cleanup_partial()
            self.secondary_button.setEnabled(True)
            self.state = "available"
            self.status_label.setText("已取消下载，可随时重新更新")
            self.primary_button.setText("立即更新")
            self.primary_button.show()
            self.secondary_button.setText("稍后")
            self.progress_bar.hide()
            return
        if self._timed_out:
            if not self._try_next_download_url():
                self._cleanup_partial()
                self._set_error("下载更新超时，请检查网络后重试", "download")
            return
        if error != QNetworkReply.NetworkError.NoError:
            if not self._try_next_download_url():
                self._cleanup_partial()
                self._set_error(f"下载更新失败，请检查网络后重试：{error_string}", "download")
            return

        info = self.info
        if info is None or self._download_final_path is None or self._download_part_path is None:
            self._cleanup_partial()
            self._set_error("下载状态异常，请重试", "check")
            return
        if self._download_total > 0 and self._download_done != info.size:
            if not self._try_next_download_url():
                self._cleanup_partial()
                self._set_error("更新包大小不一致，请重试", "download")
            return
        digest = self._download_hasher.hexdigest() if self._download_hasher is not None else ""
        if digest.lower() != info.sha256.lower():
            if not self._try_next_download_url():
                self._cleanup_partial()
                self._set_error("更新包校验失败（SHA256 不一致），请重试", "download")
            return
        part_path = self._download_part_path
        final_path = self._download_final_path
        self._download_part_path = None
        self._download_final_path = None
        try:
            part_path.replace(final_path)
        except OSError as exc:
            self._cleanup_partial()
            self._set_error(f"保存更新包失败：{exc}", "download")
            return

        self.status_label.setText("正在解压并校验更新…")
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.setValue(1000)
        QApplication.processEvents()
        try:
            staged = extract_update(final_path, self.version_dir / "extracted")
        except UpdateError as exc:
            self._set_error(str(exc), "download")
            return
        self.staged_dir = staged
        self.state = "ready"
        self.status_label.setText("更新已准备好，正在重启并安装…")
        self.accept()

    # ---------- 关闭/清理 ----------
    def _abort_reply(self) -> None:
        reply = self._reply
        self._reply = None
        self._check_timer.stop()
        self._download_timer.stop()
        if reply is not None:
            try:
                reply.abort()
            except RuntimeError:
                pass
            reply.deleteLater()

    def reject(self) -> None:  # noqa: D401 - Qt override
        self._closing = True
        self._abort_reply()
        self._cleanup_partial()
        super().reject()

    def closeEvent(self, event):  # noqa: N802 - Qt override
        self.reject()
        event.accept()
