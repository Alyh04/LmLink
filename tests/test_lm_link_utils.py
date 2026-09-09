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
