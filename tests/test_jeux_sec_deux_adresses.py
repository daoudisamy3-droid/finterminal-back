"""D56 — la SEC range ses jeux récents à une nouvelle adresse.

Tests OFFLINE : le transport HTTP est remplacé, le reste est le code servi.
Mesure : `docs/phase0/jeux-sec-adresses.md` (chaque jeu à UNE des deux adresses).
"""

from __future__ import annotations

import asyncio
import io
import zipfile
from datetime import date

import httpx
import pytest

from scripts import refresh_13f as r13f
from scripts import refresh_discovery_metrics as rdm

NEW = "/files/datastandardsinnovation/data/"
OLD = "/files/structureddata/data/"
TODAY = date(2026, 11, 27)


def _client(statuses: dict[tuple[str, str], int], seen: list[str]) -> httpx.Client:
    """`statuses[(racine, nom du jeu)]` → statut ; tout le reste est en 404."""

    def handle(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        seen.append(path)
        for (root, name), code in statuses.items():
            if path.startswith(root) and path.endswith(f"{name}.zip"):
                return httpx.Response(code, content=b"ZIP")
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handle))


Q2 = "01jun2026-31aug2026_form13f"
Q1 = "01mar2026-31may2026_form13f"


@pytest.mark.parametrize("root", [NEW, OLD])
def test_13f_download_reads_either_address(tmp_path, root):
    with _client({(root, Q2): 200}, []) as client:
        path = r13f.download_dataset(client, 2026, 2, tmp_path)
    assert path.read_bytes() == b"ZIP"


def test_13f_download_404_at_both_addresses_is_unpublished(tmp_path):
    seen: list[str] = []
    with _client({}, seen) as client, pytest.raises(r13f.DatasetUnavailable):
        r13f.download_dataset(client, 2026, 2, tmp_path)
    assert len(seen) == 2


def test_13f_download_outage_is_not_unpublished(tmp_path):
    with _client({(NEW, Q2): 503}, []) as client, pytest.raises(httpx.HTTPStatusError):
        r13f.download_dataset(client, 2026, 2, tmp_path)


def test_13f_resolution_finds_the_quarter_at_the_new_address():
    with _client({(NEW, Q2): 200, (OLD, Q1): 200}, []) as client:
        assert r13f._resolve_quarters(client, None, None, TODAY) == (2026, 2)


def test_13f_resolution_steps_back_only_on_404():
    with _client({(OLD, Q1): 200}, []) as client:
        assert r13f._resolve_quarters(client, None, None, TODAY) == (2026, 1)


def test_13f_resolution_does_not_step_back_on_outage():
    """Un 403 ou un 503 ne dit pas « pas publié » : ne pas écrire l'ancien."""
    with _client({(NEW, Q2): 403, (OLD, Q1): 200}, []) as client:
        with pytest.raises(httpx.HTTPStatusError):
            r13f._resolve_quarters(client, None, None, TODAY)


def _empty_form345() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("SUBMISSION.tsv", "ACCESSION_NUMBER\tFILING_DATE\n")
        zf.writestr("REPORTINGOWNER.tsv", "ACCESSION_NUMBER\tRPTOWNERCIK\n")
        zf.writestr("NONDERIV_TRANS.tsv", "ACCESSION_NUMBER\tTRANS_CODE\n")
    return buffer.getvalue()


def _sec(monkeypatch, answers: dict[tuple[str, str], int | Exception]) -> list[str]:
    seen: list[str] = []

    async def fake_get(url: str, timeout: float = 300.0) -> httpx.Response:
        seen.append(url)
        for (root, quarter), answer in answers.items():
            if root in url and f"{quarter}_form345" in url:
                if isinstance(answer, Exception):
                    raise answer
                return httpx.Response(answer, content=_empty_form345())
        return httpx.Response(404)

    async def fake_upsert(rows, after=None) -> int:
        return len(rows)

    monkeypatch.setattr(rdm, "_sec_get", fake_get)
    monkeypatch.setattr(rdm, "upsert", fake_upsert)
    return seen


def test_insiders_reads_the_newest_set_at_the_new_address(monkeypatch):
    seen = _sec(monkeypatch, {(NEW, "2026q3"): 200, (OLD, "2026q1"): 200})
    asyncio.run(rdm.stage_insiders([], TODAY, {}))
    assert NEW in seen[-1] and seen[-1].endswith("2026q3_form345.zip")
    assert not any("2026q1" in url for url in seen)


def test_insiders_falls_back_to_the_old_address(monkeypatch):
    seen = _sec(monkeypatch, {(OLD, "2026q1"): 200})
    asyncio.run(rdm.stage_insiders([], TODAY, {}))
    assert OLD in seen[-1] and seen[-1].endswith("2026q1_form345.zip")
    assert len(seen) == 8  # quatre trimestres, deux adresses chacun


@pytest.mark.parametrize("failure", [403, 503, httpx.ConnectError("DNS")])
def test_insiders_outage_never_reads_an_older_set(monkeypatch, failure):
    seen = _sec(monkeypatch, {(NEW, "2026q3"): failure, (OLD, "2026q1"): 200})
    with pytest.raises(rdm.IngestionError):
        asyncio.run(rdm.stage_insiders([], TODAY, {}))
    assert not any("2026q1" in url for url in seen)
