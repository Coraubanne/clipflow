# ClipFlow pour Windows

La version d’essai cible **Windows 11 x64 et Google Chrome**. L’installateur `ClipFlow-Windows-x64-Setup.exe` installe le compagnon en arrière-plan, yt-dlp, FFmpeg, Deno et les fichiers de l’extension pour votre compte Windows. La destination Premiere Pro est disponible dans la version macOS.

## Installation

1. Téléchargez et lancez [ClipFlow-Windows-x64-Setup.exe](https://github.com/Coraubanne/clipflow/releases/download/windows-v2.19.16/ClipFlow-Windows-x64-Setup.exe).
2. Dans Chrome, ouvrez `chrome://extensions` et activez le **Mode développeur**.
3. Cliquez sur **Charger l’extension non empaquetée** et, dans le sélecteur, collez `%LOCALAPPDATA%\ClipFlow\Program\Chrome`. Vous pouvez épingler ClipFlow à la barre d’outils.
4. Ouvrez une page vidéo et cliquez sur ClipFlow pour lancer le téléchargement. Le dossier **Téléchargements** de Windows est utilisé par défaut. Le réglage **Autre dossier…** mémorise le dossier choisi.

## Mises à jour

Dans l’extension, ouvrez **Réglages → Chercher une mise à jour**, puis cliquez sur **Installer** si une version est disponible. ClipFlow récupère la version Windows sur GitHub, vérifie son empreinte SHA-256, installe la mise à jour et recharge l’extension. Le dossier choisi et les autres réglages Chrome sont conservés.

Le premier exécutable de test doit être mis à jour avec l’installateur GitHub une fois. À partir de la version 2.19.15, le bouton prend en charge les mises à jour suivantes.

## Build

The [Windows workflow](https://github.com/Coraubanne/clipflow/actions/workflows/windows.yml) packages the companion and Chrome files with PyInstaller and Inno Setup. After installing on a Windows runner, it checks Chrome's native messaging registry entry, verifies the bundled yt-dlp and Deno executables, downloads an MP4 and converts a WebM into a custom directory, then checks the native connection from an isolated Chrome session. The success artifact contains the single Windows setup file.

To publish a Windows version, tag the tested Windows branch with `windows-v<major>.<minor>.<patch>` and push the tag. GitHub Actions publishes the installer and its checksum after the tests pass. Windows releases use their own tags so GitHub’s latest macOS download stays available.
