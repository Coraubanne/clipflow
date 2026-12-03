#!/usr/bin/env python3
"""ClipFlow’s background download engine built around yt-dlp."""

from __future__ import annotations

import hashlib
import json
import ipaddress
import logging
import os
import queue
import re
import shlex
import shutil
import signal
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import deque
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path

from clipflow_platform import IS_WINDOWS, child_process_options, downloads_directory, local_app_data, runtime_directory, windows_update_pending

if IS_WINDOWS:
    import msvcrt
else:
    import fcntl
import tkinter as tk
from tkinter import END, HORIZONTAL, LEFT, RIGHT, X, filedialog, messagebox, ttk
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen


APP_NAME = "ClipFlow"
CHROME_EXTENSION_ID = "emfjpphkcgnjldilcnieaoppmfpfkhfg"
FIREFOX_EXTENSION_ID = "clipflow@coraubanne"
NATIVE_HOST_NAME = "fr.tubesave.chrome"
YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
}
BROWSERS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
)
RETRYABLE_OUTPUT_MARKERS = (
    "http error 403",
    "token minting failed",
    "unable to download video data",
    "unable to download webpage",
    "connection reset",
    "network is unreachable",
    "remote end closed connection",
    "temporary failure in name resolution",
    "nodename nor servname provided",
    "name or service not known",
    "timed out",
)
AUTHENTICATION_OUTPUT_MARKERS = (
    "sign in to confirm you’re not a bot",
    "sign in to confirm you're not a bot",
    "login_required",
)
DRM_OUTPUT_MARKERS = (
    "this video is drm protected",
    "protected by drm",
    "drm protected",
)
QUALITY_FORMAT_OUTPUT_MARKERS = (
    "requested format is not available",
    "requested format not available",
)
COMPLETION_SOUNDS = (
    Path("/System/Library/Sounds/Pop.aiff"),
    Path("/System/Library/Sounds/Glass.aiff"),
)
AGENT_LOCK_NAME = "clipflow-agent.lock"
CHROME_PROFILE_PATTERN = re.compile(r"Default|Profile [0-9]{1,6}")


@dataclass(frozen=True)
class QualityProfile:
    label: str
    max_height: int | None = None
    audio_only: bool = False
    mode: str = "original"


PROFILES = (
    QualityProfile("Meilleur MP4 compatible", mode="compatible"),
    QualityProfile("Audio uniquement · MP3", audio_only=True),
)
FOUR_K_LOSSLESS_PROFILE = QualityProfile("4K MP4 sans perte", mode="4k-lossless")
HD_PROFILE = QualityProfile("MP4 jusqu’en 1080p", max_height=1080, mode="compatible")
FRAME_IO_ORIGINAL_PROFILE = QualityProfile("Original Frame.io", mode="frameio-original")
EXTENSION_PROFILE_BY_KEY = {
    "best": PROFILES[0].label,
    # Compatibilité avec les requêtes créées par les anciennes versions.
    "1080": PROFILES[0].label,
    "720": PROFILES[0].label,
    "480": PROFILES[0].label,
    "audio": PROFILES[1].label,
    "4k-mkv": FOUR_K_LOSSLESS_PROFILE.label,
    "4k-lossless": FOUR_K_LOSSLESS_PROFILE.label,
    "hd": HD_PROFILE.label,
    "original": FRAME_IO_ORIGINAL_PROFILE.label,
}


def frozen_application() -> bool:
    return bool(getattr(sys, "frozen", False))


def application_resources() -> Path:
    if IS_WINDOWS:
        return Path(__file__).resolve().parent
    if frozen_application():
        return Path(sys.executable).resolve().parents[1] / "Resources"
    return Path(__file__).resolve().parent


def acquire_agent_lock(home: Path | None = None):
    """Keep exactly one background download engine alive per user account."""
    runtime = runtime_directory(home)
    runtime.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = (runtime / AGENT_LOCK_NAME).open("a+", encoding="utf-8")
    try:
        if IS_WINDOWS:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        return None
    if not IS_WINDOWS:
        lock.seek(0)
        lock.truncate()
        lock.write(f"{os.getpid()}\n")
        lock.flush()
        os.fchmod(lock.fileno(), 0o600)
    return lock


def is_youtube_url(value: str) -> bool:
    try:
        parsed = urlparse(value.strip())
    except ValueError:
        return False
    return (
        parsed.scheme in {"http", "https"}
        and (parsed.hostname or "").lower() in YOUTUBE_HOSTS
        and bool(parsed.path)
    )


def is_direct_webm_url(value: str) -> bool:
    """Recognize standalone WebM files that need a compatible MP4 conversion."""
    try:
        parsed = urlparse(value.strip())
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"} and parsed.path.casefold().endswith(".webm")


def is_web_url(value: object) -> bool:
    """Accept public HTTP(S) pages while refusing local or credential-bearing URLs."""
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


def youtube_video_id(value: str) -> str | None:
    try:
        parsed = urlparse(value.strip())
    except ValueError:
        return None
    if (parsed.hostname or "").lower() in {"youtu.be", "www.youtu.be"}:
        identifier = parsed.path.strip("/").split("/", 1)[0]
    else:
        identifier = parse_qs(parsed.query).get("v", [""])[0]
    return identifier if re.fullmatch(r"[A-Za-z0-9_-]{6,20}", identifier) else None


def resume_legacy_partials(destination: Path, url: str) -> int:
    identifier = youtube_video_id(url)
    if not identifier:
        return 0
    marker = f"[{identifier}] "
    renamed = 0
    try:
        candidates = list(destination.iterdir())
    except OSError:
        return 0
    for source in candidates:
        if not source.is_file() or marker not in source.name or not source.name.endswith(".part"):
            continue
        prefix, legacy_suffix = source.name.rsplit(marker, 1)
        match = re.fullmatch(r"\d{8}-\d{6}-\d{6}(\..+\.part)", legacy_suffix)
        if not match:
            continue
        target = source.with_name(f"{prefix}[{identifier}]{match.group(1)}")
        if target.exists():
            continue
        try:
            source.rename(target)
            renamed += 1
        except OSError:
            pass
    return renamed


def hide_visible_partials(destination: Path, url: str) -> int:
    """Move yt-dlp resume files out of sight without breaking resumability."""
    identifier = youtube_video_id(url)
    if not identifier:
        return 0
    marker = f"[{identifier}]"
    temporary = destination / ".tubesave-incomplete"
    moved = 0
    try:
        candidates = list(destination.iterdir())
    except OSError:
        return 0
    for source in candidates:
        if (
            not source.is_file()
            or marker not in source.name
            or not any(token in source.name for token in (".part", ".ytdl"))
        ):
            continue
        try:
            temporary.mkdir(mode=0o700, exist_ok=True)
            target = temporary / source.name
            if target.exists():
                continue
            source.rename(target)
            moved += 1
        except OSError:
            pass
    return moved


def validation_timed_out(last_output_at: float, download_started: bool, now: float | None = None) -> bool:
    current_time = now if now is not None else time.monotonic()
    return not download_started and current_time - last_output_at > 60


def is_retryable_output(line: str) -> bool:
    normalized = line.casefold()
    return any(marker in normalized for marker in RETRYABLE_OUTPUT_MARKERS)


def quality_format_unavailable_output(line: str) -> bool:
    """Detect a transient YouTube response that exposes only low-quality formats."""
    normalized = line.casefold()
    return any(marker in normalized for marker in QUALITY_FORMAT_OUTPUT_MARKERS)


def authentication_required_output(line: str, download_started: bool = False) -> bool:
    """Recognize site verification failures without misclassifying a late transfer error."""
    normalized = line.casefold()
    return any(marker in normalized for marker in AUTHENTICATION_OUTPUT_MARKERS) or (
        not download_started and "http error 403" in normalized
    )


def drm_protected_output(line: str) -> bool:
    """Recognize a confirmed DRM diagnostic without matching generic copyright text."""
    normalized = line.casefold()
    return any(marker in normalized for marker in DRM_OUTPUT_MARKERS)


def already_downloaded_path(line: str) -> Path | None:
    """Recover the existing result path from yt-dlp's skip message."""
    prefix = "[download] "
    suffix = " has already been downloaded"
    if not line.startswith(prefix) or not line.endswith(suffix):
        return None
    candidate = Path(line[len(prefix) : -len(suffix)])
    return candidate if candidate.is_file() else None


def extension_inbox(home: Path | None = None) -> Path:
    return runtime_directory(home) / "Inbox"


def extension_status_directory(home: Path | None = None) -> Path:
    return runtime_directory(home) / "Status"


def cancel_request_path(job_id: str, home: Path | None = None) -> Path:
    return extension_status_directory(home) / f"{job_id}.cancel"


def write_extension_status(
    job_id: str | None,
    state: str,
    progress: float,
    message: str,
    home: Path | None = None,
    *,
    phase: str = "download",
    actual_height: int | None = None,
) -> None:
    if not job_id or not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", job_id):
        return
    directory = extension_status_directory(home)
    try:
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        target = directory / f"{job_id}.json"
        temporary = directory / f".{job_id}.tmp"
        payload = {
            "state": state,
            "phase": phase,
            "progress": max(0, min(100, round(progress))),
            "message": str(message)[:500],
            "updatedAt": int(time.time() * 1000),
        }
        if actual_height:
            payload["actualHeight"] = actual_height
        temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.chmod(temporary, 0o600)
        if IS_WINDOWS:
            # A browser host can be reading the old status as we publish the new one.
            for _ in range(3):
                try:
                    temporary.replace(target)
                    return
                except PermissionError:
                    time.sleep(0.02)
        temporary.replace(target)
    except OSError:
        pass


