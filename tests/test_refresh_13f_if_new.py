"""D151 : le passage hebdomadaire ne telecharge le 13F que s'il est neuf.

Hors reseau : l'adresse sondee, le telechargement et la lecture en base sont
remplaces. Le job `thirteenf` ne passe que le 12 de mars, juin, septembre et
decembre, et le jeu de juin-aout 2026 a paru le 14 septembre
(docs/phase0/13f-publication.md).
"""

from __future__ import annotations

import asyncio
from datetime import date

import pytest

from app.services.scheduled_refresh import JOBS
from scripts import refresh_13f


class Downloaded(Exception):
    pass


def _run(monkeypatch, *, published: tuple[int, int], ingested: date | None, **kwargs):
    async def read():
        return ingested

    def download(client, year, quarter, target_dir):
        raise Downloaded(f"{year}-Q{quarter}")

    monkeypatch.setattr(refresh_13f, "_require_user_agent", lambda: "test")
    monkeypatch.setattr(refresh_13f, "load_cusip_to_ticker", lambda: {})
    monkeypatch.setattr(refresh_13f, "_resolve_quarters", lambda *a: published)
    monkeypatch.setattr(refresh_13f, "download_dataset", download)
    monkeypatch.setattr(refresh_13f, "read_thirteenf_published_through", read)
    monkeypatch.setattr(refresh_13f, "engine", None)
    return asyncio.run(refresh_13f.refresh(today=date(2026, 12, 16), **kwargs))


def test_if_new_downloads_nothing_when_the_published_quarter_is_already_ingested(monkeypatch):
    assert _run(monkeypatch, published=(2026, 2), ingested=date(2026, 6, 30), if_new=True) == 0


@pytest.mark.parametrize("ingested", [date(2026, 6, 30), None])
def test_if_new_downloads_a_quarter_newer_than_the_table(monkeypatch, ingested):
    with pytest.raises(Downloaded, match="2026-Q3"):
        _run(monkeypatch, published=(2026, 3), ingested=ingested, if_new=True)


def test_without_the_flag_the_quarter_is_reingested(monkeypatch):
    with pytest.raises(Downloaded):
        _run(monkeypatch, published=(2026, 2), ingested=date(2026, 6, 30))


def test_the_flag_is_read_from_the_command_line(monkeypatch):
    seen = {}

    async def refresh(year=None, quarter=None, today=None, if_new=False):
        seen["if_new"] = if_new
        return 0

    monkeypatch.setattr(refresh_13f, "refresh", refresh)
    assert refresh_13f.main(["--if-new"]) == 0
    assert seen == {"if_new": True}


def test_a_weekly_job_looks_for_a_new_13f_dataset():
    """Le mercredi, apres ses propres fichiers : aucun cron Railway a toucher."""
    job = JOBS["fails_to_deliver"]
    assert job.cron == "0 5 * * 3"
    assert job.steps == (
        ("scripts.refresh_fails_to_deliver",),
        ("scripts.refresh_13f", "--if-new"),
    )
