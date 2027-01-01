"""D311-3 : la sonde du rapport ONU sort en 3 sans rien écrire quand l'hôte refuse.

Mesuré le 2027-01-01 : l'OHCHR répond 403 au poste comme à la production. Une
sonde qui écrirait une page d'erreur sous le nom du rapport ferait lire du
HTML à `parse_ohchr`, et conclurait sur un document qui n'en est pas un.
"""

from __future__ import annotations

import httpx
import pytest

from scripts import measure_d311_3_pypdf as M


class _Reponse:
    def __init__(self, status_code: int, content: bytes) -> None:
        self.status_code = status_code
        self.content = content


@pytest.fixture
def rapport(tmp_path, monkeypatch):
    chemin = tmp_path / "ohchr.pdf"
    monkeypatch.setattr(M, "RAPPORT_ONU", chemin)
    return chemin


def test_un_refus_403_sort_en_3_sans_rien_ecrire(rapport, monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda *a, **k: _Reponse(403, b"<html>Forbidden</html>"))
    assert M._fetch() == 3
    assert not rapport.exists()


def test_une_page_200_qui_n_est_pas_un_pdf_sort_en_3(rapport, monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda *a, **k: _Reponse(200, b"<html>captcha</html>"))
    assert M._fetch() == 3
    assert not rapport.exists()


def test_une_erreur_de_transport_sort_en_3(rapport, monkeypatch):
    def leve(*a, **k):
        raise httpx.ConnectError("refus")

    monkeypatch.setattr(httpx, "get", leve)
    assert M._fetch() == 3
    assert not rapport.exists()


def test_un_vrai_pdf_est_ecrit(rapport, monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda *a, **k: _Reponse(200, b"%PDF-1.7 ..."))
    assert M._fetch() == 0
    assert rapport.read_bytes().startswith(b"%PDF")
