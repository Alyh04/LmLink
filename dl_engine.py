"""Moteur de téléchargement avec navigateur persistant (CDP) et pause/reprise."""

import os
import re
import subprocess
import sys
import threading
import time
import collections
from urllib.parse import urlencode, urlparse
from urllib.request import urlopen

from lm_link_utils import (
    USER_AGENT, audio_quality, normalize_mode, pick_m3u8, parse_progress_line,
    safe_name, ytdlp_format, reformat_series_title as mk_se_title,
)

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DOWNLOADS_DIR = os.path.join(os.path.expanduser("~"), "Downloads")
DEBUG_PORT = 9222

_PYTHON = os.path.join(APP_DIR, "venv", "Scripts", "python.exe")
if not os.path.isfile(_PYTHON):
    _PYTHON = sys.executable

JS_SCAN = r"""
() => {
  const urls = new Set();
  try {
    for (const e of performance.getEntriesByType('resource')) {
      if (/\.m3u8/i.test(e.name)) urls.add(e.name);
    }
  } catch (e) {}
  const vids = document.querySelectorAll('video, audio');
  for (const v of vids) {
    try { if (v.currentSrc && /\.m3u8/i.test(v.currentSrc)) urls.add(v.currentSrc); } catch (e) {}
    for (const s of v.querySelectorAll('source')) {
      try { if (s.src && /\.m3u8/i.test(s.src)) urls.add(s.src); } catch (e) {}
    }
  }
  let playing = false;
  for (const v of vids) {
    try { if (v.duration > 0 && !v.paused && !v.ended) { playing = true; } } catch (e) {}
  }
  const title = document.title || '';
  // tentative d'obtenir le titre "réel" du site
  let realTitle = '';
  try { realTitle = (document.querySelector('meta[property="og:title"]')||{}).content || ''; } catch (e) {}
  if (!realTitle) {
    try {
      const h1 = document.querySelector('h1');
      if (h1) realTitle = h1.textContent.trim();
    } catch (e) {}
  }
  return { urls: [...urls], playing, title, realTitle };
}
"""

# État d'une fiche film : lecteur intégré, options de version, flux déjà actif.
PAGE_STATE_JS = r"""
() => {
  let options = [];
  try {
    options = [...document.querySelectorAll('[data-url]')].map(e => ({
      url: (e.getAttribute('data-url') || '').trim(),
      label: (e.innerText || e.textContent || '').trim()
    }));
  } catch (e) {}
  let videos = 0;
  try { videos = document.querySelectorAll('video').length; } catch (e) {}
  let streams = [];
  try {
    for (const e of performance.getEntriesByType('resource')) {
      if (/\.m3u8/i.test(e.name)) streams.push(e.name);
    }
  } catch (e) {}
  return { options, videos, streams, title: document.title || '' };
}
"""

# Anciens liens `/123456-slug-du-film` devenus des soft 404 (page d'accueil).
_LEGACY_PATH_RE = re.compile(r"^/(\d+)-([^/]+?)/?$")
_FS_HOSTS = {"french-stream.net", "www.french-stream.net", "french-stream.one",
             "www.french-stream.one", "french-stream.lol", "www.french-stream.lol"}
_STOP_WORDS = {"film", "streaming", "complet", "comp", "en", "stream", "vf",
               "vostfr", "vrai", "whole", "movie"}

SEARCH_RESULTS_JS = r"""
(tokens) => {
  const out = [];
  for (const a of document.querySelectorAll('a[href*="newsid="]')) {
    let title = a.getAttribute('alt') || '';
    const box = a.closest('.short-item, .search-result, .item, .story');
    if (!title && box) {
      const t = box.querySelector('.short-title, h2, h3, a');
      if (t) title = (t.getAttribute('alt') || t.textContent || '').trim();
    }
    if (!title) title = (a.textContent || '').trim();
    title = (title || '').replace(/\s+/g, ' ').trim();
    const lower = title.toLowerCase();
    let score = 0;
    for (const w of tokens) {
      if (w.length >= 3 && lower.includes(w)) score++;
    }
    if (score > 0) out.push({url: a.href, title, score});
  }
  out.sort((a, b) => b.score - a.score || b.title.length - a.title.length);
  const seen = new Set();
  return out.filter(x => {
    if (seen.has(x.url)) return false;
    seen.add(x.url);
    return true;
  }).slice(0, 5);
}
"""


def legacy_film_queries(url):
    """Renvoie les requêtes de recherche déduites d'un ancien lien de fiche."""
    try:
        parsed = urlparse(url or "")
    except Exception:
        return []
    if (parsed.hostname or "").lower() not in _FS_HOSTS:
        return []
    match = _LEGACY_PATH_RE.match(parsed.path or "")
    if not match:
        return []
    words = [w for w in re.split(r"[-_]+", match.group(2)) if w]
    if not words:
        return []
    cleaned = [w for w in words if w.lower() not in _STOP_WORDS]
    queries = []
    for parts in (cleaned, words):
        query = " ".join(parts)
        if query and query.lower() not in [q.lower() for q in queries]:
            queries.append(query)
    return queries


