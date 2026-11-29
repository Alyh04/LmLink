"""Tests unitaires des fonctions "pures" du projet.

Ces tests ne nécessitent ni réseau, ni interface graphique (Tkinter),
ni navigateur (Playwright), ni sous-processus. Ils vérifient la logique
métier isolée pour garantir la non-régression lors des refactorisations.

Exécution :
    pytest -v
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))


# ---------------------------------------------------------------------------
# dl_engine — parse_progress_line
# ---------------------------------------------------------------------------
class TestParseProgressLine:
    """Vérification du parser des lignes de progression yt-dlp."""

    def test_ligne_valide(self):
        from dl_engine import parse_progress_line
        result = parse_progress_line("42.5%|1.2MiB/s|00:05|...|...")
        assert result is not None
        pct, speed, eta = result
        assert pct == pytest.approx(42.5)
        assert speed == "1.2MiB/s"
        assert eta == "00:05"

    def test_ligne_invalide_pas_assez_de_segments(self):
        from dl_engine import parse_progress_line
        assert parse_progress_line("trop|court") is None

    def test_pourcentage_invalide_tombe_a_zero(self):
        from dl_engine import parse_progress_line
        pct, speed, eta = parse_progress_line("abc|1MiB/s|00:01|x")
        assert pct == 0.0

    def test_valeur_vide_gere(self):
        from dl_engine import parse_progress_line
        result = parse_progress_line("|1MiB/s|00:01|x")
        assert result is not None
        assert result[0] == 0.0


# ---------------------------------------------------------------------------
# downloader — clean_url
# ---------------------------------------------------------------------------
class TestCleanUrl:
    """Vérification du nettoyage d'URL (retrait des paramètres de playlist)."""

    def test_retire_parametre_list(self):
        from downloader import clean_url
        cleaned = clean_url("https://youtube.com/watch?v=abc&list=PL123&index=2")
        assert "list=" not in cleaned
        assert "index=" not in cleaned
        assert cleaned.startswith("https://youtube.com/watch?v=abc")

    def test_url_sans_parametre_inchangee(self):
        from downloader import clean_url
        url = "https://youtube.com/watch?v=abc"
        assert clean_url(url) == url


# ---------------------------------------------------------------------------
# app — helpers de formatage
# ---------------------------------------------------------------------------
class TestUrlStreamingDetection:
    """Vérification de la détection des sites de streaming."""

    def test_site_streaming_reconnu(self):
        from app import is_streaming_site
        assert is_streaming_site("https://example.com/french-stream/serie/1")
        assert is_streaming_site("https://vidzy.net/video/abc")
        assert is_streaming_site("https://uqload.org/embed/xyz")

    def test_site_standard_non_reconnu(self):
        from app import is_streaming_site
        assert not is_streaming_site("https://youtube.com/watch?v=abc")
        assert not is_streaming_site("https://twitter.com/user/status/1")


class TestFindFfmpeg:
    """find_ffmpeg doit toujours renvoyer une chaîne ou None sans lever."""

    def test_retour_type_correct(self):
        from app import find_ffmpeg
        result = find_ffmpeg()
        assert result is None or isinstance(result, str)


# ---------------------------------------------------------------------------
# dl_engine — détection du lecteur sur une fiche film
# ---------------------------------------------------------------------------
class TestFindPlayerOption:
    """La fiche film propose des boutons `data-url` vers l'embed vidéo."""

    @staticmethod
    def _page(state):
        class FakePage:
            def evaluate(self, js):
                return state if "data-url" in js else None
        return FakePage()

    def test_page_sans_lecteur(self):
        from dl_engine import find_player_option, page_state
        page = self._page({"options": [], "videos": 0, "streams": [], "title": "Accueil"})
        assert page_state(page)["videos"] == 0
        assert find_player_option(page) == (None, "")

    def test_choisit_truefrench(self):
        from dl_engine import find_player_option
        page = self._page({
            "options": [
                {"url": "https://vidzy.org/embed-french.html", "label": "Télécharger en FRENCH"},
                {"url": "https://vidzy.org/embed-true.html", "label": "Télécharger en TRUEFRENCH"},
            ],
            "videos": 0, "streams": [], "title": "Film",
        })
        url, label = find_player_option(page)
        assert url == "https://vidzy.org/embed-true.html"
        assert "TRUEFRENCH" in label

    def test_url_relative_au_protocole(self):
        from dl_engine import page_state
        page = self._page({"options": [{"url": "//vidzy.org/embed-x.html", "label": "VF"}],
                           "videos": 0, "streams": [], "title": "Film"})
        assert page_state(page)["options"][0]["url"] == "https://vidzy.org/embed-x.html"


