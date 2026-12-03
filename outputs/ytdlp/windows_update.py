"""Download and hand off a verified Windows release to its Inno Setup installer."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from clipflow_platform import child_process_options, runtime_directory, windows_update_marker, windows_update_pending
from updater import (
    CURRENT_VERSION,
    GITHUB_OWNER,
    GITHUB_REPOSITORY,
    MAX_ARCHIVE_BYTES,
    UpdateError,
    _download_url,
    _github_json,
    parse_semantic_version,
    verify_checksum,
)


SETUP = "ClipFlow-Windows-x64-Setup.exe"
CHECKSUM = f"{SETUP}.sha256"
REPOSITORY = f"{GITHUB_OWNER}/{GITHUB_REPOSITORY}"
WINDOWS_TAG = re.compile(r"windows-v((?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*))")


def installed_windows_version() -> str:
    if getattr(sys, "frozen", False):
        version_file = Path(sys.executable).with_name("installed-version.txt")
        try:
            version = version_file.read_text(encoding="ascii").strip()
            parse_semantic_version(version)
            return version
        except (OSError, UnicodeError, UpdateError):
            pass
    return CURRENT_VERSION


def latest_windows_release() -> dict[str, object]:
    current = installed_windows_version()
    payload = _github_json(f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=100", "")
    if not isinstance(payload, list):
        raise UpdateError("La version publiée sur GitHub est invalide.")

    candidates = []
    for release in payload:
        if not isinstance(release, dict) or release.get("draft"):
            continue
        tag = str(release.get("tag_name", ""))
        match = WINDOWS_TAG.fullmatch(tag)
        if not match:
            continue
        version = match[1]
        assets = release.get("assets")
        if not isinstance(assets, list):
            continue
        ids = {
            asset.get("name"): asset["id"]
            for asset in assets
            if isinstance(asset, dict) and asset.get("name") in (SETUP, CHECKSUM)
            and type(asset.get("id")) is int and asset["id"] > 0
            and asset.get("state") == "uploaded"
        }
        if len(ids) == 2:
            candidates.append((parse_semantic_version(version), tag, version, ids))

    result: dict[str, object] = {
        "ok": True, "currentVersion": current, "latestVersion": current, "available": False,
    }
    if candidates:
        version_number, tag, version, ids = max(candidates, key=lambda candidate: candidate[0])
        result.update(
            latestVersion=version, latestRelease=version, releaseTag=tag,
            available=version_number > parse_semantic_version(current),
            archiveAssetId=ids[SETUP], checksumAssetId=ids[CHECKSUM],
        )
    return result


def windows_update_status() -> dict[str, object]:
    version = installed_windows_version()
    pending = windows_update_pending()
    if not pending:
        for workspace in windows_update_marker().parent.glob(f"{version}-*"):
            if workspace.is_dir() and not workspace.is_symlink():
                shutil.rmtree(workspace, ignore_errors=True)
    return {"ok": True, "currentVersion": version, "pending": pending}


def _downloads_pending() -> bool:
    return next((runtime_directory() / "Inbox").glob("*.json"), None) is not None


def _start_installer(setup: Path, version: str) -> bool:
    from app import acquire_agent_lock

    marker = windows_update_marker()
    import msvcrt

    with marker.with_suffix(".lock").open("a+b") as guard:
        try:
            guard.seek(0)
            msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise UpdateError("Une mise à jour de ClipFlow est déjà en cours.") from None
        if windows_update_pending():
            raise UpdateError("Une mise à jour de ClipFlow est déjà en cours.")
        if parse_semantic_version(version) <= parse_semantic_version(installed_windows_version()):
            return False
        marker.write_text(str(os.getpid()), encoding="ascii")

    launched = False
    try:
        deadline = time.monotonic() + 8
        while not _downloads_pending():
            lock = acquire_agent_lock()
            if lock is not None:
                with lock:
                    if _downloads_pending():
                        break
                    try:
                        subprocess.Popen(
                            [
                                str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                                f"/CLIPFLOWPARENT={os.getpid()}",
                            ],
                            cwd=setup.parent, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            **child_process_options(),
                        )
                    except OSError:
                        raise UpdateError("Impossible de lancer l’installateur Windows.") from None
                    launched = True
                    return True
            if time.monotonic() >= deadline:
                break
            time.sleep(0.2)
        raise UpdateError("Attendez la fin des téléchargements avant d’installer la mise à jour.")
    finally:
        if not launched:
            marker.unlink(missing_ok=True)


def install_windows_release(tag: object, installer_id: object, checksum_id: object) -> dict[str, object]:
    published = latest_windows_release()
    current = published["currentVersion"]
    if not published["available"]:
        return {"ok": True, "currentVersion": current, "installed": False}
    if not WINDOWS_TAG.fullmatch(str(tag or "")) or (
        tag != published["releaseTag"]
        or installer_id != published["archiveAssetId"]
        or checksum_id != published["checksumAssetId"]
    ):
        raise UpdateError("La release GitHub a changé. Relancez la recherche de mise à jour.")

    marker = windows_update_marker()
    marker.parent.mkdir(parents=True, exist_ok=True)
    if windows_update_pending():
        raise UpdateError("Une mise à jour de ClipFlow est déjà en cours.")
    version = str(published["latestVersion"])
    workspace = Path(tempfile.mkdtemp(prefix=f"{version}-", dir=marker.parent))
    setup = workspace / SETUP
    checksum = workspace / CHECKSUM
    try:
        base_url = f"https://github.com/{REPOSITORY}/releases/download/{tag}"
        _download_url(f"{base_url}/{SETUP}", setup, "", MAX_ARCHIVE_BYTES)
        _download_url(f"{base_url}/{CHECKSUM}", checksum, "", 4096)
        verify_checksum(setup, checksum)
        if not _start_installer(setup, version):
            shutil.rmtree(workspace, ignore_errors=True)
            return {"ok": True, "currentVersion": installed_windows_version(), "installed": False}
    except Exception:
        shutil.rmtree(workspace, ignore_errors=True)
        raise
    return {"ok": True, "pending": True, "version": version}
