"""R115 / S3-1 — mesurer que la décomposition du P&L referme sur du RÉEL.

    python -m scripts.measure_pnl_decomposition --fetch   # lit et gèle
    python -m scripts.measure_pnl_decomposition           # relit le gel

Critères : `docs/phase0/pnl-decomposition.md`, poussés AVANT la première
lecture.

**Le livre du fonds est vide**, donc il n'existe aucune ligne `fund_valuation`
réelle à décomposer. Le panel est construit : de VRAIES clôtures, de VRAIS taux
de change de la BCE, sur de VRAIES séances, avec une quantité fictive. La
quantité se simplifie dans le résidu — c'est ce qui autorise à parler de mesure
plutôt que d'exemple.

**Le chemin est celui du job, pas un raccourci.** Les clôtures passent par
`YFinanceService.get_history` et les taux par `EcbClient.get_eurusd_reference_rates`,
exactement comme `FundBookService._append_valuation`. Une sonde qui lirait
ailleurs ne mesurerait pas ce que le fonds voit — la leçon de D237, où une
sonde qui n'empruntait pas le chemin du service a failli contredire une
correction juste.

Codes de sortie : 0 critères satisfaits, 1 un critère manque, 2 mauvais
argument, 3 lecture impossible.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.pnl_attribution import (  # noqa: E402
    RESIDUAL_TOLERANCE_EUR,
    attribute_series,
    summarise,
)

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
BRUT = DOCS / "pnl-decomposition-brut.json"
JUGE = DOCS / "pnl-decomposition.json"

#: Panel daté du 2026-12-21. Les trois premiers sont des lignes réellement
#: suivies (portefeuille ouvert et liste de suivi) ; `NVDA` est là pour UNE
#: raison précise — sa division 10:1 du 2024-06-10 est le seul cas limite de S3
#: qu'on ne peut pas fabriquer honnêtement.
PANEL: tuple[tuple[str, str], ...] = (
    ("AIXA.DE", "EUR"),   # ligne en euros : l'effet de change doit être nul
    ("EOG", "USD"),
    ("RIO", "USD"),
    ("NVDA", "USD"),      # la division 10:1 du 2024-06-10
)

SESSIONS = 45
#: La BCE sert 7 jours en 23 s et EXPIRE a 60 (mesure du 2026-12-21, timeout
#: client 30 s). On decoupe : le job, lui, demande un seul jour a la fois et ne
#: rencontre jamais ce mur.
FX_CHUNK_DAYS = 10
QUANTITE = 100.0
C1_MIN_SESSIONS = 100
SPLIT_DAY = date(2024, 6, 10)


def _closes_from_history(rows: Any) -> dict[str, float]:
    """Les clôtures par date ISO, telles que `get_history` les rend."""
    out: dict[str, float] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        jour = str(row.get("Date") or row.get("date") or "")[:10]
        close = row.get("Close", row.get("close"))
        if not jour or close is None:
            continue
        try:
            out[jour] = float(close)
        except (TypeError, ValueError):
            continue
    return out


async def _fetch() -> dict[str, Any]:
    from app.cache import Cache
    from app.services.ecb import EcbClient
    from app.services.yfinance_service import YFinanceService

    cache = Cache()
    yf = YFinanceService(cache)
    ecb = EcbClient(cache)
    debut = time.monotonic()
    panels: dict[str, list[dict[str, Any]]] = {}
    annee: dict[str, Any] = {}
    erreurs: dict[str, str] = {}
    fenetres_perdues: dict[str, int] = {}
    try:
        fin = date.today()
        # Large : le fixing BCE n'existe pas les jours fériés TARGET, et on ne
        # reporte jamais — mieux vaut demander trop que combler.
        usd_per_eur: dict[str, float] = {}
        debut_fx = fin - timedelta(days=120)
        borne = debut_fx
        while borne <= fin:
            haut = min(borne + timedelta(days=FX_CHUNK_DAYS), fin)
            # DEUX essais par fenetre : le client BCE rend `None` sur
            # expiration au lieu de lever, donc une fenetre perdue se traduit
            # par des seances simplement ABSENTES du panel -- un trou qui
            # ressemble a un jour ferie. Et la cause n'est PAS une source
            # perimee : interrogee seule, la BCE sert bien le 2026-12-18
            # (1,0704) et 22 taux sur la fenetre qui manquait. Ce sont des
            # HTTP 504 et des expirations PASSAGERES.
            # Mesure du 2026-12-21 : 2 fenetres sur
            # 12 expirees, et pourtant 92 seances au lieu de 176 : deux fenetres
            # perdues n'expliquent pas 28 seances manquantes par ligne en
            # dollars, donc le trou a une SECONDE cause, nommee au resultat.
            for essai in range(4):
                rates = await ecb.get_eurusd_reference_rates(borne, haut)
                if rates:
                    usd_per_eur.update(
                        {k: float(v) for k, v in rates.items() if v}
                    )
                    break
                fenetres_perdues[borne.isoformat()] = essai + 1
                # Un repit entre deux essais : les echecs mesures sont des
                # HTTP 504 et des expirations de LECTURE, pas des refus.
                await asyncio.sleep(3)
            borne = haut + timedelta(days=1)
        for symbole, devise in PANEL:
            try:
                brut = await yf.get_history(
                    symbole, period="1y", interval="1d", auto_adjust=False
                )
            except Exception as exc:  # une cotation muette est une ligne, pas un arrêt
                erreurs[symbole] = f"{type(exc).__name__}: {exc}"[:200]
                continue
            closes = _closes_from_history(brut)
            lignes: list[dict[str, Any]] = []
            for jour in sorted(closes)[-SESSIONS:]:
                if devise == "EUR":
                    taux: float | None = 1.0
                else:
                    x = usd_per_eur.get(jour)
                    # Aucun report : pas de fixing ce jour-là ⇒ la séance sort.
                    taux = (1.0 / x) if x else None
                if taux is None:
                    continue
                lignes.append(
                    {"session_date": jour, "close_native": closes[jour], "fx_rate_to_eur": taux}
                )
            panels[symbole] = lignes
            jours_tries = sorted(closes)
            annee[symbole] = {
                "sessions": len(jours_tries),
                "frozen_pairs": [
                    [a, b]
                    for a, b in zip(jours_tries, jours_tries[1:])
                    if closes[a] == closes[b]
                ],
            }
        # La division d'actions se lit sur son VRAI jour, hors de la fenêtre
        # de 90 séances : deux clôtures encadrant le 2024-06-10 sur NVDA.
        split: dict[str, Any] = {"day": SPLIT_DAY.isoformat()}
        try:
            long_brut = await yf.get_history(
                "NVDA", period="5y", interval="1d", auto_adjust=False
            )
            lc = _closes_from_history(long_brut)
            jours = sorted(j for j in lc if abs((date.fromisoformat(j) - SPLIT_DAY).days) <= 5)
            split["closes"] = {j: lc[j] for j in jours}
        except Exception as exc:
            split["error"] = f"{type(exc).__name__}: {exc}"[:200]
    finally:
        await yf.close()
        await ecb.close()
        await cache.close()
    return {
        "read_at": datetime.now(tz=timezone.utc).isoformat(),
        "panel": [s for s, _ in PANEL],
        "quantity": QUANTITE,
        "panels": panels,
        "fx_windows_lost": fenetres_perdues,
        "year_frozen_prices": annee,
        "split_probe": split,
        "errors": erreurs,
        "seconds_total": round(time.monotonic() - debut, 1),
    }


def _juger(gel: dict[str, Any]) -> dict[str, Any]:
    total = 0
    par_symbole: dict[str, Any] = {}
    pire = 0.0
    gels_de_prix = 0
    for symbole, lignes in gel["panels"].items():
        serie = attribute_series(
            [
                {
                    "session_date": date.fromisoformat(r["session_date"]),
                    "close_native": r["close_native"],
                    "fx_rate_to_eur": r["fx_rate_to_eur"],
                }
                for r in lignes
            ],
            quantity=gel.get("quantity", QUANTITE),
        )
        resume = summarise(serie)
        # Place fermée : deux clôtures consécutives identiques. On ne le
        # fabrique pas, on le COMPTE.
        gels_de_prix += sum(
            1
            for a in serie
            if a.price_effect_eur == 0.0 and a.previous_close_native == a.close_native
        )
        par_symbole[symbole] = {
            "sessions": resume["sessions"],
            "attributed": resume["attributed"],
            "max_abs_residual_eur": resume["max_abs_residual_eur"],
            "all_close": resume["all_close"],
            "price_effect_eur": resume["price_effect_eur"],
            "fx_effect_eur": resume["fx_effect_eur"],
            "change_eur": resume["change_eur"],
        }
        total += resume["attributed"]
        if resume["max_abs_residual_eur"] is not None:
            pire = max(pire, resume["max_abs_residual_eur"])

    geles_annee = sum(
        len(v.get("frozen_pairs", []))
        for v in (gel.get("year_frozen_prices") or {}).values()
    )
    euro = par_symbole.get("AIXA.DE") or {}
    verdicts = {
        # C1 : l'identité referme sur toutes les séances réelles.
        "C1": total >= C1_MIN_SESSIONS
        and all(v["all_close"] is True for v in par_symbole.values()),
        # L'effet de change d'une ligne en euros doit être EXACTEMENT nul.
        "C1_euro_line_has_no_fx_effect": euro.get("fx_effect_eur") == 0.0,
        # C3 : au moins une place fermée réellement rencontrée.
        "C3_closed_venue_seen": gels_de_prix > 0 or geles_annee > 0,
    }
    return {
        "read_at": gel.get("read_at"),
        "sessions_attributed": total,
        "max_abs_residual_eur": pire,
        "residual_tolerance_eur": RESIDUAL_TOLERANCE_EUR,
        "frozen_price_sessions": gels_de_prix,
        "frozen_price_pairs_over_one_year": geles_annee,
        "by_symbol": par_symbole,
        "errors": gel.get("errors", {}),
        "fx_windows_lost": gel.get("fx_windows_lost", {}),
        "seconds_total": gel.get("seconds_total"),
        "verdicts": verdicts,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fetch", action="store_true")
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return 2
    if args.fetch:
        gel = asyncio.run(_fetch())
        BRUT.write_text(json.dumps(gel, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"gel ecrit : {BRUT.name}", flush=True)
    if not BRUT.exists():
        print("gel absent : relancer avec --fetch", flush=True)
        return 3
    gel = json.loads(BRUT.read_text(encoding="utf-8"))
    juge = _juger(gel)
    JUGE.write_text(json.dumps(juge, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for cle in ("sessions_attributed", "max_abs_residual_eur", "frozen_price_sessions",
                "frozen_price_pairs_over_one_year",
                "seconds_total", "errors", "verdicts"):
        print(f"{cle}: {juge[cle]}", flush=True)
    return 0 if all(juge["verdicts"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
