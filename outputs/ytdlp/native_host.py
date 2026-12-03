#!/usr/bin/env python3
"""Secure Chrome Native Messaging bridge for ClipFlow."""

from __future__ import annotations

import json
import ipaddress
import os
import re
import struct
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from clipflow_platform import IS_WINDOWS, child_process_options, downloads_directory, runtime_directory, windows_update_pending


MAX_MESSAGE_SIZE = 1024 * 1024
QUALITY_KEYS = {"best", "audio", "1080", "720", "480", "4k-mkv", "4k-lossless", "hd", "original"}
DESTINATION_KEYS = {"downloads", "movies", "desktop", "custom", "premiere"}
JOB_ID_LENGTH_LIMIT = 96
CLIENT_ID_PATTERN = re.compile(r"[a-f0-9]{32}")
SCOPED_JOB_PATTERN = re.compile(r"[0-9]+-[a-f0-9]{32}-([a-f0-9]{32})")
PREMIERE_STATE_MAX_AGE_SECONDS = 15
PREMIERE_MEDIA_DIRECTORY = "Médias ClipFlow"
PREMIERE_PLUGIN_ID = "fr.clipflow.premiere.bridge"


ENGLISH_MESSAGES = {
    "Préparation…": "Preparing…",
    "Préparation du téléchargement…": "Preparing download…",
    "Connexion au site vidéo…": "Connecting to the video site…",
    "Page reçue · analyse de la vidéo…": "Page received · analyzing video…",
    "Vérification de la vidéo auprès du site…": "Checking the video with the site…",
    "Flux sélectionnés · téléchargement…": "Streams selected · downloading…",
    "Assemblage audio et vidéo sans réencodage…": "Merging audio and video without re-encoding…",
    "Conversion de la vidéo en MP4…": "Converting the video to MP4…",
    "Conversion audio en MP3…": "Converting audio to MP3…",
    "Les pistes de cette source ne sont pas prises en charge en 4K sans perte.": "The tracks in this source are not supported in lossless 4K mode.",
    "Impossible de confirmer la résolution 4K de cette source MKV.": "Could not verify the 4K resolution of this MKV source.",
    "Téléchargement annulé": "Download cancelled",
    "Le téléchargement n’a pas pu être terminé.": "The download could not be completed.",
    "Cette source est protégée par DRM.": "This source is DRM-protected.",
    "Connectez-vous au site dans Chrome, puis réessayez.": "Sign in to the site in Chrome, then try again.",
    "Fichier prêt": "File ready",
    "ClipFlow s’est rétabli après une erreur interne. Relancez le téléchargement.": "ClipFlow recovered from an internal error. Start the download again.",
    "Cette page ne correspond pas à une vidéo téléchargeable.": "This page does not match a downloadable video.",
    "Le dossier choisi n’est plus disponible.": "The selected folder is no longer available.",
    "Ce téléchargement appartient à un autre profil.": "This download belongs to a different profile.",
    "Identifiant de profil invalide.": "Invalid profile identifier.",
    "Choisissez un dossier de destination.": "Choose a destination folder.",
    "Le projet Premiere Pro actif n’est pas encore enregistré.": "The active Premiere Pro project has not been saved yet.",
    "Premiere Pro ne répond pas. Ouvrez le panneau Creator Bridge dans Premiere.": "Premiere Pro is not responding. Open the Creator Bridge panel in Premiere.",
    "L’extension Chrome ClipFlow installée est introuvable.": "The installed ClipFlow Chrome extension could not be found.",
    "L’application ClipFlow installée ne peut pas être mise à jour.": "The installed ClipFlow app cannot be updated.",
    "Une mise à jour de ClipFlow est déjà en cours.": "A ClipFlow update is already in progress.",
    "Attendez la fin des téléchargements avant d’installer la mise à jour.": "Wait for downloads to finish before installing the update.",
    "La release GitHub a changé. Relancez la recherche de mise à jour.": "The GitHub release has changed. Check for updates again.",
    "Impossible de lancer l’installateur Windows.": "Could not start the Windows installer.",
    "Impossible de joindre GitHub. Vérifiez la connexion Internet.": "Unable to reach GitHub. Check your internet connection.",
    "La mise à jour est corrompue; installation annulée.": "The update is corrupted; installation cancelled.",
}


def interface_language(message: object) -> str:
    return "en" if isinstance(message, dict) and message.get("language") == "en" else "fr"


