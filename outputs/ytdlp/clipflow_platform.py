"""Platform paths and subprocess options shared by the engine and browser host."""

import os
import subprocess
import time
from pathlib import Path

IS_WINDOWS = os.name == "nt"


def local_app_data(home: Path | None = None) -> Path:
    if home is None and (directory := os.environ.get("LOCALAPPDATA")):
        return Path(directory)
    return (home or Path.home()) / "AppData/Local"


def runtime_directory(home: Path | None = None) -> Path:
    if IS_WINDOWS:
        return local_app_data(home) / "ClipFlow/Data"
    return (home or Path.home()) / "Library/Application Support/TubeSave"


def downloads_directory(home: Path | None = None) -> Path:
    if IS_WINDOWS and home is None:
        import winreg

        try:
            key_path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                path, _ = winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")
            directory = Path(os.path.expandvars(path))
            if directory.is_absolute():
                return directory
        except (OSError, TypeError, ValueError):
            pass
    return (home or Path.home()) / "Downloads"


def child_process_options(*, new_session: bool = False) -> dict[str, int | bool]:
    if IS_WINDOWS:
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {"start_new_session": True} if new_session else {}



def windows_update_marker() -> Path:
    return runtime_directory() / "Updates" / "installing"


def windows_update_pending() -> bool:
    try:
        return time.time() - windows_update_marker().stat().st_mtime < 600
    except FileNotFoundError:
        return False
