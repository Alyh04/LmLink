"""Tests du serveur local de l'extension (logique pure, sans HTTP)."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))

import local_server  # noqa: E402


class TestPendingRequests:
    """Les demandes de l'extension sont transmises à l'application via la file."""

    def setup_method(self):
        local_server.drain_pending()

    def test_notification_et_consommation(self):
        local_server._notify("https://french-stream.one/film/x", "m3u8", "https://exemple.fr/")
        pending = local_server.drain_pending()
        assert pending == [{
            "url": "https://french-stream.one/film/x",
            "kind": "m3u8",
            "referer": "https://exemple.fr/",
        }]

    def test_file_videe_apres_consommation(self):
        local_server._notify("https://exemple.fr/video", "page", "")
        assert len(local_server.drain_pending()) == 1
        assert local_server.drain_pending() == []


class TestLocalServerPort:
    """Port du serveur local fixe et documenté."""

    def test_port_defini(self):
        assert isinstance(local_server.PORT, int)
        assert 1000 < local_server.PORT < 65535
