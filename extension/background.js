// LmLink — lecteur de messages de l'extension.
// Reçoit l'URL du flux détectée (content script ou popup) et la transmet
// au serveur local de l'application (http://127.0.0.1:8765/download).

const SERVER = "http://127.0.0.1:8765";

function doDownload(url, kind, referer) {
  return fetch(`${SERVER}/download`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url, kind: kind || "page", referer: referer || "" }),
  })
    .then((r) => r.json())
    .then((data) => ({ ok: true, data }))
    .catch((err) => ({ ok: false, error: String(err) }));
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  // Téléchargement direct (bouton flottant ou popup avec URL collée).
  if (message && message.type === "download") {
    const u = String(message.url || "").trim();
    if (!/^https?:/i.test(u)) {
      sendResponse({ ok: false, data: { ok: false, error: "URL invalide : " + u } });
      return false;
    }
    doDownload(u, message.kind, message.referer).then(sendResponse);
    return true; // réponse asynchrone
  }

  // Bouton « Télécharger la vidéo de cette page » :
  // envoie directement l'URL de la page active (= le lien de partage de la
  // vidéo), sans passer par la détection du content script. fiable à 100 %.
  if (message && message.type === "detect-page") {
    chrome.tabs.query({ active: true, currentWindow: true }, ([tab]) => {
      if (!tab || !tab.id) {
        sendResponse({ ok: false, data: { ok: false, error: "aucun onglet actif" } });
        return;
      }
      const pageUrl = String(tab.url || "").trim();
      if (!/^https?:/i.test(pageUrl)) {
        sendResponse({ ok: false, data: { ok: false, error: "page sans URL (chrome://)" } });
        return;
      }
      doDownload(pageUrl, "page", pageUrl).then(sendResponse);
    });
    return true; // réponse asynchrone
  }

  if (message && message.type === "ping") {
    fetch(`${SERVER}/ping`)
      .then((r) => r.json())
      .then((data) => sendResponse({ ok: true, data }))
      .catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }
  return false;
});