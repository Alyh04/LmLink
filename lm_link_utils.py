"""Fonctions utilitaires partagées par les modules de LmLink.

Ce module centralise le code dupliqué (détection ffmpeg, assainissement des
noms de fichiers, sélection de flux m3u8, parsing de progression, DNS DoH,
constantes HTTP, détection de site de streaming) afin de réduire la duplication
sans changer le comportement de l'application.
"""

import json
import os
import re
import shutil
import socket
from urllib.request import Request, urlopen

# User-Agent Chromium partagé par tous les modules.
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Cibles d'impersonation et runtimes JS essayés dans l'ordre par l'extracteur.
IMPERSONATE_TARGETS = ("chrome-110", "edge-101", "chrome-131", "chrome-133", "chrome-136")
JS_RUNTIMES = (r"C:\Users\Adminko\.deno\bin\deno.exe", "deno", "node")


def ytdlp_base_opts(out_dir=None, referer=None, ffmpeg=None, retries=3,
                    fragment_retries=None, quiet=False, no_warnings=False):
    """Options yt-dlp communes à tous les points d'entrée (GUI, CLI, HLS)."""
    opts = {
        "outtmpl": os.path.join(out_dir, "%(title)s.%(ext)s") if out_dir else "%(title)s.%(ext)s",
        "merge_output_format": "mp4",
        "noplaylist": True,
        "http_headers": {
            "User-Agent": USER_AGENT,
            "Referer": referer or "https://www.google.com/",
        },
        "socket_timeout": 30,
        "retries": retries,
        "quiet": quiet,
        "no_warnings": no_warnings,
        "ignoreerrors": False,
    }
    if fragment_retries is not None:
        opts["fragment_retries"] = fragment_retries
    if ffmpeg:
        opts["ffmpeg_location"] = ffmpeg
    return opts


def _supported_impersonate_targets():
    """Cibles réellement disponibles (curl_cffi) selon la version de yt-dlp."""
    try:
        from yt_dlp.networking.impersonate import ImpersonateRequestHandler
        targets = []
        for handler in ImpersonateRequestHandler.__subclasses__():
            targets.extend(getattr(handler, "supported_targets", ()) or ())
        return targets
    except Exception:
        return []


def apply_impersonation(opts, targets=IMPERSONATE_TARGETS):
    """Active l'impersonation seulement si la cible est réellement disponible.

    yt-dlp stocke ses cibles en minuscules (`chrome-133`). Une cible écrite
    `Chrome-133` est acceptée par `from_str()` mais rejetée ensuite par
    `YoutubeDL` ("target not available") : on normalise donc la casse et on
    vérifie la liste fournie par le handler curl_cffi.
    """
    try:
        from yt_dlp.networking.impersonate import ImpersonateTarget
    except Exception:
        opts.pop("impersonate", None)
        return opts

    supported = _supported_impersonate_targets()
    if not supported:
        # Handler absent (curl_cffi non installé) : ne pas poser d'option,
        # sinon YoutubeDL lève une YoutubeDLError à la construction.
        opts.pop("impersonate", None)
        return opts

    for name in targets:
        try:
            target = ImpersonateTarget.from_str(str(name).lower())
        except Exception:
            continue
        if any(target in available for available in supported):
            opts["impersonate"] = target
            return opts
    opts.pop("impersonate", None)
    return opts


def detect_js_runtime(url, include_bun=False):
    """Renvoie un runtime JS utilisable pour YouTube, sinon None."""
    if "youtube.com" not in url and "youtu.be" not in url:
        return None
    candidates = list(JS_RUNTIMES) + (["bun"] if include_bun else [])
    for exe in candidates:
        found = exe if os.path.isfile(exe) else shutil.which(exe)
        if found:
            return found
    return None


def find_ffmpeg():
    """Localise l'exécutable ffmpeg (PATH puis imageio-ffmpeg en repli)."""
    f = shutil.which("ffmpeg")
    if f:
        return f
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def safe_name(name):
    """Assainit un titre pour en faire un nom de fichier valide."""
    name = (name or "").strip() or "stream"
    name = "".join(c for c in name if c not in '<>:"/\\|?*')
    return (name or "stream")[:120]


# Patterns de saison/épisode repérés dans les titres de séries.
# Priorité : SxxEyy > 1x05 > "saison/season x épisode/ep y".
__SE_PATTERNS = [
    re.compile(r"\bS(\d{1,2})\s*E(\d{1,3})\b", re.IGNORECASE),
    re.compile(r"\b(\d{1,2})x(\d{1,3})\b", re.IGNORECASE),
    re.compile(r"\b(?:saison|season)\s*(\d{1,2})\s*[-:.]?\s*(?:épisode|episode|ep)\s*[-:.]?\s*(\d{1,3})\b", re.IGNORECASE),
]


