"""Fige les fixtures RÉELLES du lot « stress tests historiques ».

    python -m scripts.extract_stress_fixtures [--out tests/fixtures/stress]

**Zéro mock, zéro série synthétique.** Les séries écrites ici sont celles que
Yahoo et la BCE servent, telles quelles. Les ré-extraire **fait bouger les
nombres attendus** de `tests/test_portfolio_stress.py` — et c'est voulu : un
nombre attendu qui ne bouge pas quand la donnée bouge ne teste rien.

Chaque entrée protège une décision NOMMÉE
-----------------------------------------

- **`^GSPC`** — la série de référence. Elle protège la décision « aucune date
  d'épisode n'est écrite en dur » : sans elle, les six dates deviendraient des
  constantes et plus personne ne pourrait les remesurer hors réseau.
- **`^SP500TR`** — l'alternative sérieuse (rendement total, mais 61 ans de
  moins). Elle protège le CHOIX de `^GSPC` : c'est elle qui prouve que le
  choix de la série ne déplace aucune des six dates.
- **`RIO`** — la ligne la plus profonde du portefeuille (1990-06), 72
  détachements, et donc le plus grand écart mesuré entre rendement total et
  prix seul. Elle protège la décision de reconstruire depuis `Close` et
  `Dividends`.
- **`EOG`** — couverte en 2008 et la seule ligne du panel dont le signe
  s'inverse entre 2008 et 2022. Elle protège le refus de tout verdict : une
  dispersion est une mesure.
- **`AIXA.DE`** — la ligne en EUROS, et la SEULE qui rende la conversion
  observable. Elle protège le bloc de change : deux lignes du portefeuille
  (`AIXA` et `AIXA.DE`) pointent dessus, donc elle protège aussi le compteur
  de sous-jacents DISTINCTS.
- **`TMDX`** — couverte en 2020 et 2022, PAS en 2008. Elle protège la raison
  nommée `no_price_history_before_<date>` sur une couverture PARTIELLE.
- **`TTAN`** — couverte par AUCUN des trois épisodes. Elle protège le cas
  limite : une ligne qui pèse 23,74 % du portefeuille et n'apporte aucun
  rendement à aucune somme. C'est elle qui rend la sous-estimation visible.
- **`RIO.L`** — n'est PAS une ligne du portefeuille. Elle est là parce qu'elle
  cote en **GBp** : c'est le seul symbole du panel qui vérifie que la
  reconstruction du rendement total s'applique bien à une sous-unité sur la
  profondeur d'un épisode, et donc que `Adj Close` n'est jamais relu.

**Les séries sont TRONQUÉES aux fenêtres de recherche, et `first_session` est
écrit À PART.** C'est la seconde moitié de la décision : le ratio de rendement
total entre le pic et le creux ne dépend que des coupons de l'intervalle, donc
une tranche de fenêtre le reproduit EXACTEMENT, tandis qu'une série `max`
pèserait ~2 Mo par symbole en fixture. Mais la PROFONDEUR, elle, ne se déduit
pas d'une tranche — elle est écrite comme un fait mesuré, et c'est exactement
ce que `LineInput.first_session` existe pour porter.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

#: Les symboles figés, et la décision que chacun protège (cf. le docstring).
SYMBOLS: dict[str, str] = {
    "^GSPC": "serie de reference : aucune date d'episode ecrite en dur",
    "^SP500TR": "l'alternative : le choix de serie ne deplace pas les dates",
    "RIO": "la plus profonde, 72 detachements : le rendement TOTAL",
    "EOG": "signe inverse entre 2008 et 2022 : aucun verdict",
    "AIXA.DE": "la ligne EUR : le bloc de change, et le sous-jacent en double",
    "TMDX": "couverture PARTIELLE : no_price_history_before_<date>",
    "TTAN": "couverte par AUCUN episode : la sous-estimation visible",
    "RIO.L": "cote en GBp : Adj Close n'est jamais relu",
}

#: Les dernières séances, pour les POIDS. `/portfolio/risk` valorise à la
#: clôture `as_of` ; une fixture sans ces séances ne pourrait pas vérifier que
#: la route de stress sert les MÊMES poids.
RECENT_SESSIONS = 15

#: Séances conservées AVANT chaque fenêtre de recherche, et elles paient deux
#: dettes précises.
#:
#: 1. **Une place peut être fermée le jour du pic.** Mesuré : `RIO.L` n'a
#:    AUCUNE séance le 2022-01-03 (jour férié de substitution à Londres),
#:    alors que c'est le pic du S&P. Sans amorce, la clôture antérieure la plus
#:    proche présente dans la fixture serait celle de la fenêtre PRÉCÉDENTE,
#:    donc un faux de dix-huit mois — et le test vérifierait un artefact de
#:    troncature au lieu du comportement réel.
#: 2. **Un coupon daté de la première séance de la fenêtre** n'aurait pas de
#:    clôture antérieure pour calculer son facteur.
#:
#: Dix séances suffisent aux deux : le plus long pont boursier mesuré du panel
#: tient en quatre jours.
WINDOW_LEAD_SESSIONS = 10


class _NoCache:
    """Cache INERTE : une extraction qui lirait un cache figerait une mesure
    d'avant, pas la source."""

    enabled = False

    async def get(self, key: str) -> Any:
        return None

    async def set(self, key: str, value: Any, ttl: int) -> None:
        return None


