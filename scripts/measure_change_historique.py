"""D62-0 : quel EUR/USD convertir la courbe, la performance et la saisie datee ?

Rejouable, du poste (Yahoo et BCE, sans cle) :

    .venv/Scripts/python -m scripts.measure_change_historique --transactions mesures/tx.json

`--transactions` est la liste rendue par le MCP `portfolio_transactions` (ordres
et dividendes), gardee hors du depot. Rien n'est ecrit en base ; seuls des taux
publics et des ECARTS en pour cent sont figes dans `docs/phase0/`.

Candidats compares :
  A  « cloture » de la barre quotidienne du jour (le code actuel) ;
  B  fixing BCE du jour (14:15 CET) ;
  C  ouverture de la barre quotidienne suivante.
Reference : derniere heure cotee avant 16:00 a New York, la cloture des lignes
americaines. Seconde reference pour une saisie : l'heure qui finit a 11:00 NY.

REGLES, fixees avant la premiere mesure :
  R1  on change de convention si, en remplacant A par la reference, au moins un
      point de la courbe bouge de 0,5 % ou plus, OU le TWR cumule de
      0,25 point ou plus ;
  R2  le remplacant est le candidat (B ou C) d'ecart absolu MEDIAN le plus
      faible a la reference, et il doit faire mieux que A ;
  controle : avec A, la courbe rejouee doit retomber sur la courbe SERVIE par
      le MCP le 2026-11-28 a 0,01 % pres (`SERVIS`), sinon la reconstruction ne
      vaut rien et on sort en 3. La fenetre s'arrete au 26/11 : le 28 a 06:56
      UTC Yahoo rendait `NaN` pour la cloture du 27 d'AIXA.DE et d'ISDW.L, que
      la production avait en cache (un premier controle, sur le TWR au 27, est
      sorti a 29,91 contre 30,64 pour cette seule raison).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
from datetime import date, timedelta
from pathlib import Path

import yfinance as yf
from curl_cffi import requests as curl_requests

from app.cache import Cache
from app.services.ecb import EcbClient
from app.services.fx import FXService
from app.services.portfolio_service import PortfolioService
from app.services.yfinance_service import YFinanceService

SORTIE = Path("docs/phase0/change-historique.json")
SEUIL_COURBE_PCT = 0.5
SEUIL_TWR_PT = 0.25
SERVIS = {
    "2026-03-03": 71.28829754200584,
    "2026-06-03": 182.1332035250886,
    "2026-07-28": 159.22538044706994,
    "2026-09-09": 302.85511386667304,
    "2026-10-06": 315.9487439965767,
    "2026-11-05": 292.5581448242534,
    "2026-11-25": 305.88380597123364,
    "2026-11-26": 306.72292601286796,
}


class _SerieFixe:
    """FXService reduit a la serie qu'on veut essayer."""

    def __init__(self, serie: dict[str, float]) -> None:
        self.serie = serie

    async def get_eurusd_daily_series(self, period: str) -> dict[str, float]:
        return self.serie


class _Service(PortfolioService):
    transactions: list[dict] = []

    async def _load_transactions(self, db) -> list[dict]:
        return self.transactions

    async def _money_weighted_block(self, db) -> dict:
        return {}


def _ecarts(candidat: dict[str, float], reference: dict[str, float], jours: list[str]) -> dict:
    valeurs = [
        abs(candidat[j] / reference[j] - 1) * 100
        for j in jours
        if j in candidat and j in reference
    ]
    if not valeurs:
        return {"n": 0, "mediane_pct": None, "p90_pct": None, "max_pct": None}
    ordonnees = sorted(valeurs)
    return {
        "n": len(valeurs),
        "mediane_pct": round(statistics.median(valeurs), 4),
        "p90_pct": round(ordonnees[int(0.9 * (len(ordonnees) - 1))], 4),
        "max_pct": round(ordonnees[-1], 4),
    }


def _heure_ny(heures, derniere: int, premiere: int) -> dict[str, float]:
    """Cloture de la derniere barre horaire entre `premiere` et `derniere` h NY."""
    out: dict[str, float] = {}
    for index, row in heures.iterrows():
        local = index.tz_convert("America/New_York")
        valeur = row.get("Close")
        if valeur != valeur or not premiere <= local.hour <= derniere:
            continue
        out[str(local.date())] = float(valeur)
    return out


