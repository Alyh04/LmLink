"""Tests du serveur local de l'extension (logique pure).

Ces tests vérifient les fonctions utilitaires sans démarrer le serveur HTTP
ni effectuer de téléchargement réseau réel.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))


class TestLocalServerSafeName:
    """Vérification de l'assainissement des noms de fichiers."""

    def test_caracteres_invalides_retires(self):
        from local_server import _safe_name
        name = _safe_name('film:partie"1"<HD>')
        for bad in '<>:"/\\|?*':
            assert bad not in name

    def test_valeur_vide_retourne_stream(self):
        from local_server import _safe_name
        assert _safe_name("") == "stream"
        assert _safe_name(None) == "stream"

    def test_longueur_limitee(self):
        from local_server import _safe_name
        assert len(_safe_name("x" * 500)) <= 120


class TestLocalServerPort:
    """Port du serveur local fixe et documenté."""

    def test_port_defini(self):
        from local_server import PORT
        assert isinstance(PORT, int)
        assert 1000 < PORT < 65535