def localized_message(text: object, language: str) -> str:
    value = str(text)
    if language != "en":
        return value
    if value in ENGLISH_MESSAGES:
        return ENGLISH_MESSAGES[value]
    replacements = (
        ("Le moteur ClipFlow a redémarré après une erreur :", "The ClipFlow engine restarted after an error:"),
        ("Connexion au site requise dans ", "Sign-in to the site is required in "),
        ("Téléchargé · import dans Premiere Pro…", "Downloaded · importing into Premiere Pro…"),
        ("Import Premiere Pro terminé", "Premiere Pro import complete"),
        ("Import Premiere Pro encore en attente", "Premiere Pro import still pending"),
        ("Reprise automatique ", "Automatic retry "),
        ("le fichier partiel est conservé", "the partial file is preserved"),
        ("nouvelle analyse ", "new analysis "),
        ("audio original", "original audio"),
        ("débit source", "source bitrate"),
        ("sans conversion", "without conversion"),
        ("reste ", "remaining "),
    )
    for french, english in replacements:
        value = value.replace(french, english)
    return value


def is_public_web_url(value: object) -> bool:
    if not isinstance(value, str) or not value or len(value) > 8192:
        return False
    try:
        parsed = urlparse(value.strip())
        hostname = (parsed.hostname or "").rstrip(".").casefold()
    except ValueError:
        return False
    if (
        parsed.scheme not in {"http", "https"}
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
        or hostname == "localhost"
        or hostname.endswith(".localhost")
    ):
        return False
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        return True
    return not any(
        (
            address.is_private,
            address.is_loopback,
            address.is_link_local,
            address.is_multicast,
            address.is_reserved,
            address.is_unspecified,
        )
    )


def is_supported_video_request_url(value: object) -> bool:
    """Reject YouTube navigation pages while preserving generic site pages."""
    if not is_public_web_url(value):
        return False
    parsed = urlparse(str(value).strip())
    hostname = (parsed.hostname or "").rstrip(".").casefold()
    if hostname == "youtu.be":
        return bool(parsed.path.strip("/"))
    if hostname == "youtube.com" or hostname.endswith(".youtube.com"):
        path = parsed.path.rstrip("/") or "/"
        if path == "/watch":
            return bool(parse_qs(parsed.query).get("v", [""])[0])
        return any(path.startswith(prefix) for prefix in ("/shorts/", "/live/", "/embed/", "/clip/"))
    return True


def premiere_bridge_directory(home: Path | None = None) -> Path:
    return (home or Path.home()) / "Library/Application Support/ClipFlow/Premiere"


def premiere_bridge_directories(home: Path | None = None) -> list[Path]:
    """Return Adobe's private plugin folders, then the legacy bridge folder."""
    user_home = home or Path.home()
    storage = user_home / "Library/Application Support/Adobe/UXP/PluginsStorage/PPRO"
    try:
        adobe = sorted(
            storage.glob(f"*/External/{PREMIERE_PLUGIN_ID}/PluginData"),
            reverse=True,
        )
    except OSError:
        adobe = []
    return adobe + [premiere_bridge_directory(user_home)]


def active_premiere_connection(
    home: Path | None = None,
    now: float | None = None,
) -> tuple[Path, Path]:
    """Return the project and bridge folder exposed by the Premiere plugin."""
    states: list[tuple[float, dict[str, object], Path]] = []
    for bridge in premiere_bridge_directories(home):
        try:
            state = json.loads((bridge / "active-project.json").read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, ValueError, TypeError):
            continue
        if isinstance(state, dict):
            updated_at = state.get("updatedAt")
            order = float(updated_at) if isinstance(updated_at, (int, float)) else 0.0
            states.append((order, state, bridge))
    if not states:
        raise ValueError(
            "Ouvrez un projet enregistré dans Premiere Pro et ouvrez le panneau Creator Bridge."
        ) from None
    _, state, bridge = max(states, key=lambda item: item[0])
    updated_at = state.get("updatedAt")
    if not isinstance(updated_at, (int, float)):
        raise ValueError("Premiere Pro ne répond pas. Ouvrez le panneau Creator Bridge dans Premiere.")
    current = time.time() if now is None else now
    if current - (float(updated_at) / 1000.0) > PREMIERE_STATE_MAX_AGE_SECONDS:
        raise ValueError("Premiere Pro ne répond pas. Ouvrez le panneau Creator Bridge dans Premiere.")
    raw_path = state.get("projectPath")
    if not isinstance(raw_path, str) or not raw_path or len(raw_path) > 4096:
        raise ValueError("Enregistrez d’abord le projet Premiere Pro.")
    project = Path(raw_path).expanduser()
    if not project.is_absolute() or project.suffix.casefold() != ".prproj" or not project.is_file():
        raise ValueError("Le projet Premiere Pro actif n’est pas encore enregistré.")
    return project.resolve(), bridge.resolve()


