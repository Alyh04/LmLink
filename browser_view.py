"""Visionneuse de navigateur intégrée à l'application (navigateur Chromium persistant CDP).

Le Chromium persistant de l'application continue de tourner en arrière-plan
(gardant ainsi les sessions des sites de streaming), mais son rendu est capturé
(par captures d'écran via le protocole CDP) et affiché dans un panneau Tkinter du
quatrième onglet « Navigation ». Les événements souris / clavier sont retransmis
au navigateur, de sorte que l'utilisateur n'a plus besoin d'une fenêtre externe.
"""

import io
import queue
import threading
import time

import tkinter as tk
from tkinter import ttk

import dl_engine
from lm_link_utils import USER_AGENT, autostart_playback

VIEWPORT_W = 1280
VIEWPORT_H = 800


class BrowserViewer:
    """Affiche une page du navigateur persistant dans un widget Tkinter."""

    def __init__(self, parent, browser_mgr, out_queue):
        self.browser_mgr = browser_mgr
        self.out_queue = out_queue
        self.frame = ttk.Frame(parent, padding=4)

        # ---- barre d'adresse / navigation ----
        bar = ttk.Frame(self.frame)
        bar.pack(fill="x", pady=(0, 4))

        ttk.Button(bar, text="◀", width=3, command=self._history(-1)).pack(side="left")
        ttk.Button(bar, text="▶", width=3, command=self._history(1)).pack(side="left")
        ttk.Button(bar, text="⟳", width=3, command=self._reload).pack(side="left")

        self.url_var = tk.StringVar()
        self.url_entry = ttk.Entry(bar, textvariable=self.url_var)
        self.url_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.url_entry.bind("<Return>", lambda e: self._go())

        self.go_btn = ttk.Button(bar, text="Aller", command=self._go)
        self.go_btn.pack(side="left")
        ttk.Label(bar, text="Navigateur affiché : ON").pack(side="left", padx=4)

        # ---- zone d'affichage ----
        self.canvas = tk.Canvas(self.frame, bg="#2b2b2b", highlightthickness=1,
                                highlightbackground="#555")
        self.canvas.pack(fill="both", expand=True)

        self._photo = None
        self._img_id = None
        # dimensions de la page (pixels du navigateur)
        self._page_w = VIEWPORT_W
        self._page_h = VIEWPORT_H

        # ---- threads / état ----
        self._run = False
        self._worker = None
        self._cmd_queue = queue.Queue()
        self._screenshot_queue = None
        self._page = None
        self._playwright = None
        self._stream_callback = None
        self._autoplay = False
        self._seen_streams = set()
        self._page_check_started = None
        self._player_opened_for = None
        self._stream_deadline = None
        self._resolved_from = set()
        self._last_autoplay = 0.0

        self._bind_input()

    # ---------- API publique ----------
    def start(self):
        if self._run:
            return
        self._run = True
        self._worker = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker.start()

    def set_stream_callback(self, callback):
        """callback(m3u8, title, referer) appelé quand un flux est détecté."""
        self._stream_callback = callback

    def set_autoplay(self, enabled):
        self._autoplay = enabled
        if not enabled:
            self._page_check_started = None
            self._stream_deadline = None

    def navigate(self, url):
        self._cmd_queue.put(("navigate", url))

    def is_running(self):
        return self._run and self._page is not None

    def stop(self):
        """Arrête le thread Playwright proprement (évite les EPIPE à la fermeture)."""
        self._run = False
        self._cmd_queue.put(("stop", None))
        worker = getattr(self, "_worker", None)
        if worker and worker.is_alive():
            worker.join(timeout=3)

    def _history(self, delta):
        def go():
            self._cmd_queue.put(("history", delta))
        return go

    def _reload(self):
        self._cmd_queue.put(("reload", None))

    def _go(self):
        url = self.url_var.get().strip()
        if url:
            if not url.startswith(("http://", "https://")):
                url = "https://" + url
            self.url_var.set(url)
            self.navigate(url)

    # ---------- interface Tkinter ----------
    def _bind_input(self):
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<Double-Button-1>", self._on_double)

    def _canvas_to_page(self, cx, cy):
        cw = self.canvas.winfo_width() or 1
        ch = self.canvas.winfo_height() or 1
        px = int(cx / cw * self._page_w)
        py = int(cy / ch * self._page_h)
        return max(0, px), max(0, py)

    def _on_click(self, event):
        px, py = self._canvas_to_page(event.x, event.y)
        self._cmd_queue.put(("mouse", ("move", px, py)))
        self._cmd_queue.put(("mouse", ("down", px, py)))

    def _on_drag(self, event):
        px, py = self._canvas_to_page(event.x, event.y)
        self._cmd_queue.put(("mouse", ("move", px, py)))

    def _on_release(self, event):
        px, py = self._canvas_to_page(event.x, event.y)
        self._cmd_queue.put(("mouse", ("up", px, py)))

    def _on_double(self, event):
        px, py = self._canvas_to_page(event.x, event.y)
        self._cmd_queue.put(("mouse", ("dblclick", px, py)))

    def _on_wheel(self, event):
        delta = event.delta
        dy = -1 if delta > 0 else 1
        self._cmd_queue.put(("wheel", (dy * 120, 0)))

    def type_text(self, text):
        self._cmd_queue.put(("keyboard", ("type", text)))

    def key_press(self, key):
        self._cmd_queue.put(("keyboard", ("press", key)))

    # ---------- affichage ----------
    def _render_screenshot(self, img_bytes):
        try:
            from PIL import Image, ImageTk
            img = Image.open(io.BytesIO(img_bytes))
            self._page_w, self._page_h = img.size
            cw = self.canvas.winfo_width() or 1
            ch = self.canvas.winfo_height() or 1
            # adapter en gardant le ratio
            ratio = min(cw / img.width, ch / img.height)
            nw = max(1, int(img.width * ratio))
            nh = max(1, int(img.height * ratio))
            img = img.resize((nw, nh), Image.Resampling.LANCZOS)
            self._photo = ImageTk.PhotoImage(img)
            self.canvas.delete("all")
            x0 = (self.canvas.winfo_width() - nw) / 2
            y0 = (self.canvas.winfo_height() - nh) / 2
            self.canvas.create_image(x0, y0, anchor="nw", image=self._photo)
        except Exception:
            pass

    # ---------- thread de fond ----------
    def _worker_loop(self):
        import queue as q
        from playwright.sync_api import sync_playwright

        page = None
        playwright = None
        browser = None
        try:
            if not self.browser_mgr.ensure_running(headless=True):
                return
        except Exception:
            return

        try:
            playwright = sync_playwright().start()
            browser = playwright.chromium.connect_over_cdp(
                "http://127.0.0.1:{0}".format(dl_engine.DEBUG_PORT))
            ctx = browser.contexts[0] if browser.contexts else browser.new_context(
                user_agent=USER_AGENT,
                locale="fr-FR", viewport={"width": VIEWPORT_W, "height": VIEWPORT_H})
            page = ctx.new_page()
            self._page = page
            try:
                page.set_viewport_size({"width": VIEWPORT_W, "height": VIEWPORT_H})
            except Exception:
                pass

            def on_resp(resp):
                try:
                    u = resp.url
                except Exception:
                    return
                if ".m3u8" not in u.lower() or u in self._seen_streams:
                    return
                if not self._autoplay or not self._stream_callback:
                    return
                self._seen_streams.add(u)
                # scan_page choisit la meilleure URL (master/index) parmi celles
                # déjà vues, y compris dans les frames cross-origin.
                try:
                    stream, _, title = dl_engine.scan_page(page)
                except Exception:
                    stream, title = u, ""
                self._autoplay = False
                self._page_check_started = None
                self._stream_deadline = None
                self._stream_callback(stream or u, title, page.url)
            page.on("response", on_resp)

            last_shot = 0.0
            while self._run:
                # traiter les commandes
                try:
                    while True:
                        cmd, arg = self._cmd_queue.get_nowait()
                        self._handle_cmd(page, cmd, arg)
                except q.Empty:
                    pass

                now = time.time()
                if self._autoplay and self._page is not None:
                    # Le player peut apparaître après le chargement initial.
                    if now - self._last_autoplay >= 2.0:
                        self._last_autoplay = now
                        autostart_playback(page)
                    self._check_page(page, now)
                    if self._stream_deadline and now > self._stream_deadline:
                        self._error("Aucun flux vidéo détecté après 60 secondes "
                                    "(lecteur bloqué ou flux indisponible).")
                if now - last_shot >= 0.25:
                    last_shot = now
                    try:
                        data = page.screenshot(type="png")
                        self.out_queue.put(("viewer_shot", data))
                    except Exception:
                        pass
                time.sleep(0.03)
        finally:
            self._page = None
            try:
                if playwright:
                    # Le navigateur persistant reste ouvert (sessions des sites).
                    playwright.stop()
            except Exception:
                pass
            self._run = False

    def _log(self, msg):
        if self.out_queue:
            self.out_queue.put(("viewer_log", msg))

    def _error(self, msg):
        self._autoplay = False
        self._page_check_started = None
        self._stream_deadline = None
        if self.out_queue:
            self.out_queue.put(("viewer_error", msg))

    def _check_page(self, page, now):
        """Ouvre le lecteur d'une fiche film ou signale une page sans lecteur."""
        started = self._page_check_started
        if not started:
            return
        elapsed = now - started
        if elapsed < 2.0:
            return
        state = dl_engine.page_state(page)
        if state["streams"] or state["videos"]:
            self._page_check_started = None  # lecteur déjà chargé
            if self._stream_deadline is None:
                self._stream_deadline = now + 60
            return
        player, label = dl_engine.find_player_option(page)
        if player and self._player_opened_for != player:
            self._player_opened_for = player
            self._page_check_started = None
            self._log("Lecteur détecté ({0}) — ouverture automatique...".format(label or "vidéo"))
            try:
                page.goto(player, wait_until="domcontentloaded", timeout=60000)
            except Exception as e:
                self._error("Ouverture du lecteur impossible : {0}".format(e))
                return
            autostart_playback(page)
            self._page_check_started = time.time()
            return
        # Les anciens liens `/123456-slug` renvoient la page d'accueil : on
        # recherche le `?newsid=` actuel avant de déclarer l'erreur.
        if page.url not in self._resolved_from:
            self._resolved_from.add(page.url)
            resolved = dl_engine.resolve_legacy_url(page, page.url, log=self._log)
            if resolved != page.url:
                self._seen_streams.clear()
                self._player_opened_for = None
                self._stream_deadline = None
                self._page_check_started = time.time()
                self._log("Ancien lien résolu — ouverture de la fiche actuelle.")
                try:
                    page.goto(resolved, wait_until="domcontentloaded", timeout=60000)
                except Exception as e:
                    self._error("Ouverture du nouveau lien impossible : {0}".format(e))
                return
        if elapsed > 10.0:
            self._error(
                "Aucun lecteur vidéo trouvé sur cette page. "
                "Le lien est peut-être obsolète ou la page a changé de format."
            )

    def _handle_cmd(self, page, cmd, arg):
        if cmd == "navigate":
            self._seen_streams.clear()
            self._resolved_from.clear()
            self._page_check_started = time.time() if self._autoplay else None
            self._player_opened_for = None
            self._stream_deadline = None
            self._last_autoplay = 0.0
            try:
                page.goto(arg, wait_until="load", timeout=60000)
                if self.out_queue:
                    self.out_queue.put(("viewer_log", "Navigation : " + arg))
            except Exception:
                pass
            if self._autoplay:
                autostart_playback(page)
        elif cmd == "history":
            try:
                if arg < 0:
                    page.go_back()
                else:
                    page.go_forward()
            except Exception:
                pass
        elif cmd == "reload":
            try:
                page.reload()
            except Exception:
                pass
        elif cmd == "mouse":
            kind, x, y = arg
            try:
                if kind == "move":
                    page.mouse.move(x, y)
                elif kind == "down":
                    page.mouse.down()
                elif kind == "up":
                    page.mouse.up()
                elif kind == "dblclick":
                    page.mouse.dblclick(x, y)
            except Exception:
                pass
        elif cmd == "wheel":
            dx, dy = arg
            try:
                page.mouse.wheel(dx, dy)
            except Exception:
                pass
        elif cmd == "keyboard":
            kind, val = arg
            try:
                if kind == "type":
                    page.keyboard.type(val)
                elif kind == "press":
                    page.keyboard.press(val)
            except Exception:
                pass
        elif cmd == "stop":
            try:
                page.close()
            except Exception:
                pass