def parse_season_episode(title):
    """Extrait (saison, épisode) d'un titre de série, sinon None.

    Exemples reconnus : "S06E03", "S6E3", "saison 6 - épisode 3",
    "season 1 episode 5", "1x05", "S01E05".
    """
    m = _find_series_match(title)
    if not m:
        return None
    season, episode = int(m.group(1)), int(m.group(2))
    if season <= 0 or episode <= 0:
        return None
    return season, episode


def _find_series_match(title):
    if not title:
        return None
    for pat in __SE_PATTERNS:
        m = pat.search(title)
        if m:
            return m
    return None


def reformat_series_title(title):
    """Renomme un titre pour y inclure la saison et l'épisode.

    Retourne "Titre - S01E05" si une saison/épisode est identifiée,
    sinon le titre original inchangé.
    """
    m = _find_series_match(title)
    if not m:
        return title or ""
    season, episode = int(m.group(1)), int(m.group(2))
    cleaned = (title[:m.start()] + title[m.end():])
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = cleaned.strip().strip("-._ ").strip()
    if not cleaned:
        cleaned = "video"
    return "{0} - S{1:02d}E{2:02d}".format(cleaned, season, episode)


def is_streaming_site(url):
    """Vrai si l'URL correspond à un site de streaming connu."""
    return any(
        d in url for d in ["french-stream", "vidzy", "uqload", "voe", "netu", "streaming"]
    )


def pick_m3u8(urls):
    """Choisit la meilleure URL m3u8 : master avant index, puis la plus longue.

    Les URL `index-v1-a1.m3u8` sont souvent des pistes audio : les préférer
    à un `master.m3u8` ferait télécharger uniquement le son.
    """
    unique = [u for u in dict.fromkeys(urls or []) if u]
    if not unique:
        return None
    for keyword in ("master", "index"):
        cand = [u for u in unique if keyword in u.lower()]
        if cand:
            return max(cand, key=len)
    return max(unique, key=len)


# ---------------------------------------------------------------------------
# Choix vidéo / audio et qualité
# ---------------------------------------------------------------------------
QUALITY_BEST = "Meilleure disponible"
QUALITY_CHOICES = (QUALITY_BEST, "2160p", "1080p", "720p", "480p", "360p",
                   "240p", "144p")


def normalize_mode(value):
    """Normalise le mode demandé en 'video' ou 'audio'."""
    text = str(value or "").lower()
    if "audio" in text or "mp3" in text:
        return "audio"
    return "video"


def height_from_quality(value):
    """Extrait la hauteur d'une qualité ('1080p', '240', ...) sinon None."""
    match = re.search(r"(\d{3,4})\s*p?", str(value or ""), re.IGNORECASE)
    if not match:
        return None
    height = int(match.group(1))
    return height if 100 <= height <= 4320 else None


def ytdlp_format(mode="video", quality=QUALITY_BEST):
    """Sélecteur de format yt-dlp correspondant au mode et à la qualité."""
    if normalize_mode(mode) == "audio":
        return "bestaudio/best"
    height = height_from_quality(quality)
    if not height:
        return "bestvideo+bestaudio/best"
    return "bestvideo[height<={0}]+bestaudio/best[height<={0}]/best".format(height)


def audio_quality(bitrate="192k"):
    """Convertit '192k' en valeur acceptée par yt-dlp ('192K')."""
    digits = re.sub(r"\D", "", str(bitrate or ""))
    return (digits or "192") + "K"


def audio_postprocessor(bitrate="192k"):
    """Post-processeur yt-dlp pour ne garder que l'audio en MP3."""
    return {
        "key": "FFmpegExtractAudio",
        "preferredcodec": "mp3",
        "preferredquality": re.sub(r"\D", "", str(bitrate or "")) or "192",
    }


def hls_resolutions(master_url, referer=None, timeout=10):
    """Renvoie les hauteurs annoncées par un master.m3u8 (triées décroissant)."""
    if not master_url:
        return []
    req = Request(master_url, headers={
        "User-Agent": USER_AGENT,
        "Referer": referer or "https://www.google.com/",
    })
    try:
        with urlopen(req, timeout=timeout) as response:
            text = response.read().decode("utf-8", "replace")
    except Exception:
        return []

    heights = set()
    attrs = None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("#EXT-X-STREAM-INF:"):
            attrs = line.split(":", 1)[1]
            continue
        if line.startswith("#") or not line:
            continue
        if attrs:
            match = re.search(r"RESOLUTION=\d+x(\d+)", attrs, re.IGNORECASE)
            if match:
                heights.add(int(match.group(1)))
            attrs = None
    return sorted(heights, reverse=True)