def active_premiere_project(
    home: Path | None = None,
    now: float | None = None,
) -> Path:
    return active_premiere_connection(home, now)[0]


def premiere_destination(
    home: Path | None = None,
    now: float | None = None,
) -> tuple[Path, Path, Path]:
    project, bridge = active_premiere_connection(home, now)
    destination = project.parent / PREMIERE_MEDIA_DIRECTORY
    try:
        destination.mkdir(parents=False, exist_ok=True)
    except OSError as error:
        raise ValueError(f"Impossible de créer le dossier média du projet : {error}") from None
    return destination.resolve(), project, bridge


def resolve_destination(message: dict[str, object], home: Path | None = None) -> Path:
    user_home = (home or Path.home()).resolve()
    destination = message.get("destination", "downloads")
    if destination not in DESTINATION_KEYS:
        raise ValueError("Dossier de destination invalide.")
    if destination == "downloads":
        return downloads_directory(user_home if home else None).resolve()
    if destination == "movies":
        return user_home / "Movies"
    if destination == "desktop":
        return user_home / "Desktop"
    if destination == "premiere":
        if IS_WINDOWS:
            raise ValueError("Choisissez un dossier local sous Windows.")
        return premiere_destination(home)[0]

    raw_path = message.get("destinationPath")
    if not isinstance(raw_path, str) or not raw_path or len(raw_path) > 4096:
        raise ValueError("Choisissez un dossier de destination.")
    path = Path(raw_path).expanduser()
    if not path.is_absolute() or not path.is_dir():
        raise ValueError("Le dossier choisi n’est plus disponible.")
    return path.resolve()


def validated_download_job(message: dict[str, object], home: Path | None = None) -> dict[str, object]:
    url = message.get("url")
    if not is_supported_video_request_url(url):
        raise ValueError("Cette page ne correspond pas à une vidéo téléchargeable.")
    quality = message.get("quality", "best")
    if quality not in QUALITY_KEYS:
        raise ValueError("Qualité de téléchargement invalide.")
    if quality == "original":
        referer = message.get("referer")
        source = urlparse(str(url))
        if (
            not is_public_web_url(referer)
            or urlparse(str(referer)).netloc != "next.frame.io"
            or urlparse(str(referer)).scheme != "https"
            or source.scheme != "https"
            or source.netloc != "assets.frame.io"
        ):
            raise ValueError("Le fichier original doit provenir d’une page vidéo Frame.io.")
    if quality in {"1080", "720", "480"}:
        quality = "best"
    destination_key = message.get("destination", "downloads")
    premiere_project: Path | None = None
    premiere_bridge: Path | None = None
    if destination_key == "premiere":
        if IS_WINDOWS:
            raise ValueError("Choisissez un dossier local sous Windows.")
        destination, premiere_project, premiere_bridge = premiere_destination(home)
    else:
        destination = resolve_destination(message, home)
    job = {
        "url": str(url),
        "quality": str(quality),
        "destination": str(destination),
        "completionSound": message.get("completionSound", True) is not False,
        "language": interface_language(message),
    }
    if message.get("browser") == "firefox":
        job["browser"] = "firefox"
    else:
        from app import automatic_browser_session_enabled, chromium_browser, is_youtube_url, resolved_chrome_profile, valid_chrome_profile

        requested_profile = message.get("chromeProfile")
        if requested_profile:
            profile = valid_chrome_profile(requested_profile)
            if not profile:
                raise ValueError("Identifiant de profil invalide.")
            job["chromeProfile"] = profile
        elif is_youtube_url(str(url)) and automatic_browser_session_enabled(home):
            profile = resolved_chrome_profile(chromium_browser(), home=home)
            if profile:
                # The browser can switch profiles while this download waits in the queue.
                job["chromeProfile"] = profile
    if premiere_project is not None:
        job["premiereProjectPath"] = str(premiere_project)
        job["premiereBridgePath"] = str(premiere_bridge)
    referer = message.get("referer")
    if referer is not None:
        if not is_public_web_url(referer):
            raise ValueError("Adresse de page d’origine invalide.")
        job["referer"] = str(referer)
    source_title = message.get("sourceTitle")
    if source_title is not None:
        if not isinstance(source_title, str) or len(source_title) > 300:
            raise ValueError("Titre de la vidéo invalide.")
        source_title = " ".join(source_title.split())
        if source_title:
            job["sourceTitle"] = source_title
    return job


