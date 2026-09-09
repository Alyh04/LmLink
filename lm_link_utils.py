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
from urllib.request import urlopen

# User-Agent Chromium partagé par tous les modules.
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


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
    """Choisit la meilleure URL m3u8 (master/index préférée, la plus longue)."""
    if not urls:
        return None
    master = [u for u in urls if "master" in u.lower() or "index" in u.lower()]
    cand = master or urls
    return sorted(set(cand), key=len)[-1]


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
