// LmLink — content script.
//
// Détecte le flux vidéo (m3u8) de la page courante, y compris ceux qui
// apparaissent pendant la lecture (interception de fetch / XMLHttpRequest),
// puis injecte un bouton flottant « Télécharger ». Un clic sur ce bouton
// envoie l'URL du flux à l'extension -> serveur local de l'application.
//
// Exécuté dans toutes les frames (all_frames=true) afin de couvrir les
// players hébergés dans une iframe.

(() => {
  if (window.__lmLinkInjected) return;
  window.__lmLinkInjected = true;

  const m3u8Urls = new Set();
  const mediaUrls = new Set();
  let hasVideo = false;

  // 1) Récupère les m3u8 et médias déjà présents dans le DOM / performance.
  function scanDom() {
    try {
      performance.getEntriesByType("resource").forEach((e) => {
        if (/\.m3u8/i.test(e.name)) m3u8Urls.add(e.name);
        else if (/\.(mp4|webm|m4v|mov)(\?|$)/i.test(e.name)) mediaUrls.add(e.name);
      });
    } catch (e) {}
    document.querySelectorAll("video").forEach((v) => {
      hasVideo = true;
      try {
        if (v.currentSrc && /\.m3u8/i.test(v.currentSrc)) m3u8Urls.add(v.currentSrc);
        else if (v.currentSrc) mediaUrls.add(v.currentSrc);
      } catch (e) {}
      v.querySelectorAll("source").forEach((s) => {
        try {
          if (s.src && /\.m3u8/i.test(s.src)) m3u8Urls.add(s.src);
          else if (s.src) mediaUrls.add(s.src);
        } catch (e) {}
      });
    });
    // Si un flux m3u8 encore jamais envoyé est présent, on réarme le hover :
    // il pourra télécharger ce NOUVEAU lien.
    if (m3u8Urls.size) {
      for (const u of m3u8Urls) {
        if (!sentTargets.has(u)) { armHover(); break; }
      }
    }
  }

  // 2) Intercepte les fetch contenant un .m3u8.
  const origFetch = window.fetch;
  if (origFetch) {
    window.fetch = function (...args) {
      let url = null;
      try {
        url = typeof args[0] === "string" ? args[0] : args[0] && args[0].url;
      } catch (e) {}
      if (url && /\.m3u8/i.test(url)) m3u8Urls.add(url);
      return origFetch.apply(this, args);
    };
  }

  // 3) Intercepte les requêtes XMLHttpRequest contenant un .m3u8.
  const origOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url, ...rest) {
    try {
      if (/\.m3u8/i.test(String(url))) m3u8Urls.add(String(url));
    } catch (e) {}
    return origOpen.call(this, method, url, ...rest);
  };

  // 4) Choisit « la meilleure » cible de téléchargement.
  //    - Si un flux .m3u8 est trouvé -> on l'envoie en direct (meilleure qualité).
  //    - Sinon, si une vidéo est présente sur la page -> on envoie l'URL de la
  //      page : l'application (yt-dlp) sait extraire la vidéo pour YouTube et
  //      la plupart des sites.
  //    - Le referer est transmis pour les flux protégés.
  function pickBest() {
    if (m3u8Urls.size) {
      const urls = [...m3u8Urls];
      const master = urls.filter((u) => /master|index/i.test(u));
      const cand = master.length ? master : urls;
      return { url: cand.slice().sort((a, b) => b.length - a.length)[0], kind: "m3u8" };
    }
    if (hasVideo || mediaUrls.size) {
      return { url: location.href, kind: "page" };
    }
    return null;
  }

  // 5) Envoi d'un téléchargement vers l'application + retour visuel (toast).
  let toastTimer = null;
  function showToast(msg, ok) {
    if (!document.body) return;
    let t = document.getElementById("lmlink-toast");
    if (!t) {
      t = document.createElement("div");
      t.id = "lmlink-toast";
      t.style.cssText = [
        "position:fixed",
        "bottom:96px",
        "right:24px",
        "z-index:2147483647",
        "padding:10px 14px",
        "border-radius:6px",
        "color:#fff",
        "font:600 13px Arial,sans-serif",
        "box-shadow:0 4px 14px rgba(0,0,0,.4)",
        "transition:opacity .25s",
      ].join(";");
      document.body.appendChild(t);
    }
    t.style.background = ok ? "#2e7d32" : "#c62828";
    t.textContent = msg;
    t.style.opacity = "1";
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.style.opacity = "0"; }, 2500);
  }

  function sendDownload(target, onResult) {
    if (!target) {
      showToast("Aucune vidéo détectée", false);
      if (onResult) onResult(false);
      return;
    }
    const u = target.url || "";
    if (!/^https?:/i.test(u)) {
      showToast("URL invalide détectée", false);
      if (onResult) onResult(false);
      return;
    }
    try {
      chrome.runtime.sendMessage(
        { type: "download", url: u, kind: target.kind, referer: location.href },
        (resp) => {
          if (resp && resp.ok) {
            showToast("Téléchargement lancé ✓", true);
          } else {
            showToast("Erreur serveur — app fermée ?", false);
          }
          if (onResult) onResult(resp && resp.ok);
        }
      );
    } catch (e) {
      showToast("App LmLink fermée ?", false);
      if (onResult) onResult(false);
    }
  }

  // 6) Hover-audit : dès que le curseur survole une vidéo, on télécharge direct.
  //    Une seule fois par lien : après déclenchement, le hover ne renvoie plus
  //    tant qu'un NOUVEAU lien n'est pas détecté (autre page ou autre flux m3u8).
  let hoverArmed = true;
  const sentTargets = new Set(); // liens déjà transmis à l'application

  function armHover() { hoverArmed = true; }

  function isOverVideo(e) {
    let t = e.target;
    while (t && t !== document && t.nodeType === 1) {
      if (t.tagName === "VIDEO") return true;
      t = t.parentNode;
    }
    return false;
  }

  document.addEventListener(
    "mouseover",
    (e) => {
      if (!hoverArmed) return;
      if (!isOverVideo(e)) return;
      const target = pickBest();
      if (!target) return;
      if (sentTargets.has(target.url)) return; // déjà téléchargé, on ne relance pas
      // On ne transmet que si le flux est déjà là (m3u8 détecté) ou une vidéo.
      hoverArmed = false;
      sentTargets.add(target.url);
      sendDownload(target, () => { /* hover reste désarmé pour ce lien */ });
    },
    true
  );

  // Réarme le hover quand l'URL de la page change (navigation classique ou SPA).
  let lastUrl = location.href;
  setInterval(() => {
    if (location.href !== lastUrl) {
      lastUrl = location.href;
      armHover();
      scanDom();
    }
  }, 800);
  const patchHistory = (type) => {
    const orig = history[type];
    return function (...args) {
      const r = orig.apply(this, args);
      lastUrl = location.href;
      window.dispatchEvent(new Event("lmlink-nav"));
      return r;
    };
  };
  history.pushState = patchHistory("pushState");
  history.replaceState = patchHistory("replaceState");
  window.addEventListener("popstate", () => { lastUrl = location.href; armHover(); });
  window.addEventListener("lmlink-nav", () => { armHover(); scanDom(); });

  // 7) Bouton flottant (fallback) une fois qu'il y a une vidéo.
  let button = null;
  function ensureButton() {
    if (button || !document.body) return;
    if (!hasVideo && !document.querySelector("video") && m3u8Urls.size === 0 && mediaUrls.size === 0) return;

    button = document.createElement("div");
    button.id = "lmlink-download-btn";
    button.title = "Télécharger la vidéo (LmLink)";
    button.textContent = "⬇";
    button.style.cssText = [
      "position:fixed",
      "bottom:24px",
      "right:24px",
      "z-index:2147483647",
      "width:58px",
      "height:58px",
      "border-radius:50%",
      "background:#e53935",
      "color:#fff",
      "font-size:26px",
      "line-height:54px",
      "text-align:center",
      "cursor:pointer",
      "box-shadow:0 4px 14px rgba(0,0,0,.35)",
      "font-family:Arial, sans-serif",
      "user-select:none",
    ].join(";");

    button.addEventListener("click", () => {
      button.textContent = "…";
      sendDownload(pickBest(), () => {
        button.textContent = "⬇";
        hoverArmed = true;
      });
    });

    document.body.appendChild(button);
  }

  // 8) Observations continues.
  scanDom();
  setInterval(() => {
    scanDom();
    ensureButton();
  }, 1500);

  const observer = new MutationObserver(ensureButton);
  observer.observe(document.documentElement, { childList: true, subtree: true });

  // Demande de la popup/du background : renvoie la meilleure cible vidéo.
  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg && msg.type === "detect") {
      const target = pickBest();
      sendResponse({ target, referer: location.href });
    }
  });
})();
