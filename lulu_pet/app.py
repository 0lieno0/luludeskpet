from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from .assets import AssetManager
from .controller import PetController
from .lan_controller import LanController
from .paths import project_root, resource_path
from .pet_window import PetWindow
from .settings import SettingsStore, ensure_user_settings_path
from .tray import TrayController
from .update_helper import cleanup_stale_backup


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("水豚噜噜")
    app.setQuitOnLastWindowClosed(False)

    try:
        cleanup_stale_backup(project_root())
    except OSError:
        pass

    settings_store = SettingsStore(ensure_user_settings_path())
    settings = settings_store.load()
    assets = AssetManager(resource_path("assets", "manifest.json"))
    controller = PetController(assets, settings.speech_interval_seconds, settings.contract_name)
    pet = PetWindow(controller, settings, settings_store)
    pet.lan_controller = LanController(pet)
    tray = TrayController(pet)
    app.aboutToQuit.connect(pet.save_state)
    app.aboutToQuit.connect(pet.lan_controller.stop)

    tray.show()
    pet.show()
    exit_code = app.exec()
    pet.lan_controller.stop()
    tray.hide()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
