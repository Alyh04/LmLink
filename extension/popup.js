// LmLink — logique du panneau d'action de l'extension.

const statusEl = document.getElementById("status");
const urlEl = document.getElementById("url");
const goBtn = document.getElementById("go");
const pageBtn = document.getElementById("page");

function setStatus(text, ok) {
  statusEl.textContent = text;
  statusEl.className = ok ? "ok" : "err";
}

function sendDownload(payload) {
  goBtn.disabled = true;
  pageBtn.disabled = true;
  chrome.runtime.sendMessage({ type: "download", ...payload }, (resp) => {
    goBtn.disabled = false;
    pageBtn.disabled = false;
    if (resp && resp.ok && resp.data && resp.data.ok) {
      setStatus("Téléchargement lancé ✓", true);
      urlEl.value = "";
    } else {
      setStatus("Erreur : " + (resp && resp.data ? resp.data.error : "serveur injoignable"), false);
    }
  });
}

// Vérifie que le serveur local de l'application est joignable.
chrome.runtime.sendMessage({ type: "ping" }, (resp) => {
  if (resp && resp.ok) {
    setStatus("Serveur local : actif ✓", true);
    goBtn.disabled = false;
    pageBtn.disabled = false;
  } else {
    setStatus("Application LmLink fermée. Lancez-la d'abord.", false);
    goBtn.disabled = true;
    pageBtn.disabled = true;
  }
});

// Télécharge la vidéo détectée sur la page active.
pageBtn.addEventListener("click", () => {
  setStatus("Détection de la vidéo…", true);
  chrome.runtime.sendMessage({ type: "detect-page" }, (resp) => {
    if (resp && resp.ok && resp.data && resp.data.ok) {
      setStatus("Téléchargement lancé ✓", true);
    } else {
      const err = resp && resp.data ? resp.data.error : (resp && resp.error) || "aucune vidéo";
      setStatus("Erreur : " + err, false);
    }
  });
});

// Télécharge une URL collée.
goBtn.addEventListener("click", () => {
  const url = urlEl.value.trim();
  if (!url) {
    setStatus("Collez une URL.", false);
    return;
  }
  setStatus("Téléchargement en cours…", true);
  sendDownload({
    url,
    kind: /\.m3u8/i.test(url) ? "m3u8" : "page",
    referer: "",
  });
});