def _series(symbol: str) -> dict[str, Any]:
    import yfinance as yf

    from app.services.portfolio_stress import EPISODES

    ticker = yf.Ticker(symbol)
    frame = ticker.history(period="max", interval="1d", auto_adjust=False)
    rows: list[tuple[date, float, float]] = []
    for stamp, row in zip(frame.index, frame.to_dict("records")):
        close = row.get("Close")
        if close is None or close != close or close <= 0:
            continue
        amount = row.get("Dividends")
        amount = float(amount) if amount is not None and amount == amount else 0.0
        rows.append((stamp.date(), float(close), amount))
    rows.sort()

    days = [d for d, _, _ in rows]
    keep: set[date] = set()
    for episode in EPISODES:
        inside = [d for d in days if episode.start <= d <= episode.end]
        keep |= set(inside)
        before = [d for d in days if d < episode.start]
        keep |= set(before[-WINDOW_LEAD_SESSIONS:])
    keep |= set(days[-RECENT_SESSIONS:])

    return {
        # La PROFONDEUR, écrite comme un fait et non déduite de la tranche.
        "first_session": rows[0][0].isoformat(),
        "last_session": rows[-1][0].isoformat(),
        "sessions": len(rows),
        "currency": (getattr(ticker, "history_metadata", None) or {}).get("currency"),
        "nonzero_dividends": sum(1 for _, _, a in rows if a > 0),
        # La tranche : trois fenêtres d'épisode plus les dernières séances.
        "rows": [
            [d.isoformat(), c, a] for d, c, a in rows if d in keep
        ],
    }


def _rates() -> dict[str, dict[str, float]]:
    from app.services.ecb import EcbClient
    from app.services.portfolio_stress import EPISODES

    async def _run() -> dict[str, dict[str, float]]:
        client = EcbClient(_NoCache())
        out: dict[str, dict[str, float]] = {}
        for episode in EPISODES:
            out[episode.key] = (
                await client.get_reference_rates("USD", episode.start, episode.end)
                or {}
            )
        # La fenêtre récente, pour les POIDS.
        today = date.today()
        out["recent"] = (
            await client.get_reference_rates(
                "USD", today - timedelta(days=90), today
            )
            or {}
        )
        await client.close()
        return out

    return asyncio.run(_run())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="tests/fixtures/stress")
    args = parser.parse_args(argv)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    series: dict[str, Any] = {}
    for symbol, protects in SYMBOLS.items():
        entry = _series(symbol)
        entry["protects"] = protects
        series[symbol] = entry
        print(
            f"{symbol}: {entry['sessions']} seances, "
            f"{entry['first_session']} -> {entry['last_session']}, "
            f"{len(entry['rows'])} figees"
        )

    (out / "series.json").write_text(
        json.dumps(series, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    rates = _rates()
    (out / "fx.json").write_text(
        json.dumps(rates, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    for key, value in rates.items():
        print(f"fx/{key}: {len(value)} taux")
    print(f"ecrit dans {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