async def mesurer(args: argparse.Namespace) -> int:
    cutoff = date.fromisoformat(args.jusqu_au)
    _Service.transactions = json.loads(Path(args.transactions).read_text(encoding="utf-8"))

    ticker = yf.Ticker("EURUSD=X", session=curl_requests.Session(impersonate="chrome124"))
    jour = ticker.history(period="1y", interval="1d", auto_adjust=False)
    heures = ticker.history(period="1y", interval="1h", auto_adjust=False)
    fx = FXService(cache=Cache())
    serie_a = await fx.get_eurusd_daily_series("1y")
    ecb = EcbClient(cache=Cache())
    serie_b = await ecb.get_eurusd_reference_rates(cutoff - timedelta(days=365), cutoff)
    if jour.empty or heures.empty or not serie_a or not serie_b:
        sys.stdout.write("source muette, rien de mesure\n")
        return 3

    dates = [str(i.date()) for i in jour.index]
    ouvertures = [float(v) for v in jour["Open"]]
    serie_c = {d: o for d, o in zip(dates[:-1], ouvertures[1:]) if o == o}
    reference = _heure_ny(heures, 15, 12)
    matin = _heure_ny(heures, 10, 9)

    yahoo = YFinanceService(cache=Cache())
    resultats = {}
    for nom, serie in {"A": serie_a, "B": serie_b, "C": serie_c, "ref": reference}.items():
        service = _Service(Cache(), _SerieFixe(serie), yahoo)
        courbe = await service.get_portfolio_history(None, until=cutoff)
        perf = await service.get_portfolio_performance(None, ecb, as_of=cutoff)
        if perf.get("unavailable_reason"):
            sys.stdout.write(f"performance refusee ({nom}) : {perf['unavailable_reason']}\n")
            return 3
        resultats[nom] = {
            "points": {p["date"]: p["value_eur"] for p in courbe["points"]},
            "twr": perf["twr"]["cumulative_pct"],
            "benchmark_twr": perf["benchmark"]["twr_cumulative_pct"],
            "max_drawdown": perf["portfolio"]["drawdown"]["max_drawdown_pct"],
        }
    await ecb.close()
    await yahoo.close()

    ecart_controle = max(
        abs(resultats["A"]["points"][d] / v - 1) * 100 for d, v in SERVIS.items()
    )
    if ecart_controle > 0.01:
        sys.stdout.write(f"controle en echec : courbe rejouee a {ecart_controle} % de la servie\n")
        return 3

    seances = sorted(resultats["A"]["points"])
    portefeuille = {}
    for nom, res in resultats.items():
        ecarts = [
            abs(resultats["A"]["points"][d] / res["points"][d] - 1) * 100
            for d in seances
            if res["points"].get(d) and resultats["A"]["points"].get(d)
        ]
        portefeuille[nom] = {
            "twr_cumule_pct": round(res["twr"], 3),
            "benchmark_twr_cumule_pct": round(res["benchmark_twr"], 3),
            "max_drawdown_pct": round(res["max_drawdown"], 3),
            "ecart_courbe_avec_A_max_pct": round(max(ecarts), 4),
            "ecart_courbe_avec_A_median_pct": round(statistics.median(ecarts), 4),
        }

    taux = {nom: _ecarts(s, reference, seances) for nom, s in
            {"A": serie_a, "B": serie_b, "C": serie_c}.items()}
    saisie = {nom: _ecarts(s, matin, seances) for nom, s in
              {"A": serie_a, "B": serie_b, "C": serie_c}.items()}

    change_courbe = portefeuille["ref"]["ecart_courbe_avec_A_max_pct"]
    change_twr = round(abs(portefeuille["ref"]["twr_cumule_pct"] - portefeuille["A"]["twr_cumule_pct"]), 3)
    r1 = change_courbe >= SEUIL_COURBE_PCT or change_twr >= SEUIL_TWR_PT
    meilleur = min(("B", "C"), key=lambda n: taux[n]["mediane_pct"])
    r2 = meilleur if taux[meilleur]["mediane_pct"] < taux["A"]["mediane_pct"] else None

    gel = {
        "jusqu_au": args.jusqu_au,
        "controle_ecart_courbe_servie_pct": round(ecart_controle, 6),
        "seances": len(seances),
        "seances_sans_reference": [d for d in seances if d not in reference],
        "ecart_a_la_reference_cloture_ny": taux,
        "ecart_a_la_reference_11h_ny": saisie,
        "portefeuille": portefeuille,
        "regle_R1": {"courbe_max_pct": change_courbe, "twr_pt": change_twr, "changer": r1},
        "regle_R2": r2,
        "taux": {
            d: {"A": serie_a.get(d), "B": serie_b.get(d), "C": serie_c.get(d), "ref": reference.get(d)}
            for d in seances
        },
    }
    SORTIE.write_text(json.dumps(gel, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    resume = {k: v for k, v in gel.items() if k != "taux"}
    sys.stdout.write(json.dumps(resume, ensure_ascii=True, indent=1) + "\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--transactions", required=True)
    parser.add_argument("--jusqu-au", default="2026-11-26")
    return asyncio.run(mesurer(parser.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
