"""Vérifier une clôture du fonds par une SECONDE source — S10-1 (R116).

Logique pure, sans réseau ni base : les deux séries arrivent déjà lues, et ce
module ne fait que les confronter. C'est la même séparation que
`app/services/yahoo_line_watch.py` — la mesure se rejoue hors ligne sur un gel.

**Pourquoi ce module existe.** Le fonds fictif valorise ses lignes avec les
clôtures de yfinance SEUL (`FundBookService.series_for`). Le test qui portait le
nom de S10, `tests/test_fund_valuation_check.py`, recalcule hors base
l'arithmétique de `_append_valuation` : il contrôle le CALCUL, pas la SOURCE.
Recalculer sa propre arithmétique ne révèle aucune erreur de fournisseur.

Mesures : `docs/phase0/ipv-cloture.md`, rejouables par
`python -m scripts.measure_ipv_cloture`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Mapping, Sequence

#: Au-delà de quoi un écart est SIGNALÉ, en points de base.
#:
#: **Mesuré, pas choisi.** Sur 300 clôtures du panel (11 symboles, 30 séances,
#: 2026-12-21), l'accord entre yfinance et TwelveData est EXACT : médiane, p95
#: et p99 à 0,0 bp, maximum **0,001 bp** — soit du bruit de flottant sur un prix
#: servi à six décimales. Et sur `NVDA`, **1 255 séances communes couvrant le
#: split 10:1 de juin 2024, zéro écart au-delà de 50 bp** : les deux séries sont
#: ajustées des splits de la même façon.
#:
#: Le seuil est donc posé à **mille fois le bruit observé**, et il reste très
#: en dessous de toute erreur qui vaut d'être criée : un facteur 10 vaut 90 000
#: bp, un facteur 100 en vaut 990 000. Un point de base sur un titre à 100 $,
#: c'est un centime.
#:
#: **Et le seuil ne cache jamais le nombre** : `ecart_bps` est servi brut sur
#: chaque ligne, quel que soit le verdict. Un seuil qui remplace la mesure
#: serait un verdict ; ici il la QUALIFIE.
TOLERANCE_BPS = 1.0

AGREE = "agree"
DISAGREE = "disagree"
UNAVAILABLE = "unavailable"

#: Le second fournisseur n'a rien servi pour cette séance. **Ce n'est pas un
#: accord** : `ecart_bps` reste `null`, jamais `0`.
REASON_SECOND_SILENT = "second_source_silent"
#: Le fonds lui-même n'a pas de clôture à cette séance — il n'y a rien à
#: vérifier, et `_append_valuation` l'a déjà compté en `no_close`.
REASON_NO_REFERENCE = "no_reference_close"

#: D273 — LE DÉSACCORD QUI N'EN EST PAS UN : une ÉCHELLE, pas un prix.
#:
#: Quand les deux fournisseurs servent la même clôture dans deux unités —
#: l'une en livres, l'autre en pence, la paire que `total_return` a mesurée
#: fautive chez Yahoo — l'écart sort énorme mais FINI, donc il se lit comme un
#: désaccord de prix de 99 % et envoie chercher la panne chez un fournisseur
#: qui n'a rien fait de mal.
#:
#: La signature est EXACTE et INDÉPENDANTE DU PRIX, ce qui est tout l'intérêt :
#:
#:   second = 100 × référence  ->  (100r − r)/r × 10 000 = **+990 000 bps**
#:   second = référence / 100  ->  (r/100 − r)/r × 10 000 =  **−9 900 bps**
#:
#: Vérifié sur deux prix sans rapport (NEXT plc à 149,80 et AAPL à 274,31) :
#: les deux rendent exactement ces deux nombres. Le verdict reste `disagree`
#: — on ne déclare pas un accord sur deux nombres différents — mais la raison
#: NOMME l'échelle. Et rien n'est corrigé : laquelle des deux unités est la
#: bonne ne se déduit pas de l'écart.
REASON_SCALE_MISMATCH = "unit_mismatch_factor_100"

#: 20-2 — le second fournisseur REFUSE le symbole (HTTP 404) : la ligne n'est
#: pas couverte, et rien n'est comparé. Ce n'est pas `second_source_silent`,
#: qui dit qu'une SÉANCE manque chez un fournisseur qui couvre le titre.
#: Mesuré le 2026-12-27 (`docs/phase0/controle-clotures.md` §4) : AIXA.DE est
#: refusée sous ses deux formes, la seconde avec « available starting with the
#: Grow or Venture plan ». Jamais recoupée par une troisième source sans mesure.
REASON_NOT_COVERED = "second_source_not_covered"
#: Aucune clé du second fournisseur dans l'environnement : rien n'a été demandé.
REASON_UNCONFIGURED = "second_source_unconfigured"

#: Suffixe Yahoo -> code MIC de la place, pour demander à TwelveData la racine
#: et la place plutôt que le symbole Yahoo. Mesuré le 2026-12-27 : `AIXA.DE`,
#: `ISDW.L` et `6525.T` tels quels sortent tous trois en 404 « symbol invalid »,
#: racine + MIC sortent en 404 « plan » — la seule forme qu'un plan payant
#: ouvrirait. Seules les places mesurées : une table plus large serait une
#: supposition.
SUFFIX_MIC: dict[str, str] = {"DE": "XETR", "T": "XJPX", "L": "XLON"}


def second_source_params(symbol: str) -> dict[str, str]:
    """La forme de symbole demandée au second fournisseur : UNE par symbole.

    Les neuf symboles américains couverts répondent tels quels (§4) ; un
    suffixe connu part en racine + MIC. Une seule forme et pas deux : le
    budget est de 8 appels par minute, et la forme Yahoo d'un suffixe n'a
    jamais rien servi.
    """
    if "." in symbol:
        root, suffix = symbol.rsplit(".", 1)
        mic = SUFFIX_MIC.get(suffix)
        if mic:
            return {"symbol": root, "mic_code": mic}
    return {"symbol": symbol}


#: Les deux écarts de la signature ci-dessus, et la tolérance autour d'eux.
#: `1,0` bp, la MÊME que celle du verdict : au-delà, ce n'est plus un facteur
#: 100 exact, donc ce n'est plus la signature et on n'a pas le droit de le dire.
SCALE_MISMATCH_BPS: tuple[float, ...] = (990_000.0, -9_900.0)


@dataclass(frozen=True)
class CloseCheck:
    """Une séance, un symbole, deux clôtures — et ce qu'on en dit."""

    symbol: str
    session_date: date
    reference_close: float | None
    second_close: float | None
    ecart_bps: float | None
    verdict: str
    unavailable_reason: str | None


