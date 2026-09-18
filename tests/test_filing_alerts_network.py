"""Le cas JPM, en vrai — la seule chose que les fixtures ne portent pas.

Marqué `network` (hit `data.sec.gov`), skippé sans `SEC_EDGAR_USER_AGENT` :
la SEC bannit par IP les appels sans User-Agent, et le déblocage est manuel.

**Pourquoi ce fichier existe.** JPM est le pire cas du dépôt : 26 173 dépôts
dans `filings.recent`, 4,5 Mo d'index, 70 pages supplémentaires et une fenêtre
glissante de 12 mois là où le défaut en demande 24. Le figer en fixture
coûterait 2,9 Mo, soit dix fois le plus gros fichier de `tests/fixtures/`, pour
une propriété que WFC prouve déjà à 128 Ko. Le compromis : **la propriété est
verrouillée hors réseau sur WFC, et la TAILLE réelle est vérifiée ici, une fois,
quand le réseau est là.** Un chantier futur qui casserait le parcours sur un
gros déposant le verrait donc en lançant la suite complète — la commande que
`CLAUDE.md` impose avant tout merge de bump.

Une seule requête, sous `SEC_LIMITER`, sur un fichier que `/filings` télécharge
de toute façon.
"""

from __future__ import annotations

import asyncio
import json
import os
import time

import httpx
import pytest

from app.config import SEC_EDGAR_DATA_URL, SEC_EDGAR_USER_AGENT
from app.services import filing_alerts as fa
from app.services.edgar import SEC_LIMITER

pytestmark = pytest.mark.network

JPM_CIK = "0000019617"


@pytest.mark.skipif(
    not os.environ.get("SEC_EDGAR_USER_AGENT"),
    reason="SEC_EDGAR_USER_AGENT absent : la SEC bannit par IP les appels sans User-Agent",
)
def test_the_biggest_filer_of_the_repo_stays_fast_and_small():
    async def fetch() -> bytes:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(60.0, connect=15.0),
            headers={"User-Agent": SEC_EDGAR_USER_AGENT or ""},
        ) as client:
            await SEC_LIMITER.acquire()
            resp = await client.get(
                f"{SEC_EDGAR_DATA_URL}/submissions/CIK{JPM_CIK}.json"
            )
            resp.raise_for_status()
            return resp.content

    raw = asyncio.run(fetch())
    # Mesuré le 2026-09-18 : 4 525,5 Ko. La borne est large — c'est l'ordre de
    # grandeur qui compte, pas la valeur du jour.
    assert len(raw) > 1_000_000

    submissions = json.loads(raw)
    start = time.perf_counter()
    extracted = fa.extract_alerts(submissions)
    parse_seconds = time.perf_counter() - start

    # Mesuré : 14,8 ms de parcours sur 26 173 dépôts. Une seconde est deux
    # ordres de grandeur au-dessus — la borne attrape une régression de
    # complexité, pas une machine lente.
    assert parse_seconds < 1.0

    index = extracted["index"]
    assert index["filings_scanned"] > 10_000
    assert index["extra_pages_not_fetched"] > 0
    assert index["eight_k_without_items"] == 0

    payload = fa.build_payload(extracted, today=__import__("datetime").date.today())
    # La fenêtre glissante : demander 24 mois n'en examine que ~12.
    assert payload["coverage"]["depth_examined_months"] < 24
    assert payload["coverage"]["window_fully_covered"] is False

    envelope = json.dumps(
        {
            "source": "edgar",
            "data": payload,
            "symbol": "JPM",
            "family": "filing_alerts",
        },
        ensure_ascii=False,
    ).encode()
    # `/filings` sert 4,5 Mo sur ce même émetteur et est REFUSÉ par le plafond
    # MCP. Cette famille en sert moins de 20 Ko à partir du même fichier.
    assert len(envelope) < 20_000
