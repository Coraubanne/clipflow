const SETTINGS_VERSION = 7;
const EXPECTED_EXTENSION_VERSION = "2.19.13";
const browserApi = globalThis.browser ?? globalThis.chrome;
const isFirefox = typeof browserApi.runtime.getBrowserInfo === "function";
const UPDATE_CHECK_INTERVAL = 24 * 60 * 60 * 1000;
if (browserApi.runtime.getManifest().version !== EXPECTED_EXTENSION_VERSION) {
  // Une extension non empaquetée ne recharge pas toujours son service worker
  // quand ses fichiers changent. L’ouverture du popup applique la mise à jour.
  browserApi.runtime.reload();
}
const DEFAULT_SETTINGS = {
  settingsVersion: SETTINGS_VERSION,
  audioOnly: false,
  completionSound: true,
  destination: "downloads",
  destinationPath: "",
  destinationLabel: "Téléchargements",
  language: "auto",
  chromeProfile: "",
};

const UI_TEXT = {
  fr: {
    openSettings: "Ouvrir les réglages", closeSettings: "Fermer les réglages", settings: "Réglages",
    webMedia: "Médias web", settingsHint: "Personnalisez ClipFlow",
    downloadSettings: "Réglages du téléchargement", language: "Langue de l’extension", languageAuto: "Automatique",
    extensionVersion: "Extension {version}",
    saveTo: "Enregistrer dans", destinationFolder: "Dossier de destination", downloads: "Téléchargements",
    otherFolder: "Autre dossier…", chosenFolder: "Dossier choisi",
    completionSoundTitle: "Jouer un son à la fin du téléchargement", completionSound: "Son de fin",
    whenReady: "Quand le fichier est prêt", checkUpdate: "Chercher une mise à jour",
    updateHint: "ClipFlow vérifie les releases GitHub sécurisées.", fileOption: "Option du fichier",
    audioOnly: "Audio uniquement", mp3NoVideo: "MP3 sans vidéo", download: "Téléchargement",
    preparing: "Préparation…", analyzingPage: "Analyse de la page…", rescan: "Relancer l’analyse",
    searchingPlayers: "Recherche des lecteurs vidéo…", engineUnavailable: "Le moteur ClipFlow est indisponible.",
    updateFailed: "La demande de mise à jour a échoué.", installVersion: "Installer ClipFlow v{version}",
    installBridge: "Installer Creator Bridge {version}",
    bridgeCheckFailed: "Impossible de vérifier Creator Bridge.",
    bridgeInstallFailed: "Installation de Creator Bridge impossible. Relancez la vérification.",
    bridgeInstalled: "Creator Bridge est à jour. Redémarrez Premiere Pro s’il est ouvert.",
    updateAvailable: "Nouvelle version disponible · application, extension et module Premiere Pro.",
    upToDate: "ClipFlow v{version} est à jour.", checking: "Vérification…",
    secureGithub: "Connexion sécurisée à GitHub…", retry: "Réessayer", installing: "Installation…",
    installingDetail: "Téléchargement, vérification et installation en cours…", updateInstalled: "Mise à jour installée.",
    updateComplete: "Mise à jour terminée", retryInstall: "Réessayer l’installation", toFolder: "Vers {folder}",
    stateUnavailable: "État momentanément indisponible.", downloading: "Téléchargement en cours…",
    downloadComplete: "Téléchargement terminé", complete: "Terminé", fileReady: "Fichier prêt.",
    downloadCancelled: "Téléchargement annulé", downloadError: "Échec du téléchargement",
    downloadFailed: "Le téléchargement a échoué.", protected: "Protégée",
    drmManifest: "Le manifeste de cette source est chiffré par DRM.", downloadConvert: "Télécharger et convertir en MP4",
    download4k: "Télécharger en 4K",
    conversionToMp4: "MKV → MP4",
    frameIoOriginal: "Original", frameIoDownload: "Télécharger l’original",
    cancelDownload: "Annuler", cancelling: "Annulation…", conversionStage: "Conversion",
    downloading4k: "Téléchargement 4K", convertingMkv: "Conversion MKV → MP4",
    downloadedQuality: "{actual} obtenu", lowerQuality: "{expected} annoncé → {actual} obtenu",
    unknownQuality: "Qualité inconnue",
    bestMp4: "Meilleur MP4", upToQuality: "Jusqu’à {quality}",
    checkingFormats: "Analyse…",
    formatsNeedSignIn: "YouTube demande une connexion pour vérifier les qualités disponibles.",
    send: "Envoi…", unavailable: "ClipFlow est indisponible.", tf1Preparing: "Préparation automatique du flux TF1…",
    downloadQueue: "File d’attente", queued: "En attente", addedToQueue: "Ajouté à la file d’attente.", inProgress: "En cours",
    chromePageUnsupported: "Cette page du navigateur ne peut pas être analysée.", pageNoResponse: "La page n’a pas répondu à l’analyse.",
    hlsUnavailable: "Le flux HLS TF1 est indisponible.", drmPlayer: "Un lecteur protégé par DRM a été détecté. Son flux chiffré ne peut pas être téléchargé.",
    noVideo: "Aucune vidéo visible. Lancez la lecture quelques secondes puis relancez l’analyse.",
    scanFailed: "Impossible d’analyser cette page.", webmConfirm: "Cette vidéo est au format WebM. ClipFlow doit la convertir en MP4 avant de l’enregistrer. Voulez-vous continuer ?",
    detectedOne: "1 vidéo détectée{extras}.", detectedMany: "{count} vidéos détectées{extras}.",
    drmIgnored: "lecteur DRM ignoré", hiddenVariantOne: "1 variante technique masquée", hiddenVariantMany: "{count} variantes techniques masquées",
    bestSource: "meilleure source détectée", video: "Vidéo", integratedPlayer: "Lecteur intégré",
    integratedVideoPlayer: "Lecteur vidéo dans un cadre intégré", kindVideo: "VIDÉO",
  },
  en: {
    openSettings: "Open settings", closeSettings: "Close settings", settings: "Settings",
    webMedia: "Web media", settingsHint: "Customize ClipFlow",
    downloadSettings: "Download settings", language: "Extension language", languageAuto: "Automatic",
    extensionVersion: "Extension {version}",
    saveTo: "Save to", destinationFolder: "Destination folder", downloads: "Downloads",
    otherFolder: "Other folder…", chosenFolder: "Selected folder",
    completionSoundTitle: "Play a sound when the download finishes", completionSound: "Completion sound",
    whenReady: "When the file is ready", checkUpdate: "Check for updates",
    updateHint: "ClipFlow checks secure GitHub releases.", fileOption: "File option",
    audioOnly: "Audio only", mp3NoVideo: "MP3 without video", download: "Download",
    preparing: "Preparing…", analyzingPage: "Analyzing page…", rescan: "Scan again",
    searchingPlayers: "Looking for video players…", engineUnavailable: "The ClipFlow engine is unavailable.",
    updateFailed: "The update request failed.", installVersion: "Install ClipFlow v{version}",
    installBridge: "Install Creator Bridge {version}",
    bridgeCheckFailed: "Could not check for Creator Bridge updates.",
    bridgeInstallFailed: "Could not install Creator Bridge. Check for updates again.",
    bridgeInstalled: "Creator Bridge is up to date. Restart Premiere Pro if it is open.",
    updateAvailable: "New version available · app, extension and Premiere Pro panel.",
    upToDate: "ClipFlow v{version} is up to date.", checking: "Checking…",
    secureGithub: "Securely connecting to GitHub…", retry: "Try again", installing: "Installing…",
    installingDetail: "Downloading, verifying and installing…", updateInstalled: "Update installed.",
    updateComplete: "Update complete", retryInstall: "Retry installation", toFolder: "To {folder}",
    stateUnavailable: "Status temporarily unavailable.", downloading: "Downloading…",
    downloadComplete: "Download complete", complete: "Done", fileReady: "File ready.",
    downloadCancelled: "Download cancelled", downloadError: "Download failed",
    downloadFailed: "The download failed.", protected: "Protected",
    drmManifest: "This source manifest is DRM-encrypted.", downloadConvert: "Download and convert to MP4",
    download4k: "Download in 4K",
    conversionToMp4: "MKV → MP4",
    frameIoOriginal: "Original", frameIoDownload: "Download original",
    cancelDownload: "Cancel", cancelling: "Cancelling…", conversionStage: "Conversion",
    downloading4k: "4K download", convertingMkv: "MKV → MP4 conversion",
    downloadedQuality: "{actual} downloaded", lowerQuality: "{expected} shown → {actual} downloaded",
    unknownQuality: "Unknown quality",
    bestMp4: "Best MP4", upToQuality: "Up to {quality}",
    checkingFormats: "Checking…",
    formatsNeedSignIn: "YouTube requires sign-in to check available resolutions.",
    send: "Sending…", unavailable: "ClipFlow is unavailable.", tf1Preparing: "Automatically preparing the TF1 stream…",
    downloadQueue: "Download queue", queued: "Queued", addedToQueue: "Added to the download queue.", inProgress: "In progress",
    chromePageUnsupported: "This browser page cannot be analyzed.", pageNoResponse: "The page did not respond to analysis.",
    hlsUnavailable: "The TF1 HLS stream is unavailable.", drmPlayer: "A DRM-protected player was detected. Its encrypted stream cannot be downloaded.",
    noVideo: "No visible video. Start playback for a few seconds, then scan again.",
    scanFailed: "Unable to analyze this page.", webmConfirm: "This video uses WebM. ClipFlow must convert it to MP4 before saving. Continue?",
    detectedOne: "1 video detected{extras}.", detectedMany: "{count} videos detected{extras}.",
    drmIgnored: "DRM player ignored", hiddenVariantOne: "1 technical variant hidden", hiddenVariantMany: "{count} technical variants hidden",
    bestSource: "best source detected", video: "Video", integratedPlayer: "Embedded player",
    integratedVideoPlayer: "Video player in an embedded frame", kindVideo: "VIDEO",
  },
};