def parse_progress_line(line):
    """Parse '12.3%|1.2MiB/s|00:05|...' -> (pct, speed, eta) ou None."""
    parts = line.split("|")
    if len(parts) < 3:
        return None
    pct_s = parts[0].strip().rstrip("%") or "0"
    try:
        pct = float(pct_s)
    except Exception:
        pct = 0.0
    speed = parts[1].strip()
    eta = parts[2].strip()
    return pct, speed, eta


# ---------------------------------------------------------------------------
# Résolution DNS alternative (DoH) — contournement de blocage FAI.
# ---------------------------------------------------------------------------
def doh_resolve(hostname):
    """Résout un hôte via DNS over HTTPS (Cloudflare puis Google)."""
    try:
        url = "https://cloudflare-dns.com/dns-query?name=" + hostname + "&type=A&type=AAAA"
        data = json.loads(urlopen(url, timeout=15).read().decode())
        return [a["data"] for a in data.get("Answer", []) if a.get("data")]
    except Exception:
        try:
            url = "https://dns.google/resolve?name=" + hostname + "&type=A"
            data = json.loads(urlopen(url, timeout=15).read().decode())
            return [a["data"] for a in data.get("Answer", []) if a.get("type") == 1 and a.get("data")]
        except Exception:
            return []


_ORIGINAL_GETADDRINFO = socket.getaddrinfo


def _patched_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    try:
        return _ORIGINAL_GETADDRINFO(host, port, family, type, proto, flags)
    except socket.gaierror:
        ips = doh_resolve(host)
        if not ips:
            raise
        out = []
        for ip in ips:
            try:
                out.extend(_ORIGINAL_GETADDRINFO(ip, port, family, type, proto, flags))
            except Exception:
                continue
        if out:
            return out
        raise


def enable_doh(verbose=True):
    """Active la résolution DNS par DoH sur socket.getaddrinfo."""
    try:
        socket.getaddrinfo = _patched_getaddrinfo
        if verbose:
            print("[+] Résolveur DNS alternatif (DoH) activé pour contourner les blocages.\n")
    except Exception as e:
        if verbose:
            print("[!] Impossible d'activer DoH : {0}".format(e))


# ---------------------------------------------------------------------------
# Détection des erreurs transitoires de l'extracteur (challenge anti-bot).
# Certains sites (TikTok, etc.) échouent parfois une extraction pour cause de
# challenge JS intermittent ; il faut alors réessayer plutôt qu'abandonner.
# ---------------------------------------------------------------------------
TRANSIENT_ERRORS = (
    "unable to extract universal data",
    "unexpected response from webpage request",
)


def is_transient_error(message):
    """True si le message pointe une erreur transitoire d'extraction à réessayer."""
    msg = (message or "").lower()
    return any(q in msg for q in TRANSIENT_ERRORS)


# ---------------------------------------------------------------------------
# Démarrage automatique de la lecture (page + iframes de même origine).
# Partagé entre l'onglet Navigation et le téléchargement HLS.
# ---------------------------------------------------------------------------
AUTOPLAY_JS = r"""
() => {
  const tryPlay = (doc) => {
    let started = false;
    const vids = doc.querySelectorAll ? doc.querySelectorAll('video') : [];
    for (const v of vids) {
      try {
        v.muted = true;
        v.controls = true;
        v.autoplay = true;
        v.setAttribute('playsinline', '');
        v.setAttribute('webkit-playsinline', '');
        const pr = v.play();
        if (pr && pr.catch) pr.catch(() => {});
        if (!v.paused && !v.ended) started = true;
      } catch (e) {}
    }
    const btns = doc.querySelectorAll ? doc.querySelectorAll('button') : [];
    for (const b of btns) {
      const t = ((b.innerText || '') + ' ' + (b.ariaLabel || '')).toLowerCase();
      if (t.includes('play') || t.trim() === '\u25b6' || t.includes('lecture')) {
        try { b.click(); } catch (e) {}
      }
    }
    return started;
  };
  let ok = tryPlay(document);
  const frames = document.querySelectorAll('iframe');
  for (const f of frames) {
    try { if (f.contentDocument) ok = tryPlay(f.contentDocument) || ok; } catch (e) {}
  }
  return ok;
}
"""


def autostart_playback(page):
    """Lance la lecture des vidéos d'une page et de *toutes* ses frames.

    Les lecteurs des sites de streaming sont souvent hébergés dans une iframe
    cross-origin : `page.evaluate()` ne voit que le document principal, alors
    que `frame.evaluate()` (via CDP) fonctionne aussi sur les frames externes.
    """
    try:
        frames = getattr(page, "frames", None)
        if frames:
            started = False
            for frame in frames:
                try:
                    if frame.evaluate(AUTOPLAY_JS):
                        started = True
                except Exception:
                    continue
            return started
        return bool(page.evaluate(AUTOPLAY_JS))
    except Exception:
        return False