def recover_orphaned_extension_statuses(home: Path | None = None) -> int:
    """Fail unfinished statuses that no longer have a queued request after a crash."""
    inbox = extension_inbox(home)
    status_directory = extension_status_directory(home)
    try:
        pending_jobs = {path.stem for path in inbox.glob("*.json")}
        statuses = list(status_directory.glob("*.json"))
    except OSError:
        return 0

    recovered = 0
    for status_path in statuses:
        if status_path.stem in pending_jobs:
            continue
        try:
            payload = json.loads(status_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            continue
        if not isinstance(payload, dict) or payload.get("state") not in {"queued", "running"}:
            continue
        write_extension_status(
            status_path.stem,
            "error",
            payload.get("progress", 0),
            "ClipFlow s’est rétabli après une erreur interne. Relancez le téléchargement.",
            home,
        )
        recovered += 1
    return recovered


def settings_file(home: Path | None = None) -> Path:
    return runtime_directory(home) / "settings.json"


def automatic_browser_session_enabled(home: Path | None = None) -> bool:
    """Return the user's explicit, locally stored browser-session preference."""
    try:
        settings = json.loads(settings_file(home).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return False
    return (
        isinstance(settings, dict)
        and settings.get("use_browser_session_automatically") is True
    )


ExtensionRequest = tuple[
    str, Path, str, str | None, str | None, str | None, Path | None, Path | None, bool, str, str | None,
]


def extension_request_values(
    request: object,
) -> ExtensionRequest:
    if not isinstance(request, dict):
        raise ValueError("Demande Chrome invalide.")
    url = request.get("url")
    quality_key = request.get("quality")
    raw_destination = request.get("destination")
    if not is_web_url(url):
        raise ValueError("Adresse de page ou de vidéo invalide.")
    if quality_key not in EXTENSION_PROFILE_BY_KEY:
        raise ValueError("Qualité Chrome invalide.")
    if not isinstance(raw_destination, str) or len(raw_destination) > 4096:
        raise ValueError("Dossier Chrome invalide.")
    destination = Path(raw_destination).expanduser()
    if not destination.is_absolute() or not destination.is_dir():
        raise ValueError("Le dossier choisi dans Chrome n’est plus disponible.")
    raw_referer = request.get("referer")
    if raw_referer is not None and not is_web_url(raw_referer):
        raise ValueError("Adresse de page d’origine invalide.")
    referer = str(raw_referer) if raw_referer is not None else None
    raw_source_title = request.get("sourceTitle")
    if raw_source_title is not None and (
        not isinstance(raw_source_title, str) or len(raw_source_title) > 300
    ):
        raise ValueError("Titre de la vidéo invalide.")
    source_title = " ".join(raw_source_title.split()) if isinstance(raw_source_title, str) else None
    if not source_title:
        source_title = None
    raw_job_id = request.get("jobId")
    job_id = str(raw_job_id) if isinstance(raw_job_id, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,96}", raw_job_id) else None
    completion_sound = request.get("completionSound", True) is not False
    raw_chrome_profile = request.get("chromeProfile")
    chrome_profile = valid_chrome_profile(raw_chrome_profile)
    raw_premiere_project = request.get("premiereProjectPath")
    premiere_project: Path | None = None
    premiere_bridge: Path | None = None
    if raw_premiere_project is not None:
        if not isinstance(raw_premiere_project, str) or len(raw_premiere_project) > 4096:
            raise ValueError("Projet Premiere Pro invalide.")
        premiere_project = Path(raw_premiere_project).expanduser()
        if (
            not premiere_project.is_absolute()
            or premiere_project.suffix.casefold() != ".prproj"
            or not premiere_project.is_file()
        ):
            raise ValueError("Le projet Premiere Pro n’est plus disponible.")
        premiere_project = premiere_project.resolve()
        raw_premiere_bridge = request.get("premiereBridgePath")
        if not isinstance(raw_premiere_bridge, str) or len(raw_premiere_bridge) > 4096:
            raise ValueError("Pont Premiere Pro invalide.")
        premiere_bridge = Path(raw_premiere_bridge).expanduser()
        if not premiere_bridge.is_absolute() or not premiere_bridge.is_dir():
            raise ValueError("Le module ClipFlow de Premiere Pro n’est plus disponible.")
        premiere_bridge = premiere_bridge.resolve()
        legacy = premiere_bridge_directory().resolve()
        adobe_layout = (
            premiere_bridge.name == "PluginData"
            and premiere_bridge.parent.name == "fr.clipflow.premiere.bridge"
            and premiere_bridge.parent.parent.name == "External"
        )
        if premiere_bridge != legacy and not adobe_layout:
            raise ValueError("Pont Premiere Pro invalide.")
    return (
        str(url),
        destination,
        EXTENSION_PROFILE_BY_KEY[str(quality_key)],
        referer,
        source_title,
        job_id,
        premiere_project,
        premiere_bridge,
        completion_sound,
        "firefox" if request.get("browser") == "firefox" else "chrome",
        chrome_profile,
    )


def consume_extension_requests(
    inbox: Path,
    limit: int = 20,
) -> list[ExtensionRequest]:
    requests: list[ExtensionRequest] = []
    if limit <= 0:
        return requests
    try:
        files = sorted(inbox.glob("*.json"))
    except OSError:
        return requests
    for path in files:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            request = extension_request_values(payload)
        except FileNotFoundError:
            continue
        except (OSError, UnicodeError, json.JSONDecodeError, TypeError):
            request = None
            invalid_request = "Demande de téléchargement invalide."
        except ValueError as error:
            request = None
            invalid_request = str(error)
        try:
            path.unlink()
        except OSError:
            continue
        if request is None:
            write_extension_status(path.stem, "error", 0, invalid_request)
        else:
            requests.append(request)
            if len(requests) == limit:
                break
    return requests


def premiere_bridge_directory(home: Path | None = None) -> Path:
    return (home or Path.home()) / "Library/Application Support/ClipFlow/Premiere"


def queue_premiere_import(
    media_path: Path,
    project_path: Path,
    job_id: str | None = None,
    home: Path | None = None,
    bridge_path: Path | None = None,
) -> Path:
    """Atomically enqueue a finished media file for the Premiere UXP bridge."""
    media = media_path.expanduser().resolve()
    project = project_path.expanduser().resolve()
    if not media.is_file():
        raise ValueError("Le fichier téléchargé est introuvable.")
    if project.suffix.casefold() != ".prproj" or not project.is_file():
        raise ValueError("Le projet Premiere Pro n’est plus disponible.")
    identifier = job_id if job_id and re.fullmatch(r"[A-Za-z0-9_-]{1,96}", job_id) else uuid.uuid4().hex
    bridge = (bridge_path or premiere_bridge_directory(home)).expanduser().resolve()
    inbox = bridge / "Imports"
    results = bridge / "Results"
    inbox.mkdir(parents=True, exist_ok=True, mode=0o700)
    results.mkdir(parents=True, exist_ok=True, mode=0o700)
    payload = {
        "schemaVersion": 1,
        "jobId": identifier,
        "producer": "clipflow",
        "producerName": "ClipFlow",
        "kind": "media",
        "mediaPath": str(media),
        "projectPath": str(project),
        "requestedAt": int(time.time() * 1000),
    }
    target = inbox / f"{identifier}.json"
    temporary = inbox / f".{identifier}.tmp"
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.chmod(temporary, 0o600)
    temporary.replace(target)
    return results / f"{identifier}.json"


def wait_for_premiere_import(
    result_path: Path,
    events: queue.Queue[tuple[str, object]],
    timeout_seconds: float = 30.0,
) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            payload = json.loads(result_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            time.sleep(0.25)
            continue
        except (OSError, ValueError, TypeError) as error:
            events.put(("premiere_import", (False, f"Réponse Premiere Pro invalide : {error}")))
            return
        # Only remove a response after it has actually been read. Premiere can
        # create the file during the short sleep following FileNotFoundError;
        # deleting it from a finally block would lose a valid acknowledgement
        # and incorrectly report the import as still pending.
        try:
            result_path.unlink()
        except OSError:
            pass
        success = isinstance(payload, dict) and payload.get("state") == "complete"
        message = str(payload.get("message", "")) if isinstance(payload, dict) else ""
        events.put(("premiere_import", (success, message)))
        return
    events.put(
        (
            "premiere_import",
            (
                None,
                "Fichier téléchargé dans Médias ClipFlow · import Premiere Pro encore en attente.",
            ),
        )
    )


def ensure_native_host(
    browser: str, home: Path | None = None, host: Path | None = None,
) -> Path | None:
    if IS_WINDOWS:
        # The Windows installer owns the native host registry entry.
        return None
    native_host = (host or (application_resources() / "ytdlp" / "native_host")).resolve()
    if not native_host.is_file() and not frozen_application():
        native_host = (application_resources() / "native_host").resolve()
    if not native_host.is_file() or not os.access(native_host, os.X_OK):
        return None
    manifest = {
        "name": NATIVE_HOST_NAME,
        "description": "Liaison locale entre ClipFlow et le navigateur",
        "path": str(native_host),
        "type": "stdio",
    }
    if browser == "firefox":
        manifest["allowed_extensions"] = [FIREFOX_EXTENSION_ID]
        relative_folder = "Mozilla"
    else:
        manifest["allowed_origins"] = [f"chrome-extension://{CHROME_EXTENSION_ID}/"]
        relative_folder = "Google/Chrome"
    target = (home or Path.home()) / "Library/Application Support" / relative_folder / "NativeMessagingHosts" / f"{NATIVE_HOST_NAME}.json"
    try:
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        content = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
        if not target.is_file() or target.read_text(encoding="utf-8") != content:
            target.write_text(content, encoding="utf-8")
            os.chmod(target, 0o600)
    except OSError:
        return None
    return target


def ensure_chrome_native_host(home: Path | None = None, host: Path | None = None) -> Path | None:
    return ensure_native_host("chrome", home, host)


def yt_dlp_prefix() -> list[str] | None:
    try:
        import yt_dlp  # noqa: F401
    except ImportError:
        executable = shutil.which("yt-dlp")
        return [executable] if executable else None
    if frozen_application():
        return [sys.executable, "--tubesave-yt-dlp"]
    return [sys.executable, str(Path(__file__).resolve()), "--tubesave-yt-dlp"]


def ca_bundle() -> Path | None:
    try:
        import certifi

        bundle = Path(certifi.where())
        if bundle.is_file():
            return bundle
    except (ImportError, OSError):
        pass
    system_bundle = ssl.get_default_verify_paths().cafile
    return Path(system_bundle) if system_bundle and Path(system_bundle).is_file() else None


def chromium_browser() -> Path | None:
    if IS_WINDOWS:
        roots = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), str(local_app_data())]
        return next((
            path for root in roots if root
            and (path := Path(root) / "Google/Chrome/Application/chrome.exe").is_file()
        ), None)
    return next(
        (Path(candidate) for candidate in BROWSERS if Path(candidate).is_file()),
        None,
    )


def browser_cookie_source(browser: Path | None, profile: str | None = None) -> str | None:
    if not browser:
        return None
    path = str(browser).lower()
    if "google chrome" in path or (IS_WINDOWS and browser.name.casefold() == "chrome.exe"):
        name = "chrome"
    elif "chromium" in path:
        name = "chromium"
    elif "brave" in path:
        name = "brave"
    elif "microsoft edge" in path:
        name = "edge"
    else:
        return None
    return f"{name}:{profile}" if profile else name


def google_chrome_user_data(home: Path | None = None) -> Path:
    if IS_WINDOWS:
        return local_app_data(home) / "Google/Chrome/User Data"
    return (home or Path.home()) / "Library/Application Support/Google/Chrome"


def last_used_browser_profile(browser: Path | None, home: Path | None = None) -> str | None:
    if not browser:
        return None
    path = str(browser).lower()
    relative_root = None
    if browser_cookie_source(browser) == "chrome":
        relative_root = "Google/Chrome"
    elif "chromium" in path:
        relative_root = "Chromium"
    elif "brave" in path:
        relative_root = "BraveSoftware/Brave-Browser"
    elif "microsoft edge" in path:
        relative_root = "Microsoft Edge"
    if not relative_root:
        return None
    local_state = google_chrome_user_data(home) / "Local State" if IS_WINDOWS else (
        (home or Path.home()) / "Library/Application Support" / relative_root / "Local State"
    )
    try:
        data = json.loads(local_state.read_text(encoding="utf-8"))
        profile = data.get("profile", {}).get("last_used")
    except (OSError, ValueError, AttributeError):
        return None
    return profile if isinstance(profile, str) and "/" not in profile and ":" not in profile else None


def valid_chrome_profile(profile: object) -> str | None:
    return profile if isinstance(profile, str) and CHROME_PROFILE_PATTERN.fullmatch(profile) else None


def resolved_chrome_profile(
    browser: Path | None, profile: str | None = None, home: Path | None = None,
) -> str | None:
    if browser_cookie_source(browser) != "chrome":
        return None
    root = google_chrome_user_data(home)
    preferred = profile or last_used_browser_profile(browser, home)
    if valid_chrome_profile(preferred):
        folder = root / preferred
        if folder.is_dir() and not folder.is_symlink():
            return preferred
    if profile:
        return None
    try:
        profiles = [
            folder.name for folder in root.iterdir()
            if valid_chrome_profile(folder.name) and not folder.is_symlink() and folder.is_dir()
        ]
    except OSError:
        return None
    return profiles[0] if len(profiles) == 1 else None


def chromium_session_source(browser: Path | None, profile: str | None = None, home: Path | None = None) -> str | None:
    source = browser_cookie_source(browser)
    if source != "chrome":
        return browser_cookie_source(browser, last_used_browser_profile(browser, home))
    selected = resolved_chrome_profile(browser, profile, home)
    return browser_cookie_source(browser, selected) if selected else None


def with_browser_cookies(command: list[str], browser_name: str) -> list[str]:
    """Add yt-dlp's in-memory browser cookie option before the final URL."""
    end_of_options = -2 if command[-2:-1] == ["--"] else -1
    return [
        *command[:end_of_options],
        "--cookies-from-browser",
        browser_name,
        *command[end_of_options:],
    ]


def without_minimum_video_height(command: list[str]) -> list[str]:
    """Allow a genuine SD-only YouTube video after bounded HD retries."""
    relaxed = list(command)
    try:
        format_index = relaxed.index("--format") + 1
    except ValueError:
        return relaxed
    if format_index < len(relaxed):
        relaxed[format_index] = relaxed[format_index].replace("[height>=720]", "")
    return relaxed


def ffmpeg_executable() -> Path | None:
    system = shutil.which("ffmpeg")
    if system:
        return Path(system)

    # Finder may launch the framework Python through Python.app and lose the
    # virtual environment's import path. Locate the bundled executable directly
    # before relying on imageio_ffmpeg's Python package.
    embedded_environment = Path(__file__).resolve().parent / ".venv" / "lib"
    for bundled in embedded_environment.glob(
        "python*/site-packages/imageio_ffmpeg/binaries/ffmpeg-*"
    ):
        if bundled.is_file() and os.access(bundled, os.X_OK):
            return bundled

    try:
        import imageio_ffmpeg

        bundled = Path(imageio_ffmpeg.get_ffmpeg_exe())
        return bundled if bundled.is_file() else None
    except (ImportError, OSError, RuntimeError):
        return None


def child_environment(bundle: Path | None) -> dict[str, str]:
    environment = os.environ.copy()
    # The frozen yt-dlp process writes to a pipe rather than a Terminal. Without
    # unbuffered output, errors can remain invisible until the validation watchdog
    # fires, preventing the UI from reacting to an early site-level 403.
    environment["PYTHONUNBUFFERED"] = "1"
    deno = application_resources() / "runtimes" / "deno.exe"
    if IS_WINDOWS:
        environment["PYTHONIOENCODING"] = "utf-8"
        if deno.is_file():
            child_path = environment.get("PATH", "")
            environment["PATH"] = str(deno.parent) + os.pathsep + child_path
    if bundle:
        environment["SSL_CERT_FILE"] = str(bundle)
    return environment


def play_completion_sound(
    player: Path = Path("/usr/bin/afplay"),
    sounds: tuple[Path, ...] = COMPLETION_SOUNDS,
) -> bool:
    """Play a short completion sound in the background."""
    if IS_WINDOWS:
        import winsound

        try:
            winsound.PlaySound("SystemNotification", winsound.SND_ALIAS | winsound.SND_ASYNC)
        except RuntimeError:
            return False
        return True
    sound = next((candidate for candidate in sounds if candidate.is_file()), None)
    if not player.is_file() or sound is None:
        return False
    try:
        subprocess.Popen(
            [str(player), str(sound)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        return False
    return True


def direct_stream_output_template(
    url: str,
    referer: str | None,
    title_hint: str | None,
    *,
    frame_io_original: bool = False,
) -> str | None:
    """Name generic direct media after its website and human page title."""
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    hostname = (parsed.hostname or "").casefold()
    path = parsed.path.casefold()
    direct_stream = (
        path.endswith((".m3u8", ".mpd", ".mp4", ".m4v", ".mov", ".webm", ".mkv", ".ogv"))
        or "vimeocdn.com" in hostname
        or ".ism/" in path
    )
    if not (direct_stream or frame_io_original) or not title_hint:
        return None

    title = re.sub(r"[\\/:]+", " – ", title_hint)
    title = re.sub(r"[\x00-\x1f\x7f]+", " ", title)
    title = re.sub(r"\s+", " ", title).strip(" .")[:140].rstrip(" .")
    if frame_io_original:
        title = re.sub(r"\.(?:mp4|mov|mxf|m4v|webm|mkv|avi)$", "", title, flags=re.IGNORECASE)
    if not title:
        return None

    source_url = referer or url
    try:
        source_host = (urlparse(source_url).hostname or "").casefold()
    except ValueError:
        source_host = ""
    source_names = (
        ("youtube.com", "YouTube"),
        ("youtu.be", "YouTube"),
        ("vimeo.com", "Vimeo"),
        ("dailymotion.com", "Dailymotion"),
        ("dai.ly", "Dailymotion"),
        ("frame.io", "Frame.io"),
        ("tf1.fr", "TF1"),
        ("substack.com", "Substack"),
    )
    source = next(
        (
            label
            for domain, label in source_names
            if source_host == domain or source_host.endswith(f".{domain}")
        ),
        source_host.removeprefix("www.") or "Source",
    )
    source = re.sub(r"[\\/:]+", " – ", source)
    source = re.sub(r"[\x00-\x1f\x7f]+", " ", source)
    source = re.sub(r"\s+", " ", source).strip(" .")[:60].rstrip(" .") or "Source"

    normalized_referer = ""
    vimeo_id: str | None = None
    if referer:
        try:
            page = urlparse(referer)
            version = parse_qs(page.query).get("version", [""])[0] if frame_io_original else ""
            normalized_referer = page._replace(query=version, fragment="").geturl()
            page_host = (page.hostname or "").casefold()
            first_path_part = page.path.strip("/").split("/", 1)[0]
            if (page_host == "vimeo.com" or page_host.endswith(".vimeo.com")) and first_path_part.isdigit():
                vimeo_id = first_path_part
        except ValueError:
            normalized_referer = referer
    stable_stream = parsed._replace(query="", fragment="").geturl()
    digest = hashlib.sha256(f"{normalized_referer}|{stable_stream}".encode("utf-8")).hexdigest()[:8]
    identity = f"vimeo-{vimeo_id}-{digest}" if vimeo_id else f"source-{digest}"
    escaped_title = title.replace("%", "%%")
    escaped_source = source.replace("%", "%%")
    return f"{escaped_source} — {escaped_title} [{identity}].%(ext)s"


def is_direct_mkv_url(url: str) -> bool:
    return urlparse(url).path.casefold().endswith(".mkv")


def direct_mkv_is_4k(url: str, ffmpeg: Path, referer: str | None) -> bool:
    # The generic extractor omits dimensions for raw MKV links. Matroska puts
    # its track metadata at the beginning, so inspect a bounded prefix.
    headers = {"Range": "bytes=0-262143"}
    if referer:
        headers["Referer"] = referer
    request = Request(url, headers=headers)
    try:
        context = ssl.create_default_context(cafile=ca_bundle())
        with urlopen(request, timeout=4, context=context) as response:
            prefix = response.read(262144)
        result = subprocess.run(
            [str(ffmpeg), "-hide_banner", "-f", "matroska", "-i", "pipe:0"],
            input=prefix, capture_output=True, timeout=4, check=False, **child_process_options(),
        )
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False
    # FFmpeg reports the input streams on stderr and exits without an output.
    return bool(re.search(rb"Stream #0:\d+[^\n]*Video:[^\n]*\b\d{4}x2160\b", result.stderr))


def mkv_4k_selector() -> str:
    split_video = "bv[height=2160][ext~='^(webm|mp4|mkv)$'][vcodec!^=avc1]"
    original_aac = "ba[acodec~='^(aac$|mp4a[.])'][format_note*=original]"
    return (
        f"{split_video}+{original_aac}/"
        f"{split_video}+ba[format_note*=original]/"
        f"b[height=2160][ext=mkv][format_note*=original]/"
        f"{split_video}+ba/b[height=2160][ext=mkv]"
    )


def mkv_4k_format_args(url: str) -> list[str]:
    if is_direct_mkv_url(url):
        # The raw stream is separately checked before the download starts.
        return ["--format", "b*[height=?2160][ext=mkv]"]
    return ["--format-sort-force", "--format-sort", "lang,res,br,fps", "--format", mkv_4k_selector(),
            "--merge-output-format", "mkv"]


def standard_video_selector(url: str, max_height: int | None = None) -> str:
    # Select direct HTTPS H.264/AVC MP4 tracks first. YouTube's HLS links
    # can expire during long downloads, whereas its direct DASH tracks are
    # resumable and reliable. Keep HLS as a fallback for other sites.
    height = "[height>=720]" if is_youtube_url(url) else ""
    if max_height:
        height += f"[height<=?{max_height}]"
    video_direct = f"bv[ext=mp4][vcodec^=avc1]{height}[protocol^=http]"
    direct = f"{video_direct}+ba[ext=m4a][protocol^=http]"
    direct_combined = f"b[ext=mp4][vcodec^=avc1]{height}[protocol^=http]"
    fallback = (
        f"bv[ext=mp4][vcodec^=avc1]{height}+ba[ext=m4a]/"
        f"bv[ext=mp4][vcodec^=avc1]{height}+ba[ext=mp4]/"
        f"b[ext=mp4][vcodec^=avc1]{height}"
    )
    # Generic direct MP4 links often omit codec metadata even when the
    # actual file is H.264/AAC (for example SeeArtTV). Keep them as a final
    # no-conversion fallback after the stricter AVC choices.
    generic_mp4 = (
        f"b[ext=mp4]{height}[protocol^=http]/"
        f"b[ext=mp4]{height}"
    )
    original_audio = ""
    if is_youtube_url(url):
        # YouTube can expose automatic translations as additional audio
        # tracks. Prefer the extractor's explicit original marker first,
        # but retain the normal choices for older videos whose metadata
        # does not identify any track as original.
        original_audio = (
            f"{video_direct}+ba[ext=m4a][format_note*=original][protocol^=http]/"
            f"bv[ext=mp4][vcodec^=avc1]{height}+ba[ext=m4a][format_note*=original]/"
            f"bv[ext=mp4][vcodec^=avc1]{height}+ba[ext=mp4][format_note*=original]/"
            f"b[ext=mp4][vcodec^=avc1]{height}[format_note*=original]/"
        )
    return f"{original_audio}{direct}/{direct_combined}/{fallback}/{generic_mp4}"


def probe_media_formats(
    url: str, referer: str | None = None, *, browser: str | None = None,
    prefer_browser_session: bool = False,
    chrome_profile: str | None = None,
) -> dict[str, object]:
    prefix = yt_dlp_prefix()
    ffmpeg = ffmpeg_executable()
    if not prefix or not ffmpeg:
        return {}
    if is_direct_mkv_url(url):
        height = 2160 if direct_mkv_is_4k(url, ffmpeg, referer) else None
        return {"mkvHeight": height, "standardAvailable": False} if height else {}
    command = [
        *prefix, "--ignore-config", "--no-playlist", "--dump-single-json",
        "--socket-timeout", "6", "--extractor-retries", "0",
        "--extractor-args", "generic:impersonate", "--ffmpeg-location", str(ffmpeg),
    ]
    if referer:
        command.extend(["--referer", referer])
    command.extend(["--", url])

    def fetch_formats(arguments: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            arguments, env=child_environment(ca_bundle()),
            capture_output=True, encoding="utf-8", errors="replace", timeout=12, check=False,
            **child_process_options(),
        )

    youtube = is_youtube_url(url)

    def authorized_session() -> str | None:
        if not youtube or browser not in ("chrome", "firefox") or not automatic_browser_session_enabled():
            return None
        if browser == "firefox":
            return "firefox"
        return chromium_session_source(chromium_browser(), chrome_profile)

    try:
        source = authorized_session() if prefer_browser_session else None
        if source:
            result = fetch_formats(with_browser_cookies(command, source))
            if result.returncode:
                source = None
                result = fetch_formats(command)
        else:
            result = fetch_formats(command)
            if youtube and result.returncode and authentication_required_output(result.stderr):
                source = authorized_session()
                if source:
                    result = fetch_formats(with_browser_cookies(command, source))
        if youtube and result.returncode and authentication_required_output(result.stderr):
            return {"probeState": "authentication-required"}
        info = json.loads(result.stdout) if result.returncode == 0 else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}
    if not isinstance(info, dict) or info.get("_type") not in {None, "video"}:
        return {}
    formats = describe_media_formats(info, url, ffmpeg)
    if youtube:
        formats.update(
            stableVideo=info.get("live_status") in {"not_live", "was_live"},
            usedBrowserSession=bool(source),
        )
    return formats


def describe_media_formats(info: dict[str, object], url: str, ffmpeg: Path) -> dict[str, object]:
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import DownloadError, ExtractorError

    # Replay the same selectors against one extracted metadata response.
    # A logger keeps diagnostics off the native messaging stdout stream.
    logger = logging.Logger("clipflow-format-probe", logging.CRITICAL)

    def selected(selector: str, container: str) -> dict | None:
        options = {
            "format": selector, "format_sort": ["lang", "res", "br", "fps"],
            "format_sort_force": True, "merge_output_format": container,
            "ffmpeg_location": str(ffmpeg), "logger": logger,
        }
        try:
            with YoutubeDL(options, auto_init=False) as ydl:
                return ydl.process_ie_result(deepcopy(info), download=False)
        except (DownloadError, ExtractorError):
            return None

    if is_direct_webm_url(url):
        standard = selected("bestvideo*+bestaudio/best", "webm")
        return {"standardHeight": (standard or {}).get("height"), "standardAvailable": bool(standard)}

    standard_selector = standard_video_selector(url)
    standard = selected(standard_selector, "mp4")
    if not standard and is_youtube_url(url):
        standard = selected(standard_selector.replace("[height>=720]", ""), "mp4")
    mkv = selected(mkv_4k_selector(), "mkv")
    summary = {"standardHeight": (standard or {}).get("height"), "standardAvailable": bool(standard)}
    if mkv and mkv.get("height") == 2160 and mkv.get("ext") == "mkv":
        summary["mkvHeight"] = 2160
        hd_selector = standard_video_selector(url, HD_PROFILE.max_height).replace("[height>=720]", "")
        hd = selected(hd_selector, "mp4")
        if hd and hd.get("height"):
            summary["hdHeight"] = hd["height"]
    return summary


def build_download_command(
    prefix: list[str],
    url: str,
    destination: Path,
    profile: QualityProfile,
    ffmpeg: Path | None,
    browser: Path | None,
    referer: str | None = None,
    title_hint: str | None = None,
) -> list[str]:
    if not ffmpeg:
        installer = "ClipFlow-Windows-x64-Setup.exe" if IS_WINDOWS else "installer.command"
        raise ValueError(f"FFmpeg est nécessaire. Relancez {installer}.")

    output_template = direct_stream_output_template(
        url, referer, title_hint, frame_io_original=profile == FRAME_IO_ORIGINAL_PROFILE,
    )
    if output_template is None:
        output_template = (
            "%(channel,uploader,creator,webpage_url_domain,extractor|Source).60B"
            " — %(title|Vidéo).150B [%(id)s].%(ext)s"
        )
    command = [
        *prefix,
        "--ignore-config",
        "--newline",
        "--no-colors",
        "--no-playlist",
        # Let yt-dlp's generic extractor use the bundled curl-cffi browser
        # impersonation when a page is protected by Cloudflare. Specialized
        # extractors (YouTube, Vimeo, Dailymotion, etc.) remain unchanged.
        "--extractor-args",
        "generic:impersonate",
        "--socket-timeout",
        "30",
        "--extractor-retries",
        "5",
        "--retries",
        "10",
        "--fragment-retries",
        "20",
        "--retry-sleep",
        "linear=1::2",
        "--retry-sleep",
        "fragment:linear=1::2",
        "--retry-sleep",
        "extractor:linear=1::2",
        "--continue",
        "--concurrent-fragments",
        "4",
        "--progress-template",
        "download:[progress]%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s",
        "--print",
        "before_dl:[format]%(height)s|%(vcodec)s|%(tbr)s|%(language)s|%(duration)s",
        "--print",
        "after_move:[done]%(filepath)s",
        # --print implicitly enables yt-dlp's quiet mode. Turn it back off so
        # extraction errors and fragment 403s reach the GUI as they happen.
        "--no-quiet",
        "--paths",
        f"home:{destination}",
        "--paths",
        "temp:.tubesave-incomplete",
        "--output",
        output_template,
    ]
    lossless_4k = profile.mode == "4k-lossless"
    if lossless_4k or profile.max_height:
        # Resolution-specific downloads must not reuse an existing standard MP4.
        resolution = "4K sans perte" if lossless_4k else "%(height)sp"
        command[-1] = output_template.removesuffix(".%(ext)s") + f" {resolution}.%(ext)s"
    if ffmpeg:
        command.extend(["--ffmpeg-location", str(ffmpeg)])
    if referer:
        command.extend(["--referer", referer])

    if lossless_4k:
        if prefix[-1] != "--tubesave-yt-dlp":
            raise ValueError("Le moteur ClipFlow est nécessaire pour la conversion sans perte.")
        # The finished MP4 is used locally. Skip the second pass that prepares it for streaming.
        command.extend([
            *mkv_4k_format_args(url), "--recode-video", "mp4",
            "--use-postprocessor", "ClipFlow4K",
            "--postprocessor-args", "ClipFlow4K+ffmpeg_o:-movflags -faststart",
        ])
    elif profile == FRAME_IO_ORIGINAL_PROFILE:
        command.extend(["--format", "best"])
    elif profile.audio_only:
        audio_selector = (
            "ba[format_note*=original]/ba/b"
            if is_youtube_url(url)
            else "bestaudio/best"
        )
        command.extend(
            [
                "--format-sort-force",
                "--format-sort",
                "lang,br",
                "--format",
                audio_selector,
                "--extract-audio",
                "--audio-format",
                "mp3",
                "--audio-quality",
                "0",
            ]
        )
    else:
        if is_direct_webm_url(url):
            # Some documentation sites use genuine silent WebM animations as
            # their only video source. They are not split technical tracks, but
            # macOS and Premiere need an H.264 MP4 file. Recode only this direct
            # WebM case; normal MP4/HLS/DASH downloads remain conversion-free.
            command.extend(
                [
                    "--format",
                    "bestvideo*+bestaudio/best",
                    "--recode-video",
                    "mp4",
                    "--postprocessor-args",
                    "VideoConvertor:-c:v libx264 -pix_fmt yuv420p -c:a aac -movflags +faststart",
                ]
            )
            command.append(url)
            return command
        command.extend(
            [
                "--format-sort-force",
                "--format-sort",
                "lang,res,br,fps",
            ]
        )
        command.extend([
            "--format", standard_video_selector(url, profile.max_height),
            "--merge-output-format", "mp4",
        ])
    command.append(url)
    return command


class DownloadWorker:
    def __init__(
        self,
        command: list[str],
        events: queue.Queue[tuple[str, object]],
        environment: dict[str, str],
        cookie_browser: str | None,
        automatic_cookies: bool = False,
        direct_4k_mkv: tuple[str, Path, str | None] | None = None,
        redact_urls: bool = False,
        single_file_download: bool = False,
    ) -> None:
        self.command = command
        self.youtube_hd_guard = is_youtube_url(command[-1]) and any(
            "[height>=720]" in argument for argument in command
        )
        self.events = events
        self.environment = environment
        self.cookie_browser = cookie_browser
        self.automatic_cookies = automatic_cookies
        self.direct_4k_mkv = direct_4k_mkv
        self.redact_urls = redact_urls
        self.single_file_download = single_file_download
        self.process: subprocess.Popen[str] | None = None
        self.cancelled = False
        self.cookie_decision = threading.Event()
        self.cookies_allowed = False
        self._last_output_at = time.monotonic()
        self._attempt_timed_out = False
        self._download_started = False
        self._download_component = 0
        self._conversion_report: Path | None = None
        self._conversion_output: Path | None = None
        self._conversion_duration = 0.0
        self._result_file: Path | None = None

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def cancel(self) -> None:
        self.cancelled = True
        self.cookie_decision.set()
        self._terminate(self.process)

    @staticmethod
    def _terminate(process: subprocess.Popen[str] | None) -> None:
        if process and process.poll() is None:
            try:
                if IS_WINDOWS:
                    taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/taskkill.exe"
                    subprocess.run(
                        [str(taskkill), "/PID", str(process.pid), "/T", "/F"],
                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        timeout=5, check=True, **child_process_options(),
                    )
                else:
                    os.killpg(os.getpgid(process.pid), signal.SIGTERM)
            except (OSError, subprocess.SubprocessError):
                if IS_WINDOWS and process.poll() is None:
                    try:
                        process.terminate()
                    except OSError:
                        pass

    def allow_browser_cookies(self, allowed: bool) -> None:
        self.cookies_allowed = allowed
        self.cookie_decision.set()

    def _run(self) -> None:
        converts_video = "--recode-video" in self.command
        if converts_video or "--extract-audio" in self.command:
            with tempfile.TemporaryDirectory(prefix="clipflow-progress-") as directory:
                self._conversion_report = Path(directory) / "ffmpeg.txt"
                args = f"-nostats -stats_period 0.5 -progress {shlex.quote(str(self._conversion_report))}"
                if converts_video:
                    index = self.command.index("--postprocessor-args") + 1
                    self.command[index] += f" {args}"
                else:
                    self.command[-1:-1] = ["--postprocessor-args", f"ExtractAudio+ffmpeg_o:{args}"]
                self._run_attempts()
        else:
            self._run_attempts()

    def _run_attempts(self) -> None:
        try:
            if self.direct_4k_mkv:
                verified = direct_mkv_is_4k(*self.direct_4k_mkv)
                if not verified and not self.cancelled:
                    self.events.put(("error", "Impossible de confirmer la résolution 4K de cette source MKV."))
                    return
            automatic_retries = 0
            quality_retries = 0
            quality_fallback_used = False
            cookies_attempted = False
            while not self.cancelled:
                return_code, retryable, authentication_required, timed_out, quality_unavailable = self._download_once()
                if self.cancelled:
                    break
                if return_code == 0:
                    actual_height = None
                    if self._result_file and "--extract-audio" not in self.command and "--ffmpeg-location" in self.command:
                        ffmpeg = self.command[self.command.index("--ffmpeg-location") + 1]
                        actual_height = final_video_height(ffmpeg, self._result_file)
                    self.events.put(("finished", actual_height))
                    return
                if quality_unavailable and self.youtube_hd_guard and not quality_fallback_used:
                    if quality_retries < 2:
                        quality_retries += 1
                        self.events.put(("retry_quality", quality_retries))
                        time.sleep(quality_retries)
                        continue
                    self.command = without_minimum_video_height(self.command)
                    quality_fallback_used = True
                    self.events.put(("quality_fallback", None))
                    continue
                if authentication_required and self.cookie_browser and not cookies_attempted:
                    cookies_attempted = True
                    if self.automatic_cookies:
                        self.command = with_browser_cookies(self.command, self.cookie_browser)
                        self.events.put(("retry_with_cookies", self.cookie_browser))
                        continue
                    self.events.put(("needs_cookies", self.cookie_browser))
                    self.cookie_decision.wait()
                    if self.cancelled:
                        self.events.put(("cancelled", None))
                        return
                    if self.cookies_allowed:
                        self.command = with_browser_cookies(self.command, self.cookie_browser)
                        self.events.put(("retry_with_cookies", self.cookie_browser))
                        continue
                    self.events.put(("failed", return_code))
                    return
                if automatic_retries < 2 and (retryable or timed_out):
                    automatic_retries += 1
                    self.events.put(("retry", automatic_retries))
                    time.sleep(automatic_retries)
                    continue
                if timed_out:
                    self.events.put(("timeout", None))
                    return
                self.events.put(("failed", return_code))
                return
            if self._conversion_output:
                try:
                    self._conversion_output.unlink(missing_ok=True)
                except OSError:
                    pass
            self.events.put(("cancelled", None))
        except Exception as error:
            self.events.put(("error", str(error)))

    def _watch_process(self, process: subprocess.Popen[str]) -> None:
        last_percent = 0
        while process.poll() is None and not self.cancelled:
            time.sleep(0.5)
            if self._conversion_report and self._conversion_output and self._conversion_duration > 0:
                percent = conversion_percent(self._conversion_report, self._conversion_duration)
                if percent > last_percent and process.poll() is None and not self.cancelled:
                    self.events.put(("conversion_progress", percent))
                    last_percent = percent
            if validation_timed_out(self._last_output_at, self._download_started):
                self._attempt_timed_out = True
                self._terminate(process)
                return

    def _download_once(self) -> tuple[int, bool, bool, bool, bool]:
        self._attempt_timed_out = False
        self._last_output_at = time.monotonic()
        self._download_started = False
        self._download_component = 0
        self._conversion_duration = 0.0
        self._conversion_output = None
        self._result_file = None
        if self._conversion_report:
            self._conversion_report.unlink(missing_ok=True)
        self.events.put(("phase", "Connexion au site vidéo…"))
        self.process = subprocess.Popen(
            self.command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=self.environment,
            **child_process_options(new_session=True),
        )
        if self.cancelled:
            self._terminate(self.process)
        threading.Thread(
            target=self._watch_process,
            args=(self.process,),
            daemon=True,
        ).start()
        assert self.process.stdout is not None
        retryable = False
        authentication_required = False
        quality_unavailable = False
        for raw_line in self.process.stdout:
            self._last_output_at = time.monotonic()
            line = raw_line.strip()
            if line.startswith("[progress]"):
                self._download_started = True
                parts = line.removeprefix("[progress]").split("|", 2)
                try:
                    percent = float(parts[0].strip().replace("%", ""))
                except ValueError:
                    percent = 0.0
                if self.single_file_download:
                    percent *= 0.99
                elif self._download_component >= 2:
                    percent = 85.0 + (percent * 0.14)
                else:
                    percent = percent * 0.85
                self.events.put(
                    ("progress", (percent, parts[1].strip() if len(parts) > 1 else "", parts[2].strip() if len(parts) > 2 else ""))
                )
            elif line.startswith("[format]"):
                parts = line.removeprefix("[format]").split("|", 4)
                if len(parts) == 5:
                    try:
                        self._conversion_duration = float(parts[4])
                    except ValueError:
                        pass
                self.events.put(("format", parts[:4]))
            elif line.startswith("[done]"):
                final_path = line.removeprefix("[done]").strip()
                if final_path:
                    self._result_file = Path(final_path)
                    self.events.put(("file", final_path))
            elif existing := already_downloaded_path(line):
                self._result_file = existing
                self.events.put(("file", str(existing)))
                self.events.put(("existing", str(existing)))
            elif line:
                if authentication_required_output(line, self._download_started):
                    authentication_required = True
                    if "http error 403" in line.casefold() and not self._download_started:
                        self.events.put(("phase", "Flux refusé par le site · validation nécessaire…"))
                        self._terminate(self.process)
                if is_retryable_output(line):
                    retryable = True
                if quality_format_unavailable_output(line):
                    quality_unavailable = True
                if "Extracting cookies from" in line:
                    self.events.put(("phase", "Lecture autorisée de la session Chrome…"))
                elif "Extracted " in line and "cookies" in line:
                    self.events.put(("phase", "Session Chrome chargée · validation du site…"))
                elif "Downloading webpage" in line:
                    self.events.put(("phase", "Page reçue · analyse de la vidéo…"))
                elif "Downloading" in line and "player API" in line:
                    self.events.put(("phase", "Vérification de la vidéo auprès du site…"))
                elif line.startswith("[download] Destination:"):
                    self._download_component += 1
                    self.events.put(("phase", "Flux sélectionnés · téléchargement…"))
                elif line.startswith("[Merger]"):
                    self.events.put(("phase", "Assemblage audio et vidéo sans réencodage…"))
                elif line.startswith(("[VideoConvertor] Converting ", "[ClipFlow4K] Converting ", "[ExtractAudio] Destination:")):
                    audio = line.startswith("[ExtractAudio]")
                    self._start_conversion(line, audio)
                if self.redact_urls:
                    line = re.sub(r"https?://\S+", "[lien temporaire]", line)
                self.events.put(("log", line))
        return (
            self.process.wait(),
            retryable,
            authentication_required,
            self._attempt_timed_out,
            quality_unavailable,
        )

    def _start_conversion(self, line: str, audio: bool) -> None:
        self._download_started = True
        self.events.put(("conversion", "Conversion audio en MP3…" if audio else "Conversion de la vidéo en MP4…"))
        output = Path(line.partition("Destination: ")[2])
        if not output.is_absolute() or output.parent.name != ".tubesave-incomplete":
            return
        self._conversion_output = output
        if self._conversion_duration > 0:
            return
        if audio:
            candidates = [path for path in output.parent.iterdir() if path.stem == output.stem and path != output]
            if len(candidates) != 1:
                return
            source = candidates[0]
        else:
            match = re.match(r"\[(?:VideoConvertor|ClipFlow4K)\] Converting video from ([a-z0-9]+) to ", line)
            if not match:
                return
            source = output.with_suffix(f".{match[1]}")
        ffmpeg = self.command[self.command.index("--ffmpeg-location") + 1]
        self._conversion_duration = media_duration(ffmpeg, source)


def final_video_height(ffmpeg: str, output: Path) -> int | None:
    try:
        if not output.is_absolute() or not output.is_file():
            return None
        # Uppercase V excludes cover art and video thumbnails.
        result = subprocess.run(
            [
                ffmpeg, "-hide_banner", "-nostdin", "-protocol_whitelist", "file", "-i", str(output),
                "-map", "0:V:0", "-map_metadata", "-1", "-c:v", "copy", "-frames:v", "0", "-f", "null", "-",
            ],
            capture_output=True, encoding="utf-8", errors="replace", timeout=4, check=False, **child_process_options(),
        )
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    # Read the mapped stream description. Stream copy with zero frames keeps
    # the original dimensions and does not produce a file.
    _, output_header, output_info = result.stderr.rpartition("Output #0, null,")
    if not output_header:
        return None
    for line in output_info.splitlines():
        stream = re.match(r"\s*Stream #0:\d+[^:\r\n]*: Video: (.*)", line)
        if not stream:
            continue
        dimensions = re.search(r"\b[1-9]\d{0,4}x([1-9]\d{0,4})\b", stream[1])
        if dimensions:
            return int(dimensions[1])
    return None


def media_duration(ffmpeg: str, source: Path) -> float:
    try:
        result = subprocess.run(
            [ffmpeg, "-hide_banner", "-i", str(source)],
            capture_output=True, text=True, timeout=4, check=False, **child_process_options(),
        )
    except (OSError, subprocess.TimeoutExpired):
        return 0.0
    match = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", result.stderr)
    if not match:
        return 0.0
    hours, minutes, seconds = map(float, match.groups())
    return hours * 3600 + minutes * 60 + seconds


def conversion_percent(report: Path, duration: float) -> int:
    try:
        with report.open("rb") as stream:
            stream.seek(max(0, report.stat().st_size - 4096))
            timestamps = re.findall(rb"(?m)^out_time_us=(\d+)$", stream.read(8192))
    except OSError:
        return 0
    return min(99, int(int(timestamps[-1]) / (duration * 10000))) if timestamps else 0


class HeadlessValue:
    """Small in-memory replacement for Tk variables used by the agent."""

    def __init__(self, value: object = "") -> None:
        self.value = value

    def get(self) -> object:
        return self.value

    def set(self, value: object) -> None:
        self.value = value


class HeadlessControl:
    """Accept widget-style state updates without creating a macOS window."""

    def __init__(self) -> None:
        self.values: dict[str, object] = {}

    def __setitem__(self, key: str, value: object) -> None:
        self.values[key] = value

    def configure(self, **values: object) -> None:
        self.values.update(values)


class TubeSaveApp(tk.Tk):
    BG = "#F5F5F7"
    CARD = "#FFFFFF"
    TEXT = "#1D1D1F"
    MUTED = "#6E6E73"
    BLUE = "#0A84FF"
    BLUE_ACTIVE = "#0071E3"
    LINE = "#D2D2D7"
    SOFT = "#E9E9EB"
    SHADOW = "#DEDEE3"
    IDLE_SHUTDOWN_SECONDS = 45.0

    def __init__(self) -> None:
        # useTk=False creates only a Tcl event interpreter. No NSApplication,
        # WindowServer connection, Dock tile or hidden macOS window is created.
        super().__init__(useTk=False)
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self.worker: DownloadWorker | None = None
        self.last_file: Path | None = None
        self.actual_video_height: int | None = None
        self.result_was_existing = False
        self.logs: list[str] = []
        self.log_file = Path(tempfile.gettempdir()) / "ClipFlow-download.log"
        self.prefix = yt_dlp_prefix()
        self.bundle = ca_bundle()
        self.browser = chromium_browser()
        self.ffmpeg = ffmpeg_executable()
        self.format_details = ""
        self.extension_jobs: deque[ExtensionRequest] = deque()
        self.active_job_id: str | None = None
        self.active_premiere_project: Path | None = None
        self.active_premiere_bridge: Path | None = None
        self.background_job = False
        self.completion_sound_enabled = True
        self.current_progress = 0.0
        self.last_activity_at = time.monotonic()
        self.premiere_import_pending = False
        self.request_referer: str | None = None
        self.request_profile = PROFILES[0]
        self.request_source_title: str | None = None
        self.request_browser = "chrome"
        self.request_chrome_profile: str | None = None
        self.extension_inbox = extension_inbox()
        self.native_host_manifest = ensure_chrome_native_host()
        ensure_native_host("firefox")
        self.automatic_browser_session = automatic_browser_session_enabled()

        self.url = HeadlessValue()
        self.folder = HeadlessValue(str(downloads_directory()))
        self.audio_only = HeadlessValue(False)
        self.status = HeadlessValue("Prêt à télécharger")
        self.details = HeadlessValue(self._environment_status())
        self.bar = HeadlessControl()
        self.percent = HeadlessControl()
        self.download = HeadlessControl()
        self.cancel = HeadlessControl()
        self.open_result = HeadlessControl()
        self.after(100, self._poll)
        self.after(250, self._poll_extension_requests)
        self.after(5000, self._idle_shutdown_check)

    def run_forever(self) -> None:
        """Run Tcl timers without ever loading the graphical Tk framework."""
        self.tk.call("vwait", "::clipflow_agent_running")

    def _environment_status(self) -> str:
        missing = []
        if not self.prefix: missing.append("yt-dlp")
        if not self.bundle: missing.append("certificats")
        if not self.ffmpeg: missing.append("FFmpeg")
        return "Prêt · MP4 H.264 compatible · sans conversion" if not missing else "Manque : " + ", ".join(missing)

    def _show_window(self) -> None:
        return

    def _build_ui(self) -> None:
        style = ttk.Style(self)
        style.configure(
            "ClipFlow.Horizontal.TProgressbar",
            background=self.BLUE,
            borderwidth=0,
            lightcolor=self.BLUE,
            darkcolor=self.BLUE,
            troughcolor="#E5E5EA",
            thickness=7,
        )

        body = tk.Frame(self, bg=self.BG)
        body.pack(fill="both", expand=True, padx=24, pady=(18, 16))

        header = tk.Frame(body, bg=self.BG)
        header.pack(fill=X, pady=(0, 14))
        if self.brand_icon:
            tk.Label(header, image=self.brand_icon, bg=self.BG).pack(side=LEFT, padx=(0, 14))
        title_block = tk.Frame(header, bg=self.BG)
        title_block.pack(side=LEFT, anchor="center")
        tk.Label(title_block, text="ClipFlow", font=("SF Pro Display", 21, "bold"), fg=self.TEXT, bg=self.BG).pack(anchor="w")

        card_shadow = tk.Frame(body, bg=self.SHADOW)
        card_shadow.pack(fill=X)
        card = tk.Frame(card_shadow, bg=self.CARD)
        card.pack(fill=X, padx=(0, 3), pady=(0, 4))
        form = tk.Frame(card, bg=self.CARD)
        form.pack(fill=X, padx=16, pady=14)
        self._label(form, "Lien vidéo")
        row = tk.Frame(form, bg=self.CARD)
        row.pack(fill=X, pady=(6, 12))
        entry = tk.Entry(
            row,
            textvariable=self.url,
            font=("Helvetica Neue", 11),
            relief="flat",
            bd=0,
            bg="#FBFBFD",
            fg=self.TEXT,
            insertbackground=self.TEXT,
            highlightthickness=0,
        )
        entry.pack(side=LEFT, fill=X, expand=True, ipady=10)
        entry.bind("<Return>", lambda _event: self._start())
        self._button(row, "Coller", self._paste).pack(side=RIGHT, padx=(9, 0))

        split = tk.Frame(form, bg=self.CARD)
        split.pack(fill=X)
        left = tk.Frame(split, bg=self.CARD)
        left.pack(side=LEFT, fill=X, expand=True, padx=(0, 10))
        right = tk.Frame(split, bg=self.CARD)
        right.pack(side=RIGHT, padx=(10, 0), anchor="s")
        self._label(left, "Enregistrer dans")
        folder_row = tk.Frame(left, bg=self.CARD)
        folder_row.pack(fill=X, pady=(7, 0))
        tk.Entry(
            folder_row,
            textvariable=self.folder,
            font=("Helvetica Neue", 10),
            relief="flat",
            bd=0,
            bg="#FBFBFD",
            fg=self.TEXT,
            highlightthickness=0,
        ).pack(side=LEFT, fill=X, expand=True, ipady=9)
        self._button(folder_row, "Choisir", self._choose).pack(side=RIGHT, padx=(8, 0))
        tk.Checkbutton(
            right,
            text="Audio uniquement (MP3)",
            variable=self.audio_only,
            font=("Helvetica Neue", 11),
            bg=self.CARD,
            fg=self.TEXT,
            activebackground=self.CARD,
            activeforeground=self.TEXT,
            selectcolor=self.CARD,
            highlightthickness=0,
        ).pack(anchor="w", pady=(0, 8))
        tk.Label(
            right,
            text="MP4 compatible avec macOS",
            font=("Helvetica Neue", 9),
            bg=self.CARD,
            fg=self.MUTED,
        ).pack(anchor="w")

        progress_shadow = tk.Frame(body, bg=self.SHADOW)
        progress_shadow.pack(fill=X, pady=(10, 0))
        progress_card = tk.Frame(progress_shadow, bg=self.CARD)
        progress_card.pack(fill=X, padx=(0, 3), pady=(0, 4))
        inside = tk.Frame(progress_card, bg=self.CARD)
        inside.pack(fill=X, padx=16, pady=12)
        status_row = tk.Frame(inside, bg=self.CARD)
        status_row.pack(fill=X)
        tk.Label(status_row, textvariable=self.status, font=("Helvetica Neue", 12, "bold"), bg=self.CARD, fg=self.TEXT).pack(side=LEFT)
        self.percent = tk.Label(status_row, text="0 %", font=("SF Pro Display", 22, "bold"), bg=self.CARD, fg=self.BLUE)
        self.percent.pack(side=RIGHT)
        self.bar = ttk.Progressbar(inside, orient=HORIZONTAL, maximum=100, style="ClipFlow.Horizontal.TProgressbar")
        tk.Label(inside, textvariable=self.details, font=("Helvetica Neue", 10), bg=self.CARD, fg=self.MUTED).pack(anchor="w", pady=(8, 0))

        actions = tk.Frame(body, bg=self.BG)
        actions.pack(fill=X, pady=(12, 0))
        self.download = tk.Button(
            actions,
            text="Télécharger",
            command=self._start,
            bg=self.BLUE,
            fg="white",
            activebackground=self.BLUE_ACTIVE,
            activeforeground="white",
            font=("Helvetica Neue", 11, "bold"),
            relief="flat",
            bd=0,
            highlightthickness=0,
            padx=22,
            pady=11,
        )
        self.download.pack(side=RIGHT)
        self.cancel = self._button(actions, "Annuler", self._cancel)
        self.cancel.configure(state="disabled")
        self.cancel.pack(side=RIGHT, padx=(0, 9))
        self.open_result = self._button(actions, "Afficher le fichier", self._reveal)
        self.open_result.configure(state="disabled")
        self.open_result.pack(side=LEFT)

    def _label(self, parent: tk.Widget, text: str) -> None:
        tk.Label(parent, text=text, font=("Helvetica Neue", 10, "bold"), bg=self.CARD, fg=self.TEXT).pack(anchor="w")

    def _button(self, parent: tk.Widget, text: str, command: object) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=command,
            font=("Helvetica Neue", 10, "bold"),
            relief="flat",
            bd=0,
            bg=self.SOFT,
            fg=self.TEXT,
            activebackground="#DCDCE0",
            activeforeground=self.TEXT,
            highlightthickness=0,
            padx=13,
            pady=9,
        )

    def _paste(self) -> None:
        try:
            self.url.set(self.clipboard_get().strip())
        except tk.TclError:
            messagebox.showinfo(APP_NAME, "Le presse-papiers ne contient pas de texte.")

    def _choose(self) -> None:
        selected = filedialog.askdirectory(initialdir=self.folder.get() or str(Path.home()))
        if selected: self.folder.set(selected)

    def _start_error(self, message: str, warning: bool = False) -> None:
        write_extension_status(self.active_job_id, "error", 0, message)
        self.active_job_id = None
        self.background_job = False

    def _start(self) -> None:
        if self.worker: return
        if self.active_job_id and cancel_request_path(self.active_job_id).exists():
            self._event("cancelled", None)
            return
        if not is_web_url(self.url.get()):
            self._start_error("Collez un lien public de page ou de vidéo valide.", warning=True)
            return
        if not all((self.prefix, self.bundle, self.ffmpeg)):
            self._start_error("Des composants manquent. Réinstallez ClipFlow.")
            return
        destination = Path(self.folder.get()).expanduser()
        try: destination.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            self._start_error(f"Dossier inutilisable : {error}")
            return
        resume_legacy_partials(destination, self.url.get().strip())
        hide_visible_partials(destination, self.url.get().strip())
        profile = PROFILES[1] if self.audio_only.get() else self.request_profile
        self.request_profile = PROFILES[0]
        url = self.url.get().strip()
        direct_4k_mkv = None
        if profile.mode == "4k-lossless" and is_direct_mkv_url(url):
            direct_4k_mkv = (url, self.ffmpeg, self.request_referer)
        try:
            command = build_download_command(
                self.prefix,
                url,
                destination,
                profile,
                self.ffmpeg,
                self.browser,
                self.request_referer,
                self.request_source_title,
            )
        except ValueError as error:
            self._start_error(str(error))
            return
        frame_io_download = self.request_referer is not None and urlparse(self.request_referer).netloc == "next.frame.io"
        self.request_referer = None
        self.request_source_title = None
        if self.request_browser == "firefox":
            cookie_source = "firefox"
        else:
            cookie_source = chromium_session_source(self.browser, self.request_chrome_profile)
        self.request_browser = "chrome"
        self.request_chrome_profile = None
        self.last_file = None
        self.result_was_existing = False
        self.logs.clear()
        self.format_details = ""
        try:
            self.log_file.write_text("", encoding="utf-8")
        except OSError:
            pass
        self.bar["value"] = 0
        self.current_progress = 0.0
        self.percent.configure(text="0 %")
        self.status.set("Validation auprès du site…")
        self.details.set("Analyse de la page vidéo en arrière-plan")
        self.download.configure(state="disabled")
        self.cancel.configure(state="normal")
        self.open_result.configure(state="disabled")
        self.worker = DownloadWorker(
            command,
            self.events,
            child_environment(self.bundle),
            cookie_source,
            self.automatic_browser_session and is_youtube_url(self.url.get()),
            direct_4k_mkv=direct_4k_mkv,
            redact_urls=frame_io_download,
            single_file_download=profile == FRAME_IO_ORIGINAL_PROFILE,
        )
        self.last_activity_at = time.monotonic()
        write_extension_status(self.active_job_id, "running", 1, "Analyse de la vidéo…")
        self.worker.start()

    def _poll_extension_requests(self) -> None:
        try:
            for marker in extension_status_directory().glob("*.cancel"):
                if marker.stem == self.active_job_id:
                    if self.worker and not self.worker.cancelled:
                        self._cancel()
                    continue
                queued = self.extension_inbox / f"{marker.stem}.json"
                if queued.exists():
                    queued.unlink(missing_ok=True)
                    write_extension_status(marker.stem, "cancelled", 0, "Téléchargement annulé")
                marker.unlink(missing_ok=True)
            # Never remove several requests from disk while a download or a
            # Premiere import is active. If this process becomes stale, the
            # native host can see the pending file and launch a fresh instance.
            if not self.worker and not self.premiere_import_pending:
                if not self.extension_jobs:
                    self.extension_jobs.extend(
                        consume_extension_requests(self.extension_inbox, limit=1)
                    )
                if self.extension_jobs:
                    (
                        url, destination, quality, referer, source_title, job_id,
                        premiere_project, premiere_bridge, completion_sound, self.request_browser,
                        self.request_chrome_profile,
                    ) = self.extension_jobs.popleft()
                    self.active_job_id = job_id
                    self.active_premiere_project = premiere_project
                    self.active_premiere_bridge = premiere_bridge
                    # Every queued request comes from an extension, including legacy requests
                    # without a job identifier. It must therefore stay non-interactive.
                    self.background_job = True
                    self.completion_sound_enabled = completion_sound
                    self.url.set(url)
                    self.folder.set(str(destination))
                    self.audio_only.set(quality == PROFILES[1].label)
                    self.request_profile = next(
                        (profile for profile in (FOUR_K_LOSSLESS_PROFILE, HD_PROFILE, FRAME_IO_ORIGINAL_PROFILE)
                         if profile.label == quality),
                        PROFILES[0],
                    )
                    self.request_referer = referer
                    self.request_source_title = source_title
                    self.status.set("Vidéo détectée par l’extension")
                    self.details.set("ClipFlow prépare le téléchargement…")
                    self.last_activity_at = time.monotonic()
                    write_extension_status(job_id, "running", 1, "Préparation du téléchargement…")
                    self.after(120, self._start)
        except Exception as error:
            write_extension_status(
                self.active_job_id,
                "error",
                self.current_progress,
                f"Le moteur ClipFlow a redémarré après une erreur : {error}",
            )
            self._reset()
        finally:
            # A request can stay on disk while another video is downloading.
            # Let the native host distinguish a healthy queue from a stuck app.
            try:
                os.utime(self.extension_inbox.parent / AGENT_LOCK_NAME)
            except OSError:
                pass
            self.after(400, self._poll_extension_requests)

    def _cancel(self) -> None:
        if self.worker:
            self.cancel.configure(state="disabled")
            self.worker.cancel()

    def _poll(self) -> None:
        while True:
            try:
                event, payload = self.events.get_nowait()
            except queue.Empty:
                break
            try:
                self._event(event, payload)
            except Exception as error:
                self.logs.append(f"Erreur interne : {error}")
                write_extension_status(
                    self.active_job_id,
                    "error",
                    self.current_progress,
                    "ClipFlow s’est rétabli après une erreur interne. Relancez le téléchargement.",
                )
                self._reset()
        self.after(100, self._poll)

    def _idle_shutdown_check(self) -> None:
        pending_on_disk = False
        try:
            pending_on_disk = next(self.extension_inbox.glob("*.json"), None) is not None
        except OSError:
            pass
        if self.worker or self.premiere_import_pending or self.extension_jobs or pending_on_disk:
            self.last_activity_at = time.monotonic()
        elif (IS_WINDOWS and windows_update_pending()) or (
            time.monotonic() - self.last_activity_at >= self.IDLE_SHUTDOWN_SECONDS
        ):
            self.tk.setvar("::clipflow_agent_running", "idle")
            return
        self.after(5000, self._idle_shutdown_check)

    def _event(self, event: str, payload: object) -> None:
        if event == "progress":
            value, speed, eta = payload  # type: ignore[misc]
            self.current_progress = float(value)
            self.last_activity_at = time.monotonic()
            self.bar["value"] = value
            self.percent.configure(text=f"{value:.0f} %")
            self.status.set("Téléchargement en cours")
            transfer = f"{speed} · reste {eta}" if eta and eta != "<NA>" else str(speed)
            self.details.set(" · ".join(part for part in (self.format_details, transfer) if part))
            write_extension_status(self.active_job_id, "running", self.current_progress, self.details.get())
        elif event == "format":
            parts = list(payload)  # type: ignore[arg-type]
            height = parts[0] if parts else "?"
            codec = parts[1] if len(parts) > 1 else "codec original"
            bitrate = parts[2] if len(parts) > 2 else ""
            language = parts[3] if len(parts) > 3 else ""
            rate = f"{bitrate} kb/s" if bitrate not in {"", "NA", "None"} else "débit source"
            audio = f"audio original {language}" if language not in {"", "NA", "None"} else "audio original"
            self.format_details = f"Flux source {height}p · {codec} · {audio} · {rate}"
            self.details.set(self.format_details)
        elif event == "file":
            self.last_file = Path(str(payload))
        elif event == "existing":
            self.result_was_existing = True
            self.status.set("Vidéo déjà téléchargée")
            self.details.set(Path(str(payload)).name)
        elif event == "log":
            line = str(payload)
            self.logs.append(line)
            self.logs = self.logs[-8:]
            try:
                with self.log_file.open("a", encoding="utf-8") as log:
                    log.write(line + "\n")
            except OSError:
                pass
        elif event == "phase":
            self.details.set(str(payload))
            write_extension_status(self.active_job_id, "running", max(1, self.current_progress), str(payload))
        elif event in {"conversion", "conversion_progress"}:
            if event == "conversion":
                self.status.set(str(payload))
                self.details.set(str(payload))
                self.current_progress = 0
            else:
                self.current_progress = float(payload)
            self.bar["value"] = self.current_progress
            self.percent.configure(text=f"{self.current_progress:.0f} %")
            write_extension_status(
                self.active_job_id, "running", self.current_progress, self.details.get(), phase="conversion",
            )
        elif event == "retry":
            self.status.set("Connexion rétablie · nouvel essai…")
            self.details.set(f"Reprise automatique {payload}/2 · le fichier partiel est conservé")
            write_extension_status(self.active_job_id, "running", max(1, self.current_progress), self.details.get())
        elif event == "retry_quality":
            self.status.set("Recherche de la meilleure qualité…")
            self.details.set(f"YouTube n’a renvoyé que la basse définition · nouvelle analyse {payload}/2")
            write_extension_status(self.active_job_id, "running", max(1, self.current_progress), self.details.get())
        elif event == "quality_fallback":
            self.status.set("Qualité maximale de la source…")
            self.details.set("Aucun flux HD disponible après vérification · téléchargement du meilleur flux proposé")
            write_extension_status(self.active_job_id, "running", max(1, self.current_progress), self.details.get())
        elif event == "needs_cookies":
            browser_name = str(payload).capitalize()
            write_extension_status(
                self.active_job_id,
                "error",
                self.current_progress,
                f"Connexion au site requise dans {browser_name}.",
            )
            if self.worker:
                self.worker.allow_browser_cookies(False)
            return
        elif event == "retry_with_cookies":
            browser_name = str(payload).capitalize()
            self.status.set(f"Nouvel essai avec la session {browser_name}…")
            self.details.set("Autorisation mémorisée sur ce Mac · session utilisée temporairement")
            write_extension_status(self.active_job_id, "running", max(1, self.current_progress), self.details.get())
        elif event == "finished":
            if self.active_job_id and cancel_request_path(self.active_job_id).exists():
                self._event("cancelled", None)
                return
            self.actual_video_height = payload if isinstance(payload, int) else None
            self.current_progress = 100.0
            self.bar["value"] = 100
            self.percent.configure(text="100 %")
            if self.completion_sound_enabled and not self.result_was_existing and self.last_file is not None:
                play_completion_sound()
            if self.active_premiere_project is not None:
                if self.last_file is None:
                    self._finish_premiere_import(
                        False,
                        "Le téléchargement est terminé, mais son fichier final est introuvable.",
                    )
                    return
                try:
                    result_path = queue_premiere_import(
                        self.last_file,
                        self.active_premiere_project,
                        self.active_job_id,
                        bridge_path=self.active_premiere_bridge,
                    )
                except (OSError, ValueError) as error:
                    self._finish_premiere_import(False, str(error))
                    return
                self.worker = None
                self.premiere_import_pending = True
                self.cancel.configure(state="disabled")
                self.status.set("Import dans Premiere Pro…")
                self.details.set(self.last_file.name)
                write_extension_status(
                    self.active_job_id,
                    "running",
                    99,
                    "Téléchargé · import dans Premiere Pro…",
                    phase="import",
                    actual_height=self.actual_video_height,
                )
                threading.Thread(
                    target=wait_for_premiere_import,
                    args=(result_path, self.events),
                    daemon=True,
                ).start()
                return
            self.status.set(
                "Vidéo déjà présente dans le dossier"
                if self.result_was_existing
                else "Téléchargement terminé"
            )
            self.details.set(self.last_file.name if self.last_file else "Fichier prêt")
            write_extension_status(
                self.active_job_id, "complete", 100, self.details.get(), actual_height=self.actual_video_height,
            )
            self._reset()
            if self.last_file: self.open_result.configure(state="normal")
        elif event == "premiere_import":
            success, message = payload  # type: ignore[misc]
            self._finish_premiere_import(success, str(message))
        elif event == "cancelled":
            self.status.set("Téléchargement annulé")
            self.details.set("Vous pouvez recommencer")
            write_extension_status(self.active_job_id, "cancelled", self.current_progress, "Téléchargement annulé")
            self._reset()
        elif event == "timeout":
            self.status.set("Validation interrompue")
            self.details.set("Aucune réponse après trois essais automatiques")
            write_extension_status(self.active_job_id, "error", self.current_progress, self.details.get())
            self._reset()
        elif event in {"failed", "error"}:
            details = "\n".join(self.logs[-5:]) or str(payload)
            self.status.set("Échec du téléchargement")
            self.details.set("Vous pouvez réessayer sans fermer ClipFlow")
            if drm_protected_output(details):
                concise_error = "Cette source est protégée par DRM."
            elif "ClipFlow 4K lossless: unsupported tracks" in details:
                concise_error = "Les pistes de cette source ne sont pas prises en charge en 4K sans perte."
            elif authentication_required_output(details):
                concise_error = "Connectez-vous au site dans Chrome, puis réessayez."
            else:
                concise_error = "Le téléchargement n’a pas pu être terminé."
            write_extension_status(self.active_job_id, "error", self.current_progress, concise_error)
            self._reset()
            return

    def _reset(self) -> None:
        if self.active_job_id:
            try:
                cancel_request_path(self.active_job_id).unlink(missing_ok=True)
            except OSError:
                pass
        self.worker = None
        self.premiere_import_pending = False
        self.active_job_id = None
        self.active_premiere_project = None
        self.active_premiere_bridge = None
        self.actual_video_height = None
        self.background_job = False
        self.completion_sound_enabled = True
        self.last_activity_at = time.monotonic()
        self.download.configure(state="normal")
        self.cancel.configure(state="disabled")

    def _finish_premiere_import(self, success: bool | None, message: str) -> None:
        job_id = self.active_job_id
        background_job = self.background_job
        downloaded = self.last_file is not None and self.last_file.is_file()
        if success is True:
            self.status.set("Ajouté à Premiere Pro")
            self.details.set(self.last_file.name if self.last_file else "Média importé")
            write_extension_status(
                job_id, "complete", 100, "Téléchargé et ajouté à Premiere Pro", actual_height=self.actual_video_height,
            )
        elif success is None and downloaded:
            self.status.set("Téléchargement terminé")
            self.details.set(message or "Fichier prêt dans Médias ClipFlow")
            write_extension_status(
                job_id, "complete", 100, self.details.get(), actual_height=self.actual_video_height,
            )
        else:
            self.status.set("Téléchargé · import Premiere impossible")
            self.details.set(message or "Le fichier reste disponible dans Médias ClipFlow")
            write_extension_status(
                job_id,
                "complete" if downloaded else "error",
                100 if downloaded else self.current_progress,
                self.details.get(),
                actual_height=self.actual_video_height if downloaded else None,
            )
        self._reset()
        if self.last_file:
            self.open_result.configure(state="normal")

    def _reveal(self) -> None:
        target = self.last_file or Path(self.folder.get())
        try:
            subprocess.Popen(["open", "-R", str(target)] if target.is_file() else ["open", str(target)])
        except OSError as error:
            messagebox.showerror(APP_NAME, str(error))

    def _close(self) -> None:
        if self.worker: self.worker.cancel()
        self.tk.setvar("::clipflow_agent_running", "stopped")


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--clipflow-register-browser-hosts":
        registrations = [ensure_native_host(browser) for browser in ("chrome", "firefox")]
        return 0 if all(registrations) else 1
    if len(sys.argv) > 1 and sys.argv[1] == "--tubesave-yt-dlp":
        if frozen_application() and not IS_WINDOWS:
            import yt_dlp_plugins.extractor.ytjsc  # noqa: F401
            os.environ["YTDLP_NO_PLUGINS"] = "1"
        if IS_WINDOWS:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        import yt_dlp

        if "ClipFlow4K" in sys.argv[2:]:
            from clipflow_ffmpeg import register_clipflow_4k

            register_clipflow_4k()
        yt_dlp.main(sys.argv[2:])
        return 0
    if len(sys.argv) > 1 and (
        sys.argv[1] == "--tubesave-native-host"
        or (IS_WINDOWS and sys.argv[1].removesuffix("/") == f"chrome-extension://{CHROME_EXTENSION_ID}")
    ):
        import native_host

        return native_host.main()
    agent_lock = acquire_agent_lock()
    if agent_lock is None:
        return 0
    try:
        if frozen_application() and not IS_WINDOWS:
            try:
                from updater import cleanup_installed_duplicates

                cleanup_installed_duplicates(Path(sys.executable).resolve().parents[2])
            except Exception:
                # Housekeeping must never prevent a requested download.
                pass
        recover_orphaned_extension_statuses()
        TubeSaveApp().run_forever()
    finally:
        agent_lock.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
