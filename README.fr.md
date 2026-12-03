# ClipFlow

<img src="outputs/ytdlp/assets/ClipFlow.png" width="88" align="right" alt="Icône ClipFlow">

Collectez des vidéos web pour le montage, la recherche d’archives et la production documentaire. ClipFlow repère les médias compatibles dans votre navigateur et les enregistre sur votre ordinateur. Sur macOS, vous pouvez aussi envoyer le fichier terminé vers Premiere Pro.

[Read in English](README.md)

## Télécharger ClipFlow

| Système | Navigateur | Installateur |
| --- | --- | --- |
| **Windows 11 x64** · Bêta | Google Chrome | **[Télécharger pour Windows (.exe)](https://github.com/Coraubanne/clipflow/releases/download/windows-v2.19.15/ClipFlow-Windows-x64-Setup.exe)** |
| **macOS 12+** · Apple Silicon | Google Chrome ou Firefox 140+ | **[Télécharger pour macOS (.dmg)](https://github.com/Coraubanne/clipflow/releases/latest/download/ClipFlow-Installer.dmg)** |

Utilisez l’installateur de votre système. L’option GitHub **Code → Download ZIP** télécharge le code source.

## Installer ClipFlow

### Windows

1. Lancez `ClipFlow-Windows-x64-Setup.exe`. Il installe le compagnon en arrière-plan et les fichiers de l’extension Chrome.
2. Dans Chrome, ouvrez `chrome://extensions` et activez le **Mode développeur**.
3. Cliquez sur **Charger l’extension non empaquetée** et choisissez `%LOCALAPPDATA%\ClipFlow\Program\Chrome`.

Le chargement de l’extension se fait une seule fois. Si vous avez installé la première bêta Windows, lancez une fois l’installateur actuel pour activer les mises à jour depuis Chrome. [Notes de version Windows](https://github.com/Coraubanne/clipflow/releases/tag/windows-v2.19.15)

### macOS

1. Ouvrez `ClipFlow-Installer.dmg` et lancez **Installer ClipFlow**. Il installe le compagnon en arrière-plan, les fichiers du navigateur et Creator Bridge.
2. Chargez ClipFlow dans votre navigateur.

   | Navigateur | Configuration |
   | --- | --- |
   | Google Chrome | Ouvrez `chrome://extensions`, activez le **Mode développeur**, cliquez sur **Charger l’extension non empaquetée** et choisissez `~/Documents/ClipFlow/ClipFlow Chrome`. |
   | Firefox | Ouvrez `about:debugging#/runtime/this-firefox`, cliquez sur **Charger un module complémentaire temporaire** et choisissez `~/Documents/ClipFlow/ClipFlow-Firefox-unsigned.xpi`. Rechargez-le après avoir redémarré Firefox. |

Firefox utilise une version de test non signée. [Guide Mozilla sur les modules temporaires](https://extensionworkshop.com/documentation/develop/temporary-installation-in-firefox/) · [Notes de version macOS](https://github.com/Coraubanne/clipflow/releases/latest)

## Télécharger une vidéo

1. Ouvrez la page de la vidéo et lancez sa lecture si ClipFlow a besoin de détecter le flux.
2. Ouvrez ClipFlow depuis la barre d’outils, vérifiez la miniature et cliquez sur **Télécharger**.
3. Retrouvez le fichier dans **Téléchargements** ou changez la destination dans les réglages. L’option **Audio seul** enregistre un MP3.

ClipFlow cherche la meilleure qualité qu’il peut livrer en MP4, jusqu’en 4K lorsqu’un flux compatible est disponible. Il privilégie la piste audio d’origine si la source l’identifie et demande confirmation avant de convertir un WebM détecté. Les fichiers sont nommés sur le modèle `Chaîne — Titre de la vidéo [identifiant].mp4`.

Les cartes affichent la résolution détectée. Pour un flux 4K en MKV ou des pistes 4K à assembler en MKV, la carte 4K propose un MP4 2160p sans perte. ClipFlow copie les pistes compatibles et encode l’image sans perte si nécessaire. Le fichier peut être plus volumineux et porte le suffixe `4K sans perte`. Le panneau de suivi affiche la progression de la conversion et permet d’annuler un travail en attente ou en cours.

La compatibilité dépend du lecteur et des formats proposés par le site. Utilisez ClipFlow pour les médias que vous êtes autorisé à télécharger. Les flux protégés par DRM sont incompatibles. [Conditions d’utilisation](LEGAL.fr.md)

## Envoyer un fichier vers Premiere Pro sur macOS

Ouvrez un projet enregistré dans **Premiere Pro 25.6 ou ultérieur**, puis affichez **Fenêtre → Plug-ins UXP → Creator Bridge**. Choisissez **Premiere Pro** comme destination dans ClipFlow avant de lancer le téléchargement. ClipFlow enregistre le fichier à côté du projet et demande à Creator Bridge de l’ajouter au panneau Projet. [Creator Bridge](https://github.com/Coraubanne/CreatorBridge)

## Mettre à jour

Dans Chrome, ouvrez **Réglages → Chercher une mise à jour**, puis cliquez sur **Installer** si une version est disponible. ClipFlow vérifie la version GitHub pour votre système et l’empreinte SHA-256 du téléchargement. Il met à jour le compagnon en arrière-plan et recharge l’extension.

Sur macOS, choisir Premiere Pro comme destination active une vérification séparée de Creator Bridge. Pour Firefox, téléchargez le dernier XPI pour macOS et chargez-le comme module temporaire. [Historique des versions macOS](CHANGELOG.md)

## Projet et assistance

- [Signaler un bug reproductible](https://github.com/Coraubanne/clipflow/issues) · [Politique de contribution](CONTRIBUTING.md)
- [Vie privée](PRIVACY.md) · [Signaler une vulnérabilité](SECURITY.md)
- [Publication et sauvegardes](GITHUB.md) · [Tests GitHub Actions](https://github.com/Coraubanne/clipflow/actions/workflows/test.yml)
- [Licence MIT](LICENSE) · [Composants tiers](THIRD_PARTY_NOTICES.md)

<details>
<summary>Compiler et tester sur macOS</summary>

Le paquet Firefox est produit à partir du code partagé dans `outputs/ClipFlow Chrome`. Le compagnon macOS utilise [yt-dlp](https://github.com/yt-dlp/yt-dlp) et FFmpeg.

```sh
git submodule update --init
cd outputs/ytdlp
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-lock.txt
PYTHONPATH=. .venv/bin/python -m unittest discover -s tests
.venv/bin/pyinstaller --clean --noconfirm TubeSave.spec
```

</details>
