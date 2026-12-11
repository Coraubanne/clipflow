# ClipFlow

<img src="outputs/ytdlp/assets/ClipFlow.png" width="88" align="right" alt="ClipFlow icon">

Collect web video for editing, archival research and documentary production. ClipFlow detects compatible media in your browser and saves it to your computer. On macOS, you can also send the finished file to Premiere Pro.

[Lire en français](README.fr.md)

## Download ClipFlow

| Platform | Browser | Installer |
| --- | --- | --- |
| **Windows 11 x64** · Beta | Google Chrome | **[Download for Windows (.exe)](https://github.com/Coraubanne/clipflow/releases/download/windows-v2.19.16/ClipFlow-Windows-x64-Setup.exe)** |
| **macOS 12+** · Apple Silicon | Google Chrome or Firefox 140+ | **[Download for macOS (.dmg)](https://github.com/Coraubanne/clipflow/releases/latest/download/ClipFlow-Installer.dmg)** |

Run the installer for your platform. GitHub’s **Code → Download ZIP** downloads the project source.

## Install

### Windows

1. Run `ClipFlow-Windows-x64-Setup.exe`. It installs the background companion and the Chrome extension files.
2. Open `chrome://extensions` in Chrome and turn on **Developer mode**.
3. Click **Load unpacked** and select `%LOCALAPPDATA%\ClipFlow\Program\Chrome`.

You only need to load the extension once. If you installed the first Windows beta, run the current installer once to enable updates from Chrome. [Windows release notes](https://github.com/Coraubanne/clipflow/releases/tag/windows-v2.19.16)

### macOS

1. Open `ClipFlow-Installer.dmg` and run **Installer ClipFlow**. It installs the background companion, the browser files and Creator Bridge.
2. Load ClipFlow in your browser.

   | Browser | Setup |
   | --- | --- |
   | Google Chrome | Open `chrome://extensions`, enable **Developer mode**, choose **Load unpacked** and select `~/Documents/ClipFlow/ClipFlow Chrome`. |
   | Firefox | Open `about:debugging#/runtime/this-firefox`, choose **Load Temporary Add-on**, and select `~/Documents/ClipFlow/ClipFlow-Firefox-unsigned.xpi`. Load it again after restarting Firefox. |

Firefox uses an unsigned test build. [Mozilla’s temporary installation guide](https://extensionworkshop.com/documentation/develop/temporary-installation-in-firefox/) · [macOS release notes](https://github.com/Coraubanne/clipflow/releases/latest)

## Download a video

1. Open the video’s page and start playback if ClipFlow needs to detect the stream.
2. Open the ClipFlow toolbar popup, check the thumbnail and choose **Download**.
3. Find the file in **Downloads** or change the destination from the settings. Use **Audio only** to save an MP3.

ClipFlow looks for the highest quality it can deliver as MP4, including 4K where a compatible stream is available. It prioritizes the original audio track when the source identifies it and asks before converting a detected WebM. Finished files use a name such as `Channel — Video title [identifier].mp4`.

Cards show the detected resolution. For a 4K MKV or separate 4K streams ClipFlow can merge into MKV, the 4K card produces a lossless 2160p MP4. ClipFlow copies compatible tracks and encodes the video losslessly when needed. The finished file can be larger and has a `4K sans perte` suffix. The progress panel shows conversion progress and lets you cancel queued or active jobs.

Site compatibility depends on the player and the media formats it exposes. Use ClipFlow for media you’re authorized to download. DRM-protected streams are unsupported. [Usage and legal notes](LEGAL.md)

## Send a file to Premiere Pro on macOS

Open a saved project in **Premiere Pro 25.6 or later**, then open **Window → UXP Plug-ins → Creator Bridge**. Choose **Premiere Pro** as the ClipFlow destination before starting the download. ClipFlow saves the file next to the project and asks Creator Bridge to import it into the Project panel. [Creator Bridge](https://github.com/Coraubanne/CreatorBridge)

## Updates

In Chrome, open **Settings → Check for updates**, then click **Install** when a new version is available. ClipFlow checks the GitHub release for your platform, verifies the download’s SHA-256 checksum, updates the background companion and reloads the extension.

On macOS, choosing Premiere Pro as the destination enables a separate Creator Bridge check. Firefox users can download the latest XPI for macOS and load it as a temporary add-on. [macOS version history](CHANGELOG.md)

## Project and support

- [Report a reproducible issue](https://github.com/Coraubanne/clipflow/issues) · [Contribution policy](CONTRIBUTING.md)
- [Privacy](PRIVACY.md) · [Security reports](SECURITY.md)
- [Publication and backups](GITHUB.md) · [Test workflow](https://github.com/Coraubanne/clipflow/actions/workflows/test.yml)
- [MIT license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)

<details>
<summary>Build and test on macOS</summary>

The Firefox package is built from the shared browser source under `outputs/ClipFlow Chrome`. The macOS companion uses [yt-dlp](https://github.com/yt-dlp/yt-dlp) and FFmpeg.

```sh
git submodule update --init
cd outputs/ytdlp
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-lock.txt
PYTHONPATH=. .venv/bin/python -m unittest discover -s tests
.venv/bin/pyinstaller --clean --noconfirm TubeSave.spec
```

</details>
