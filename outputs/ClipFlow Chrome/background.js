const NATIVE_HOST = "fr.tubesave.chrome";
const browserApi = globalThis.browser ?? globalThis.chrome;
const isFirefox = typeof browserApi.runtime.getBrowserInfo === "function";
const SETTINGS_VERSION = 7;
const QUALITY_KEYS = new Set(["best", "audio", "1080", "720", "480", "4k-mkv", "4k-lossless", "hd"]);
const DESTINATION_KEYS = new Set(["downloads", "movies", "desktop", "custom", "premiere"]);
const NETWORK_MEDIA_PREFIX = "tubeSaveNetworkMedia:";
const NETWORK_MEDIA_TTL = 30 * 60 * 1000;
const TF1_PENDING_PREFIX = "tubeSaveTf1Pending:";
const TF1_STATUS_PREFIX = "tubeSaveTf1Status:";
const ACTIVE_JOB_PREFIX = "clipFlowActiveJob:";
const CLIENT_ID_KEY = "clipFlowClientId";
const TF1_PENDING_TTL = 2 * 60 * 1000;
const JOB_POLL_INTERVAL = 700;
const QUEUED_JOB_POLL_INTERVAL = 1800;
const FORMAT_CACHE_KEY = "clipFlowFormatSummaries";
const FORMAT_CACHE_TTL = 2 * 60 * 1000;
const FORMAT_CACHE_LIMIT = 48;
const YOUTUBE_FORMAT_CACHE_KEY = "clipFlowYouTubeFormatSummaries";
const YOUTUBE_FORMAT_CACHE_TTL = 24 * 60 * 60 * 1000;
const YOUTUBE_TAB_PREFIX = "clipFlowYouTubeTab:";
const YOUTUBE_SESSION_KEY = "clipFlowYouTubeSessionUntil";
const YOUTUBE_SESSION_TTL = 15 * 60 * 1000;
let networkMediaWrites = Promise.resolve();
let formatCacheWrites = Promise.resolve();
let warmingYouTubeFormats = false;
const pendingFormatProbes = new Map();
const pendingFrameIoDownloads = new Set();
const tf1HlsRequests = new Set();
const activeJobPollers = new Map();
let clientIdentity;

function networkMediaKey(tabId) {
  return `${NETWORK_MEDIA_PREFIX}${tabId}`;
}

function tf1PendingKey(tabId) {
  return `${TF1_PENDING_PREFIX}${tabId}`;
}

function tf1StatusKey(tabId) {
  return `${TF1_STATUS_PREFIX}${tabId}`;
}

function activeJobKey(tabId, jobId) {
  return `${ACTIVE_JOB_PREFIX}${tabId}${jobId ? `:${jobId}` : ""}`;
}

async function rememberActiveJob(tabId, response, { language = "fr", sourceTitle = "", expectedHeight, quality }) {
  if (!Number.isInteger(tabId) || tabId < 0 || typeof response?.jobId !== "string") return;
  await browserApi.storage.local.set({
    [activeJobKey(tabId, response.jobId)]: {
      jobId: response.jobId,
      tabId,
      title: sourceTitle,
      expectedHeight,
      convertsMkv: quality === "4k-lossless" || quality === "4k-mkv",
      destinationLabel: response.destinationLabel || "Téléchargements",
      state: "queued",
      progress: 1,
      message: "Préparation…",
      language: interfaceLanguage(language),
      updatedAt: Date.now(),
    },
  });
  monitorActiveJob(tabId, response.jobId, language);
}

async function updateJobBadge(tabId, response) {
  const badgeText = response.state === "queued" ? "…" : response.state === "complete"
    ? "✓"
    : response.state === "error" ? "!" : response.state === "cancelled" ? ""
    : `${Math.max(1, Math.min(99, Number(response.progress) || 1))}%`;
  await browserApi.action.setBadgeText({ tabId, text: badgeText }).catch(() => {});
  await browserApi.action.setBadgeBackgroundColor({
    tabId,
    color: response.state === "complete" ? "#248a3d" : response.state === "error" ? "#d70015" : "#0a84ff",
  }).catch(() => {});
}

function stopActiveJobMonitor(jobId) {
  const current = activeJobPollers.get(jobId);
  if (current?.timer) clearTimeout(current.timer);
  activeJobPollers.delete(jobId);
}

function monitorActiveJob(tabId, jobId, language = "fr") {
  if (!Number.isInteger(tabId) || tabId < 0 || typeof jobId !== "string" || !jobId) return;
  stopActiveJobMonitor(jobId);
  const token = { jobId, timer: null };
  activeJobPollers.set(jobId, token);

  const poll = async () => {
    if (activeJobPollers.get(jobId) !== token) return;
    let delay = JOB_POLL_INTERVAL;
    try {
      const response = await sendNativeMessage({ action: "status", jobId, language: interfaceLanguage(language) });
      await rememberJobStatus(tabId, jobId, response);
      if (response.state === "queued") delay = QUEUED_JOB_POLL_INTERVAL;
      if (finishedJob(response)) {
        stopActiveJobMonitor(jobId);
        return;
      }
    } catch (_error) {
      // Le prochain passage reprend automatiquement après un redémarrage bref
      // du moteur local ou du service worker Manifest V3.
    }
    if (activeJobPollers.get(jobId) === token) {
      token.timer = setTimeout(poll, delay);
    }
  };
  poll();
}