def resolve_legacy_url(page, url, log=None):
    """Résout un ancien lien `/123456-slug` vers le `?newsid=` actuel.

    Le site renvoie la page d'accueil pour ces anciens liens. On interroge alors
    son moteur de recherche interne avec le slug, puis on choisit le résultat
    dont le titre partage le plus de mots. Renvoie l'URL d'origine si rien n'est
    trouvé, pour laisser les messages d'erreur habituels faire leur travail.
    """
    queries = legacy_film_queries(url)
    if not queries or not page:
        return url

    def _log(msg):
        if log:
            try:
                log(msg)
            except Exception:
                pass

    for query in queries:
        tokens = [w.lower() for w in query.split()
                  if w.lower() not in _STOP_WORDS and len(w) >= 3]
        if not tokens:
            continue
        search_url = "https://french-stream.net/index.php?" + urlencode({
            "do": "search", "subaction": "search", "story": query,
        })
        _log("Ancien lien détecté — recherche du film : " + query)
        try:
            page.goto(search_url, wait_until="domcontentloaded", timeout=45000)
            results = page.evaluate(SEARCH_RESULTS_JS, tokens) or []
        except Exception:
            continue
        for result in results:
            resolved = (result or {}).get("url")
            if resolved and resolved != url:
                _log("Nouveau lien trouvé : {0} — {1}".format(
                    (result.get("title") or "film")[:70], resolved))
                return resolved
    return url


def _cdp_version_timeout(port, timeout=1.5):
    try:
        with urlopen(f"http://127.0.0.1:{port}/json/version", timeout=timeout):
            return True
    except Exception:
        return False


def _chromium_exe():
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            return p.chromium.executable_path
    except Exception:
        for cand in [
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%PROGRAMFILES%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%PROGRAMFILES(X86)%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
        ]:
            if os.path.isfile(cand):
                return cand
    return None


class BrowserManager:
    """Gère un navigateur Chromium persistant accessible via le port CDP."""

    def __init__(self, port=DEBUG_PORT):
        self.port = port
        self.proc = None
        self.lock = threading.Lock()
        self.user_data = os.path.join(APP_DIR, ".browser_profile")

    def is_running(self):
        return _cdp_version_timeout(self.port)

    def ensure_running(self, headless=False):
        if self.is_running():
            return True
        with self.lock:
            if self.is_running():
                return True
            exe = _chromium_exe()
            if not exe:
                return False
            os.makedirs(self.user_data, exist_ok=True)
            args = [
                exe,
                f"--remote-debugging-port={self.port}",
                f"--user-data-dir={self.user_data}",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-features=Translate",
                "--lang=fr-FR",
                "--start-maximized",
            ]
            if headless:
                args.append("--headless=new")
            try:
                self.proc = subprocess.Popen(
                    args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                )
            except Exception:
                return False
            # attendre que le port s'ouvre
            for _ in range(40):
                if self.is_running():
                    return True
                time.sleep(0.3)
            return self.is_running()

    def connect(self):
        from playwright.sync_api import sync_playwright
        p = sync_playwright().start()
        try:
            browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{self.port}")
        except Exception:
            p.stop()
            raise
        return p, browser

    def shutdown(self):
        if self.proc:
            try:
                self.proc.terminate()
            except Exception:
                pass
            self.proc = None


def scan_page(page):
    """Audite une page déjà ouverte : page principale + toutes ses iframes.

    Renvoie (m3u8, playing, title).

    L'audit traverse toutes les frames (le player d'un site de streaming est
    souvent hébergé dans une iframe) afin de récupérer le flux .m3u8 sans
    devoir ouvrir un nouvel onglet ni lancer une nouvelle navigation.
    """
    m3u8 = None
    playing = False
    title = ""
    urls = set()

    try:
        frames = page.frames
    except Exception:
        frames = [page.main_frame]
    if not frames:
        frames = [page.main_frame]

    for frame in frames:
        try:
            res = frame.evaluate(JS_SCAN)
        except Exception:
            # Frames cross-origin parfois non évaluables -> on les ignore.
            continue
        try:
            for u in res.get("urls", []):
                if u:
                    urls.add(u)
        except Exception:
            pass
        if res.get("playing"):
            playing = True
        rt = (res.get("realTitle") or res.get("title") or "").strip()
        if rt and not title:
            title = rt

    if urls:
        m3u8 = pick_m3u8(list(urls))
    return m3u8, playing, title


