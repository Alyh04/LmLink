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
        ttk.Button(bar, text="Navigateur affiché : ON", command=self._close_browser,
                   state="disabled").pack(side="left", padx=4)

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

        self._bind_input()

    # ---------- API publique ----------
    def start(self):
        if self._run:
            return
        self._run = True
        self._worker = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker.start()

    def set_stream_callback(self, callback):
        """callback(m3u8, title) appelé quand un flux est détecté sur la page."""
        self._stream_callback = callback

    def set_autoplay(self, enabled):
        self._autoplay = enabled

    def navigate(self, url):
        self._cmd_queue.put(("navigate", url))

    def is_running(self):
        return self._run and self._page is not None

    def stop(self):
        self._run = False
        self._cmd_queue.put(("stop", None))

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

    def _close_browser(self):
        pass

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
                user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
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
                if ".m3u8" in u and ("master" in u or "chunk" in u or "index" in u):
                    if self._stream_callback:
                        try:
                            _, _, t = dl_engine.scan_page(page)
                        except Exception:
                            t = ""
                        self._stream_callback(u, t)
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
                if browser:
                    # on ne ferme pas le navigateur persistant, juste la page
                    pass
                if playwright:
                    playwright.stop()
            except Exception:
                pass
            self._run = False

    def _autostart_playback(self, page):
        try:
            res = page.evaluate("""() => {
              const tryPlay = (doc) => {
                let started = false;
                const vids = doc.querySelectorAll ? doc.querySelectorAll('video') : [];
                for (const v of vids) {
                  try {
                    v.muted = true; v.controls = true; v.autoplay = true;
                    v.setAttribute('playsinline', '');
                    v.setAttribute('webkit-playsinline', '');
                    const pr = v.play();
                    if (pr && pr.catch) pr.catch(()=>{});
                    if (!v.paused && !v.ended) started = true;
                  } catch (e) {}
                }
                const btns = doc.querySelectorAll ? doc.querySelectorAll('button') : [];
                for (const b of btns) {
                  const t = ((b.innerText||'') + ' ' + (b.ariaLabel||'')).toLowerCase();
                  if (t.includes('play') || t.trim() === '\u25b6' || t.includes('lecture')) {
                    try { b.click(); } catch(e){}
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
            }""")
            return bool(res)
        except Exception:
            return False

    def _handle_cmd(self, page, cmd, arg):
        if cmd == "navigate":
            try:
                page.goto(arg, wait_until="load", timeout=60000)
                if self.out_queue:
                    self.out_queue.put(("viewer_log", "Navigation : " + arg))
            except Exception:
                pass
            if self._autoplay:
                self._autostart_playback(page)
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
