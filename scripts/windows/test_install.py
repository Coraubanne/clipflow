"""Exercise Chrome's native messaging protocol and an installed download on Windows CI."""

import base64
import hashlib
import json
import struct
import subprocess
import tempfile
import time
import winreg
from pathlib import Path


def send(host, origin, **message):
    payload = json.dumps(message).encode("utf-8")
    process = subprocess.run(
        [host, origin, "--parent-window=0"],
        input=struct.pack("<I", len(payload)) + payload,
        capture_output=True,
        check=True,
        timeout=25,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    size, = struct.unpack_from("<I", process.stdout)
    assert size == len(process.stdout) - 4, process.stdout
    response = json.loads(process.stdout[4:])
    assert response["ok"], response
    return response


def main():
    key_name = r"Software\Google\Chrome\NativeMessagingHosts\fr.tubesave.chrome"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_name) as key:
        path, _ = winreg.QueryValueEx(key, "")
    manifest_path = Path(path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    extension = json.loads((manifest_path.parent / "Chrome/manifest.json").read_text(encoding="utf-8"))
    digest = hashlib.sha256(base64.b64decode(extension["key"])).hexdigest()[:32]
    extension_id = digest.translate(str.maketrans("0123456789abcdef", "abcdefghijklmnop"))
    origin = f"chrome-extension://{extension_id}/"
    assert manifest["allowed_origins"] == [origin], manifest

    host = manifest_path.parent / manifest["path"]
    version = subprocess.check_output(
        [host, "--tubesave-yt-dlp", "--version"], timeout=25, text=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    ).strip()
    project = json.loads(Path("PROJECT_VERSION.json").read_text(encoding="utf-8"))
    assert version == project["yt_dlp_version"], version
    subprocess.run(
        [host.parent / "_internal/runtimes/deno.exe", "--version"], check=True, timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    assert send(host, origin, action="ping")["version"]

    with tempfile.TemporaryDirectory(prefix="ClipFlow échantillon ") as folder:
        result = send(
            host, origin, action="download", browser="chrome", quality="best",
            url="https://developer.mozilla.org/shared-assets/videos/flower.mp4",
            destination="custom", destinationPath=folder, completionSound=False,
        )
        job_id = result["jobId"]
        deadline = time.monotonic() + 70
        status = {}
        while time.monotonic() < deadline:
            status = send(host, origin, action="status", jobId=job_id)
            if status["state"] not in {"queued", "running", "unknown"}:
                break
            time.sleep(1)
        assert status["state"] == "complete", status
        assert status["actualHeight"] > 0, status
        files = list(Path(folder).glob("*.mp4"))
        assert len(files) == 1 and files[0].stat().st_size > 10000, files
        print(f"Downloaded {status['actualHeight']}p MP4 through the installed native host.")


if __name__ == "__main__":
    main()