def page_state(page):
    """Renvoie l'état de la page : options de lecteur, vidéos, flux, titre."""
    try:
        state = page.evaluate(PAGE_STATE_JS) or {}
    except Exception:
        state = {}
    options = [
        {
            "url": ("https:" + o["url"]) if o.get("url", "").startswith("//") else o.get("url", ""),
            "label": o.get("label", ""),
        }
        for o in state.get("options", []) if o.get("url")
    ]
    return {
        "options": options,
        "videos": int(state.get("videos") or 0),
        "streams": list(state.get("streams") or []),
        "title": (state.get("title") or "").strip(),
    }


def find_player_option(page):
    """Renvoie (url, libellé) du lecteur à ouvrir, sinon (None, '').

    Les fiches films récentes ont des boutons `data-url` pointant vers
    l'embed (Vidzy, Uqload…). On privilégie la version TRUEFRENCH quand elle
    existe, sinon la première option proposée.
    """
    options = page_state(page)["options"]
    if not options:
        return None, ""
    for opt in options:
        if "truefrench" in opt["label"].lower() and opt["url"].startswith("http"):
            return opt["url"], opt["label"]
    for opt in options:
        if opt["url"].startswith("http"):
            return opt["url"], opt["label"]
    return None, ""


class HlsDownload:
    """Téléchargement d'un flux m3u8 via yt-dlp en sous-processus (pause/reprise)."""

    def __init__(self, stream_url, title, referer, out_dir=DOWNLOADS_DIR,
                 ffmpeg=None, mode="video", quality="Meilleure disponible",
                 audio_bitrate="192k"):
        self.stream_url = stream_url
        self.title = title
        self.referer = referer
        self.out_dir = out_dir
        self.ffmpeg = ffmpeg
        self.mode = normalize_mode(mode)
        self.quality = quality
        self.audio_bitrate = audio_bitrate
        self.proc = None
        self.paused = False
        self.finished = False
        self.error = None
        self.lock = threading.RLock()
        self._lines = collections.deque()
        self._reader_thread = None
        self._run = True
        self.filename_base = safe_name(mk_se_title(title))
        self.ext = "mp3" if self.mode == "audio" else "mp4"
        self.out_file = self.filename_base + "." + self.ext

    def _reader(self):
        try:
            stream = self.proc.stdout
            for raw in iter(stream.readline, ""):
                if not self._run:
                    break
                self._lines.append(raw.strip())
        except Exception:
            pass

    def start(self):
        with self.lock:
            # attendre la fin d'un éventuel ancien processus avant d'en relancer un
            if self.proc is not None and self.proc.poll() is None:
                try:
                    self.proc.wait(timeout=5)
                except Exception:
                    self._kill_tree(self.proc)
            self.paused = False
            cmd = [
                _PYTHON, "-m", "yt_dlp",
                "--newline",
                "--progress-template",
                "%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s|"
                "%(progress._downloaded_bytes_str)s|%(progress._total_bytes_estimate_str)s",
                "-o", os.path.join(self.out_dir, self.filename_base + ".%(ext)s"),
                "-f", ytdlp_format(self.mode, self.quality),
                "--no-playlist", "--continue",
                "--retries", "5", "--fragment-retries", "5", "--socket-timeout", "30",
                "--user-agent", USER_AGENT,
            ]
            if self.mode == "audio":
                cmd += ["--extract-audio", "--audio-format", "mp3",
                        "--audio-quality", audio_quality(self.audio_bitrate)]
            else:
                cmd += ["--merge-output-format", "mp4"]
            if self.referer:
                cmd += ["--referer", self.referer]
            if self.ffmpeg:
                cmd += ["--ffmpeg-location", self.ffmpeg]
            cmd.append(self.stream_url)
            self.proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                universal_newlines=True, errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self._lines.clear()
            self._run = True
            self._reader_thread = threading.Thread(target=self._reader, daemon=True)
            self._reader_thread.start()

    def pause(self):
        with self.lock:
            self.paused = True
            if self.proc is not None and self.proc.poll() is None:
                self._kill_tree(self.proc)

    def resume(self):
        with self.lock:
            if self.paused:
                self.paused = False
                self.start()

    @staticmethod
    def _kill_tree(proc):
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
                )
            else:
                proc.kill()
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    def read_lines(self):
        """Renvoie les lignes de sortie disponibles (non bloquant)."""
        out = []
        try:
            while True:
                out.append(self._lines.popleft())
        except IndexError:
            return out

    def poll_status(self):
        if self.proc is None:
            return "stopped"
        rc = self.proc.poll()
        if rc is not None:
            if self.paused:
                return "paused"
            if rc == 0:
                self.finished = True
                return "finished"
            self.error = rc
            return "error"
        return "downloading"

    def read_final_title(self):
        # après fin, on devine le fichier réellement produit
        for ext in (self.ext, "mp4", "mp3", "m4a", "webm"):
            out = os.path.join(self.out_dir, self.filename_base + "." + ext)
            if os.path.isfile(out):
                return os.path.basename(out)
        return self.out_file
