"""Extraction des fixtures RÉELLES des cônes de volatilité réalisée.

Fige sur disque les séries qui servent aux tests hors réseau : l'historique
COMPLET (`period=max`, intervalle `1d`, série ajustée telle que le back la
sert) de quatre cotations, chacune choisie pour la décision qu'elle protège.

Aucune donnée synthétique, aucun mock : les tests tournent sur les clôtures
réellement servies par `YFinanceService.get_history`, simplement figées à une
date. Ré-extraire **fait bouger les nombres attendus** de
`tests/test_volatility_cones.py` : c'est voulu — un nombre attendu qui ne bouge
pas quand la donnée bouge ne teste rien.

Usage :

    python -m scripts.extract_cone_fixtures
    python -m scripts.extract_cone_fixtures --cutoff 2026-10-09

**Pourquoi l'historique COMPLET et pas cinq ans comme `extract_risk_fixtures`.**
Un cône situe la volatilité du moment dans son PROPRE historique : une fixture
tronquée ne testerait pas la grandeur servie, elle en testerait une autre. Le
poids est assumé — mesuré sous 1 Mo pour les quatre, du même ordre que
`tests/fixtures/pence_total_return/`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import date, datetime, timezone
from pathlib import Path

from app.cache import Cache
from app.services.risk import last_closed_session_date, parse_closes
from app.services.volatility_cones import LOOKBACK_PERIOD
from app.services.yfinance_service import YFinanceService

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "cones"

#: Chaque cotation protège une décision NOMMÉE. Ajouter une entrée sans dire
#: laquelle, c'est ajouter du poids sans ajouter de garde.
SYMBOLS: dict[str, str] = {
    # Témoin positif et le plus long historique du panel : c'est lui qui mesure
    # le poids du payload sur 46 ans de cotation, et qui prouve que les huit
    # fenêtres sont servies quand l'historique suffit.
    "AAPL": "témoin positif, historique le plus long (1980-12-12)",
    # Sous-unité GBp ET place de Londres : la série servie est RECONSTRUITE
    # depuis `Close` + `Dividends`, et c'est la cotation sur laquelle
    # l'invariance d'unité est mesurée au lieu d'être supposée.
    "RIO.L": "sous-unité GBp, série reconstruite, place de Londres",
    # EUR, XETRA : la seule du jeu dont la devise de cotation n'est pas le
    # dollar. Elle garde la décision « aucune conversion de change », celle qui
    # sépare ce chiffre de `volatility_annualized_pct.eur` de /portfolio/risk.
    "AIXA.DE": "EUR, devise de cotation servie sans conversion",
    # LE CAS DE REFUS. 457 séances au 2026-10-09, GARCH entièrement `null` en
    # `insufficient_history` : cinq fenêtres sur huit sont servies, trois
    # refusées avec leurs deux comptes. C'est la fixture qui garde le fait que
    # le cône NE DOIT PAS hériter du seuil de 1 000 séances de /volatility.
    "TTAN": "cas de REFUS partiel : 457 séances, 5 fenêtres servies sur 8",
}


async def extract(cutoff_override: str | None = None) -> None:
    cutoff = (
        date.fromisoformat(cutoff_override)
        if cutoff_override
        else last_closed_session_date(datetime.now(tz=timezone.utc))
    )
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(tz=timezone.utc).isoformat(timespec="seconds")

    # `Cache()` sans `connect()` : no-op, donc extraction reproductible depuis
    # la source et jamais depuis une entrée Redis tiède.
    service = YFinanceService(cache=Cache())
    try:
        for symbol, why in SYMBOLS.items():
            rows = await service.get_history(
                symbol, period=LOOKBACK_PERIOD, interval="1d"
            )
            closes = parse_closes(rows, cutoff)
            if not closes:
                raise SystemExit(f"{symbol} : aucune clôture exploitable")
            payload = {
                "symbol": symbol,
                "protects": why,
                "source": "yfinance",
                "period": LOOKBACK_PERIOD,
                "interval": "1d",
                "auto_adjust": True,
                "cutoff": cutoff.isoformat(),
                "extracted_at": stamp,
                "closes": {d.isoformat(): v for d, v in sorted(closes.items())},
            }
            path = FIXTURES_DIR / f"closes_{symbol.replace('.', '_')}.json"
            # Compact : 29 000 points écrits avec un retour à la ligne par
            # point pèseraient quatre fois plus pour la même information.
            path.write_text(
                json.dumps(payload, separators=(",", ":")), encoding="utf-8"
            )
            print(f"{path.name} : {len(closes)} séances ({why})")
    finally:
        await service.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cutoff",
        default=None,
        help="date ISO de dernière séance close ; par défaut l'horloge de la place",
    )
    args = parser.parse_args(argv)
    asyncio.run(extract(args.cutoff))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
