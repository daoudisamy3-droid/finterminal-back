"""Poser l'ISIN sur les résultats de `/search`, depuis NOTRE référentiel (R106).

Module PUR : il reçoit la charge utile de la recherche et un index déjà lu, et
pose l'ISIN sur chaque cotation. Aucun réseau, aucune base.

**POURQUOI UN ISIN EST SERVI MAINTENANT, ALORS QUE LA ROUTE LE REFUSAIT.** Le
refus n'a jamais porté sur l'ISIN : il portait sur `yfinance.Ticker.isin`, qui
n'interroge pas Yahoo mais `businessinsider.com` et, faute du ticker exact,
prend la PREMIÈRE ligne des résultats — mesuré en R30 : `ASML.AS` rendait un
ISIN **argentin**, `MC.PA` (LVMH) un ISIN **canadien**, `AIXA.DE` et `RIO.L`
rien. Les deux faux passent la validation par clé de contrôle : ce sont de
vrais ISIN, d'autres sociétés.

Le référentiel hors ligne est une **autre source, mesurée sur ces mêmes cas** le
2026-12-27 :

| symbole | `yfinance` (R30) | référentiel |
| --- | --- | --- |
| `ASML.AS` | ISIN argentin | **`NL0010273215`** |
| `MC.PA` | ISIN canadien | **`FR0000121014`** |
| `AIXA.DE` | rien | **`DE000A0WMPJ6`** |
| `RIO.L` | rien | **`GB0007188757`** |

Les quatre sont justes, et les six symboles du portefeuille aussi. **Ce n'est
donc pas le même arbitrage** : on ne comble pas un trou par une source douteuse,
on sert une source dont la justesse a été vérifiée sur les cas qui avaient
disqualifié l'autre.

**L'ISIN SERVI EST CELUI DE LA COTATION, PAS CELUI DE L'ÉMETTEUR**, et la
nuance se mesure : `NVO` rend `US6701002056`, l'ISIN de l'ADR américain, et non
le danois de Novo Nordisk. C'est le bon ISIN **du symbole demandé**. À
l'inverse, `RIO` et `RIO.L` partagent `GB0007188757` : un ISIN peut désigner
plusieurs symboles, jamais l'inverse.

**Aucun ISIN n'est deviné, calculé ni complété.** Trois raisons d'absence,
distinctes et jamais confondues — une classe d'actifs sans colonne ISIN en
amont, un symbole que la source laisse vide, et un symbole absent du
référentiel. Un quart des lignes amont n'a aucun ISIN : c'est dit, pas comblé.
"""

from typing import Any

from app.services.instrument_reference import (
    ISIN_CLASSE_SANS_COLONNE,
    ISIN_HORS_REFERENTIEL,
    ISIN_SYMBOLE_SANS_VALEUR,
)

SOURCE = "finterminal-offline-reference"

#: La raison servie quand le référentiel lui-même n'a pas pu être lu — distincte
#: des trois autres : « je n'ai pas pu regarder » n'est pas « j'ai regardé et il
#: n'y est pas ».
REFERENTIEL_ILLISIBLE = "offline_reference_unavailable"

RAISONS: tuple[str, ...] = (
    ISIN_CLASSE_SANS_COLONNE,
    ISIN_SYMBOLE_SANS_VALEUR,
    ISIN_HORS_REFERENTIEL,
    REFERENTIEL_ILLISIBLE,
)


def _poser(
    ligne: dict[str, Any],
    index: dict[str, tuple[str | None, str | None]] | None,
    raison_globale: str,
) -> None:
    symbole = str(ligne.get("symbol") or "").strip()
    if index is None:
        ligne["isin"] = None
        ligne["isin_unavailable_reason"] = raison_globale
        return
    isin, raison = index.get(symbole.upper(), (None, ISIN_HORS_REFERENTIEL))
    ligne["isin"] = isin
    ligne["isin_unavailable_reason"] = None if isin else raison


def symboles(payload: dict[str, Any]) -> list[str]:
    """Les symboles des DEUX voies, en majuscules, sans doublon.

    Sert à borner la lecture de la base : on interroge les symboles rendus, pas
    le référentiel entier.
    """
    vus: dict[str, None] = {}
    par_nom = payload.get("by_name") or {}
    for groupe in par_nom.get("matches") or []:
        for ligne in groupe.get("listings") or []:
            symbole = str(ligne.get("symbol") or "").strip().upper()
            if symbole:
                vus[symbole] = None
    for ligne in payload.get("by_symbol") or []:
        symbole = str(ligne.get("symbol") or "").strip().upper()
        if symbole:
            vus[symbole] = None
    return list(vus)


def annotate(
    payload: dict[str, Any],
    index: dict[str, tuple[str | None, str | None]] | None,
    unavailable_reason: str = REFERENTIEL_ILLISIBLE,
) -> dict[str, Any]:
    """Pose `isin` sur chaque cotation des deux voies, et rend le bloc source.

    `index` à `None` : le référentiel n'a pas pu être lu, chaque ligne porte
    `unavailable_reason` — **la recherche Yahoo reste servie**, exactement comme
    une table SEC illisible ne fait pas tomber la recherche.
    """
    par_nom = payload.get("by_name") or {}
    for groupe in par_nom.get("matches") or []:
        for ligne in groupe.get("listings") or []:
            _poser(ligne, index, unavailable_reason)
    for ligne in payload.get("by_symbol") or []:
        _poser(ligne, index, unavailable_reason)

    servis = sum(1 for s in symboles(payload) if index and index.get(s, (None,))[0])
    return {
        "source": SOURCE if index is not None else None,
        "symbols_requested": len(symboles(payload)),
        "isin_served": servis if index is not None else 0,
        "unavailable_reason": None if index is not None else unavailable_reason,
        "note": (
            "ISIN lu dans notre propre référentiel hors ligne (FinanceDatabase, "
            "MIT), jamais chez `yfinance.Ticker.isin`, qui rend l'ISIN d'une "
            "AUTRE société hors US. C'est l'ISIN de la COTATION demandée, pas "
            "celui de l'émetteur : `NVO` rend l'ISIN de l'ADR américain. Une "
            "absence porte toujours sa raison, et les quatre raisons ne se "
            "confondent pas."
        ),
        "reasons": list(RAISONS),
    }