# ---------------------------------------------------------------------------
# dl_engine — résolution des anciens liens `/123456-slug`
# ---------------------------------------------------------------------------
class TestResolveLegacyUrl:
    """Un vieux lien renvoyant l'accueil doit être résolu vers le newsid actuel."""

    OLD = "https://french-stream.net/168658-wedding-nightmare-film-streaming-comp"
    NEW = "https://french-stream.net/index.php?newsid=15126436"

    def test_requete_depuis_ancien_slug(self):
        from dl_engine import legacy_film_queries
        assert legacy_film_queries(self.OLD) == [
            "wedding nightmare",
            "wedding nightmare film streaming comp",
        ]

    def test_url_deja_actuelle_non_concernee(self):
        from dl_engine import legacy_film_queries
        assert legacy_film_queries(self.NEW) == []
        assert legacy_film_queries("https://example.com/123-un-film") == []

    def test_resolution_vers_nouveau_lien(self):
        from dl_engine import SEARCH_RESULTS_JS, resolve_legacy_url

        class FakePage:
            def __init__(self):
                self.goto_urls = []

            def goto(self, url, **kwargs):
                self.goto_urls.append(url)

            def evaluate(self, js, tokens):
                assert js == SEARCH_RESULTS_JS
                assert "wedding" in tokens
                return [{
                    "url": TestResolveLegacyUrl.NEW,
                    "title": "Wedding Nightmare : Deuxième Partie",
                    "score": 2,
                }]

        logs = []
        page = FakePage()
        assert resolve_legacy_url(page, self.OLD, log=logs.append) == self.NEW
        assert any("do=search" in u for u in page.goto_urls)
        assert any("Nouveau lien trouvé" in m for m in logs)

    def test_aucun_resultat_garde_url_originale(self):
        from dl_engine import resolve_legacy_url

        class FakePage:
            def goto(self, url, **kwargs):
                pass

            def evaluate(self, js, tokens):
                return []

        assert resolve_legacy_url(FakePage(), self.OLD) == self.OLD


# ---------------------------------------------------------------------------
# dl_engine — options de téléchargement HLS (vidéo / MP3)
# ---------------------------------------------------------------------------
class TestHlsDownloadOptions:
    """La commande yt-dlp doit refléter le mode et la qualité choisis."""

    @staticmethod
    def _commande(hls):
        import io
        from unittest.mock import Mock, patch

        proc = Mock()
        proc.poll.return_value = None
        proc.stdout = io.StringIO("")
        with patch("dl_engine.subprocess.Popen", return_value=proc) as popen:
            hls.start()
            hls._run = False
        return popen.call_args[0][0]

    def test_qualite_video_240p(self):
        import dl_engine

        hls = dl_engine.HlsDownload(
            "https://exemple/master.m3u8", "Film", "https://referer",
            out_dir="D", mode="video", quality="240p",
        )
        cmd = self._commande(hls)
        assert "height<=240" in cmd[cmd.index("-f") + 1]
        assert "--merge-output-format" in cmd
        assert "--extract-audio" not in cmd
        assert hls.out_file.endswith(".mp4")

    def test_mode_audio_mp3(self):
        import dl_engine

        hls = dl_engine.HlsDownload(
            "https://exemple/master.m3u8", "Film", "https://referer",
            out_dir="D", mode="Audio MP3", quality="1080p",
            audio_bitrate="320k",
        )
        cmd = self._commande(hls)
        assert cmd[cmd.index("-f") + 1] == "bestaudio/best"
        assert "--extract-audio" in cmd
        assert cmd[cmd.index("--audio-quality") + 1] == "320K"
        assert "--merge-output-format" not in cmd
        assert hls.out_file.endswith(".mp3")


# ---------------------------------------------------------------------------
# browser_view — mapping de coordonnées de la visionneuse intégrée
# ---------------------------------------------------------------------------
class TestBrowserViewerMapping:
    """Vérification du calcul des coordonnées canevas -> page (navigation intégrée)."""

    def _make_viewer(self):
        # Fake widget minimal (pas d'écran, pas de Tk) pour tester la pure logique.
        import browser_view

        class FakeCanvas:
            def __init__(self):
                self._w = 640
                self._h = 400

            def winfo_width(self):
                return self._w

            def winfo_height(self):
                return self._h

        fk = FakeCanvas()
        viewer = object.__new__(browser_view.BrowserViewer)
        viewer.canvas = fk
        viewer._page_w = browser_view.VIEWPORT_W
        viewer._page_h = browser_view.VIEWPORT_H
        return viewer

    def test_mapping_coin_haut_gauche(self):
        viewer = self._make_viewer()
        px, py = viewer._canvas_to_page(0, 0)
        assert px == 0 and py == 0

    def test_mapping_coin_bas_droit(self):
        viewer = self._make_viewer()
        px, py = viewer._canvas_to_page(640, 400)
        assert px == 1280 and py == 800

    def test_mapping_milieu(self):
        viewer = self._make_viewer()
        px, py = viewer._canvas_to_page(320, 200)
        assert px == 640 and py == 400

    def test_mapping_ne_jamais_négatif(self):
        viewer = self._make_viewer()
        px, py = viewer._canvas_to_page(-50, -20)
        assert px == 0 and py == 0