def parse_twelvedata_closes(payload: object) -> dict[str, float]:
    """Les clôtures de TwelveData, par date ISO.

    **Ce parseur vit ICI et pas dans le script de mesure.** La première version
    le laissait dans `scripts/measure_ipv_cloture.py`, et l'étape de job
    l'importait de là : une étape de production qui dépend d'un script de
    mesure, donc deux chemins qui peuvent diverger sans qu'aucun test ne casse.
    C'est la règle que le dépôt applique déjà à `total_return.py` — une seule
    implémentation, réexportée, jamais recopiée.

    Trois traits mesurés qu'aucune documentation ne remplace : les valeurs sont
    des **chaînes**, l'ordre est **descendant**, et le payload ne porte **ni
    colonne de dividende ni colonne de split**.

    **Attention au sens de ce dernier trait** : il décrit les COLONNES, pas
    l'ajustement des prix. Mesuré le 2026-12-21 sur `NVDA` — 1 255 séances
    communes couvrant le split 10:1 de juin 2024, **zéro écart au-delà de
    50 bp** — la série EST ajustée des splits. Conclure l'inverse de la
    docstring du client ferait attendre un désaccord systématique du ratio de
    split, et un seuil posé là-dessus serait faux.
    """
    out: dict[str, float] = {}
    valeurs = (payload or {}).get("values") if isinstance(payload, dict) else None
    for row in valeurs or []:
        if not isinstance(row, dict):
            continue
        jour = str(row.get("datetime") or "")[:10]
        brut = row.get("close")
        if not jour or brut in (None, ""):
            continue
        try:
            out[jour] = float(brut)
        except (TypeError, ValueError):
            continue
    return out


def ecart_bps(reference: float, second: float) -> float | None:
    """L'écart en points de base, rapporté à la clôture de RÉFÉRENCE.

    La référence est celle que le fonds écrit dans `fund_valuation` : c'est
    d'elle que l'écart se mesure. Rapporter l'écart au second fournisseur ferait
    dépendre le chiffre de la source qu'on contrôle, et un fournisseur qui
    servirait zéro rendrait la division impossible du mauvais côté.
    """
    if not reference:
        return None
    return (second - reference) / reference * 10_000


