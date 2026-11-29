"""Serveur HTTP local de l'extension navigateur.

L'extension Chrome « LmLink » ne peut pas télécharger directement un flux
vidéo (contraintes de sécurité d'un navigateur). Elle envoie donc l'URL du
flux (m3u8) ou de la page à ce serveur local, intégré à l'application, qui
transmet la demande à l'interface (voir app.py -> DownloaderApp._poll).

Endpoints :
    GET  /ping       -> { "ok": true }   (santé du serveur)
    POST /download   -> { "ok": true, "accepted": true }  (démarre un téléchargement)
"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8765

# File des téléchargements demandés par l'extension et non encore traités par
# l'interface. Le serveur ne télécharge pas lui-même : il transmet la demande
# à l'application (qui l'affiche dans la liste et lance le pipeline habituel).
_PENDING = []
_PENDING_LOCK = threading.Lock()


def _notify(url, kind, referer):
    """Ajoute une demande de téléchargement venant de l'extension."""
    with _PENDING_LOCK:
        _PENDING.append({"url": url, "kind": kind, "referer": referer})


def drain_pending():
    """Renvoie et vide les demandes pendantes."""
    with _PENDING_LOCK:
        items = _PENDING[:]
        _PENDING.clear()
    return items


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
