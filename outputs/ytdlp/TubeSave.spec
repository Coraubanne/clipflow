import shutil
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules, copy_metadata


project = Path(SPECPATH)
windows = sys.platform == "win32"
datas = [(str(project / "assets" / "ClipFlow.png"), "assets")]
binaries = []
hiddenimports = ["native_host", "updater"]

for package in ("yt_dlp", "yt_dlp_ejs", "imageio_ffmpeg", "certifi", "curl_cffi"):
    package_datas, package_binaries, package_imports = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_imports

for distribution in ("yt-dlp", "yt-dlp-ejs", "imageio-ffmpeg", "certifi", "curl-cffi"):
    datas += copy_metadata(distribution)

if windows:
    deno = shutil.which("deno.exe")
    if not deno:
        raise SystemExit("Install Deno before building ClipFlow for Windows.")
    binaries.append((deno, "runtimes"))
else:
    datas += [
        (str(project / "native_host"), "ytdlp"),
        (str(project / "creator-bridge-update.sh"), "ytdlp"),
    ]
    datas += collect_data_files("yt_dlp_plugins")
    datas += copy_metadata("yt-dlp-apple-webkit-jsi")
    hiddenimports += collect_submodules("yt_dlp_plugins")
    hiddenimports += [
        "yt_dlp_plugins.extractor.webkit_jsi",
        "yt_dlp_plugins.extractor.ytjsc",
        "yt_dlp_plugins.webkit_jsi.lib.api",
        "yt_dlp_plugins.webkit_jsi.lib.consts",
        "yt_dlp_plugins.webkit_jsi.lib.easy",
        "yt_dlp_plugins.webkit_jsi.lib.logging",
        "yt_dlp_plugins.webkit_jsi.lib.pyneapple_objc",
    ]

a = Analysis(
    [str(project / "app.py")],
    pathex=[str(project)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ClipFlow",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=windows,
    hide_console="hide-early" if windows else None,
    argv_emulation=False,
    target_arch=None if windows else "arm64",
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ClipFlow",
)
if not windows:
    app = BUNDLE(
        coll,
        name="ClipFlow.app",
        icon=str(project / "assets" / "ClipFlow.png"),
        bundle_identifier="fr.clipflow.app",
        version="2.19.13",
        info_plist={
            "CFBundleDisplayName": "ClipFlow",
            "CFBundleName": "ClipFlow",
            "CFBundleShortVersionString": "2.19.13",
            "CFBundleVersion": "85",
            "CFBundleDevelopmentRegion": "fr",
            "LSApplicationCategoryType": "public.app-category.utilities",
            "LSUIElement": True,
            "LSMinimumSystemVersion": "12.0",
            "NSHighResolutionCapable": True,
        },
    )
