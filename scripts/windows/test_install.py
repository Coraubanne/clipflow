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
        jobs = {}
        for extension in ("mp4", "webm"):
            destination = Path(folder) / extension
            destination.mkdir()
            result = send(
                host, origin, action="download", browser="chrome", quality="best",
                url=f"https://developer.mozilla.org/shared-assets/videos/flower.{extension}",
                destination="custom", destinationPath=str(destination), completionSound=False,
            )
            jobs[result["jobId"]] = destination

        deadline = time.monotonic() + 100
        while jobs and time.monotonic() < deadline:
            for job_id, destination in list(jobs.items()):
                status = send(host, origin, action="status", jobId=job_id)
                if status["state"] in {"queued", "running", "unknown"}:
                    continue
                assert status["state"] == "complete", status
                assert status["actualHeight"] > 0, status
                files = list(destination.glob("*.mp4"))
                assert len(files) == 1 and files[0].stat().st_size > 10000, files
                assert not list(destination.glob("*.webm"))
                print(f"{destination.name}: saved {status['actualHeight']}p MP4 through the installed native host.")
                del jobs[job_id]
            if jobs:
                time.sleep(1)
        assert not jobs, f"Jobs did not finish: {jobs}"


if __name__ == "__main__":
    main()
