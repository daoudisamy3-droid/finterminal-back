"""Fige les fixtures B3 et BCE du chantier `b3-market-cap`. RÉSEAU, LECTURE SEULE.

    python -m scripts.extract_b3_fixtures

Aucune écriture en base, aucun DDL. Le script rejoue les appels de la mesure du
2026-09-20 et réécrit `tests/fixtures/b3/`. **Les ré-extraire fait bouger les
nombres attendus des tests, et c'est voulu** : un nombre attendu qui ne bouge
pas quand la donnée bouge ne teste rien.

CHAQUE FIXTURE PROTÈGE UNE DÉCISION NOMMÉE
-------------------------------------------
Ajouter une racine ici sans dire ce qu'elle garde, c'est ajouter du poids sans
ajouter de garde.

| racine / série | la décision qu'elle protège |
|---|---|
| `QQQQQQ` | **le faux vert grave** : six lettres, racine inexistante, HTTP 200 et la fiche de l'ETF `QQQQ` (30 000 actions, `codeCVM: "0"`) |
| `ZZZZ` | second faux vert : « ISIN GENERIC », 2 actions, `codeCVM: "0"` |
| `XXXX` | troisième : « RCS », 1 action, `codeCVM: "0"` — trois fiches différentes, un seul témoin commun |
| `EMBR` | **les deux témoins ne suffisent pas** : EMBRAST passe les deux (`codeCVM: "917848"`, `code: "EMBR"`) et n'est pas Embraer |
| `PETR` | la fiche de référence : ON et PN séparés, `codeCVM` et `code` concordants, `GetDetail` déclarant `PETR3` et `PETR4` |
| `USIM` | deux classes préférentielles vivantes (`USIM5`, `USIM6`) pour UN seul `numberPreferredShares` |
| `WEGE` | `numberPreferredShares` à `0` : un fait, pas un trou — et pas un dénominateur |
| `JBSS` | le code de négociation **contredit** : « JBS N.V. » ne déclare plus que `JBSS32` |
| `CSRN` | `GetDetail` **silencieux** (aucun code servi) sur un émetteur bien réel — le silence n'est pas une contradiction |
| `B3SA` | la racine qui porte un CHIFFRE, que `[A-Z]{4}` laissait tomber |
| EUR/USD + EUR/BRL | le croisement de change, les deux jambes du même jour |
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.cache import Cache  # noqa: E402
from app.services import b3_listed  # noqa: E402
from app.services.ecb import EcbClient  # noqa: E402

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "b3"

# Les racines RÉELLES, et ce qu'elles gardent (cf. le tableau du docstring).
REAL_ROOTS = ("PETR", "USIM", "WEGE", "JBSS", "CSRN", "B3SA", "EMBR")

# Les sondes qui n'existent pas. B3 répond 200 à toutes les trois.
FALSE_GREEN_ROOTS = ("QQQQQQ", "ZZZZ", "XXXX")

FX_WINDOW_DAYS = 20


def _supplement_raw(root: str) -> dict | None:
    """La fiche BRUTE, sans la garde — une fixture doit porter ce que la source sert.

    `b3_listed.get_supplement` applique `accepts_supplement` et rend `None` sur
    les faux verts : geler sa sortie ne figerait donc jamais les trois fiches
    que les tests existent pour refuser.
    """
    decoded = b3_listed.call(
        "GetListedSupplementCompany", {"issuingCompany": root, "language": "pt-br"}
    )
    if isinstance(decoded, list) and decoded and isinstance(decoded[0], dict):
        return decoded[0]
    return None


def _trim(fiche: dict | None) -> dict | None:
    """Retire les trois sous-listes volumineuses, hors périmètre de ce chantier.

    `cashDividends` (343 lignes pour Petrobras), `stockDividends` et
    `subscriptions` sont le chantier SUIVANT ; les figer ici ferait grossir la
    fixture de deux ordres de grandeur pour des champs qu'aucun test ne lit.
    """
    if fiche is None:
        return None
    return {
        key: value
        for key, value in fiche.items()
        if key not in ("cashDividends", "stockDividends", "subscriptions")
    }


async def main() -> int:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")

    supplements: dict[str, dict | None] = {}
    details: dict[str, dict | None] = {}
    for root in REAL_ROOTS:
        fiche = _supplement_raw(root)
        supplements[root] = _trim(fiche)
        code_cvm = str((fiche or {}).get("codeCVM") or "").strip()
        details[root] = (
            b3_listed.get_detail(code_cvm) if code_cvm and code_cvm != "0" else None
        )
        print(f"{root} : fiche {'servie' if fiche else 'absente'}")

    false_greens = {root: _trim(_supplement_raw(root)) for root in FALSE_GREEN_ROOTS}
    for root, fiche in false_greens.items():
        print(f"{root} : {(fiche or {}).get('tradingName')!r}")

    (FIXTURES_DIR / "supplements.json").write_text(
        json.dumps(
            {"extracted_at": stamp, "source": "B3 GetListedSupplementCompany",
             "fiches": supplements},
            indent=1, ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (FIXTURES_DIR / "details.json").write_text(
        json.dumps(
            {"extracted_at": stamp, "source": "B3 GetDetail", "fiches": details},
            indent=1, ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (FIXTURES_DIR / "false_greens.json").write_text(
        json.dumps(
            {"extracted_at": stamp, "source": "B3 GetListedSupplementCompany",
             "fiches": false_greens},
            indent=1, ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    client = EcbClient(cache=Cache())
    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=FX_WINDOW_DAYS)
    try:
        usd = await client.get_reference_rates("USD", start, today)
        brl = await client.get_reference_rates("BRL", start, today)
    finally:
        await client.close()
    if not usd or not brl:
        raise SystemExit("BCE : une des deux séries est indisponible, extraction abandonnée")
    (FIXTURES_DIR / "ecb_rates.json").write_text(
        json.dumps(
            {
                "extracted_at": stamp,
                "series_usd": EcbClient.FX_REFERENCE_SERIES.format(currency="USD"),
                "series_brl": EcbClient.FX_REFERENCE_SERIES.format(currency="BRL"),
                "start": start.isoformat(),
                "end": today.isoformat(),
                "usd_per_eur": usd,
                "brl_per_eur": brl,
            },
            indent=1,
        ),
        encoding="utf-8",
    )
    print(f"BCE : {len(usd)} taux USD, {len(brl)} taux BRL")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
