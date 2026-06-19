"""Smoke test réseau : Form 4 EOG via edgartools, extraction au moins 1 filing parsé.

Marqué `network`, skippé si EDGAR_IDENTITY absent (anti-hang headless, cf. PR #12).
Borné à head(5) pour limiter le coût réseau (1 fetch SEC par filing).
"""

from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.network


@pytest.mark.skipif(
    not os.environ.get("EDGAR_IDENTITY"),
    reason="EDGAR_IDENTITY absent : skip pour éviter le prompt interactif edgartools",
)
def test_form4_extraction_eog_head5():
    from edgar import Company

    from app.services.edgar_smart_money import extract_market_transactions

    filings = Company("EOG").get_filings(form="4").head(5)
    filings_list = list(filings)
    assert len(filings_list) > 0, "EOG devrait avoir des Form 4 récents"

    parsed_ok = 0
    for filing in filings_list:
        try:
            form4 = filing.obj()
        except Exception:
            continue
        if form4 is None:
            continue
        parsed_ok += 1
        insider = getattr(form4, "insider_name", None) or "?"
        # Smoke : le helper d'extraction ne doit pas crasher sur un Form4 réel.
        _ = extract_market_transactions(form4, insider)
    assert parsed_ok >= 1, "Aucun Form 4 parsé : indice d'un casse-tête edgartools"