def check_one(
    symbol: str,
    session_date: date,
    reference: float | None,
    second: float | None,
    *,
    tolerance_bps: float = TOLERANCE_BPS,
) -> CloseCheck:
    """Le verdict d'UNE séance. Jamais de correction, jamais de choix.

    `tolerance_bps` n'existe que pour le contrôle du portefeuille (20-2), dont
    le seuil a été fixé AVANT sa mesure (`controle-clotures.md` §2) ; le fonds
    garde le sien (S10-1).
    """
    if reference is None:
        return CloseCheck(
            symbol, session_date, None, second, None, UNAVAILABLE, REASON_NO_REFERENCE
        )
    if second is None:
        return CloseCheck(
            symbol, session_date, reference, None, None, UNAVAILABLE, REASON_SECOND_SILENT
        )
    ecart = ecart_bps(reference, second)
    if ecart is None:
        return CloseCheck(
            symbol, session_date, reference, second, None, UNAVAILABLE, REASON_NO_REFERENCE
        )
    # La COMPARAISON arrondit, la VALEUR SERVIE non.
    #
    # Sans cet arrondi, une différence posée à exactement un point de base sort
    # du flottant à `1.0000000000287557` et tombe du mauvais côté du seuil : un
    # désaccord déclaré pour un dix-milliardième de point de base. La frontière
    # n'a aucun sens à cette précision — le bruit mesuré entre les deux sources
    # est de 0,001 bp, soit six ordres de grandeur au-dessus.
    #
    # Arrondir le verdict et pas la mesure, c'est la même règle que le taux
    # d'impôt borné de `/quality` : l'écrêtage se voit, il ne se substitue pas
    # au nombre.
    verdict = AGREE if round(abs(ecart), 6) <= tolerance_bps else DISAGREE
    # D273 : un facteur 100 exact se NOMME, il ne se range pas sous « les deux
    # prix ne sont pas d'accord ». Testé APRÈS le verdict et sans le changer :
    # deux nombres différents restent un désaccord, c'est sa CAUSE qui change.
    raison = (
        REASON_SCALE_MISMATCH
        if verdict == DISAGREE and _est_un_facteur_cent(ecart)
        else None
    )
    return CloseCheck(symbol, session_date, reference, second, ecart, verdict, raison)


def _est_un_facteur_cent(ecart: float) -> bool:
    """L'écart porte-t-il la signature d'un facteur 100 ?

    Comparaison ARRONDIE, comme celle du verdict et pour la même raison : un
    facteur 100 posé exactement sort du flottant à quelques milliardièmes de
    point de base du nombre entier.
    """
    return any(
        round(abs(ecart - attendu), 6) <= TOLERANCE_BPS
        for attendu in SCALE_MISMATCH_BPS
    )


def check_series(
    symbol: str,
    reference: Mapping[date, float],
    second: Mapping[date, float],
    *,
    tolerance_bps: float = TOLERANCE_BPS,
) -> list[CloseCheck]:
    """Toutes les séances que l'UNE OU L'AUTRE sert, triées.

    L'union et non l'intersection : une séance que seul le fonds porte est
    précisément celle qu'aucun second avis ne couvre, et la taire la ferait
    passer pour vérifiée.
    """
    return [
        check_one(
            symbol, jour, reference.get(jour), second.get(jour), tolerance_bps=tolerance_bps
        )
        for jour in sorted(set(reference) | set(second))
    ]


def frozen_reference_sessions(checks: Sequence[CloseCheck]) -> list[date]:
    """Les séances où la RÉFÉRENCE ne bouge pas alors que le second avance.

    C'est la panne réaliste d'un fournisseur de prix : il republie la clôture
    de la veille. Elle ne se voit pas dans l'écart d'UNE séance — les deux
    sources peuvent s'accorder au centime le premier jour du gel — donc elle
    demande de regarder DEUX séances consécutives.

    `null` n'est pas `0` ici non plus : une séance dont l'une des deux clôtures
    manque n'est jamais déclarée figée, faute de pouvoir comparer.
    """
    gelees: list[date] = []
    pistes = [c for c in checks if c.reference_close is not None and c.second_close is not None]
    for avant, apres in zip(pistes, pistes[1:]):
        bouge_second = ecart_bps(avant.second_close, apres.second_close)
        if avant.reference_close == apres.reference_close and (
            bouge_second is not None and abs(bouge_second) > TOLERANCE_BPS
        ):
            gelees.append(apres.session_date)
    return gelees


def summarise(
    checks: Sequence[CloseCheck], *, tolerance_bps: float = TOLERANCE_BPS
) -> dict[str, object]:
    """Le compte-rendu, sans verdict d'ensemble.

    `disagreements` porte les séances, pas leur nombre seul : un contrôle qui
    dit « 3 désaccords » sans dire lesquels n'est pas vérifiable.
    """
    desaccords = [c for c in checks if c.verdict == DISAGREE]
    indisponibles = [c for c in checks if c.verdict == UNAVAILABLE]
    ecarts = [abs(c.ecart_bps) for c in checks if c.ecart_bps is not None]
    return {
        "sessions": len(checks),
        "compared": len(ecarts),
        "agreements": sum(1 for c in checks if c.verdict == AGREE),
        "disagreements": [
            {
                "session_date": c.session_date.isoformat(),
                "symbol": c.symbol,
                "reference_close": c.reference_close,
                "second_close": c.second_close,
                "ecart_bps": c.ecart_bps,
            }
            for c in desaccords
        ],
        "unavailable": len(indisponibles),
        "unavailable_reasons": sorted({c.unavailable_reason for c in indisponibles if c.unavailable_reason}),
        # `null` et non `0` quand rien n'a pu être comparé : un maximum de zéro
        # dirait « tout concorde » là où on n'a pas pu regarder.
        "max_abs_bps": max(ecarts) if ecarts else None,
        "tolerance_bps": tolerance_bps,
        "frozen_reference_sessions": [j.isoformat() for j in frozen_reference_sessions(checks)],
    }
