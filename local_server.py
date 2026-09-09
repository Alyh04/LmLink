"""Serveur HTTP local de l'extension navigateur.

L'extension Chrome « LmLink » ne peut pas télécharger directement un flux
vidéo (contraintes de sécurité d'un navigateur). Elle envoie donc l'URL du
flux (m3u8) ou de la page à ce serveur local, intégré à l'application, qui
lance le téléchargement via yt-dlp + ffmpeg en meilleure qualité.

Endpoints :
    GET  /ping                  -> { "ok": true }           (santé du serveur)
    POST /download              -> { "ok": true, "job": id }  (démarre un téléchargement)
    GET  /download/<job_id>     -> état d'avancement du job

Ce module ne doit pas être importé au niveau racine de l'app : il est démarré
en arrière-plan au lancement de l'interface (voir app.py -> DownloaderApp).
"""

import json
import os
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import yt_dlp

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DOWNLOADS_DIR = os.path.join(os.path.expanduser("~"), "Downloads")
PORT = 8765

_JOBS = {}
_JOBS_LOCK = threading.Lock()

# File des téléchargements demandés par l'extension et non encore traités par
# l'interface. Le serveur ne télécharge plus lui-même : il transmet la demande
# à l'application (qui l'affiche dans la liste et lance le pipeline habituel).
_PENDING = []
_PENDING_LOCK = threading.Lock()


def _notify(url, kind, referer):
    """Ajoute une demande de téléchargement venant de l'extension."""
    with _PENDING_LOCK:
        _PENDING.append({"url": url, "kind": kind, "referer": referer})


def drain_pending():
    """Renvoie et vide les demandes pendantes : [(url, kind, referer), ...]."""
    with _PENDING_LOCK:
        items = _PENDING[:]
        _PENDING.clear()
    return items


def _find_ffmpeg():
    import shutil
    f = shutil.which("ffmpeg")
    if f:
        return f
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _safe_name(name):
    name = (name or "").strip() or "stream"
    name = "".join(c for c in name if c not in '<>:"/\\|?*')
    return (name or "stream")[:120]


class DownloadJob:
    """Représente un téléchargement lancé par l'extension."""

    def __init__(self, url, kind, out_dir):
        self.id = uuid.uuid4().hex[:12]
        self.url = url
        self.kind = kind  # "m3u8" ou "page"
        self.status = "queued"
        self.progress = 0.0
        self.file = ""
        self.error = ""
        self.out_dir = out_dir
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.status = "downloading"
        self.thread.start()
        return self

    def _run(self):
        ffmpeg = _find_ffmpeg()
        opts = {
            "outtmpl": os.path.join(self.out_dir, "%(title)s.%(ext)s"),
            "merge_output_format": "mp4",
            "noplaylist": True,
            "socket_timeout": 30,
            "retries": 5,
            "fragment_retries": 5,
        }
        if ffmpeg:
            opts["ffmpeg_location"] = ffmpeg
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(self.url, download=True)
                title = info.get("title", "stream")
                ext = info.get("ext", "mp4")
                self.file = f"{_safe_name(title)}.{ext}"
            self.status = "done"
        except Exception as e:  # noqa: BLE001
            self.status = "error"
            self.error = str(e)

    def as_dict(self):
        return {
            "id": self.id,
            "url": self.url,
            "kind": self.kind,
            "status": self.status,
            "progress": round(self.progress, 1),
            "file": self.file,
            "error": self.error,
        }


class _Handler(BaseHTTPRequestHandler):

    def _send_json(self, obj, code=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        if self.path == "/ping":
            self._send_json({"ok": True, "port": PORT})
            return
        if self.path.startswith("/download/"):
            job_id = self.path.split("/")[-1]
            with _JOBS_LOCK:
                job = _JOBS.get(job_id)
            if job is None:
                self._send_json({"ok": False, "error": "job introuvable"}, 404)
                return
            self._send_json({"ok": True, "job": job.as_dict()})
            return
        self._send_json({"ok": False, "error": "endpoint inconnu"}, 404)

    def do_POST(self):
        if self.path == "/download":
            body = self._read_body()
            url = (body.get("url") or "").strip()
            kind = (body.get("kind") or "page").strip()
            referer = (body.get("referer") or "").strip()
            if not url:
                self._send_json({"ok": False, "error": "'url' requis"}, 400)
                return
            if not (url.startswith("http://") or url.startswith("https://")):
                self._send_json({"ok": False, "error": "URL invalide : " + url[:60]}, 400)
                return
            # On ne télécharge pas ici : on transmet la demande à l'application
            # qui l'affiche dans sa liste et le traite par son pipeline habituel.
            _notify(url, kind, referer)
            self._send_json({"ok": True, "accepted": True}, 202)
            return
        self._send_json({"ok": False, "error": "endpoint inconnu"}, 404)

    def log_message(self, *args):  # silencieux
        pass


_server = None
_server_thread = None


def start_server(port=PORT):
    """Démarre le serveur local en arrière-plan (idempotent)."""
    global _server, _server_thread
    if _server is not None:
        return True
    try:
        _server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
        _server_thread = threading.Thread(target=_server.serve_forever, daemon=True)
        _server_thread.start()
        return True
    except Exception:
        _server = None
        return False


def stop_server():
    global _server, _server_thread
    if _server is not None:
        try:
            _server.shutdown()
        except Exception:
            pass
        _server.server_close()
        _server = None
        _server_thread = None


if __name__ == "__main__":
    print(f"Serveur local LmLink sur http://127.0.0.1:{PORT}")
    start_server()
    time.sleep(3600)