function finishedJob(job) {
  return ["complete", "error", "cancelled"].includes(job.state);
}

async function rememberJobStatus(tabId, jobId, response) {
  const currentKey = activeJobKey(tabId, jobId);
  const legacyKey = activeJobKey(tabId);
  const stored = await browserApi.storage.local.get(currentKey);
  const original = stored[currentKey] || (await browserApi.storage.session.get(legacyKey))[legacyKey];
  if (original?.jobId !== jobId) return;
  await browserApi.storage.local.set({
    [currentKey]: {
      ...original, state: response.state, phase: response.phase,
      progress: response.progress, message: response.message, actualHeight: response.actualHeight, updatedAt: Date.now(),
    },
  });
  if (!stored[currentKey]) await browserApi.storage.session.remove(legacyKey);
  const active = (await jobEntries()).map(({ job }) => job).filter((job) => job.tabId === tabId);
  const badgeJob = active.find((job) => job.state === "running") || active.find((job) => job.state === "queued");
  await updateJobBadge(tabId, badgeJob || response);
}

function storedJobs(stored) {
  return Object.entries(stored).flatMap(([key, job]) => {
    if (!key.startsWith(ACTIVE_JOB_PREFIX) || typeof job?.jobId !== "string") return [];
    const tabId = Number(key.slice(ACTIVE_JOB_PREFIX.length).split(":")[0]);
    return Number.isInteger(tabId) && tabId >= 0 ? [{ key, job: { ...job, tabId } }] : [];
  });
}

async function resumeActiveJobMonitors() {
  for (const { job } of await jobEntries()) {
    if (!finishedJob(job)) monitorActiveJob(job.tabId, job.jobId, job.language);
  }
}

async function jobEntries() {
  const [legacy, current] = await Promise.all([
    browserApi.storage.session.get(null), browserApi.storage.local.get(null),
  ]);
  const entries = storedJobs({ ...legacy, ...current });
  return [...new Map(entries.map((entry) => [entry.job.jobId, entry])).values()];
}

function setTf1Status(tabId, state, message) {
  return browserApi.storage.session.set({
    [tf1StatusKey(tabId)]: { state, message, updatedAt: Date.now() },
  });
}

function responseHeader(headers, name) {
  return (headers || []).find((header) => header.name?.toLowerCase() === name)?.value || "";
}

function requestHeader(headers, name) {
  return (headers || []).find((header) => header.name?.toLowerCase() === name)?.value || "";
}