def inbox_directory(home: Path | None = None) -> Path:
    return runtime_directory(home) / "Inbox"


def status_directory(home: Path | None = None) -> Path:
    return runtime_directory(home) / "Status"


def valid_job_id(value: object) -> str:
    if not isinstance(value, str) or not value or len(value) > JOB_ID_LENGTH_LIMIT:
        raise ValueError("Identifiant de téléchargement invalide.")
    if any(character not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for character in value):
        raise ValueError("Identifiant de téléchargement invalide.")
    return value


def status_path(job_id: object, home: Path | None = None) -> Path:
    return status_directory(home) / f"{valid_job_id(job_id)}.json"


def native_client_id(message: dict[str, object]) -> str | None:
    client_id = message.get("clientId")
    if client_id is None:
        return None
    if not isinstance(client_id, str) or not CLIENT_ID_PATTERN.fullmatch(client_id):
        raise ValueError("Identifiant de profil invalide.")
    return client_id


def write_status(job_id: str, state: str, progress: int, message: str) -> None:
    directory = status_directory()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = status_path(job_id)
    temporary = directory / f".{job_id}.tmp"
    payload = {
        "state": state,
        "progress": max(0, min(100, int(progress))),
        "message": str(message)[:500],
        "updatedAt": int(time.time() * 1000),
    }
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.chmod(temporary, 0o600)
    temporary.replace(target)


def read_status(message: dict[str, object]) -> dict[str, object]:
    job_id = valid_job_id(message.get("jobId"))
    scope = SCOPED_JOB_PATTERN.fullmatch(job_id)
    if scope and scope[1] != native_client_id(message):
        raise ValueError("Ce téléchargement appartient à un autre profil.")
    path = status_path(job_id)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"ok": True, "state": "unknown", "progress": 0, "message": "Préparation…"}
    except (OSError, ValueError, TypeError):
        raise RuntimeError("État du téléchargement indisponible.")
    if not isinstance(payload, dict):
        raise RuntimeError("État du téléchargement invalide.")
    return {
        "ok": True,
        "state": str(payload.get("state", "unknown")),
        "phase": str(payload.get("phase", "download")),
        "progress": max(0, min(100, int(payload.get("progress", 0)))),
        "actualHeight": payload.get("actualHeight"),
        "message": localized_message(payload.get("message", ""), interface_language(message))[:500],
        "updatedAt": int(payload.get("updatedAt", 0)),
    }


def request_cancel(message: dict[str, object]) -> dict[str, object]:
    status = read_status(message)
    if status["state"] not in {"queued", "running"} or status["phase"] == "import":
        return {"ok": True, "requested": False}
    from app import cancel_request_path

    cancel_request_path(valid_job_id(message.get("jobId"))).touch(mode=0o600)
    return {"ok": True, "requested": True}


def app_bundle() -> Path:
    if IS_WINDOWS:
        return Path(sys.executable).resolve()
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parents[2]
    return Path(__file__).resolve().parents[3]


