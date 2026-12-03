# ClipFlow pour Windows

La version d’essai cible **Windows 11 x64 et Google Chrome**. L’installateur `ClipFlow-Windows-x64-Setup.exe` installe le compagnon en arrière-plan, yt-dlp, FFmpeg, Deno et les fichiers de l’extension pour votre compte Windows. Premiere Pro et les mises à jour depuis l’extension sont réservés à la version macOS pour cette première version.

## Installation

1. Lancez `ClipFlow-Windows-x64-Setup.exe`.
2. Dans Chrome, ouvrez `chrome://extensions` et activez le **Mode développeur**.
3. Cliquez sur **Charger l’extension non empaquetée** et, dans le sélecteur, collez `%LOCALAPPDATA%\ClipFlow\Program\Chrome`. Vous pouvez épingler ClipFlow à la barre d’outils.
4. Ouvrez une page vidéo et cliquez sur ClipFlow pour lancer le téléchargement. Le dossier **Téléchargements** de Windows est utilisé par défaut. Le réglage **Autre dossier…** mémorise le dossier choisi.

Pour mettre à jour cette version d’essai, installez le nouvel exécutable au même emplacement, puis cliquez sur le bouton de rechargement de ClipFlow dans `chrome://extensions`.

## Build

The [Windows workflow](https://github.com/Coraubanne/clipflow/actions/workflows/windows.yml) packages the companion and Chrome files with PyInstaller and Inno Setup. After installing on a Windows runner, it checks Chrome's native messaging registry entry, verifies the bundled yt-dlp and Deno executables, downloads an MP4 and converts a WebM into a custom directory, then checks the native connection from an isolated Chrome session. The success artifact contains the single Windows setup file.
