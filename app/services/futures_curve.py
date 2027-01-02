"""La courbe des échéances : la clôture de chaque contrat daté, gardée chaque soir (R171, lot P22).

Module PUR : le registre des matières, la construction des symboles datés et la
mise en lignes d'un historique. Aucun réseau, aucune base — la lecture est dans
`scripts/refresh_futures_curve.py` (seconde étape du job `valuation_multiples`),
le service dans `app/routes/futures_curve.py`.

Mesure qui fonde le lot, `docs/phase0/p22-courbe-echeances.md` (R160, relevé du
2027-01-02) : les 21 matières servent au moins trois échéances cotées et à jour
chez Yahoo, mais **un contrat échu disparaît** (5 à 6 disparus sur 6 échus pour
les matières qui cotent tous les mois). La courbe passée ne se reconstruit donc
pas : elle se constitue soir après soir, et la réponse dit depuis quand.

Aucune échéance interpolée, aucun verdict de déport ou de report : des
clôtures et leurs échéances.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Any

SOURCE = "yfinance"
MEASURED_IN = "docs/phase0/p22-courbe-echeances.md"
MONTH_CODES = "FGHJKMNQUVXZ"
ALL_MONTHS = MONTH_CODES

#: Premier mois sondé, relatif au mois de la capture. −1 : un contrat du mois
#: passé peut coter encore (`LEZ26.CME` le 2026-12-31, R160).
FIRST_OFFSET = -1
#: Dernier mois sondé. 24 : la borne de R160, atteinte par WTI et gaz naturel
#: (2029-01) — leur courbe peut être plus longue, non sondée.
LAST_OFFSET = 24
#: Fenêtre relue à chaque passage : un soir manqué (panne, redéploiement) se
#: rattrape sur les séances du mois, sans rien inventer. PAS `5d` : mesuré le
#: samedi 2027-01-02 (`mesures/r171_sonde.py`), `CLH27.NYM`, `GCG27.CMX` et
#: `ZCH27.CBT` rendent 0 ligne en `5d` et 22 en `1mo` (dernière le 2026-12-31) ;
#: le premier passage en `5d` n'avait lu que les quatre matières d'ICE US.
HISTORY_PERIOD = "1mo"


@dataclass(frozen=True)
class Commodity:
    key: str  # le symbole continu servi ailleurs (`CL=F`)
    label: str
    root: str
    exchange: str  # suffixe Yahoo
    months: str  # codes de mois qui cotent, lus par R160 (C6)


#: Les 21 matières de R160, dans son ordre. `months` : les codes qui cotaient
#: le jour du relevé ; « tous » pour les six courbes mensuelles. Un mois listé
#: plus tard hors de ces codes ne serait pas vu : limite dite dans la réponse.
COMMODITIES: dict[str, Commodity] = {
    c.key: c
    for c in (
        Commodity("CL=F", "pétrole brut WTI", "CL", "NYM", ALL_MONTHS),
        Commodity("BZ=F", "pétrole Brent", "BZ", "NYM", ALL_MONTHS),
        Commodity("NG=F", "gaz naturel Henry Hub", "NG", "NYM", ALL_MONTHS),
        Commodity("HG=F", "cuivre", "HG", "CMX", ALL_MONTHS),
        Commodity("GC=F", "or", "GC", "CMX", ALL_MONTHS),
        Commodity("SI=F", "argent", "SI", "CMX", ALL_MONTHS),
        Commodity("ZW=F", "blé (Chicago)", "ZW", "CBT", "HKNUZ"),
        Commodity("ZC=F", "maïs", "ZC", "CBT", "HKNUZ"),
        Commodity("PL=F", "platine", "PL", "NYM", "FGJNV"),
        Commodity("TTF=F", "gaz naturel TTF", "TTF", "NYM", "FGHK"),
        Commodity("PA=F", "palladium", "PA", "NYM", "FGHMUZ"),
        Commodity("ALI=F", "aluminium", "ALI", "CMX", "FGHJKM"),
        Commodity("ZS=F", "soja", "ZS", "CBT", "FHKNQUX"),
        Commodity("ZR=F", "riz paddy", "ZR", "CBT", "FHKNU"),
        Commodity("SB=F", "sucre brut n° 11", "SB", "NYB", "HKNV"),
        Commodity("KC=F", "café arabica", "KC", "NYB", "HKNUZ"),
        Commodity("CC=F", "cacao", "CC", "NYB", "HKNUZ"),
        Commodity("CT=F", "coton n° 2", "CT", "NYB", "HKNVZ"),
        Commodity("ZL=F", "huile de soja", "ZL", "CBT", "FHKNQUVZ"),
        Commodity("LE=F", "bovins vivants", "LE", "CME", "GJMQVZ"),
        Commodity("HE=F", "porcs maigres", "HE", "CME", "GJKMNQVZ"),
    )
}


@dataclass(frozen=True)
class Contract:
    commodity: str
    symbol: str  # `CLF27.NYM`
    delivery_month: str  # `2027-01`


def contracts_for(key: str, today: date) -> list[Contract]:
    """Les symboles datés à sonder pour une matière, du plus proche au plus lointain."""
    c = COMMODITIES[key]
    base = today.year * 12 + today.month - 1
    out = []
    for k in range(FIRST_OFFSET, LAST_OFFSET + 1):
        year, m0 = divmod(base + k, 12)
        code = MONTH_CODES[m0]
        if code not in c.months:
            continue
        out.append(Contract(key, f"{c.root}{code}{str(year)[2:]}.{c.exchange}", f"{year}-{m0 + 1:02d}"))
    return out


def all_contracts(today: date) -> list[Contract]:
    return [x for key in COMMODITIES for x in contracts_for(key, today)]


def _close(value: Any) -> float | None:
    """Une clôture utilisable, ou `None` : absente, NaN ou non positive."""
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or f <= 0:
        return None
    return f


def rows_from_history(
    contract: Contract, records: list[dict[str, Any]], *, captured_on: date
) -> list[dict[str, Any]]:
    """Une ligne par séance portant une clôture ; une séance sans clôture n'en a pas.

    `records` est la forme de `YFinanceService.get_history` (`Date`, `Close`).
    Une clôture absente n'est jamais remplacée par celle de la veille.
    """
    out = []
    for r in records:
        close = _close(r.get("Close"))
        raw_date = r.get("Date")
        if close is None or not raw_date:
            continue
        out.append({
            "session_date": date.fromisoformat(str(raw_date)[:10]),
            "contract": contract.symbol,
            "commodity": contract.commodity,
            "delivery_month": contract.delivery_month,
            "close": close,
            "captured_on": captured_on,
        })
    return out