let settings = { ...DEFAULT_SETTINGS };
let activePage = null;

const audioOnly = document.getElementById("audio-only");
const completionSound = document.getElementById("completion-sound");
const language = document.getElementById("language");
const destination = document.getElementById("destination");
const settingsToggle = document.getElementById("settings-toggle");
const settingsPanel = document.getElementById("settings-panel");
const pageTitle = document.getElementById("page-title");
const status = document.getElementById("status");
const videos = document.getElementById("videos");
const rescan = document.getElementById("rescan");
const progressSection = document.getElementById("download-progress");
const progressItems = document.getElementById("download-items");
const progressTemplate = document.getElementById("progress-template");
const displayedJobs = new Map();
const checkUpdate = document.getElementById("check-update");
const updateStatus = document.getElementById("update-status");
const bridgeUpdateStatus = document.getElementById("bridge-update-status");
const installBridgeUpdate = document.getElementById("install-bridge-update");
let bridgeUpdate = null;
let bridgeFeedback = "";
let bridgeRequest = 0;
const extensionVersion = document.getElementById("extension-version");
let availableUpdate = null;
let isWindows = false;
let lastUpdateResponse = null;
const formatProbeSlots = Array.from({ length: 3 }, () => Promise.resolve());
let nextFormatProbeSlot = 0;
let scanRequest = 0;

function activeLanguage() {
  if (settings.language === "fr" || settings.language === "en") return settings.language;
  return String(browserApi.i18n.getUILanguage?.() || navigator.language || "en").toLowerCase().startsWith("fr") ? "fr" : "en";
}

function t(key, values = {}) {
  const text = UI_TEXT[activeLanguage()]?.[key] || UI_TEXT.fr[key] || key;
  return Object.entries(values).reduce((result, [name, value]) => result.replaceAll(`{${name}}`, String(value)), text);
}

function cleanMediaTitle(value) {
  return String(value || "")
    .replace(/^\s*[\[(]\d+[\])]\s*/, "")
    .trim();
}

function applyLanguage() {
  document.documentElement.lang = activeLanguage();
  document.querySelectorAll("[data-i18n]").forEach((element) => {
    element.textContent = t(element.dataset.i18n);
  });
  document.querySelectorAll("[data-i18n-title]").forEach((element) => {
    element.title = t(element.dataset.i18nTitle);
  });
  document.querySelectorAll("[data-i18n-aria]").forEach((element) => {
    element.setAttribute("aria-label", t(element.dataset.i18nAria));
  });
  extensionVersion.textContent = t("extensionVersion", { version: browserApi.runtime.getManifest().version });
  if (lastUpdateResponse) displayUpdate(lastUpdateResponse);
  renderBridgeUpdate();
}

async function runtimeMessage(message) {
  let response;
  try {
    response = await browserApi.runtime.sendMessage(message);
  } catch {
    throw new Error(t("engineUnavailable"));
  }
  if (!response?.ok) throw new Error(response?.error || t("updateFailed"));
  return response;
}

function displayUpdate(response) {
  lastUpdateResponse = response;
  availableUpdate = response.available ? response : null;
  settingsToggle.classList.toggle("update-ready", Boolean(availableUpdate));
  if (availableUpdate) {
    checkUpdate.textContent = t("installVersion", { version: response.latestVersion || response.latestRelease });
    updateStatus.textContent = t("updateAvailable");
  } else {
    checkUpdate.textContent = t("checkUpdate");
    updateStatus.textContent = t("upToDate", { version: response.currentVersion || response.currentRelease });
  }
}

async function findUpdate(manual = false) {
  if (!manual) {
    const stored = await browserApi.storage.local.get("clipFlowUpdateCheck");
    const cached = stored.clipFlowUpdateCheck;
    const installedVersion = browserApi.runtime.getManifest().version;
    if (
      cached
      && String(cached.extensionVersion || "") === installedVersion
      && Date.now() - Number(cached.checkedAt || 0) < UPDATE_CHECK_INTERVAL
    ) {
      displayUpdate(cached);
      return;
    }
  }
  checkUpdate.disabled = true;
  checkUpdate.textContent = t("checking");
  updateStatus.textContent = t("secureGithub");
  try {
    const response = await runtimeMessage({ type: "check_update", language: activeLanguage() });
    const cached = { ...response, extensionVersion: browserApi.runtime.getManifest().version, checkedAt: Date.now() };
    await browserApi.storage.local.set({ clipFlowUpdateCheck: cached });
    displayUpdate(cached);
  } catch (error) {
    updateStatus.textContent = error.message;
    checkUpdate.textContent = t("retry");
  } finally {
    checkUpdate.disabled = false;
  }
}

async function waitForWindowsUpdate(version) {
  checkUpdate.disabled = true;
  checkUpdate.textContent = t("installing");
  updateStatus.textContent = t("installingDetail");
  const deadline = Date.now() + 120000;
  do {
    // The host can briefly be unavailable while Setup replaces its files.
    const response = await runtimeMessage({ type: "windows_update_status" }).catch(() => null);
    if (response?.currentVersion === version) {
      await browserApi.storage.local.remove(["clipFlowWindowsUpdate", "clipFlowUpdateCheck"]);
      checkUpdate.textContent = t("updateComplete");
      updateStatus.textContent = t("updateInstalled");
      setTimeout(() => browserApi.runtime.reload(), 900);
      return;
    }
    if (response && !response.pending) break;
    await new Promise((resolve) => setTimeout(resolve, 1200));
  } while (Date.now() < deadline);
  await browserApi.storage.local.remove("clipFlowWindowsUpdate");
  throw new Error(t("updateFailed"));
}

async function startUpdateCheck() {
  if (isWindows) {
    const { clipFlowWindowsUpdate } = await browserApi.storage.local.get("clipFlowWindowsUpdate");
    if (clipFlowWindowsUpdate) {
      try {
        await waitForWindowsUpdate(clipFlowWindowsUpdate);
      } catch (error) {
        updateStatus.textContent = error.message;
        checkUpdate.textContent = t("checkUpdate");
        checkUpdate.disabled = false;
      }
      return;
    }
  }
  await findUpdate(false);
}

async function installAvailableUpdate() {
  if (!availableUpdate) {
    await findUpdate(true);
    return;
  }
  checkUpdate.disabled = true;
  checkUpdate.textContent = t("installing");
  updateStatus.textContent = t("installingDetail");
  try {
    const response = await runtimeMessage({
      type: "install_update",
      release: availableUpdate.latestRelease,
      releaseTag: availableUpdate.releaseTag,
      archiveAssetId: availableUpdate.archiveAssetId,
      checksumAssetId: availableUpdate.checksumAssetId,
      language: activeLanguage(),
    });
    if (response.pending) {
      await waitForWindowsUpdate(response.version);
      return;
    }
    await browserApi.storage.local.remove("clipFlowUpdateCheck");
    updateStatus.textContent = activeLanguage() === "en"
      ? "ClipFlow was updated. Restart Premiere Pro if it was open."
      : (response.message || t("updateInstalled"));
    checkUpdate.textContent = t("updateComplete");
    if (!isFirefox) setTimeout(() => browserApi.runtime.reload(), 900);
  } catch (error) {
    updateStatus.textContent = error.message;
    checkUpdate.textContent = t("retryInstall");
    checkUpdate.disabled = false;
  }
}

function renderBridgeUpdate() {
  const premiere = settings.destination === "premiere";
  installBridgeUpdate.hidden = !premiere || !bridgeUpdate;
  if (bridgeUpdate) installBridgeUpdate.textContent = t("installBridge", { version: bridgeUpdate });
  bridgeUpdateStatus.hidden = !premiere || !bridgeFeedback;
  bridgeUpdateStatus.textContent = bridgeFeedback ? t(bridgeFeedback) : "";
}

function resetBridgeUpdate() {
  bridgeRequest += 1;
  bridgeUpdate = null;
  bridgeFeedback = "";
  renderBridgeUpdate();
}

async function updateCreatorBridge(install = false) {
  if (settings.destination !== "premiere") return;
  const version = bridgeUpdate;
  const request = ++bridgeRequest;
  bridgeUpdate = null;
  bridgeFeedback = install ? "installing" : "checking";
  renderBridgeUpdate();
  try {
    const result = await runtimeMessage({
      type: install ? "install_bridge_update" : "check_bridge_update", version, language: activeLanguage(),
    });
    if (request !== bridgeRequest) return;
    bridgeUpdate = result.available ? result.latestVersion : null;
    bridgeFeedback = install ? "bridgeInstalled" : "";
  } catch {
    if (request !== bridgeRequest) return;
    bridgeFeedback = install ? "bridgeInstallFailed" : "bridgeCheckFailed";
  }
  renderBridgeUpdate();
}

function setSettingsOpen(open) {
  settingsPanel.hidden = !open;
  document.body.classList.toggle("settings-open", open);
  settingsToggle.setAttribute("aria-expanded", String(open));
  settingsToggle.setAttribute("aria-label", open ? t("closeSettings") : t("openSettings"));
}

async function saveSettings() {
  settings.settingsVersion = SETTINGS_VERSION;
  await browserApi.storage.local.set({ tubeSaveSettings: settings });
}

async function saveDestination() {
  await saveSettings();
  if (isWindows) return;
  await runtimeMessage({ type: "sync_bridge_destination", language: activeLanguage() })
    .catch(() => {});
}

