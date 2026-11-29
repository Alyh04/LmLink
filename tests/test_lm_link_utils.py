"""Tests du module utilitaire partagé lm_link_utils (logique pure sans réseau)."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))


class TestParseSeasonEpisode:
    """Extraction saison/épisode depuis les titres de séries."""

    def test_format_s_exx(self):
        from lm_link_utils import parse_season_episode
        assert parse_season_episode("Peaky Blinders S05E03") == (5, 3)

    def test_format_s_xe_x(self):
        from lm_link_utils import parse_season_episode
        assert parse_season_episode("Monarch S6E3") == (6, 3)

    def test_format_1x05(self):
        from lm_link_utils import parse_season_episode
        assert parse_season_episode("Stranger Things 1x05") == (1, 5)

    def test_format_saison_episode(self):
        from lm_link_utils import parse_season_episode
        assert parse_season_episode("Breaking Bad saison 2 - épisode 4") == (2, 4)

    def test_format_season_episode_anglais(self):
        from lm_link_utils import parse_season_episode
        assert parse_season_episode("The Office season 1 episode 5") == (1, 5)

    def test_aucun_pattern_retourne_none(self):
        from lm_link_utils import parse_season_episode
        assert parse_season_episode("Un simple film") is None
        assert parse_season_episode("") is None
        assert parse_season_episode(None) is None

    def test_priorite_a_sxxexx(self):
        from lm_link_utils import parse_season_episode
        # "saison 3" ne doit pas primer sur S01E02 présent en clair
        assert parse_season_episode("Solo saison 3 S01E02") == (1, 2)


class TestReformatSeriesTitle:
    """Nommage final des fichiers avec la mention saison/épisode."""

    def test_ajoute_tag_se(self):
        from lm_link_utils import reformat_series_title
        assert reformat_series_title("Peaky Blinders - S05E03") == "Peaky Blinders - S05E03"

    def test_normalise_petites_lettres(self):
        from lm_link_utils import reformat_series_title
        assert reformat_series_title("Cobra Kai s1e5") == "Cobra Kai - S01E05"

    def test_normalise_format_1x05(self):
        from lm_link_utils import reformat_series_title
        assert reformat_series_title("Stranger Things 1x05") == "Stranger Things - S01E05"

    def test_titre_sans_se_est_inchange(self):
        from lm_link_utils import reformat_series_title
        assert reformat_series_title("Un film sans série") == "Un film sans série"

    def test_valeur_vide_retourne_vide(self):
        from lm_link_utils import reformat_series_title
        assert reformat_series_title("") == ""

    def test_titre_seul_sans_nom_fall_back_video(self):
        from lm_link_utils import reformat_series_title
        assert reformat_series_title("saison 1 episode 2") == "video - S01E02"


class TestPickM3u8:
    """Sélection du flux : le master doit primer sur une piste index/audio."""

    def test_master_avant_index(self):
        from lm_link_utils import pick_m3u8
        master = "https://v6.vidzy.org/hls/master.m3u8?t=abc"
        index = "https://v6.vidzy.org/hls/index-v1-a1.m3u8?t=abc&long=1"
        assert pick_m3u8([index, master]) == master

    def test_liste_vide(self):
        from lm_link_utils import pick_m3u8
        assert pick_m3u8([]) is None
        assert pick_m3u8(None) is None


class TestApplyImpersonation:
    """La cible impersonnée doit être normalisée et réellement disponible."""

    def test_cible_disponible_est_normalisee(self, monkeypatch):
        import lm_link_utils
        from yt_dlp.networking.impersonate import ImpersonateTarget

        supported = [ImpersonateTarget(client="chrome", version="131",
                                       os="windows", os_version="10")]
        monkeypatch.setattr(lm_link_utils, "_supported_impersonate_targets",
                            lambda: supported)

        opts = lm_link_utils.apply_impersonation({}, ("Chrome-133", "Chrome-131"))
        assert str(opts["impersonate"]) == "chrome-131"

    def test_aucune_cible_disponible(self, monkeypatch):
        import lm_link_utils
        monkeypatch.setattr(lm_link_utils, "_supported_impersonate_targets", lambda: [])
        opts = lm_link_utils.apply_impersonation({"impersonate": "ancienne"})
        assert "impersonate" not in opts


class TestDownloadOptions:
    """Choix vidéo/audio, qualité et bitrate MP3."""

    def test_normalise_mode(self):
        from lm_link_utils import normalize_mode
        assert normalize_mode("Vidéo (MP4)") == "video"
        assert normalize_mode("Audio MP3") == "audio"
        assert normalize_mode(None) == "video"

    def test_hauteur_depuis_qualite(self):
        from lm_link_utils import height_from_quality
        assert height_from_quality("1080p") == 1080
        assert height_from_quality("240") == 240
        assert height_from_quality("Meilleure disponible") is None

    def test_format_video(self):
        from lm_link_utils import QUALITY_BEST, ytdlp_format
        assert ytdlp_format("video", QUALITY_BEST) == "bestvideo+bestaudio/best"
        fmt = ytdlp_format("video", "240p")
        assert "height<=240" in fmt
        assert fmt.endswith("/best")

    def test_format_audio(self):
        from lm_link_utils import ytdlp_format
        assert ytdlp_format("Audio MP3", "1080p") == "bestaudio/best"

    def test_qualite_et_postprocesseur_mp3(self):
        from lm_link_utils import audio_postprocessor, audio_quality
        assert audio_quality("192k") == "192K"
        pp = audio_postprocessor("320k")
        assert pp["key"] == "FFmpegExtractAudio"
        assert pp["preferredcodec"] == "mp3"
        assert pp["preferredquality"] == "320"

    def test_resolutions_master_hls(self, monkeypatch):
        import io
        import lm_link_utils

        playlist = (
            "#EXTM3U\n"
            "#EXT-X-STREAM-INF:BANDWIDTH=100,RESOLUTION=640x360\n360.m3u8\n"
            "#EXT-X-STREAM-INF:BANDWIDTH=900,RESOLUTION=1920x1080\n1080.m3u8\n"
        )
        monkeypatch.setattr(
            lm_link_utils, "urlopen",
            lambda req, timeout=10: io.BytesIO(playlist.encode("utf-8")),
        )
        assert lm_link_utils.hls_resolutions("https://exemple/master.m3u8") == [1080, 360]


class TestSafeName:
    """Assainissement des noms de fichiers."""

    def test_caracteres_invalides_retires(self):
        from lm_link_utils import safe_name
        name = safe_name('film:partie"1"<HD>|ok?')
        for bad in '<>:"/\\|?*':
            assert bad not in name

    def test_valeur_vide_retourne_stream(self):
        from lm_link_utils import safe_name
        assert safe_name("") == "stream"

    def test_troncature_a_120(self):
        from lm_link_utils import safe_name
        assert len(safe_name("x" * 300)) == 120


class TestAutostartPlayback:
    """L'autoplay doit parcourir toutes les frames, y compris cross-origin."""

    def test_toutes_les_frames_sont_essayees(self):
        from lm_link_utils import autostart_playback

        class Frame:
            def __init__(self, result):
                self.result = result
                self.called = False

            def evaluate(self, js):
                self.called = True
                if self.result == "raise":
                    raise RuntimeError("frame cross-origin")
                return self.result

        frames = [Frame("raise"), Frame(False), Frame(True)]
        page = type("Page", (), {"frames": frames})()
        assert autostart_playback(page) is True
        assert all(f.called for f in frames)

    def test_aucune_frame_ne_leve_derreur(self):
        from lm_link_utils import autostart_playback

        class Frame:
            def evaluate(self, js):
                raise RuntimeError("bloqué")

        page = type("Page", (), {"frames": [Frame()]})()
        assert autostart_playback(page) is False


class TestIsStreamingSite:
    """Détection des sites de streaming."""

    def test_detecte_sites_connus(self):
        from lm_link_utils import is_streaming_site
        assert is_streaming_site("https://french-stream.one/film/xyz")
        assert is_streaming_site("http://vidzy.io/watch/abc")

    def test_ignore_urls_normales(self):
        from lm_link_utils import is_streaming_site
        assert not is_streaming_site("https://www.youtube.com/watch?v=abc")
        assert not is_streaming_site("")