def launch_app_for_job(job_path: Path, bundle: Path | None = None, wait_seconds: float = 4.0) -> None:
    """Open ClipFlow and recover from a stale LaunchServices instance."""
    from app import AGENT_LOCK_NAME

    app = bundle or app_bundle()
    heartbeat = job_path.parent.parent / AGENT_LOCK_NAME
    requested_at = time.time_ns()

    if IS_WINDOWS:
        command = [str(app)]
        if not bundle and not getattr(sys, "frozen", False):
            command.append(str(Path(__file__).with_name("app.py")))
        try:
            subprocess.Popen(
                [*command, "--tubesave-background"], stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}, **child_process_options(),
            )
        except OSError as error:
            raise RuntimeError("ClipFlow n’a pas pu être ouvert.") from error
        return

    def launch(*options: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["/usr/bin/open", "-g", "-j", *options, str(app), "--args", "--tubesave-background"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
        )

    result = launch()
    if result.returncode != 0:
        raise RuntimeError("ClipFlow n’a pas pu être ouvert.")

    deadline = time.monotonic() + max(0.0, wait_seconds)
    while job_path.exists():
        try:
            if heartbeat.stat().st_mtime_ns >= requested_at:
                return
        except OSError:
            pass
        if time.monotonic() >= deadline:
            break
        time.sleep(0.1)
    if not job_path.exists():
        return

    # `open` can successfully target an old, unresponsive process. A fresh
    # instance safely consumes the still-pending file exactly once.
    result = launch("-n")
    if result.returncode != 0:
        raise RuntimeError("ClipFlow est bloqué et n’a pas pu être relancé.")


def queue_download(message: dict[str, object]) -> dict[str, object]:
    client_id = native_client_id(message)
    job = validated_download_job(message)
    inbox = inbox_directory()
    inbox.mkdir(parents=True, exist_ok=True, mode=0o700)
    identifier = f"{time.time_ns()}-{uuid.uuid4().hex}"
    if client_id:
        identifier += f"-{client_id}"
    job["jobId"] = identifier
    temporary = inbox / f".{identifier}.tmp"
    destination = inbox / f"{identifier}.json"
    temporary.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
    os.chmod(temporary, 0o600)
    write_status(identifier, "queued", 1, "Préparation du téléchargement…")
    temporary.replace(destination)

    try:
        if IS_WINDOWS and windows_update_pending():
            raise ValueError("Une mise à jour de ClipFlow est déjà en cours.")
        launch_app_for_job(destination)
    except Exception:
        try:
            destination.unlink()
        except FileNotFoundError:
            # The agent accepted the request while the launch was completing.
            pass
        else:
            write_status(identifier, "error", 0, "ClipFlow n’a pas pu être ouvert.")
            raise
    destination_path = Path(job["destination"])
    return {
        "ok": True,
        "message": "Request sent to ClipFlow." if interface_language(message) == "en" else "Demande envoyée à ClipFlow.",
        "destination": str(destination_path),
        "destinationLabel": (
            ("Premiere Pro · ClipFlow Media" if interface_language(message) == "en" else "Premiere Pro · Médias ClipFlow")
            if "premiereProjectPath" in job
            else destination_path.name or str(destination_path)
        ),
        "jobId": identifier,
    }


def choose_folder(language: str = "fr") -> dict[str, object]:
    prompt = "Choose where ClipFlow will save videos" if language == "en" else "Choisissez où ClipFlow enregistrera les vidéos"
    if IS_WINDOWS:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        try:
            root.withdraw()
            root.attributes("-topmost", True)
            chosen = filedialog.askdirectory(
                parent=root, title=prompt, initialdir=str(downloads_directory()), mustexist=True,
            )
        finally:
            root.destroy()
        if not chosen:
            raise RuntimeError("Folder selection cancelled." if language == "en" else "Sélection du dossier annulée.")
        selected = Path(chosen)
        return {"ok": True, "path": str(selected), "label": selected.name or str(selected)}

    script = (
        f'POSIX path of (choose folder with prompt "{prompt}" '
        "default location (path to downloads folder))"
    )
    result = subprocess.run(
        ["/usr/bin/osascript", "-e", script],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError("Folder selection cancelled." if language == "en" else "Sélection du dossier annulée.")
    selected = Path(result.stdout.rstrip("\n"))
    if not selected.is_absolute() or not selected.is_dir():
        raise RuntimeError("The selected folder is invalid." if language == "en" else "Le dossier sélectionné est invalide.")
    return {"ok": True, "path": str(selected), "label": selected.name or str(selected)}


def handle_message(message: object) -> dict[str, object]:
    if not isinstance(message, dict):
        raise ValueError("Message invalide.")
    action = message.get("action")
    language = interface_language(message)
    if action == "download":
        return queue_download(message)
    if action in {"probe_4k_mkv", "probe_media_formats"}:
        url = message.get("url")
        referer = message.get("referer")
        if not is_supported_video_request_url(url) or (referer and not is_public_web_url(referer)):
            return {"ok": True, "available": False}
        from app import probe_media_formats, valid_chrome_profile

        formats = probe_media_formats(
            str(url), str(referer) if referer else None, browser=message.get("browser"),
            prefer_browser_session=message.get("preferBrowserSession") is True,
            chrome_profile=valid_chrome_profile(message.get("chromeProfile")),
        )
        return {"ok": True, "available": bool(formats.get("mkvHeight")), **formats}
    if action == "status":
        return read_status(message)
    if action == "cancel":
        return request_cancel(message)
    if action == "choose_folder":
        return choose_folder(language)
    if action == "check_update":
        if IS_WINDOWS:
            from windows_update import latest_windows_release

            return latest_windows_release()
        from updater import latest_release

        return latest_release()
    if action in {"sync_bridge_destination", "check_bridge_update", "install_bridge_update"}:
        if IS_WINDOWS:
            return {"ok": True, "available": False}
        browser = "firefox" if message.get("browser") == "firefox" else "chrome"
        client_id = native_client_id(message)
        scope = f"-{client_id}" if client_id else ""
        preference = inbox_directory().parent / f"bridge-destination-{browser}{scope}.json"
        if action == "sync_bridge_destination":
            mode = "premiere" if message.get("destination") == "premiere" else "local"
            preference.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with tempfile.NamedTemporaryFile(mode="w", dir=preference.parent, delete=False, encoding="utf-8") as stream:
                temporary = Path(stream.name)
                try:
                    json.dump({"outputMode": mode}, stream)
                    stream.flush()
                    temporary.replace(preference)
                finally:
                    temporary.unlink(missing_ok=True)
            return {"ok": True}
        try:
            allowed = json.loads(preference.read_text(encoding="utf-8")) == {"outputMode": "premiere"}
        except (OSError, ValueError):
            allowed = False
        if not allowed:
            return {"ok": True, "available": False}
        helper = (
            app_bundle() / "Contents/Resources/ytdlp/creator-bridge-update.sh"
            if getattr(sys, "frozen", False)
            else Path(__file__).with_name("creator-bridge-update.sh")
        )
        mode = "check" if action == "check_bridge_update" else "install"
        version = str(message.get("version", ""))[:32]
        try:
            result = subprocess.run(
                ["/bin/zsh", str(helper), mode, version, str(Path.home()), str(preference)],
                capture_output=True, check=True,
                text=True, timeout=55,
            )
            return json.loads(result.stdout)
        except (subprocess.SubprocessError, OSError, ValueError):
            return {"ok": False}
    if action == "windows_update_status" and IS_WINDOWS:
        from windows_update import windows_update_status

        return windows_update_status()
    if action == "install_update":
        if IS_WINDOWS:
            from windows_update import install_windows_release

            return install_windows_release(
                message.get("releaseTag"),
                message.get("archiveAssetId"),
                message.get("checksumAssetId"),
            )
        from updater import install_release

        response = install_release(
            message.get("releaseTag") or int(message.get("release", 0)),
            int(message.get("archiveAssetId", 0)),
            int(message.get("checksumAssetId", 0)),
            app_bundle(),
            allow_without_chrome=message.get("browser") == "firefox",
        )
        if language == "en" and response.get("installed"):
            response["message"] = "ClipFlow was updated. Restart Premiere Pro if it was open."
        return response
    if action == "ping":
        return {"ok": True, "version": "2.1"}
    raise ValueError("Action inconnue.")


def read_message(stream: object = None) -> object:
    source = stream or sys.stdin.buffer
    raw_length = source.read(4)
    if len(raw_length) != 4:
        raise EOFError("Message Chrome incomplet.")
    length = struct.unpack("@I", raw_length)[0]
    if length > MAX_MESSAGE_SIZE:
        raise ValueError("Message Chrome trop volumineux.")
    payload = source.read(length)
    if len(payload) != length:
        raise EOFError("Message Chrome tronqué.")
    return json.loads(payload.decode("utf-8"))


def write_message(message: dict[str, object], stream: object = None) -> None:
    target = stream or sys.stdout.buffer
    payload = json.dumps(message, ensure_ascii=False).encode("utf-8")
    target.write(struct.pack("@I", len(payload)))
    target.write(payload)
    target.flush()


def main() -> int:
    if IS_WINDOWS:
        import msvcrt

        msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
        msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
    message: object = {}
    try:
        message = read_message()
        response = handle_message(message)
    except Exception as error:  # Chrome must always receive a structured response.
        response = {"ok": False, "error": localized_message(error, interface_language(message))}
    write_message(response)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
