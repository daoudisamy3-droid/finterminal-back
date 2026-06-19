"""Smoke test edgartools : confirme l'import et un appel basique vers EDGAR.

Marqué `network` (hit EDGAR). Skippé si EDGAR_IDENTITY est absente, sinon
edgartools déclenche un prompt interactif qui hang en headless / CI.

edgartools v5.36 lit EDGAR_IDENTITY depuis l'env à chaque requête
(httprequests.py) : pas d'appel à `set_identity()` nécessaire.
"""

from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.network


@pytest.mark.skipif(
    not os.environ.get("EDGAR_IDENTITY"),
    reason="EDGAR_IDENTITY absent : skip pour éviter le prompt interactif edgartools",
)
def test_edgartools_resolves_cik_for_eog():
    from edgar import Company

    cik = Company("EOG").cik
    assert isinstance(cik, int) and cik > 0