async function loadSettings() {
  const [stored, platform] = await Promise.all([
    browserApi.storage.local.get("tubeSaveSettings"),
    browserApi.runtime.getPlatformInfo?.(),
  ]);
  isWindows = platform?.os === "win";
  if (isWindows) {
    destination.querySelector('option[value="premiere"]').remove();
  }
  const previous = stored.tubeSaveSettings || {};
  settings = {
    ...DEFAULT_SETTINGS,
    ...previous,
    settingsVersion: SETTINGS_VERSION,
    audioOnly: typeof previous.audioOnly === "boolean"
      ? previous.audioOnly
      : previous.quality === "audio",
    completionSound: previous.completionSound !== false,
  };
  delete settings.quality;
  const destinations = isWindows ? ["downloads", "custom"] : ["downloads", "premiere", "custom"];
  if (!destinations.includes(settings.destination)) {
    settings.destination = "downloads";
    settings.destinationPath = "";
  }
  audioOnly.checked = settings.audioOnly;
  videos.classList.toggle("audio-only", settings.audioOnly);
  completionSound.checked = settings.completionSound;
  language.value = ["auto", "fr", "en"].includes(settings.language) ? settings.language : "auto";
  settings.language = language.value;
  applyLanguage();
  if (settings.destination !== "custom") {
    const labels = { downloads: "downloads" };
    settings.destinationLabel = labels[settings.destination]
      ? t(labels[settings.destination])
      : "Premiere Pro";
  }
  if (settings.destination === "custom" && settings.destinationPath) {
    const option = document.createElement("option");
    option.value = "custom";
    option.textContent = settings.destinationLabel || t("chosenFolder");
    destination.insertBefore(option, destination.querySelector('option[value="choose"]'));
  }
  destination.value = settings.destination;
  void saveDestination().catch(() => {});
}

function readYouTubePlayerFormats(expectedId) {
  // Runs in the page's world. Return only resolution information, never
  // stream URLs or other playback data. A navigation can leave stale players.
  const player = document.getElementById("movie_player")
    || document.querySelector("ytd-player, .html5-video-player");
  const current = player?.getPlayerResponse?.();
  const response = [current, window.ytInitialPlayerResponse].find((data) =>
    data?.videoDetails?.videoId === expectedId && data.playabilityStatus?.status === "OK");
  if (!response || document.querySelector("video")?.mediaKeys) return null;

  const streams = response.streamingData;
  const formats = Array.isArray(streams?.formats) ? streams.formats : [];
  const adaptive = Array.isArray(streams?.adaptiveFormats) ? streams.adaptiveFormats : [];
  if (streams?.licenseInfos?.length || [...formats, ...adaptive].some((track) => track.drmFamilies?.length)) {
    return null;
  }

  const isAudio = (track) => /^audio\/(?:mp4|webm)\b/i.test(track.mimeType || "");
  const aac = adaptive.some((track) => /^audio\/mp4;.*\bmp4a\./i.test(track.mimeType || ""));
  const avc = (track) => /^video\/mp4;.*\bavc1\./i.test(track.mimeType || "");
  const heightOf = (track) => {
    const height = Number(track.height);
    return Number.isInteger(height) && height > 0 && height <= 4320 ? height : 0;
  };
  const standard = [...formats.filter(avc), ...(aac ? adaptive.filter(avc) : [])].map(heightOf);
  const standardHeight = Math.max(0, ...standard);
  const hdHeight = Math.max(0, ...standard.filter((height) => height <= 1080));
  const confirmed4k = adaptive.some(isAudio) && adaptive.some((track) =>
    heightOf(track) === 2160 && /^video\/(?:mp4|webm);.*\b(?:vp0?9|av01)\b/i.test(track.mimeType || ""));

  // Some web players expose the resolution ladder but no track details.
  // Only use levels from the current player, never from an initial response.
  const labels = current === response ? [
    player.getAvailableQualityLevels?.(), player.getAvailableQualityLabels?.(),
  ].flat().filter((label) => typeof label === "string") : [];
  const playerHeights = labels.map((label) => {
    const height = label.match(/^(?:hd)?(\d{3,4})(?:p(?:\d{2})?(?:\s+HDR)?)?$/i)?.[1];
    if (height) return Number(height);
    return { tiny: 144, small: 240, medium: 360, large: 480 }[label] || 0;
  }).filter((height) => height <= 4320);
  const offers4k = confirmed4k || playerHeights.includes(2160);
  return {
    standardHeight: offers4k ? hdHeight : standardHeight,
    useHdProfile: offers4k && hdHeight > 0 && hdHeight !== standardHeight,
    previewHeight: Math.max(0, ...playerHeights.filter((height) => !offers4k || height <= 1080)),
    mkvHeight: offers4k ? 2160 : 0,
    complete: confirmed4k && hdHeight >= 1080 && !response.videoDetails.isLiveContent,
  };
}