function hlsManifestHasDrm(manifest) {
  return String(manifest || "").split(/\r?\n/).some((line) => {
    if (!/^#EXT-X-(?:SESSION-)?KEY:/i.test(line)) return false;
    return /URI=["']?skd:\/\//i.test(line)
      || /KEYFORMAT=["']?(?:com\.apple\.streamingkeydelivery|com\.microsoft\.playready)/i.test(line)
      || /KEYFORMAT=["']?urn:uuid:(?:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed|9a04f079-9840-4286-ab92-e65be0885f95)/i.test(line);
  });
}

async function inspectHlsDrm(streamUrl) {
  const pending = [streamUrl];
  const visited = new Set();
  let checked = false;
  while (pending.length && visited.size < 4) {
    const currentUrl = pending.shift();
    if (!currentUrl || visited.has(currentUrl)) continue;
    visited.add(currentUrl);
    try {
      const response = await fetch(currentUrl, { cache: "no-store", credentials: "omit" });
      if (!response.ok) continue;
      const manifest = await response.text();
      checked = true;
      if (hlsManifestHasDrm(manifest)) return true;
      for (const rawLine of manifest.split(/\r?\n/)) {
        const line = rawLine.trim();
        if (!line || line.startsWith("#") || !/\.m3u8(?:$|[?#])/i.test(line)) continue;
        try { pending.push(new URL(line, currentUrl).href); } catch (_error) { /* manifeste invalide */ }
      }
    } catch (_error) {
      // yt-dlp effectuera la vérification si Chrome ne peut pas lire le manifeste.
    }
  }
  return checked ? false : null;
}

function dashManifestHasDrm(manifest) {
  const text = String(manifest || "");
  if (!/<(?:[\w.-]+:)?ContentProtection\b/i.test(text)) return false;
  return /schemeIdUri\s*=\s*["']urn:mpeg:dash:mp4protection:2011["']/i.test(text)
    || /schemeIdUri\s*=\s*["']urn:uuid:(?:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed|9a04f079-9840-4286-ab92-e65be0885f95|94ce86fb-07ff-4f43-adb8-93d2fa968ca2|e2719d58-a985-b3c9-781a-b030af78d30e)["']/i.test(text)
    || /<(?:[\w.-]+:)?pssh\b/i.test(text)
    || /<mspr:pro\b/i.test(text);
}

async function inspectDashDrm(streamUrl) {
  try {
    const response = await fetch(streamUrl, { cache: "no-store", credentials: "omit" });
    if (!response.ok) return null;
    return dashManifestHasDrm(await response.text());
  } catch (_error) {
    // yt-dlp effectuera la vérification si Chrome ne peut pas lire le manifeste.
    return null;
  }
}

function networkMediaKind(url, contentType) {
  let parsed;
  try { parsed = new URL(url); } catch (_error) { return ""; }
  const path = parsed.pathname.toLowerCase();
  const mime = String(contentType || "").toLowerCase();
  if (/\.(?:m4s|cmfv|cmfa|ts)(?:$|[?#])/i.test(url)
      || /(?:^|[/_.-])(?:segment|fragment|chunk|init)(?:[/_.-]|$)/i.test(path)) return "";
  if (/no[-_]?drm/i.test(url)) {
    // "nodrm" décrit justement un flux non chiffré ; ne pas le confondre avec un DRM.
  } else if (/(?:widevine|playready|fairplay|clearkey|license|licence)/i.test(url)) {
    return "";
  }
  if (/\.m3u8(?:$|[?#])/i.test(url) || /mpegurl/i.test(mime)) return "HLS";
  if (/\.mpd(?:$|[?#])/i.test(url) || /dash\+xml/i.test(mime)) return "DASH";
  if (/\.mp4(?:$|[?#])/i.test(url) || /^video\/mp4/i.test(mime)) return "MP4";
  if (/\.webm(?:$|[?#])/i.test(url) || /^video\/webm/i.test(mime)) return "WEBM";
  if (/\.mkv(?:$|[?#])/i.test(url) || /^video\/x-matroska/i.test(mime)) return "MKV";
  if (/^video\//i.test(mime)) return "VIDÉO";
  // TF1 masque parfois le manifeste derrière une URL sans extension. Cette URL
  // reste directement exploitable par yt-dlp et redirige vers le flux signé.
  if (parsed.hostname === "delivery.tf1.fr") return "VIDÉO";
  return "";
}

function storeNetworkMedia(tabId, item) {
  const key = networkMediaKey(tabId);
  const storedItem = { ...item, detectedAt: Date.now() };
  networkMediaWrites = networkMediaWrites.then(async () => {
    const stored = await browserApi.storage.session.get(key);
    const current = Array.isArray(stored[key]) ? stored[key] : [];
    const recent = current.filter((entry) => Date.now() - Number(entry.detectedAt || 0) < NETWORK_MEDIA_TTL);
    const withoutDuplicate = recent.filter((entry) => entry.url !== storedItem.url);
    await browserApi.storage.session.set({ [key]: [...withoutDuplicate, storedItem].slice(-20) });
  }).catch(() => {});
  return networkMediaWrites;
}

async function rememberNetworkMedia(details) {
  if (details.tabId < 0 || details.method !== "GET") return;
  const contentType = responseHeader(details.responseHeaders, "content-type");
  const kind = networkMediaKind(details.url, contentType);
  if (!kind) return;
  const manifestDrm = kind === "HLS"
    ? await inspectHlsDrm(details.url)
    : kind === "DASH"
      ? await inspectDashDrm(details.url)
      : null;
  await storeNetworkMedia(details.tabId, {
    url: details.url,
    label: "Vidéo détectée pendant la lecture",
    detail: manifestDrm === true
      ? `${new URL(details.url).hostname} · manifeste protégé par DRM`
      : `${new URL(details.url).hostname} · flux observé par ClipFlow`,
    kind,
    drmProtected: manifestDrm === true,
    pageFallback: false,
    priority: 125,
    playerKey: "",
    source: "network-monitor",
    mediaRole: "audio-video",
  });
}

async function requestTf1HlsVariant(details) {
  if (details.tabId < 0 || details.method !== "GET") return;
  const authorization = requestHeader(details.requestHeaders, "authorization");
  if (!authorization) {
    const pendingKey = tf1PendingKey(details.tabId);
    const stored = await browserApi.storage.session.get(pendingKey);
    if (stored[pendingKey]) {
      await setTf1Status(details.tabId, "error", "La session TF1 n’a pas fourni l’autorisation du flux HLS.");
    }
    return;
  }
  let url;
  try { url = new URL(details.url); } catch (_error) { return; }
  const mediaId = url.pathname.split("/").filter(Boolean).at(-1);
  if (!mediaId) return;
  const requestKey = `${details.tabId}:${mediaId}`;
  if (tf1HlsRequests.has(requestKey)) return;
  tf1HlsRequests.add(requestKey);
  url.searchParams.set("format", "hls");
  const headers = { Authorization: authorization };
  const requestId = requestHeader(details.requestHeaders, "x-request-id");
  if (requestId) headers["x-request-id"] = requestId;
  await setTf1Status(details.tabId, "requesting", "Recherche du flux HLS officiel TF1…");

  try {
    const response = await fetch(url.href, { headers, cache: "no-store", credentials: "omit" });
    if (!response.ok) throw new Error(`Réponse TF1 ${response.status}`);
    const payload = await response.json();
    const delivery = payload?.delivery || {};
    const rawUrl = delivery.url;
    const streamDescription = [
      rawUrl,
      delivery.streamId,
      delivery["stream-id"],
      payload?.media?.streamId,
      payload?.media?.["stream-id"],
    ].filter((value) => typeof value === "string").join(" ");
    const explicitlyClear = /no[-_]?drm/i.test(streamDescription);
    const drmFlag = (value) => value === true
      || (typeof value === "string" && /(?:widevine|playready|fairplay|drm)/i.test(value));
    const apiMarksDrm = !explicitlyClear && (
      drmFlag(payload?.media?.drm)
      || drmFlag(delivery.drm)
      || (Array.isArray(delivery.drms) && delivery.drms.length > 0)
    );
    if (typeof rawUrl !== "string") throw new Error("TF1 n’a pas fourni de flux HLS");
    const streamUrl = normalizedWebUrl(rawUrl);
    const manifestDrm = await inspectHlsDrm(streamUrl);
    await storeNetworkMedia(details.tabId, {
      url: streamUrl,
      label: payload?.media?.title || "Vidéo TF1",
      detail: manifestDrm === true
        ? "HLS officiel TF1 · protégé par DRM"
        : apiMarksDrm
          ? "HLS officiel TF1 · vérification du manifeste par yt-dlp"
          : "HLS officiel TF1 · audio et vidéo",
      kind: "HLS",
      drmProtected: manifestDrm === true,
      pageFallback: false,
      priority: 145,
      playerKey: "",
      source: "tf1-hls",
      mediaRole: "audio-video",
    });
    await setTf1Status(
      details.tabId,
      manifestDrm === true ? "protected" : "ready",
      manifestDrm === true
        ? "TF1 fournit uniquement un flux chiffré pour cette vidéo."
        : "Flux HLS officiel TF1 prêt.",
    );

    const pendingKey = tf1PendingKey(details.tabId);
    const stored = await browserApi.storage.session.get(pendingKey);
    const pending = stored[pendingKey];
    if (pending && Number(pending.expiresAt) > Date.now() && pending.nativeRequest) {
      await browserApi.storage.session.remove(pendingKey);
      if (manifestDrm === true) {
        await browserApi.action.setBadgeText({ tabId: details.tabId, text: "DRM" });
        await browserApi.action.setBadgeBackgroundColor({ tabId: details.tabId, color: "#7a2e0b" });
        return;
      }
      const response = await sendNativeMessage({
        ...pending.nativeRequest,
        url: streamUrl,
        referer: pending.pageUrl || pending.nativeRequest.referer || "",
      });
      await rememberActiveJob(details.tabId, response, pending.nativeRequest);
      await setTf1Status(
        details.tabId,
        "sent",
        pending.nativeRequest.language === "en" ? "Download sent to ClipFlow." : "Téléchargement envoyé à ClipFlow.",
      );
      await browserApi.action.setBadgeText({ tabId: details.tabId, text: "✓" });
      await browserApi.action.setBadgeBackgroundColor({ tabId: details.tabId, color: "#16803a" });
    }
  } catch (error) {
    await setTf1Status(details.tabId, "error", error.message || "Flux HLS TF1 indisponible.");
    await browserApi.action.setBadgeText({ tabId: details.tabId, text: "!" });
    await browserApi.action.setBadgeBackgroundColor({ tabId: details.tabId, color: "#b42318" });
  } finally {
    tf1HlsRequests.delete(requestKey);
  }
}

browserApi.webRequest.onBeforeSendHeaders.addListener(
  requestTf1HlsVariant,
  { urls: ["https://mediainfo.tf1.fr/mediainfocombo/*"], types: ["xmlhttprequest"] },
  isFirefox ? ["requestHeaders"] : ["requestHeaders", "extraHeaders"],
);

browserApi.webRequest.onHeadersReceived.addListener(
  rememberNetworkMedia,
  { urls: ["https://*.tf1.fr/*"], types: ["media", "xmlhttprequest", "other"] },
  ["responseHeaders"],
);

browserApi.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  if (changeInfo.status === "loading") browserApi.storage.session.remove(networkMediaKey(tabId));
  if (changeInfo.url && tab.active && !tab.incognito) void warmYouTubeFormats(tabId, changeInfo.url);
});

browserApi.tabs.onRemoved.addListener((tabId) => {
  browserApi.storage.session.remove([
    networkMediaKey(tabId), tf1PendingKey(tabId), tf1StatusKey(tabId), `${YOUTUBE_TAB_PREFIX}${tabId}`,
  ]);
});

function normalizedWebUrl(rawUrl, errorMessage = "Adresse de vidéo invalide.") {
  let url;
  try {
    url = new URL(rawUrl);
  } catch (_error) {
    throw new Error(errorMessage);
  }
  if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) {
    throw new Error(errorMessage);
  }
  const hostname = url.hostname.replace(/^\[|\]$/g, "").replace(/\.$/, "").toLowerCase();
  if (!hostname || hostname === "localhost" || hostname.endsWith(".localhost")) {
    throw new Error(errorMessage);
  }
  const ipv4 = hostname.match(/^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/);
  if (ipv4) {
    const octets = ipv4.slice(1).map(Number);
    const [a, b] = octets;
    const invalid = octets.some((part) => part > 255)
      || a === 0 || a === 10 || a === 127 || a >= 224
      || (a === 100 && b >= 64 && b <= 127)
      || (a === 169 && b === 254)
      || (a === 172 && b >= 16 && b <= 31)
      || (a === 192 && b === 168);
    if (invalid) throw new Error(errorMessage);
  } else if (hostname.includes(":")) {
    const compact = hostname.toLowerCase();
    if (compact === "::" || compact === "::1" || /^f[cd]/.test(compact) || /^fe[89ab]/.test(compact)) {
      throw new Error(errorMessage);
    }
  }
  url.hash = "";
  return url.href;
}

function interfaceLanguage(value) {
  return value === "en" ? "en" : "fr";
}

function backgroundText(language, key) {
  const messages = {
    fr: {
      engineUnavailable: "Le moteur ClipFlow est indisponible. Réinstallez l’application puis réessayez.",
      refused: "ClipFlow n’a pas accepté la demande.", requestRefused: "Demande refusée.", invalidTab: "Onglet invalide.",
      unknownAction: "Action inconnue.", invalidVideo: "Adresse de vidéo invalide.", invalidReferer: "Adresse de page d’origine invalide.",
      chooseFolder: "Choisissez d’abord un dossier de destination.",
      frameIoUnavailable: "Frame.io n’a pas fourni le lien de l’original. Vérifiez que ce fichier est téléchargeable et réessayez.",
    },
    en: {
      engineUnavailable: "The ClipFlow engine is unavailable. Reinstall the app and try again.",
      refused: "ClipFlow did not accept the request.", requestRefused: "Request denied.", invalidTab: "Invalid tab.",
      unknownAction: "Unknown action.", invalidVideo: "Invalid video address.", invalidReferer: "Invalid source page address.",
      chooseFolder: "Choose a destination folder first.",
      frameIoUnavailable: "Frame.io did not provide an original-file link. Check that this file is available for download and try again.",
    },
  };
  return messages[interfaceLanguage(language)][key];
}

function nativeClientId() {
  clientIdentity ||= (async () => {
    const stored = await browserApi.storage.local.get(CLIENT_ID_KEY);
    if (/^[a-f0-9]{32}$/.test(stored[CLIENT_ID_KEY] || "")) return stored[CLIENT_ID_KEY];
    const id = crypto.randomUUID().replaceAll("-", "");
    await browserApi.storage.local.set({ [CLIENT_ID_KEY]: id });
    return id;
  })().catch((error) => {
    clientIdentity = null;
    throw error;
  });
  return clientIdentity;
}

async function selectedChromeProfile() {
  const { tubeSaveSettings } = await browserApi.storage.local.get("tubeSaveSettings");
  return tubeSaveSettings?.chromeProfile || "";
}

async function sendNativeMessage(message) {
  let response;
  try {
    const clientId = await nativeClientId();
    response = await browserApi.runtime.sendNativeMessage(NATIVE_HOST, { ...message, clientId });
  } catch {
    throw new Error(backgroundText(message.language, "engineUnavailable"));
  }
  if (response?.ok !== true) {
    throw new Error(response?.error || backgroundText(message.language, "refused"));
  }
  return response;
}

function youtubeFormatId(rawUrl) {
  let url;
  try { url = new URL(rawUrl); } catch { return ""; }
  if (url.protocol !== "https:" || url.username || url.password) return "";
  let id;
  if (url.hostname === "youtu.be") {
    id = url.pathname.split("/")[1];
  } else if (url.hostname === "youtube.com" || url.hostname.endsWith(".youtube.com")) {
    id = url.pathname === "/watch" ? url.searchParams.get("v")
      : url.pathname.match(/^\/(?:shorts|live|embed)\/([\w-]+)\/?$/)?.[1];
  }
  return /^[\w-]{11}$/.test(id || "") ? id : "";
}

async function warmYouTubeFormats(tabId, url) {
  if (!youtubeFormatId(url) || warmingYouTubeFormats) return;
  const key = `${YOUTUBE_TAB_PREFIX}${tabId}`;
  try {
    const tab = await browserApi.storage.session.get(key);
    if (!tab[key] || warmingYouTubeFormats) return;
    warmingYouTubeFormats = true;
    try {
      await probeMediaFormats(url, "", tab[key], false, { warm: true });
    } finally {
      warmingYouTubeFormats = false;
    }
  } catch { /* The popup can retry even if the background check fails. */ }
}

async function readFormatCache(storage, storageKey) {
  const stored = await storage.get(storageKey).catch(() => ({}));
  const now = Date.now();
  const entries = stored[storageKey];
  return Array.isArray(entries) ? entries.filter((entry) => entry.expiresAt > now) : [];
}

async function probeMediaFormats(url, referer, language, refresh, { warm = false, incognito = false } = {}) {
  const videoId = referer ? "" : youtubeFormatId(url);
  const persistent = Boolean(videoId) && !incognito;
  const chromeProfile = persistent && !isFirefox ? await selectedChromeProfile() : "";
  const sessionKey = chromeProfile ? `${YOUTUBE_SESSION_KEY}:${chromeProfile}` : YOUTUBE_SESSION_KEY;
  const storageKey = persistent ? YOUTUBE_FORMAT_CACHE_KEY : FORMAT_CACHE_KEY;
  const storage = persistent ? browserApi.storage.local : browserApi.storage.session;
  const keyParts = persistent ? ["youtube", videoId] : [url, referer, incognito];
  if (chromeProfile) keyParts.push(chromeProfile);
  const bytes = new TextEncoder().encode(JSON.stringify(keyParts));
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  const key = Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
  // A prefetch without an authenticated session cannot replace an explicit request.
  const pending = pendingFormatProbes.get(key);
  if (pending && (warm || !pending.publicOnly)) return pending.promise;
  const entry = { publicOnly: warm, promise: null };
  const probe = (async () => {
    if (!refresh) {
      const cached = (await readFormatCache(storage, storageKey)).find((entry) => entry.key === key);
      if (cached) return cached.result;
    }
    const session = videoId && !incognito
      ? await browserApi.storage.session.get(sessionKey).catch(() => ({})) : {};
    const preferBrowserSession = session[sessionKey] > Date.now();
    entry.publicOnly = warm && !preferBrowserSession;
    const result = await sendNativeMessage({
      action: "probe_media_formats", url, referer, language,
      browser: entry.publicOnly || incognito ? undefined : (isFirefox ? "firefox" : "chrome"),
      preferBrowserSession,
      chromeProfile: entry.publicOnly ? "" : chromeProfile,
    });
    if (videoId && result.usedBrowserSession && !incognito) {
      await browserApi.storage.session.set({ [sessionKey]: Date.now() + YOUTUBE_SESSION_TTL }).catch(() => {});
    }
    if (result.standardAvailable === true || result.mkvHeight === 2160) {
      formatCacheWrites = formatCacheWrites.then(async () => {
        if (pendingFormatProbes.get(key) !== entry) return;
        const others = (await readFormatCache(storage, storageKey)).filter((entry) => entry.key !== key);
        const has4k = result.mkvHeight === 2160 || result.standardHeight >= 2160;
        const ttl = persistent && result.stableVideo ? (has4k ? YOUTUBE_FORMAT_CACHE_TTL : YOUTUBE_SESSION_TTL) : FORMAT_CACHE_TTL;
        const entries = [{ key, result, expiresAt: Date.now() + ttl }, ...others];
        await storage.set({ [storageKey]: entries.slice(0, FORMAT_CACHE_LIMIT) });
      }).catch(() => {});
      await formatCacheWrites;
    }
    return result;
  })().finally(() => {
    if (pendingFormatProbes.get(key) === entry) pendingFormatProbes.delete(key);
  });
  entry.promise = probe;
  pendingFormatProbes.set(key, entry);
  return probe;
}

async function findFrameIoOriginal(assetUrl) {
  const asset = new URL(assetUrl);
  const sameAsset = () => location.origin === asset.origin && location.pathname === asset.pathname
    && new URL(location.href).searchParams.get("version") === asset.searchParams.get("version");
  const trigger = document.querySelector('[data-testid="breadcrumb-asset-menu-trigger"]');
  if (location.origin !== "https://next.frame.io" || !sameAsset() || !trigger) return null;

  async function waitFor(getValue, timeout) {
    const deadline = Date.now() + timeout;
    do {
      if (!sameAsset()) return null;
      const value = getValue();
      if (value) return value;
      await new Promise((resolve) => setTimeout(resolve, 50));
    } while (Date.now() < deadline);
    return null;
  }

  if (trigger.getAttribute("aria-expanded") !== "true") {
    trigger.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
  }
  const menu = await waitFor(() => document.getElementById(trigger.getAttribute("aria-controls")), 1250);
  const download = Array.from(menu?.querySelectorAll('[role="menuitem"]') || []).find((item) => (
    item.getAttribute("aria-haspopup") === "menu"
    && !item.hasAttribute("disabled") && item.getAttribute("aria-disabled") !== "true"
    && /^(?:download|télécharger|téléchargement)$/i.test(item.textContent.trim())
  ));
  if (!download) return null;
  if (download.getAttribute("aria-expanded") !== "true") {
    download.dispatchEvent(new Event("touchstart", { bubbles: true, cancelable: true }));
  }
  const original = await waitFor(() => document.querySelector('[data-testid="Download original file"]'), 1250);
  if (!original || original.hasAttribute("disabled") || original.getAttribute("aria-disabled") === "true") return null;

  // The official download action gives the browser a temporary URL in a hidden iframe.
  // Hand that URL to ClipFlow before the iframe starts a duplicate browser transfer.
  const body = document.body;
  const originalAppend = body.appendChild;
  const ownAppend = Object.getOwnPropertyDescriptor(body, "appendChild");
  const storage = window.localStorage;
  const originalGetItem = Storage.prototype.getItem;
  let source = "";
  const existingDialogs = new Set(document.querySelectorAll('[role="dialog"], [role="alertdialog"]'));
  let confirmed = false;
  function captureDownload(node) {
    const frame = node instanceof DocumentFragment && node.childElementCount === 1 ? node.firstElementChild : null;
    if (frame instanceof HTMLIFrameElement && frame.style.display === "none" && sameAsset()) {
      const target = new URL(frame.src, location.href);
      if (target.origin === "https://assets.frame.io" && !target.username && !target.password
        && target.searchParams.has("response-content-disposition")
        && target.searchParams.has("Signature") && target.searchParams.has("Key-Pair-Id")) {
        source = target.href;
        return node;
      }
    }
    return originalAppend.call(this, node);
  }
  function browserTransferPreference(key) {
    if (this === storage && key === "downloadPreference") return '"browser"';
    return originalGetItem.call(this, key);
  }
  try {
    // Keep Frame.io's desktop transfer preference intact while this action uses its browser route.
    Storage.prototype.getItem = browserTransferPreference;
    body.appendChild = captureDownload;
    original.click();
    return await waitFor(() => {
      if (!source && !confirmed) {
        for (const dialog of document.querySelectorAll('[role="dialog"], [role="alertdialog"]')) {
          if (existingDialogs.has(dialog)) continue;
          const browserOption = Array.from(dialog.querySelectorAll('button, [role="button"]')).find((button) => (
            !button.hasAttribute("disabled") && button.getAttribute("aria-disabled") !== "true"
            && /^(?:download in browser|télécharger dans (?:le )?navigateur)$/i.test(button.textContent.trim())
          ));
          if (browserOption) {
            confirmed = true;
            browserOption.click();
            break;
          }
        }
      }
      return source;
    }, 15000);
  } finally {
    if (Storage.prototype.getItem === browserTransferPreference) Storage.prototype.getItem = originalGetItem;
    if (body.appendChild === captureDownload) {
      if (ownAppend) Object.defineProperty(body, "appendChild", ownAppend);
      else delete body.appendChild;
    }
  }
}

async function handleMessage(message, sender) {
  const language = interfaceLanguage(message?.language);
  if (sender.id !== browserApi.runtime.id || !message || typeof message !== "object") {
    throw new Error(backgroundText(language, "requestRefused"));
  }

  if (message.type === "get_network_media") {
    const tabId = Number(message.tabId);
    if (!Number.isInteger(tabId) || tabId < 0) throw new Error(backgroundText(language, "invalidTab"));
    await networkMediaWrites;
    const key = networkMediaKey(tabId);
    const statusKey = tf1StatusKey(tabId);
    const stored = await browserApi.storage.session.get([key, statusKey]);
    const media = (Array.isArray(stored[key]) ? stored[key] : [])
      .filter((entry) => Date.now() - Number(entry.detectedAt || 0) < NETWORK_MEDIA_TTL);
    return { ok: true, media, tf1Status: stored[statusKey] || null };
  }
  if (message.type === "choose_folder") {
    return sendNativeMessage({ action: "choose_folder", language });
  }
  if (message.type === "check_update") {
    return sendNativeMessage({ action: "check_update", language });
  }
  if (message.type === "windows_update_status") {
    return sendNativeMessage({ action: "windows_update_status", language });
  }
  if (["sync_bridge_destination", "check_bridge_update", "install_bridge_update"].includes(message.type)) {
    const { tubeSaveSettings } = await browserApi.storage.local.get("tubeSaveSettings");
    const browser = isFirefox ? "firefox" : "chrome";
    if (message.type === "sync_bridge_destination") {
      return sendNativeMessage({ action: message.type, destination: tubeSaveSettings?.destination, browser, language });
    }
    if (tubeSaveSettings?.destination !== "premiere") return { ok: true };
    return sendNativeMessage({ action: message.type, version: message.version, browser, language });
  }
  if (message.type === "install_update") {
    const response = await sendNativeMessage({
      action: "install_update",
      release: Number(message.release),
      releaseTag: typeof message.releaseTag === "string" ? message.releaseTag.slice(0, 32) : "",
      archiveAssetId: Number(message.archiveAssetId),
      checksumAssetId: Number(message.checksumAssetId),
      browser: isFirefox ? "firefox" : "chrome",
      language,
    });
    if (response.pending) {
      await browserApi.storage.local.set({ clipFlowWindowsUpdate: response.version });
    }
    return response;
  }
  if (message.type === "get_active_jobs") {
    const tabId = Number(message.tabId);
    if (!Number.isInteger(tabId) || tabId < 0) throw new Error(backgroundText(language, "invalidTab"));
    const entries = await jobEntries();
    const cutoff = Date.now() - 24 * 60 * 60 * 1000;
    const stale = entries.filter(({ job }) => finishedJob(job) && job.updatedAt < cutoff);
    for (const storage of [browserApi.storage.session, browserApi.storage.local]) {
      if (stale.length) await storage.remove(stale.map(({ key }) => key));
    }
    const jobs = entries.map(({ job }) => job).filter((job) => !finishedJob(job))
      .sort((first, second) => Number(first.state === "queued") - Number(second.state === "queued")
        || first.jobId.localeCompare(second.jobId));
    const recent = entries.map(({ job }) => job)
      .filter((job) => finishedJob(job) && job.tabId === tabId && job.updatedAt >= cutoff)
      .sort((first, second) => second.updatedAt - first.updatedAt)[0];
    if (recent && recent.state !== "cancelled" && (!jobs.length || recent.actualHeight)) jobs.push(recent);
    return { ok: true, jobs };
  }
  if (message.type === "download_status" || message.type === "cancel_download") {
    const tabId = Number(message.tabId);
    if (!Number.isInteger(tabId) || tabId < 0) throw new Error(backgroundText(language, "invalidTab"));
    const entries = await jobEntries();
    const belongsToTab = entries.some(({ job }) => job.jobId === message.jobId && job.tabId === tabId);
    if (message.type === "cancel_download") {
      if (!belongsToTab) return { ok: true, requested: false };
      return sendNativeMessage({ action: "cancel", jobId: message.jobId, language });
    }
    if (!belongsToTab) throw new Error(backgroundText(language, "requestRefused"));
    return sendNativeMessage({ action: "status", jobId: message.jobId, language });
  }
  if (message.type === "probe_media_formats") {
    const url = normalizedWebUrl(message.url, backgroundText(language, "invalidVideo"));
    const referer = message.referer
      ? normalizedWebUrl(message.referer, backgroundText(language, "invalidReferer"))
      : "";
    const tabId = message.tabId;
    const incognito = message.incognito === true;
    if (!referer && youtubeFormatId(url) && Number.isInteger(tabId) && !incognito) {
      void browserApi.storage.session.set({ [`${YOUTUBE_TAB_PREFIX}${tabId}`]: language }).catch(() => {});
    }
    return probeMediaFormats(url, referer, language, message.refresh === true, { incognito });
  }
  if (message.type !== "download") {
    throw new Error(backgroundText(language, "unknownAction"));
  }

  const url = normalizedWebUrl(message.url, backgroundText(language, "invalidVideo"));
  const referer = message.referer
    ? normalizedWebUrl(message.referer, backgroundText(language, "invalidReferer"))
    : "";
  const requestedQuality = QUALITY_KEYS.has(message.quality) ? message.quality : "best";
  const quality = ["audio", "4k-mkv", "4k-lossless", "hd"].includes(requestedQuality) ? requestedQuality : "best";
  const destination = DESTINATION_KEYS.has(message.destination)
    ? message.destination
    : "downloads";
  const destinationPath = destination === "custom" && typeof message.destinationPath === "string"
    ? message.destinationPath.slice(0, 4096)
    : "";
  const sourceTitle = typeof message.sourceTitle === "string"
    ? message.sourceTitle.replace(/[\u0000-\u001f\u007f]/g, " ").trim().slice(0, 300)
    : "";
  if (destination === "custom" && !destinationPath) {
    throw new Error(backgroundText(language, "chooseFolder"));
  }

  const nativeRequest = {
    action: "download",
    browser: isFirefox ? "firefox" : "chrome",
    chromeProfile: isFirefox ? "" : await selectedChromeProfile(),
    url,
    quality,
    expectedHeight: quality !== "audio" && Number.isInteger(message.expectedHeight)
      && message.expectedHeight > 0 && message.expectedHeight <= 16384 ? message.expectedHeight : 0,
    completionSound: message.completionSound !== false,
    destination,
    destinationPath,
    settingsVersion: message.settingsVersion === SETTINGS_VERSION ? SETTINGS_VERSION : 0,
    language,
  };
  if (referer) nativeRequest.referer = referer;
  if (sourceTitle) nativeRequest.sourceTitle = sourceTitle;

  const tabId = Number(message.tabId);
  if (message.frameIoOriginal === true) {
    const asset = new URL(url);
    const error = backgroundText(language, "frameIoUnavailable");
    if (!Number.isInteger(tabId) || tabId < 0 || asset.origin !== "https://next.frame.io"
      || !/^\/project\/[^/]+\/view\/[^/]+/.test(asset.pathname) || pendingFrameIoDownloads.has(tabId)) throw new Error(error);
    pendingFrameIoDownloads.add(tabId);
    try {
      const [injection] = await browserApi.scripting.executeScript({
        target: { tabId },
        world: "MAIN",
        func: findFrameIoOriginal,
        args: [url],
      });
      const resolved = normalizedWebUrl(injection?.result, error);
      if (new URL(resolved).origin !== "https://assets.frame.io") throw new Error(error);
      nativeRequest.url = resolved;
      nativeRequest.referer = url;
      nativeRequest.quality = quality === "audio" ? "audio" : "original";
      const response = await sendNativeMessage(nativeRequest);
      await rememberActiveJob(tabId, response, nativeRequest);
      return response;
    } finally {
      pendingFrameIoDownloads.delete(tabId);
    }
  }
  let refererUrl;
  try { refererUrl = referer ? new URL(referer) : null; } catch (_error) { refererUrl = null; }
  const isTf1Page = refererUrl && /(^|\.)tf1\.fr$/i.test(refererUrl.hostname);
  const isTf1Dash = isTf1Page && /(?:\.mpd(?:$|[?#])|vod-das\.|\.ism\/)/i.test(url);
  if (!["4k-mkv", "4k-lossless"].includes(quality) && isTf1Dash && Number.isInteger(tabId) && tabId >= 0) {
    await browserApi.storage.session.set({
      [tf1PendingKey(tabId)]: {
        nativeRequest,
        pageUrl: referer,
        expiresAt: Date.now() + TF1_PENDING_TTL,
      },
    });
    await setTf1Status(
      tabId,
      "reloading",
      language === "en" ? "Automatically reloading to obtain the TF1 HLS stream…" : "Recharge automatique pour obtenir le flux HLS TF1…",
    );
    await browserApi.action.setBadgeText({ tabId, text: "…" });
    await browserApi.action.setBadgeBackgroundColor({ tabId, color: "#1367d1" });
    await browserApi.tabs.reload(tabId);
    return {
      ok: true,
      preparing: true,
      destinationLabel: language === "en" ? "ClipFlow after TF1 preparation" : "ClipFlow après la préparation TF1",
    };
  }
  const response = await sendNativeMessage(nativeRequest);
  await rememberActiveJob(tabId, response, nativeRequest);
  return response;
}

browserApi.runtime.onMessage.addListener((message, sender, sendResponse) => {
  handleMessage(message, sender)
    .then((response) => sendResponse(response))
    .catch((error) => sendResponse({ ok: false, error: error.message }));
  return true;
});

resumeActiveJobMonitors();
