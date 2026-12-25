"""Mesure D253 : le coût réel des calculs de portefeuille sans plafond.

Rejouable :

    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe \
        -m scripts.measure_d253_calculs_sans_plafond

Aucun réseau, aucune base : les quatre fonctions mesurées sont PURES et
reçoivent des entrées construites ici. Ce que la mesure cherche n'est pas « est-ce
lent » mais **la FORME de la courbe** — un coût linéaire se supporte, un coût
quadratique explose, et c'est le rapport entre deux tailles qui le dit, jamais un
chiffre isolé.

Les tailles sont choisies pour encadrer le réel : le portefeuille de Daoudi porte
une quinzaine d'ordres et cinq lignes. Les tailles hautes ne prétendent pas le
décrire — elles décrivent ce que l'API ferait si quelqu'un écrivait ces lignes,
ce que rien n'empêche aujourd'hui (aucun plafond à l'écriture, `/transactions`
accepte 10 000 lignes par appel).
"""

from __future__ import annotations

import random
import time
from datetime import date, timedelta
from typing import Any

from app.services.portfolio_history import build_history
from app.services.dividend_reconciliation import reconcile_ticker
from app.services.risk import pairwise_session_counts
from app.services.xirr import xirr

PREMIERE_SEANCE = date(2015, 1, 2)


def _seances(n: int) -> list[date]:
    """n séances ouvrées consécutives depuis la première."""
    jours: list[date] = []
    j = PREMIERE_SEANCE
    while len(jours) < n:
        if j.weekday() < 5:
            jours.append(j)
        j += timedelta(days=1)
    return jours


def _closes(tickers: list[str], jours: list[date]) -> dict[str, dict[date, float]]:
    alea = random.Random(20261225)
    return {
        t: {j: 100.0 + alea.random() * 10 for j in jours}
        for t in tickers
    }


def _ordres(tickers: list[str], jours: list[date], par_ticker: int) -> list[dict[str, Any]]:
    alea = random.Random(7)
    ordres: list[dict[str, Any]] = []
    for t in tickers:
        for _ in range(par_ticker):
            ordres.append(
                {
                    "ticker": t,
                    "transaction_type": "BUY",
                    "date": alea.choice(jours),
                    "quantity": 1.0,
                    "unit_price": 100.0,
                    "currency": "USD",
                }
            )
    return ordres


def _chrono(fn) -> float:
    debut = time.perf_counter()
    fn()
    return time.perf_counter() - debut


def mesure_historique() -> None:
    print("\n=== F34 / F138 — build_history ===")
    print("La fonction boucle sur le calendrier x les lignes detenues, et sur un")
    print("JOUR MANQUANT `_carry` balaye TOUTE la serie, `_held_on` TOUS les pas.")
    print()
    print(f"{'seances':>8} {'lignes':>7} {'ordres':>7} {'points':>7} {'secondes':>10} {'x taille':>9} {'x temps':>9}")
    precedent: tuple[int, float] | None = None
    for seances, lignes, par_ticker in (
        (250, 5, 3),
        (500, 5, 3),
        (1000, 5, 3),
        (2000, 5, 3),
        (2000, 20, 3),
        (2000, 20, 50),
    ):
        jours = _seances(seances)
        tickers = [f"T{i:03d}" for i in range(lignes)]
        closes = _closes(tickers, jours)
        # Le change porte UN TROU sur deux : c'est le cas reel (la BCE ne cote
        # pas les jours feries) et c'est lui qui declenche le balayage.
        fx = {j: 1.1 for i, j in enumerate(jours) if i % 2 == 0}
        ordres = _ordres(tickers, jours, par_ticker)
        duree = _chrono(
            lambda: build_history(ordres, closes, fx, until=jours[-1])
        )
        taille = seances * lignes
        if precedent is None:
            print(f"{seances:>8} {lignes:>7} {len(ordres):>7} {seances:>7} {duree:>10.3f} {'—':>9} {'—':>9}")
        else:
            t0, d0 = precedent
            print(
                f"{seances:>8} {lignes:>7} {len(ordres):>7} {seances:>7} {duree:>10.3f}"
                f" {taille / t0:>9.2f} {duree / d0:>9.2f}"
            )
        precedent = (taille, duree)


def mesure_xirr() -> None:
    print("\n=== F47 — xirr ===")
    print("400 passes de bissection, chacune parcourant TOUS les flux.")
    print()
    print(f"{'flux':>8} {'secondes':>10} {'x flux':>8} {'x temps':>9}")
    precedent: tuple[int, float] | None = None
    jours = _seances(3000)
    for n in (15, 150, 1500, 15000):
        flux = [(jours[i % len(jours)], -100.0) for i in range(n - 1)]
        flux.append((jours[-1], 100.0 * n))
        duree = _chrono(lambda: xirr(flux))
        if precedent is None:
            print(f"{n:>8} {duree:>10.4f} {'—':>8} {'—':>9}")
        else:
            n0, d0 = precedent
            print(f"{n:>8} {duree:>10.4f} {n / n0:>8.1f} {duree / d0:>9.2f}")
        precedent = (n, duree)