function detectVideosOnPage(uiLanguage = "fr") {
  const copy = uiLanguage === "en" ? {
    detectedVideo: "Detected video", youtubePlayer: "YouTube player", bestQuality: "best quality via yt-dlp",
    dailymotionPlayer: "Dailymotion player", htmlPlayer: "HTML5 player", video: "Video",
    substackSource: "Substack MP4 source", fromPage: "extracted from page", declaredStream: "Stream declared by page",
    linkedMedia: "Linked media", mediaLink: "Media link found on page", declaredMedia: "Media declared in page data",
    embeddedPlayer: "Embedded player", embeddedPlayerPage: "Embedded video player page", originalPage: "Extracted from original page",
    mediaStream: "Media stream", detectedStream: "Detected {kind} stream", network: "network", networkActivity: "network activity",
  } : {
    detectedVideo: "Vidéo détectée", youtubePlayer: "lecteur YouTube", bestQuality: "meilleure qualité via yt-dlp",
    dailymotionPlayer: "lecteur Dailymotion", htmlPlayer: "lecteur HTML5", video: "Vidéo",
    substackSource: "source MP4 Substack", fromPage: "extraction depuis la page", declaredStream: "Flux déclaré par la page",
    linkedMedia: "Média lié", mediaLink: "Lien média présent dans la page", declaredMedia: "Média déclaré dans les données de la page",
    embeddedPlayer: "Lecteur intégré", embeddedPlayerPage: "Page du lecteur vidéo intégré", originalPage: "Extraction depuis la page d’origine",
    mediaStream: "Flux média", detectedStream: "Flux {kind} détecté", network: "réseau", networkActivity: "activité réseau",
  };
  const detectorText = (key, values = {}) => Object.entries(values).reduce(
    (result, [name, value]) => result.replaceAll(`{${name}}`, String(value)), copy[key],
  );
  const pageUrl = location.href;
  const title = document.title || location.hostname;
  const pageThumbnailSource = document.querySelector(
    'meta[property="og:image"], meta[property="og:image:secure_url"], meta[name="twitter:image"], meta[name="twitter:image:src"]',
  )?.content || "";
  let pageThumbnail = "";
  try {
    const resolvedThumbnail = new URL(pageThumbnailSource, pageUrl);
    if (["http:", "https:"].includes(resolvedThumbnail.protocol)) pageThumbnail = resolvedThumbnail.href;
  } catch (_error) { /* aucune miniature de page exploitable */ }
  const pageThumbnailLooksGeneric = /(?:^|[\/_-])(?:logo|brand|icon|favicon|avatar)(?:[\/_\-.]|$)/i.test(pageThumbnail);
  const found = [];
  const seen = new Map();
  const allVideoElements = Array.from(document.querySelectorAll("video"));
  const visibleVideoElements = allVideoElements.filter((video) => {
    const rect = video.getBoundingClientRect();
    const style = getComputedStyle(video);
    return rect.width >= 80 && rect.height >= 45
      && style.display !== "none"
      && style.visibility !== "hidden"
      && Number(style.opacity || 1) > 0;
  });
  const videoElements = visibleVideoElements.length ? visibleVideoElements : allVideoElements;
  const embeddedPlayers = Array.from(document.querySelectorAll("iframe[src]"))
    .filter((frame) => /youtube|youtu\.be|vimeo|dailymotion|player|video/i.test(frame.src));
  const segmentPattern = /\.(?:m4s|cmfv|cmfa|ts)(?:$|[?#])/i;
  const drmPattern = /(?:widevine|playready|fairplay|license|licence|clearkey|media.?keys)/i;
  let drmDetected = false;
  let durationSeconds = 0;

  function isYouTubeVideoPage(rawUrl) {
    try {
      const parsed = new URL(rawUrl);
      const host = parsed.hostname.toLowerCase();
      if (host === "youtu.be") return parsed.pathname.length > 1;
      if (host !== "youtube.com" && !host.endsWith(".youtube.com")) return true;
      if (parsed.pathname === "/watch") return Boolean(parsed.searchParams.get("v"));
      return ["/shorts/", "/live/", "/embed/", "/clip/"].some((prefix) => parsed.pathname.startsWith(prefix));
    } catch (_error) {
      return false;
    }
  }

  function youtubeVideoId(rawUrl) {
    try {
      const parsed = new URL(rawUrl);
      if (parsed.hostname === "youtu.be") return parsed.pathname.split("/").filter(Boolean)[0] || "";
      if (parsed.pathname === "/watch") return parsed.searchParams.get("v") || "";
      const match = parsed.pathname.match(/^\/(?:shorts|live|embed)\/([^/?#]+)/);
      return match?.[1] || "";
    } catch (_error) {
      return "";
    }
  }

  function isDailymotionVideoPage(rawUrl) {
    try {
      const parsed = new URL(rawUrl);
      const host = parsed.hostname.toLowerCase();
      if (!/(^|\.)dailymotion\.[a-z]{2,3}$/i.test(host)) return false;
      if (/\/(?:video|embed\/video|crawler\/video)\/[a-z0-9]+/i.test(parsed.pathname)) return true;
      return parsed.pathname.includes("/player") && Boolean(parsed.searchParams.get("video"));
    } catch (_error) {
      return false;
    }
  }

  try {
    drmDetected = allVideoElements.some((video) => Boolean(video.mediaKeys));
    durationSeconds = Math.max(
      0,
      ...allVideoElements.map((video) => Number.isFinite(video.duration) ? video.duration : 0),
    );
  } catch (_error) {
    drmDetected = false;
  }

  function classify(url) {
    let decoded = url;
    try { decoded = decodeURIComponent(url); } catch (_error) { /* URL signée */ }
    if (/\.m3u8(?:$|[?#&])/i.test(decoded) || /(?:format|type)=m3u8/i.test(decoded)) return "HLS";
    if (/\.mpd(?:$|[?#&])/i.test(decoded) || /(?:format|type)=mpd/i.test(decoded)) return "DASH";
    if (/\.mp4(?:$|[?#&])/i.test(decoded) || /(?:format|type)=mp4/i.test(decoded)) return "MP4";
    if (/\.webm(?:$|[?#&])/i.test(decoded)) return "WEBM";
    if (/\.mkv(?:$|[?#&])/i.test(decoded)) return "MKV";
    if (/\.(?:m4v|mov|ogv)(?:$|[?#&])/i.test(decoded)) return "VIDÉO";
    if (/\.(?:m4a|mp3|aac|ogg|opus)(?:$|[?#&])/i.test(decoded)) return "AUDIO";
    return "FLUX";
  }

  function parsedDuration(rawValue) {
    if (typeof rawValue === "number" && Number.isFinite(rawValue)) return rawValue;
    if (typeof rawValue !== "string") return 0;
    if (/^\d+(?:\.\d+)?$/.test(rawValue.trim())) return Number(rawValue);
    const match = rawValue.match(/^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?$/i);
    if (!match) return 0;
    return (Number(match[1]) || 0) * 3600 + (Number(match[2]) || 0) * 60 + (Number(match[3]) || 0);
  }

  function visibleRect(element) {
    const rect = element?.getBoundingClientRect?.();
    if (!rect || rect.width < 80 || rect.height < 45) return null;
    if (rect.right <= 0 || rect.bottom <= 0 || rect.left >= innerWidth || rect.top >= innerHeight) return null;
    return {
      x: Math.max(0, rect.left),
      y: Math.max(0, rect.top),
      width: Math.min(rect.width, innerWidth - Math.max(0, rect.left)),
      height: Math.min(rect.height, innerHeight - Math.max(0, rect.top)),
      viewportWidth: innerWidth,
      viewportHeight: innerHeight,
    };
  }

  function captureVideoFrame(video) {
    try {
      if (!video || video.readyState < 2 || !video.videoWidth || !video.videoHeight) return "";
      const width = Math.min(240, video.videoWidth);
      const height = Math.max(1, Math.round(width * video.videoHeight / video.videoWidth));
      const canvas = document.createElement("canvas");
      canvas.width = width;
      canvas.height = Math.min(160, height);
      const context = canvas.getContext("2d", { alpha: false });
      if (!context) return "";
      context.drawImage(video, 0, 0, canvas.width, canvas.height);
      const data = canvas.toDataURL("image/jpeg", 0.74);
      return data.length <= 180_000 ? data : "";
    } catch (_error) {
      return "";
    }
  }

  function add(rawUrl, label, detail, options = {}) {
    let resolved;
    try {
      resolved = new URL(rawUrl, pageUrl);
    } catch (_error) {
      return;
    }
    if (!["http:", "https:"].includes(resolved.protocol)) return;
    resolved.hash = "";
    const url = resolved.href;
    if (options.fromNetwork && segmentPattern.test(resolved.pathname)) return;
    if (!/no[-_]?drm/i.test(url) && drmPattern.test(url)) {
      drmDetected = true;
      return;
    }
    const kind = options.kind || classify(url);
    const descriptor = `${label || ""} ${detail || ""} ${url}`.toLowerCase();
    let mediaRole = options.mediaRole || "unknown";
    if (kind === "AUDIO" || /(?:audio[\s_-]*(?:only|seul)|sound[\s_-]*only|bestaudio)/i.test(descriptor)) {
      mediaRole = "audio-only";
    } else if (/(?:video[\s_-]*only|sans[\s_-]*audio|no[\s_-]*audio|bestvideo)/i.test(descriptor)) {
      mediaRole = "video-only";
    } else if (/(?:audio\s*(?:\+|&|and|et|\/)\s*vid[eé]o|vid[eé]o\s*(?:\+|&|and|et|\/)\s*audio|muxed|progressive)/i.test(descriptor)) {
      mediaRole = "audio-video";
    } else if (["HLS", "DASH", "PAGE", "PLAYER"].includes(kind)) {
      mediaRole = "audio-video";
    }
    const candidate = {
      url,
      label: label || title || copy.detectedVideo,
      detail: detail || resolved.hostname,
      kind,
      height: Number(options.height) || 0,
      pageFallback: Boolean(options.pageFallback),
      frameIoOriginal: Boolean(options.frameIoOriginal),
      priority: Number(options.priority) || 0,
      playerKey: options.playerKey || "",
      source: options.source || "page",
      mediaRole,
      thumbnail: "",
      thumbnailScore: 0,
      thumbnailRect: options.thumbnailRect || null,
    };
    const capturedThumbnail = typeof options.capturedThumbnail === "string"
      && /^data:image\/(?:jpeg|png|webp);base64,/i.test(options.capturedThumbnail)
      && options.capturedThumbnail.length <= 180_000
      ? options.capturedThumbnail
      : "";
    if (capturedThumbnail) {
      candidate.thumbnail = capturedThumbnail;
      candidate.thumbnailScore = 100;
    } else {
      const thumbnailSource = options.thumbnail || pageThumbnail;
      try {
        const thumbnail = new URL(thumbnailSource, pageUrl);
        if (["http:", "https:"].includes(thumbnail.protocol)) {
          candidate.thumbnail = thumbnail.href;
          candidate.thumbnailScore = options.thumbnailScore
            || (thumbnail.href === pageThumbnail && pageThumbnailLooksGeneric ? 5 : 40);
        }
      } catch (_error) { /* la carte restera sans miniature */ }
    }
    const identity = options.playerKey ? `${url}|${options.playerKey}` : url;
    const previousIndex = seen.get(identity);
    if (previousIndex !== undefined) {
      const previous = found[previousIndex];
      if (previous.priority < candidate.priority) {
        if (candidate.thumbnailScore < previous.thumbnailScore) {
          candidate.thumbnail = previous.thumbnail;
          candidate.thumbnailScore = previous.thumbnailScore;
          candidate.thumbnailRect ||= previous.thumbnailRect;
        }
        found[previousIndex] = candidate;
      } else if (candidate.thumbnailScore > previous.thumbnailScore) {
        previous.thumbnail = candidate.thumbnail;
        previous.thumbnailScore = candidate.thumbnailScore;
        previous.thumbnailRect ||= candidate.thumbnailRect;
      }
      return;
    }
    seen.set(identity, found.length);
    found.push(candidate);
  }

  if (location.hostname === "next.frame.io" && /^\/project\/[^/]+\/view\/[^/]+/.test(location.pathname)) {
    const player = document.querySelector('video[data-player="main"]');
    const filename = title.match(/^(.+?\.(?:mp4|mov|mxf|m4v|webm|mkv|avi))(?:\s+-\s+|$)/i)?.[1];
    if ((player || filename) && document.querySelector('[data-testid="breadcrumb-asset-menu-trigger"]')) {
      add(pageUrl, filename || title, "", {
        kind: "PAGE",
        frameIoOriginal: true,
        thumbnail: player?.poster || pageThumbnail,
        thumbnailScore: player?.poster ? 70 : 0,
        capturedThumbnail: drmDetected ? "" : captureVideoFrame(player),
        thumbnailRect: drmDetected ? null : visibleRect(player),
      });
    }
    return { pageUrl, pageTitle: title, frameIoAsset: true, videos: found };
  }

  const youtube = /(^|\.)youtube\.com$/i.test(location.hostname) || location.hostname === "youtu.be";
  if (youtube) {
    const player = videoElements[0];
    const width = player?.videoWidth || player?.clientWidth || 0;
    const height = player?.videoHeight || player?.clientHeight || 0;
    const dimensions = width && height ? `${width}×${height}` : copy.youtubePlayer;
    if (isYouTubeVideoPage(pageUrl)) {
      const videoId = youtubeVideoId(pageUrl);
      add(pageUrl, title, `${dimensions} · ${copy.bestQuality}`, {
        kind: "PAGE",
        pageFallback: true,
        priority: 120,
        thumbnail: videoId ? `https://i.ytimg.com/vi/${encodeURIComponent(videoId)}/hqdefault.jpg` : pageThumbnail,
        thumbnailScore: videoId ? 90 : 40,
      });
    }
    return { pageUrl, pageTitle: title, drmDetected, videos: found };
  }

  const dailymotion = /(^|\.)dailymotion\.[a-z]{2,3}$/i.test(location.hostname);
  if (dailymotion) {
    const player = videoElements[0];
    const width = player?.videoWidth || player?.clientWidth || 0;
    const height = player?.videoHeight || player?.clientHeight || 0;
    const dimensions = width && height ? `${width}×${height}` : copy.dailymotionPlayer;
    if (isDailymotionVideoPage(pageUrl)) {
      add(pageUrl, title, `${dimensions} · ${copy.bestQuality}`, {
        kind: "PAGE",
        pageFallback: true,
        priority: 125,
        playerKey: "dailymotion-player",
        source: "page",
        mediaRole: "audio-video",
        thumbnail: pageThumbnail,
      });
    }
    return { pageUrl, pageTitle: title, drmDetected, durationSeconds, videos: found };
  }

  videoElements.forEach((video, index) => {
    const width = video.videoWidth || video.clientWidth || 0;
    const height = video.videoHeight || video.clientHeight || 0;
    const dimensions = width && height ? `${width}×${height}` : copy.htmlPlayer;
    const substackPlayer = /(^|\.)substack\.com$/i.test(location.hostname)
      ? video.closest("[data-media-upload-id]")
      : null;
    const substackMediaId = substackPlayer
      ? video.dataset.videoId || substackPlayer.dataset.mediaUploadId || ""
      : "";
    let nearbyLabel = "";
    let previous = substackPlayer?.previousElementSibling || null;
    for (let distance = 0; previous && distance < 5; distance += 1) {
      const emphasized = previous.querySelector?.("strong")?.textContent?.trim();
      if (emphasized) {
        nearbyLabel = emphasized;
        break;
      }
      previous = previous.previousElementSibling;
    }
    const label = nearbyLabel
      || video.getAttribute("aria-label")
      || video.getAttribute("title")
      || `${copy.video} ${index + 1}`;
    const rect = video.getBoundingClientRect();
    const capturedThumbnail = captureVideoFrame(video);
    const thumbnailRect = visibleRect(video);
    const playerKey = visibleVideoElements.length
      ? `visual-${Math.round(rect.left / 40)}-${Math.round(rect.top / 40)}-${Math.round(rect.width / 40)}-${Math.round(rect.height / 40)}`
      : `player-${index}`;
    const sources = [
      substackMediaId
        ? `${location.origin}/api/v1/video/upload/${encodeURIComponent(substackMediaId)}/src?type=mp4`
        : "",
      video.currentSrc,
      video.src,
      ...Array.from(video.querySelectorAll("source[src]"), (source) => source.src),
    ].filter(Boolean);
    const directSources = sources.filter((source) => /^https?:/i.test(source));
    directSources.forEach((source) => {
      const isSubstackMp4 = Boolean(substackMediaId) && source.includes(`/video/upload/${substackMediaId}/`);
      add(source, label, isSubstackMp4 ? `${dimensions} · ${copy.substackSource}` : `${dimensions} · ${copy.htmlPlayer}`, {
        priority: isSubstackMp4 ? 130 : 100,
        playerKey,
        height: source === video.currentSrc && ["MP4", "WEBM", "MKV"].includes(classify(source))
          ? video.videoHeight : 0,
        source: isSubstackMp4 ? "substack" : "player",
        // A URL carried by a real <video> element is a complete source for
        // progressive players such as SeeArtTV. Without this hint, the filter
        // could prefer the unsupported HTML page over the MP4 being played.
        mediaRole: "audio-video",
        thumbnail: video.poster || pageThumbnail,
        thumbnailScore: video.poster ? 70 : 40,
        capturedThumbnail,
        thumbnailRect,
      });
    });
    add(pageUrl, label, `${dimensions} · ${copy.fromPage}`, {
      kind: "PAGE",
      pageFallback: true,
      priority: directSources.length ? 55 : 75,
      playerKey,
      source: "page",
      mediaRole: "audio-video",
      thumbnail: video.poster || pageThumbnail,
      thumbnailScore: video.poster ? 70 : 40,
      capturedThumbnail,
      thumbnailRect,
    });
  });

  for (const selector of [
    'meta[property="og:video"]',
    'meta[property="og:video:url"]',
    'meta[property="og:video:secure_url"]',
    'meta[property="og:video:stream"]',
    'meta[name="twitter:player:stream"]',
  ]) {
    document.querySelectorAll(selector).forEach((meta) => {
      add(meta.content, title, copy.declaredStream, { priority: 90, source: "metadata" });
    });
  }

  const mediaPattern = /\.(?:mp4|m4v|mov|webm|mkv|m3u8|mpd|mp3|m4a|aac|ogg|ogv)(?:$|[?#&])/i;
  const linkedMedia = Array.from(document.querySelectorAll("a[href], source[src], embed[src]"), (element) => (
    element.href || element.src
  )).filter(Boolean);
  linkedMedia.filter((href) => mediaPattern.test(href)).slice(0, 30).forEach((href, index) => {
    add(href, `${copy.linkedMedia} ${index + 1}`, copy.mediaLink, { priority: 70, source: "link" });
  });

  let structuredVideoIndex = 0;
  document.querySelectorAll("script[type='application/ld+json']").forEach((script) => {
    let root;
    try { root = JSON.parse(script.textContent || "null"); } catch (_error) { return; }
    const pending = [root];
    let inspected = 0;
    while (pending.length && inspected < 250) {
      const value = pending.pop();
      inspected += 1;
      if (!value || typeof value !== "object") continue;
      if (Array.isArray(value)) {
        pending.push(...value.slice(0, 50));
        continue;
      }
      const type = Array.isArray(value["@type"]) ? value["@type"].join(" ") : value["@type"];
      if (/VideoObject|AudioObject|MediaObject/i.test(String(type || ""))) {
        durationSeconds = Math.max(durationSeconds, parsedDuration(value.duration));
        const typeText = String(type || "");
        const audioOnlyObject = /AudioObject/i.test(typeText) && !/VideoObject/i.test(typeText);
        const structuredKey = !videoElements.length && structuredVideoIndex < embeddedPlayers.length
          ? `embed-${structuredVideoIndex}`
          : `structured-${structuredVideoIndex}`;
        structuredVideoIndex += 1;
        const thumbnail = Array.isArray(value.thumbnailUrl)
          ? value.thumbnailUrl.find((item) => typeof item === "string")
          : (typeof value.thumbnailUrl === "string" ? value.thumbnailUrl : "");
        for (const property of ["contentUrl", "embedUrl", "url"]) {
          if (!audioOnlyObject && typeof value[property] === "string") {
            add(value[property], value.name || `${copy.video} ${structuredVideoIndex}`, copy.declaredMedia, {
              priority: 85,
              source: "structured",
              playerKey: structuredKey,
              mediaRole: /VideoObject/i.test(typeText) ? "audio-video" : "unknown",
              thumbnail,
              thumbnailScore: thumbnail ? 65 : 0,
            });
          }
        }
      }
      pending.push(...Object.values(value).filter((item) => item && typeof item === "object").slice(0, 50));
    }
  });

  embeddedPlayers.forEach((frame, index) => {
    const thumbnailRect = visibleRect(frame);
    add(frame.src, `${copy.embeddedPlayer} ${index + 1}`, copy.embeddedPlayerPage, {
      kind: "PLAYER",
      pageFallback: true,
      priority: 65,
      source: "embed",
      playerKey: `embed-${index}`,
      thumbnailRect,
    });
  });

  if (!videoElements.length && embeddedPlayers.length === 1) {
    add(pageUrl, title, copy.originalPage, {
      kind: "PAGE",
      pageFallback: true,
      priority: 80,
      source: "page",
      playerKey: "embed-0",
      mediaRole: "audio-video",
    });
  }

  const resources = performance.getEntriesByType("resource").slice(-1500);
  resources.forEach((entry) => {
    if (!entry?.name || typeof entry.name !== "string") return;
    if (!/no[-_]?drm/i.test(entry.name) && drmPattern.test(entry.name)) {
      drmDetected = true;
      return;
    }
    const kind = classify(entry.name);
    const initiator = String(entry.initiatorType || "").toLowerCase();
    const parsedResource = new URL(entry.name);
    const hiddenDelivery = parsedResource.hostname === "delivery.tf1.fr";
    const isStream = kind === "HLS" || kind === "DASH" || hiddenDelivery;
    const isDirectMedia = ["MP4", "WEBM", "MKV", "VIDÉO", "AUDIO"].includes(kind);
    const wasLoadedByMedia = ["video", "audio", "media"].includes(initiator);
    if (!isStream && !isDirectMedia && !wasLoadedByMedia) return;
    add(entry.name, kind === "FLUX" ? copy.mediaStream : detectorText("detectedStream", { kind }), `${entry.name.split("/")[2] || copy.network} · ${copy.networkActivity}`, {
      kind: hiddenDelivery ? "VIDÉO" : (kind === "FLUX" ? "RÉSEAU" : kind),
      priority: isStream ? 115 : (wasLoadedByMedia ? 105 : 95),
      fromNetwork: true,
      source: "network",
    });
  });

  found.sort((left, right) => right.priority - left.priority || left.label.localeCompare(right.label));
  return { pageUrl, pageTitle: title, drmDetected, durationSeconds, videos: found.slice(0, 30) };
}

function selectRealVideos(candidates) {
  if (!candidates.length) return { videos: [], hiddenCount: 0 };

  const kindRank = {
    HLS: 60,
    DASH: 55,
    MP4: 45,
    WEBM: 40,
    MKV: 38,
    "VIDÉO": 35,
    PAGE: 25,
    PLAYER: 20,
    FLUX: 10,
    "RÉSEAU": 5,
    AUDIO: 0,
  };
  const roleRank = {
    "audio-video": 200,
    unknown: 0,
    "video-only": -200,
    "audio-only": -400,
  };
  const extractorBonus = (video) => /(^|\.)dailymotion\.[a-z]{2,3}$/i.test((() => {
    try { return new URL(video.url).hostname; } catch (_error) { return ""; }
  })()) ? 100 : 0;
  const score = (video) => (roleRank[video.mediaRole] ?? 0)
    + (kindRank[video.kind] ?? 10)
    + extractorBonus(video)
    + ((video.priority || 0) / 100);
  const best = (items) => [...items].sort((left, right) => score(right) - score(left))[0];
  const possibleVideos = candidates.filter((video) => video.kind !== "AUDIO"
    && video.kind !== "RÉSEAU"
    && video.mediaRole !== "audio-only");
  const combinedVideos = possibleVideos.filter((video) => video.mediaRole === "audio-video");
  const usable = combinedVideos.length
    ? combinedVideos
    : possibleVideos.filter((video) => video.mediaRole !== "video-only");
  const playerGroups = new Map();

  usable.forEach((video) => {
    if (!video.playerKey) return;
    if (!playerGroups.has(video.playerKey)) playerGroups.set(video.playerKey, []);
    playerGroups.get(video.playerKey).push(video);
  });

  const htmlPlayerGroups = new Map(
    Array.from(playerGroups).filter(([key]) => /(?:^|:)(?:player-\d+|visual-)/.test(key)),
  );
  const preferredGroups = htmlPlayerGroups.size ? htmlPlayerGroups : playerGroups;

  let selected = [];
  if (preferredGroups.size === 1) {
    // Un seul lecteur : les manifests et fichiers vus sur le réseau sont ses variantes,
    // pas des vidéos supplémentaires. On n'affiche que la meilleure source complète.
    const onlyGroup = Array.from(preferredGroups.values())[0];
    const ungroupedStreams = usable.filter((video) => !video.playerKey && ["HLS", "DASH", "MP4", "WEBM", "MKV", "VIDÉO"].includes(video.kind));
    selected = [best([...onlyGroup, ...ungroupedStreams])];
  } else if (preferredGroups.size > 1) {
    // Plusieurs vrais éléments <video> : une carte par lecteur, sans ses variantes.
    selected = Array.from(preferredGroups.values(), (group) => best(group));
  } else if (usable.length) {
    // Lecteur personnalisé sans élément <video> accessible : manifeste, fichier direct,
    // puis page du lecteur, dans cet ordre.
    selected = [best(usable)];
  } else {
    // Dernier recours pour certains lecteurs opaques : une seule requête média générique.
    const fallback = best(candidates.filter((video) => video.kind !== "AUDIO"
      && video.mediaRole !== "audio-only"
      && video.mediaRole !== "video-only"));
    if (fallback) selected = [fallback];
  }

  const unique = [];
  const seen = new Set();
  selected.filter(Boolean).forEach((video) => {
    const key = `${video.url}|${video.playerKey || ""}`;
    if (seen.has(key)) return;
    seen.add(key);
    unique.push(video);
  });
  return { videos: unique, hiddenCount: Math.max(0, candidates.length - unique.length) };
}

function setStatus(text, kind = "normal") {
  status.textContent = text;
  status.dataset.kind = kind;
}

function showProgress(job, button = null, feedback = null) {
  if (!job.jobId || job.state === "cancelled" || displayedJobs.has(job.jobId)) return;
  const card = progressTemplate.content.firstElementChild.cloneNode(true);
  const label = card.querySelector(".progress-label");
  const detail = card.querySelector(".progress-detail");
  const outputQuality = card.querySelector(".progress-quality");
  const percent = card.querySelector(".progress-percent");
  const fill = card.querySelector(".progress-fill");
  const cancel = card.querySelector(".cancel-download");
  const destination = t("toFolder", { folder: job.destinationLabel || t("downloads") });
  let cancelRequested = false;
  let cancellationError = "";
  let terminal = false;

  for (const [id, previous] of displayedJobs) {
    if (previous.terminal) {
      previous.card.remove();
      displayedJobs.delete(id);
    }
  }
  const view = { card, terminal: false };
  displayedJobs.set(job.jobId, view);
  progressItems.append(card);
  progressSection.hidden = false;

  function render(response) {
    const complete = response.state === "complete";
    const cancelled = response.state === "cancelled";
    const failed = response.state === "error";
    terminal = complete || cancelled || failed;
    if (cancelled) {
      if (button) {
        button.disabled = false;
        button.textContent = t("retry");
      }
      if (feedback) {
        feedback.dataset.kind = "success";
        feedback.textContent = response.message || t("downloadCancelled");
      }
      card.remove();
      displayedJobs.delete(job.jobId);
      progressSection.hidden = displayedJobs.size === 0;
      return;
    }
    const queued = response.state === "queued";
    const converting = response.phase === "conversion";
    view.terminal = terminal;
    card.classList.toggle("is-queued", queued);
    if (terminal) progressItems.append(card);
    const progress = complete ? 100 : Math.max(0, Math.min(99, Math.round(Number(response.progress) || 0)));
    card.classList.toggle("conversion-starting", converting && !terminal && progress === 0);
    if (complete) label.textContent = t("downloadComplete");
    else if (failed) label.textContent = t("downloadError");
    else if (converting || (job.convertsMkv && response.state === "running" && response.phase === "download")) {
      const step = t(converting ? (job.convertsMkv ? "convertingMkv" : "conversionStage") : "downloading4k");
      label.textContent = job.title ? `${step} · ${job.title}` : step;
    }
    else label.textContent = job.title || destination;
    label.title = job.title || "";
    detail.textContent = cancellationError || (queued ? t("queued") : response.message || t("preparing"));
    const actualHeight = response.actualHeight;
    outputQuality.hidden = !Number.isInteger(actualHeight) || actualHeight <= 0;
    if (!outputQuality.hidden) {
      const lower = job.expectedHeight > actualHeight;
      outputQuality.textContent = t(lower ? "lowerQuality" : "downloadedQuality", {
        actual: qualityLabel(actualHeight),
        expected: qualityLabel(job.expectedHeight),
      });
      outputQuality.dataset.kind = lower ? "warning" : "verified";
    }
    percent.textContent = `${progress} %`;
    fill.style.width = `${progress}%`;
    cancel.hidden = terminal || response.state === "unknown" || response.phase === "import";
    cancel.disabled = cancelRequested;
    renderCancelButton();

    if (button) {
      button.disabled = !failed;
      button.textContent = complete ? t("complete") : failed ? t("retry") : t(queued ? "queued" : "inProgress");
    }
    if (terminal && feedback) {
      feedback.dataset.kind = failed ? "error" : "success";
      feedback.textContent = complete ? t("fileReady") : (response.message || label.textContent);
    }
  }

  function renderCancelButton() {
    const action = t(cancelRequested ? "cancelling" : "cancelDownload");
    cancel.title = action;
    cancel.setAttribute("aria-label", job.title ? `${action} – ${job.title}` : action);
    cancel.textContent = card.classList.contains("is-queued") ? (cancelRequested ? "…" : "×") : action;
  }

  cancel.addEventListener("click", async () => {
    cancelRequested = true;
    cancel.disabled = true;
    renderCancelButton();
    cancellationError = "";
    try {
      const result = await runtimeMessage({
        type: "cancel_download", jobId: job.jobId, tabId: job.tabId, language: activeLanguage(),
      });
      cancelRequested = result.requested === true;
    } catch (error) {
      cancellationError = error.message;
      cancelRequested = false;
    }
    cancel.disabled = cancelRequested;
    renderCancelButton();
  });

  const poll = async () => {
    try {
      const response = await runtimeMessage({
        type: "download_status", jobId: job.jobId, tabId: job.tabId, language: activeLanguage(),
      });
      render(response);
      if (!terminal) setTimeout(poll, response.state === "queued" ? 1800 : 700);
    } catch (error) {
      detail.textContent = error.message || t("stateUnavailable");
      setTimeout(poll, 1200);
    }
  };
  render(job);
  if (!terminal) poll();
}

async function restoreActiveProgress(tabId) {
  const response = await runtimeMessage({ type: "get_active_jobs", tabId, language: activeLanguage() }).catch(() => null);
  response?.jobs?.forEach((job) => showProgress(job));
}

function requiresWebmConversion(video) {
  if (video.kind === "WEBM") return true;
  try {
    return new URL(video.url).pathname.toLowerCase().endsWith(".webm");
  } catch (_error) {
    return false;
  }
}

function capturedTabImage(windowId) {
  return browserApi.tabs.captureVisibleTab(windowId, { format: "jpeg", quality: 72 }).catch(() => "");
}

function croppedVisibleThumbnail(screenshotUrl, rect) {
  return new Promise((resolve) => {
    if (!screenshotUrl || !rect?.width || !rect?.height || !rect.viewportWidth || !rect.viewportHeight) {
      resolve("");
      return;
    }
    const image = new Image();
    image.onload = () => {
      try {
        const scaleX = image.naturalWidth / rect.viewportWidth;
        const scaleY = image.naturalHeight / rect.viewportHeight;
        const sourceX = Math.max(0, Math.round(rect.x * scaleX));
        const sourceY = Math.max(0, Math.round(rect.y * scaleY));
        const sourceWidth = Math.min(image.naturalWidth - sourceX, Math.round(rect.width * scaleX));
        const sourceHeight = Math.min(image.naturalHeight - sourceY, Math.round(rect.height * scaleY));
        if (sourceWidth < 40 || sourceHeight < 24) {
          resolve("");
          return;
        }
        const canvas = document.createElement("canvas");
        canvas.width = 240;
        canvas.height = Math.max(90, Math.min(150, Math.round(240 * sourceHeight / sourceWidth)));
        const context = canvas.getContext("2d", { alpha: false });
        if (!context) {
          resolve("");
          return;
        }
        context.drawImage(image, sourceX, sourceY, sourceWidth, sourceHeight, 0, 0, canvas.width, canvas.height);
        resolve(canvas.toDataURL("image/jpeg", 0.76));
      } catch (_error) {
        resolve("");
      }
    };
    image.onerror = () => resolve("");
    image.src = screenshotUrl;
  });
}

function setCardThumbnail(card, url) {
  card.classList.toggle("without-thumbnail", !url);
  if (!url) return;
  let thumbnail = card.querySelector(".video-thumbnail");
  if (!thumbnail) {
    thumbnail = document.createElement("img");
    thumbnail.className = "video-thumbnail";
    thumbnail.alt = "";
    thumbnail.loading = "eager";
    thumbnail.referrerPolicy = "no-referrer";
    thumbnail.addEventListener("error", () => {
      thumbnail.remove();
      card.classList.add("without-thumbnail");
    });
    card.prepend(thumbnail);
  }
  thumbnail.src = url;
}

function updateVideoThumbnail(page, index, thumbnail, score) {
  if (page !== activePage || !thumbnail) return;
  const video = page.videos[index];
  if ((video.thumbnailScore || 0) >= score) return;
  video.thumbnail = thumbnail;
  video.thumbnailScore = score;
  for (const card of videos.querySelectorAll(`[data-index="${index}"]`)) {
    setCardThumbnail(card, thumbnail);
  }
}

async function enrichWeakThumbnails(tab, page) {
  const targets = page.videos
    .map((video, index) => ({ video, index }))
    .filter(({ video }) => video.thumbnailRect && (video.thumbnailScore || 0) < 70);
  if (!targets.length) return;
  const screenshot = await capturedTabImage(tab.windowId);
  if (!screenshot || page !== activePage) return;
  await Promise.all(targets.map(async ({ video, index }) => {
    const thumbnail = await croppedVisibleThumbnail(screenshot, video.thumbnailRect);
    updateVideoThumbnail(page, index, thumbnail, 95);
  }));
}

async function inlineAmazonThumbnails(urls) {
  return Promise.all(urls.map(async (url) => {
    try {
      const response = await fetch(url, {
        cache: "force-cache",
        credentials: "omit",
        referrerPolicy: "no-referrer",
      });
      if (!response.ok) return "";
      const blob = await response.blob();
      if (!blob.type.startsWith("image/") || blob.size > 180_000) return "";
      const encoded = await new Promise((resolve) => {
        const reader = new FileReader();
        reader.onload = () => resolve(typeof reader.result === "string" ? reader.result : "");
        reader.onerror = () => resolve("");
        reader.readAsDataURL(blob);
      });
      return /^data:image\//i.test(encoded) && encoded.length <= 250_000 ? encoded : "";
    } catch (_error) {
      return "";
    }
  }));
}

async function enrichAmazonThumbnails(tab, page) {
  const frames = new Map();
  page.videos.forEach((video, index) => {
    if (!Number.isInteger(video.thumbnailFrameId) || !video.thumbnail) return;
    if (!/(^|\.)media-amazon\./i.test(new URL(video.thumbnail).hostname)) return;
    if (!frames.has(video.thumbnailFrameId)) frames.set(video.thumbnailFrameId, []);
    frames.get(video.thumbnailFrameId).push({ url: video.thumbnail, index });
  });
  await Promise.allSettled(Array.from(frames, async ([frameId, targets]) => {
    const [injection] = await browserApi.scripting.executeScript({
      target: { tabId: tab.id, frameIds: [frameId] },
      func: inlineAmazonThumbnails,
      args: [targets.map(({ url }) => url)],
    });
    targets.forEach(({ index }, position) => {
      updateVideoThumbnail(page, index, injection?.result?.[position], 100);
    });
  }));
}

function qualityLabel(height) {
  if (!Number.isInteger(height) || height <= 0) return t("unknownQuality");
  if (height === 2160) return "4K";
  if (height === 4320) return "8K";
  return `${height}p`;
}

function createVideoCard(video, index, initialQuality = "best") {
  const isBestCard = initialQuality === "best";
  const playerFormats = isBestCard && video.playerFormats;
  let downloadQuality = playerFormats?.useHdProfile ? "hd" : initialQuality;
  const probeFormats = isBestCard && !video.frameIoOriginal && !video.drmProtected
    && (!playerFormats?.complete || activePage.refreshFormats);
  const card = document.createElement("article");
  card.className = "video-card";
  card.dataset.quality = initialQuality;
  setCardThumbnail(card, video.thumbnail);
  const heading = document.createElement("div");
  heading.className = "video-heading";
  const kind = document.createElement("span");
  kind.className = "video-kind";
  const initialHeight = playerFormats?.standardHeight || video.height;
  let advertisedHeight = video.frameIoOriginal ? 0 : initialHeight;
  const initialLabel = initialHeight ? qualityLabel(initialHeight)
    : playerFormats?.previewHeight ? t("upToQuality", { quality: qualityLabel(playerFormats.previewHeight) })
    : isBestCard && video.youtubePage ? t("bestMp4")
    : probeFormats ? t("checkingFormats") : qualityLabel(initialHeight);
  kind.textContent = video.frameIoOriginal ? t("frameIoOriginal")
    : initialLabel;
  const title = document.createElement("div");
  title.className = "video-title";
  title.textContent = video.label;
  heading.append(kind, title);
  const detail = document.createElement("div");
  detail.className = "video-detail";
  const videoFormat = document.createElement("span");
  videoFormat.className = "format-video";
  videoFormat.textContent = video.frameIoOriginal
    ? (video.label.match(/\.([a-z0-9]{2,4})$/i)?.[1]?.toUpperCase() || "Frame.io")
    : initialQuality === "4k-mkv" ? t("conversionToMp4") : "MP4";
  const audioFormat = document.createElement("span");
  audioFormat.className = "format-audio";
  audioFormat.textContent = "MP3";
  detail.append(videoFormat, audioFormat);
  const button = document.createElement("button");
  button.type = "button";
  button.className = "download";
  const actions = document.createElement("div");
  actions.className = "video-actions";
  actions.append(button);
  const defaultButtonLabel = video.frameIoOriginal ? t("frameIoDownload")
    : initialQuality === "4k-mkv" ? t("download4k") : requiresWebmConversion(video)
    ? t("downloadConvert")
    : t("download");
  button.textContent = defaultButtonLabel;
  const feedback = document.createElement("div");
  feedback.className = "video-feedback";
  card.dataset.index = String(index);
  card.append(heading, detail, actions, feedback);

  const page = activePage;
  if (video.drmProtected) {
    button.disabled = true;
    button.textContent = t("protected");
    feedback.dataset.kind = "error";
    feedback.textContent = t("drmManifest");
    return card;
  }

  const referer = video.url === page.pageUrl ? "" : page.pageUrl;
  async function startDownload(button, quality, defaultButtonLabel) {
    button.disabled = true;
    button.textContent = t("send");
    feedback.textContent = "";
    const expectedHeight = quality === "audio" ? 0 : advertisedHeight;
    try {
      const response = await runtimeMessage({
        type: "download",
        frameIoOriginal: video.frameIoOriginal === true,
        tabId: page.tabId,
        url: video.url,
        referer,
        sourceTitle: video.label || page.pageTitle || "",
        quality,
        expectedHeight,
        completionSound: settings.completionSound,
        destination: settings.destination,
        destinationPath: settings.destinationPath,
        settingsVersion: SETTINGS_VERSION,
        language: activeLanguage(),
      });
      button.textContent = defaultButtonLabel;
      feedback.dataset.kind = "success";
      feedback.textContent = response.preparing
        ? t("tf1Preparing")
        : t("addedToQueue");
      if (response.jobId) {
        showProgress({
          ...response, tabId: page.tabId, title: video.label,
          expectedHeight, convertsMkv: quality === "4k-lossless",
          state: "queued", phase: "download", progress: 1, message: t("preparing"),
        }, button, feedback);
      } else {
        button.disabled = false;
        button.textContent = defaultButtonLabel;
      }
    } catch (error) {
      button.disabled = false;
      button.textContent = defaultButtonLabel;
      feedback.dataset.kind = "error";
      feedback.textContent = error.message || t("unavailable");
    }
  }
  button.addEventListener("click", () => {
    if (downloadQuality === "4k-mkv") {
      if (!settings.audioOnly) startDownload(button, "4k-lossless", defaultButtonLabel);
      return;
    }
    if (!settings.audioOnly && requiresWebmConversion(video) && !window.confirm(t("webmConfirm"))) return;
    startDownload(button, settings.audioOnly ? "audio" : downloadQuality, defaultButtonLabel);
  });

  let losslessCard;
  if (playerFormats?.mkvHeight === 2160) {
    losslessCard = createVideoCard({ ...video, height: 2160 }, index, "4k-mkv");
  }
  if (probeFormats) {
    const slot = nextFormatProbeSlot++ % formatProbeSlots.length;
    formatProbeSlots[slot] = formatProbeSlots[slot]
      .then(async () => {
        if (!card.isConnected || page !== activePage) return;
        const result = await runtimeMessage({
          type: "probe_media_formats", url: video.url, referer,
          tabId: page.tabId, incognito: page.incognito,
          refresh: page.refreshFormats, language: activeLanguage(),
        });
        if (!card.isConnected || page !== activePage) return;
        const height = result.hdHeight || result.standardHeight || initialHeight;
        advertisedHeight = height;
        kind.textContent = height ? qualityLabel(height) : video.youtubePage ? initialLabel : qualityLabel(video.height);
        if (result.probeState === "authentication-required" && !feedback.textContent && !button.disabled) {
          feedback.textContent = t("formatsNeedSignIn");
        }
        if (typeof result.standardAvailable === "boolean") {
          downloadQuality = result.hdHeight && result.hdHeight !== result.standardHeight ? "hd" : initialQuality;
        }
        if (result.mkvHeight === 2160) {
          card.classList.toggle("no-standard", result.standardAvailable === false);
          if (!losslessCard) {
            losslessCard = createVideoCard({ ...video, height: result.mkvHeight }, index, "4k-mkv");
            card.after(losslessCard);
          }
        }
      })
      .catch(() => {
        if (card.isConnected && page === activePage && !video.youtubePage) {
          advertisedHeight = video.height;
          kind.textContent = qualityLabel(advertisedHeight);
        }
      });
  }

  if (!losslessCard) return card;
  const cards = document.createDocumentFragment();
  cards.append(card, losslessCard);
  return cards;
}

async function scan({ refreshFormats = false } = {}) {
  const request = ++scanRequest;
  activePage = null;
  videos.replaceChildren();
  pageTitle.textContent = t("analyzingPage");
  setStatus(t("searchingPlayers"));
  rescan.disabled = true;
  try {
    const [tab] = await browserApi.tabs.query({ active: true, currentWindow: true });
    if (request !== scanRequest) return;
    if (Number.isInteger(tab?.id)) restoreActiveProgress(tab.id);
    if (!tab?.id || !/^https?:/i.test(tab.url || "")) {
      throw new Error(t("chromePageUnsupported"));
    }
    const tabUrl = new URL(tab.url);
    const host = tabUrl.hostname;
    const youtube = /(^|\.)youtube\.com$/i.test(host) || host === "youtu.be";
    const youtubeId = youtube && (tabUrl.pathname === "/watch" ? tabUrl.searchParams.get("v")
      : host === "youtu.be" ? tabUrl.pathname.split("/")[1]
      : tabUrl.pathname.match(/^\/(?:shorts|live|embed)\/([\w-]+)\/?$/)?.[1]);
    const knownPlayerSite = youtube || /(^|\.)dailymotion\.[a-z]{2,3}$/i.test(host);
    const playerSite = knownPlayerSite || host === "next.frame.io";
    const localFormats = /^[\w-]{11}$/.test(youtubeId || "") ? browserApi.scripting.executeScript({
      target: { tabId: tab.id },
      world: "MAIN",
      func: readYouTubePlayerFormats,
      args: [youtubeId],
    }).then(([injection]) => injection?.result).catch(() => null) : null;
    const getMonitoredMedia = () => runtimeMessage({
      type: "get_network_media", tabId: tab.id, language: activeLanguage(),
    }).catch(() => null);
    const monitored = playerSite ? null : getMonitoredMedia();
    const detect = (allFrames) => browserApi.scripting.executeScript({
      target: { tabId: tab.id, allFrames },
      func: detectVideosOnPage,
      args: [activeLanguage()],
    });
    let results = playerSite ? await detect(false).catch(() => null) : null;
    const mainVideoFound = Boolean(results?.[0]?.result?.frameIoAsset
      || (knownPlayerSite && results?.[0]?.result?.videos?.length));
    const monitoredMediaRequest = mainVideoFound ? null : (monitored || getMonitoredMedia());
    try {
      if (!mainVideoFound) results = await detect(true);
    } catch (_frameError) {
      if (!results) results = await detect(false);
    }
    const [monitoredResult, playerFormats] = await Promise.all([monitoredMediaRequest, localFormats]);
    if (request !== scanRequest) return;
    const mainResult = results.find((result) => result.frameId === 0)?.result;
    if (!mainResult) throw new Error(t("pageNoResponse"));
    const topPlayerKeys = new Set(mainResult.videos.map((video) => video.playerKey).filter(Boolean));
    const singleEmbeddedPlayer = topPlayerKeys.has("embed-0")
      && !Array.from(topPlayerKeys).some((key) => /^embed-[1-9]\d*$/.test(key));
    const merged = new Map();
    const topFrameRects = new Map();
    let drmDetected = false;
    let durationSeconds = 0;
    results.forEach((injection) => {
      const frame = injection.result;
      if (!frame) return;
      drmDetected ||= Boolean(frame.drmDetected);
      durationSeconds = Math.max(durationSeconds, Number(frame.durationSeconds) || 0);
      frame.videos.forEach((original) => {
        const video = { ...original, thumbnailFrameId: injection.frameId };
        if (youtube && injection.frameId === 0 && video.pageFallback && !frame.drmDetected) {
          video.youtubePage = true;
          video.playerFormats = playerFormats;
        }
        if (video.playerKey) {
          video.playerKey = injection.frameId !== 0 && singleEmbeddedPlayer
            ? "0:embed-0"
            : `${injection.frameId}:${video.playerKey}`;
          if (injection.frameId === 0 && video.thumbnailRect) topFrameRects.set(video.playerKey, video.thumbnailRect);
          if (injection.frameId !== 0) video.thumbnailRect = null;
        }
        if (injection.frameId !== 0 && video.pageFallback && video.kind === "PAGE") {
          video.kind = "PLAYER";
          video.label = frame.pageTitle || t("integratedPlayer");
          video.detail = t("integratedVideoPlayer");
          video.priority = Math.max(65, video.priority || 0);
        }
        const identity = `${video.url}|${video.playerKey || ""}`;
        const previous = merged.get(identity);
        if (!previous || (previous.priority || 0) < (video.priority || 0)) merged.set(identity, video);
      });
    });
    merged.forEach((video) => {
      if (!video.thumbnailRect && video.playerKey && topFrameRects.has(video.playerKey)) {
        video.thumbnailRect = topFrameRects.get(video.playerKey);
      }
    });
    const monitoredMedia = Array.isArray(monitoredResult?.media) ? monitoredResult.media : [];
    const tf1Status = monitoredResult?.tf1Status || null;
    monitoredMedia.forEach((video) => {
      const identity = `${video.url}|${video.playerKey || ""}`;
      const previous = merged.get(identity);
      if (!previous || (previous.priority || 0) < (video.priority || 0)) merged.set(identity, video);
    });
    const allCandidates = Array.from(merged.values())
      .sort((left, right) => (right.priority || 0) - (left.priority || 0) || left.label.localeCompare(right.label));
    const mediaTitle = cleanMediaTitle(tab.title || mainResult.pageTitle);
    const recentTf1Error = tf1Status?.state === "error"
      && Date.now() - Number(tf1Status.updatedAt || 0) < 30 * 1000
      && !allCandidates.some((video) => video.source === "tf1-hls");
    if (recentTf1Error) {
      pageTitle.textContent = mediaTitle;
      setStatus(tf1Status.message || t("hlsUnavailable"), "error");
      return;
    }
    const filtered = selectRealVideos(allCandidates);
    const multipleVideos = filtered.videos.length > 1;
    const selectedVideos = filtered.videos.map((video, index) => ({
      ...video,
      label: cleanMediaTitle(multipleVideos || video.frameIoOriginal
        ? (video.label || `${t("video")} ${index + 1}`)
        : (mediaTitle || video.label)),
    }));
    activePage = {
      tabId: tab.id,
      incognito: tab.incognito === true,
      pageUrl: tab.url,
      pageTitle: mediaTitle,
      drmDetected: drmDetected || selectedVideos.some((video) => video.drmProtected),
      durationSeconds,
      videos: selectedVideos.slice(0, 12),
      hiddenSourceCount: filtered.hiddenCount,
      refreshFormats,
    };
    pageTitle.textContent = activePage.pageTitle;
    if (!activePage.videos.length) {
      if (activePage.drmDetected) {
        setStatus(t("drmPlayer"), "warning");
      } else {
        setStatus(t("noVideo"));
      }
      return;
    }
    const count = activePage.videos.length;
    const drmNote = activePage.drmDetected ? t("drmIgnored") : "";
    const notes = [];
    if (activePage.hiddenSourceCount) notes.push(t(activePage.hiddenSourceCount > 1 ? "hiddenVariantMany" : "hiddenVariantOne", { count: activePage.hiddenSourceCount }));
    if (drmNote) notes.push(drmNote);
    const extras = notes.length ? ` · ${notes.join(" · ")}` : "";
    setStatus(t(count > 1 ? "detectedMany" : "detectedOne", { count, extras }), activePage.drmDetected ? "warning" : "normal");
    activePage.videos.forEach((video, index) => videos.append(createVideoCard(video, index)));
    void enrichWeakThumbnails(tab, activePage).catch(() => {});
    void enrichAmazonThumbnails(tab, activePage).catch(() => {});
  } catch (error) {
    if (request === scanRequest) setStatus(error.message || t("scanFailed"), "error");
  } finally {
    if (request === scanRequest) rescan.disabled = false;
  }
}

audioOnly.addEventListener("change", async () => {
  settings.audioOnly = audioOnly.checked;
  videos.classList.toggle("audio-only", settings.audioOnly);
  await saveSettings();
});

completionSound.addEventListener("change", async () => {
  settings.completionSound = completionSound.checked;
  await saveSettings();
});

language.addEventListener("change", async () => {
  settings.language = language.value;
  if (settings.destination !== "custom") {
    const labels = { downloads: "downloads" };
    settings.destinationLabel = labels[settings.destination]
      ? t(labels[settings.destination])
      : "Premiere Pro";
  }
  applyLanguage();
  setSettingsOpen(true);
  await saveSettings();
  await scan();
});

destination.addEventListener("change", async () => {
  if (destination.value === "choose") {
    destination.disabled = true;
    try {
      const response = await runtimeMessage({ type: "choose_folder", language: activeLanguage() });
      settings.destination = "custom";
      settings.destinationPath = response.path;
      settings.destinationLabel = response.label || t("chosenFolder");
      let custom = destination.querySelector('option[value="custom"]');
      if (!custom) {
        custom = document.createElement("option");
        custom.value = "custom";
        destination.insertBefore(custom, destination.querySelector('option[value="choose"]'));
      }
      custom.textContent = settings.destinationLabel;
      destination.value = "custom";
      resetBridgeUpdate();
      await saveDestination();
    } catch (error) {
      destination.value = settings.destination;
      setStatus(error.message, "error");
    } finally {
      destination.disabled = false;
    }
    return;
  }
  settings.destination = destination.value;
  resetBridgeUpdate();
  if (settings.destination !== "custom") {
    settings.destinationPath = "";
    settings.destinationLabel = destination.options[destination.selectedIndex].text;
  }
  await saveDestination();
});

settingsToggle.addEventListener("click", () => {
  setSettingsOpen(settingsPanel.hidden);
});

checkUpdate.addEventListener("click", () => {
  if (!availableUpdate) updateCreatorBridge();
  return installAvailableUpdate();
});
installBridgeUpdate.addEventListener("click", () => updateCreatorBridge(true));

rescan.addEventListener("click", () => scan({ refreshFormats: true }));

loadSettings()
  .then(() => Promise.all([scan(), startUpdateCheck()]))
  .catch((error) => setStatus(error.message, "error"));
