# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

ROOT = Path.cwd()

# 本应用只用到 QtCore / QtGui / QtWidgets。
# 剔除用不到的 Qt 模块、翻译文件与软件 OpenGL，减小安装包体积；
# 同时不把本机个人设置 config/settings.json（及示例文件）打进包里。
_DROP_QT_PREFIXES = (
    "PySide6/opengl32sw.dll",
    "PySide6/translations/",
    "PySide6/Qt6Quick.dll",
    "PySide6/Qt6Qml.dll",
    "PySide6/Qt6QmlModels.dll",
    "PySide6/Qt6QmlMeta.dll",
    "PySide6/Qt6QmlWorkerScript.dll",
    "PySide6/Qt6Pdf.dll",
    "PySide6/Qt6Network.dll",
    "PySide6/QtNetwork.pyd",
    "PySide6/Qt6VirtualKeyboard.dll",
    "PySide6/plugins/networkinformation/",
    "PySide6/plugins/tls/",
    "PySide6/plugins/generic/",
)
_DROP_DATA_PREFIXES = (
    "config/settings.json",
    "config/settings.example.json",
)


def _matches(dest, prefix):
    return dest == prefix or dest.startswith(prefix if prefix.endswith("/") else prefix + "/")


def _keep_entry(entry):
    dest = entry[0].replace("\\", "/")
    return not any(_matches(dest, prefix) for prefix in _DROP_QT_PREFIXES + _DROP_DATA_PREFIXES)


a = Analysis(
    ["run_lulu_pet.py"],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(ROOT / "assets"), "assets"),
        (str(ROOT / "config"), "config"),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
a.binaries = [entry for entry in a.binaries if _keep_entry(entry)]
a.datas = [entry for entry in a.datas if _keep_entry(entry)]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="LuluDesktopPet",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="LuluDesktopPet",
)