def mesure_rapprochement() -> None:
    print("\n=== F48 — reconcile_ticker ===")
    print("Pour CHAQUE detachement, `_quantity_held_on` reparcourt TOUTES les")
    print("transactions du ticker. Produit detachements x transactions.")
    print()
    print(f"{'detach.':>8} {'txs':>7} {'secondes':>10} {'x taille':>9} {'x temps':>9}")
    jours = _seances(4000)
    precedent: tuple[int, float] | None = None
    for n_det, n_tx in ((40, 15), (80, 150), (160, 1500), (160, 15000)):
        detach = [(jours[i * (len(jours) // max(n_det, 1))], 0.5) for i in range(n_det)]
        txs = [
            {
                "ticker": "T",
                "transaction_type": "BUY",
                "date": jours[i % len(jours)],
                "quantity": 1.0,
                "unit_price": 100.0,
            }
            for i in range(n_tx)
        ]
        duree = _chrono(
            lambda: reconcile_ticker(txs, detach, as_of=jours[-1], splits=None)
        )
        taille = n_det * n_tx
        if precedent is None:
            print(f"{n_det:>8} {n_tx:>7} {duree:>10.4f} {'—':>9} {'—':>9}")
        else:
            t0, d0 = precedent
            print(f"{n_det:>8} {n_tx:>7} {duree:>10.4f} {taille / t0:>9.1f} {duree / d0:>9.2f}")
        precedent = (taille, duree)


def mesure_paires() -> None:
    print("\n=== F51 — pairwise_session_counts ===")
    print("Une intersection d'ensembles par PAIRE : n(n-1)/2 paires, chacune")
    print("construisant deux ensembles de toutes les seances de la ligne.")
    print()
    print(f"{'lignes':>8} {'paires':>8} {'secondes':>10} {'x lignes':>9} {'x temps':>9}")
    jours = _seances(2000)
    precedent: tuple[int, float] | None = None
    for n in (5, 10, 20, 40, 80):
        rendements = {
            f"T{i:03d}": {j: 0.001 for j in jours}
            for i in range(n)
        }
        tickers = sorted(rendements)
        duree = _chrono(lambda: pairwise_session_counts(rendements, tickers))
        paires = n * (n - 1) // 2
        if precedent is None:
            print(f"{n:>8} {paires:>8} {duree:>10.4f} {'—':>9} {'—':>9}")
        else:
            n0, d0 = precedent
            print(f"{n:>8} {paires:>8} {duree:>10.4f} {n / n0:>9.1f} {duree / d0:>9.2f}")
        precedent = (n, duree)


def mesure_historique_profond() -> None:
    print("\n=== F34 / F138 — la PROFONDEUR, qu'un ordre antidate suffit a ouvrir ===")
    print("Rien ne refuse aujourd'hui un ordre date de 1970 (les bornes de saisie")
    print("vont de 1970 a demain) : la fenetre devient celle de la serie entiere.")
    print()
    print(f"{'seances':>8} {'annees':>7} {'secondes':>10} {'x seances':>10} {'x temps':>9}")
    precedent: tuple[int, float] | None = None
    for seances in (1000, 2000, 4000, 8000):
        jours = _seances(seances)
        tickers = ["T000", "T001", "T002", "T003", "T004"]
        closes = _closes(tickers, jours)
        fx = {j: 1.1 for i, j in enumerate(jours) if i % 2 == 0}
        ordres = _ordres(tickers, jours, 3)
        duree = _chrono(lambda: build_history(ordres, closes, fx, until=jours[-1]))
        if precedent is None:
            print(f"{seances:>8} {seances // 250:>7} {duree:>10.3f} {'—':>10} {'—':>9}")
        else:
            s0, d0 = precedent
            print(
                f"{seances:>8} {seances // 250:>7} {duree:>10.3f}"
                f" {seances / s0:>10.1f} {duree / d0:>9.2f}"
            )
        precedent = (seances, duree)


def main() -> None:
    print("Mesure D253 — le coût des calculs de portefeuille sans plafond")
    print("Aucun réseau, aucune base. Fonctions pures, entrées construites ici.")
    mesure_historique()
    mesure_historique_profond()
    mesure_xirr()
    mesure_rapprochement()
    mesure_paires()
    print()
    print("Lire la FORME, pas le chiffre : un « x temps » proche du « x taille »")
    print("est linéaire et se supporte ; un « x temps » proche de son CARRÉ dit")
    print("qu'une ligne de plus coûte plus cher que la précédente.")


if __name__ == "__main__":
    main()
