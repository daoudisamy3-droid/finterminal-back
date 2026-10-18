"""Séries de rendement total : UN seul chemin de construction, partagé.

Mesures : `docs/phase0/pence-total-return.md`. Décision :
`docs/pence-total-return.md`.

## Le défaut amont

`Adj Close` n'est pas calculé par yfinance : c'est le champ `adjclose` de
l'API chart de Yahoo, recopié tel quel (`yfinance.utils.parse_quotes`), et
`auto_adjust=True` ne fait que réécrire O/H/L/C avec le rapport
`Adj Close / Close`. Sur une ligne cotée dans une SOUS-UNITÉ monétaire
(pence, cents sud-africains, agorot), Yahoo applique le coupon comme s'il
était exprimé dans l'unité PRINCIPALE : le facteur du jour de détachement vaut
`1 − d/(100·P)` au lieu de `1 − d/P`. Mesuré le 2026-09-17, rapport servi /
attendu de **0,0100** sur les 9 lignes GBp du panel, sur NPN.JO (ZAc) et sur
LUMI.TA (ILA) ; **1,0000** sur les lignes USD, EUR et GBP (VUSA.L).

`Dividends` est, lui, dans l'unité de COTATION : Tesco sert 9,45 le
2025-05-15, le dividende final publié par l'émetteur est de 9,45 pence. Les
splits ne sont pas en cause : le rapport `Adj Close / Close` ne bouge pas un
jour de split sans coupon (AAPL, GSK.L, ULVR.L, NPN.JO).

## La règle

- Devise de cotation dans `MINOR_UNIT_CURRENCIES` → rendement total
  RECONSTRUIT depuis `Close` et `Dividends` d'un appel `auto_adjust=False`.
- Toute autre devise → la série de la source, inchangée au bit près.
- Devise INCONNUE → la série de la source. Aucune déduction par le suffixe
  du symbole : `.L` porte aussi des lignes en GBP (VUSA.L) et en USD
  (ISDW.L), que la source ajuste juste.

**Et une TROISIÈME règle, qui n'est pas une exception de DEVISE mais de
GRANULARITÉ.** Sur un intervalle hors `REBUILT_INTERVALS` — l'intraday horaire
et 4 h — la source n'ajuste AUCUN DIVIDENDE, pour aucune devise
(`UNADJUSTED_RULE`), et `auto_adjust` y est sans effet (0 clôture déplacée sur
6 538 barres de RIO.L). Les trois règles portent trois noms distincts, et
`adjustment_rule_block` sert celle qui s'applique réellement plutôt que
d'affirmer la seule règle de la devise.

**Le nom de cette troisième règle nomme le DIVIDENDE et pas le split, et les
deux axes ont été mesurés séparément.** La série horaire EST ajustée des
splits : rapport de 1,0000 à la série quotidienne sur les 426 séances qui
précèdent le 4:1 de CRWD, 0,9999 sur ANET, et aucun saut au passage (M4). Un
nom qui aurait dit « non ajusté » tout court aurait donc affirmé le contraire
de la mesure sur cet axe, dans le champ même qui existe pour l'empêcher.
Mesures : `docs/phase0/ohlcv-close-trois-sens.md`, décision :
`docs/ohlcv-close-trois-sens.md`.

`risk_metrics` reconstruit, lui, sur TOUTES les lignes (PR #102) : il ne lit
jamais `Adj Close`, et la reconstruction recoupe la source à 4e-6 là où
celle-ci est juste. Les deux usages partagent la même fonction de facteurs.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Any

from app.services.ohlcv_intervals import REBUILT_INTERVALS

TOTAL_RETURN_RULE = "rebuilt_from_close_and_dividends"
SOURCE_ADJUSTED_RULE = "source_adj_close"

#: Troisième règle, et ce n'est PAS un défaut de la source : la série sort
#: d'elle sans aucun ajustement de dividende. C'est ce qu'elle SERT en
#: intraday, où `auto_adjust` est sans effet — mesuré sur RIO.L, cotée en GBp,
#: 6 538 barres horaires dont 6 portent un dividende, **0 clôture déplacée**,
#: écart maximal 0,000000 % (`docs/phase0/ohlcv-intraday-hourly.md` M6.a). Il
#: n'y a donc aucun facteur 100 à corriger là : il n'y a aucun ajustement DE
#: DIVIDENDE.
#:
#: **Le nom porte `dividend_` parce que l'autre axe a été mesuré, et qu'il
#: répond l'inverse.** La série horaire est ajustée des SPLITS (M4 : rapport
#: 1,0000 à la quotidienne sur les 426 séances précédant le 4:1 de CRWD,
#: 0,9999 sur ANET, aucun saut au passage). Un nom qui aurait prétendu à
#: l'absence d'ajustement en général aurait été faux sur cet axe — et un NOM
#: servi est une affirmation, exactement comme un chiffre servi.
UNADJUSTED_RULE = "dividend_unadjusted_close"

# Sous-unités monétaires servies par Yahoo comme devise de cotation. `GBX` est
# le code ISO-like que d'autres fournisseurs emploient pour le penny ; Yahoo
# sert `GBp`, mais une devise lue ailleurs doit déclencher la même règle.
# Chacune des trois familles a été MESURÉE fautive (cf. docstring du module).
MINOR_UNIT_CURRENCIES: frozenset[str] = frozenset({"GBp", "GBX", "ZAc", "ILA"})

#: Correspondance sous-unité → unité principale. Elle vit ICI, à côté de
#: l'ensemble des sous-unités, et pas dans chacun des modules qui en ont
#: besoin : deux tables du même fait divergeraient au premier ajout, et c'est
#: exactement le piège que `MINOR_UNIT_CURRENCIES` évite déjà pour la liste.
#: `yf_fundamentals` (qui NOMME la relation de devise) et `dcf` (qui NOMME le
#: refus de la marge de sécurité, cf. `dcf.currency_refusal`) l'importent déjà.
#: Le module qui CONVERTIRA un jour — `app/services/currency.py`, **à venir,
#: il n'existe pas sur le disque** — l'importera aussi ; ne pas aller le
#: chercher aujourd'hui (constat du 2026-10-04, `docs/devise-dcf.md` D5).
MINOR_UNIT_PARENT: dict[str, str] = {
    "GBp": "GBP",
    "GBX": "GBP",
    "ZAc": "ZAR",
    "ILA": "ILS",
}

#: Facteur entre une sous-unité et son unité principale. Cent partout — un
#: penny, un cent sud-africain et un agora valent tous un centième de leur
#: unité. **Ce n'est PAS un taux de change**, et le confondre avec un change
#: est la faute mesurée par `docs/pence-total-return.md` (+50,8 % de rendement
#: total servi au lieu de +112,2 % sur RIO.L).
MINOR_UNIT_FACTOR = 100

# Colonnes de prix réécrites par `auto_adjust=True` (cf. `yfinance.utils.auto_adjust`).
_PRICE_COLUMNS = ("Open", "High", "Low")


def is_minor_unit_currency(code: str | None) -> bool:
    """`True` si la devise de cotation est une sous-unité (pence, cents, agorot).

    Sensible à la casse, à dessein : `GBp` est le penny, `GBP` la livre, et
    confondre les deux déclencherait la reconstruction sur une ligne juste.
    """
    return code in MINOR_UNIT_CURRENCIES


def adjustment_rule(currency: str | None) -> str:
    """Nom machine de la règle appliquée à une série ajustée de cette devise."""
    return TOTAL_RETURN_RULE if is_minor_unit_currency(currency) else SOURCE_ADJUSTED_RULE


def adjustment_rule_block(
    interval: str | None = None, source: str | None = None
) -> dict[str, Any]:
    """Bloc de payload qui dit comment la série « dividendes réinvestis » est bâtie.

    **Sans `interval`, la sortie est celle d'avant, au bit près.** C'est le
    contrat des trois appelants déjà en place — `/ticker/{s}/volatility`,
    `/portfolio/risk` et `/ticker/{s}/volatility-cones` — qui l'étalent par
    `**splat` dans leur propre bloc après y avoir posé `applied` eux-mêmes. Un
    `applied` surgissant ici écraserait le leur, et ce lot ne touche pas leurs
    payloads.

    **Avec `interval`, le bloc dit si l'exception sous-unité PORTE sur cette
    granularité**, et elle ne porte que sur les intervalles reconstruits. La
    table consultée est `REBUILT_INTERVALS`, celle que
    `yfinance_service.get_history` lit déjà pour décider : deux tables du même
    fait divergeraient au premier ajout, exactement le piège que ce module
    nomme pour `MINOR_UNIT_PARENT`.

    Hors de ces intervalles, la règle ne dépend plus de la devise — la source
    n'ajuste rien — donc `applied` est servi, et c'est le SEUL cas où le bloc
    affirme une règle unique. Sur un intervalle reconstruit, `applied` est
    ABSENT à dessein : la règle y dépend de la devise de cotation, qui n'est
    pas dans la réponse servie, et la deviner serait inventer un champ.

    **`source` est un SECOND axe, et l'ignorer ferait MENTIR ce bloc.** Toute
    la règle ci-dessus est mesurée sur la jambe yfinance, qui est en tête de la
    famille (`_US_ROUTING["ohlcv"] = ["yfinance", "fmp", "twelvedata"]`). Les
    replis ne servent pas la même grandeur : `normalize.py` a MESURÉ le
    2026-09-18 que TwelveData sert une série ajustée des **splits** et **pas
    des dividendes**, et l'ajustement de la jambe FMP n'a **jamais** été
    mesuré. Servir `source_adj_close` parce que le timeframe est `1day`, quand
    c'est TwelveData qui a répondu, remplacerait une absence par une
    affirmation fausse — exactement le défaut que ce bloc existe pour fermer.

    Donc : hors jambe yfinance, `applied` vaut `None` et
    `applied_unavailable_reason` dit ce qui est su et ce qui ne l'est pas. Le
    vocabulaire de règle n'est PAS étendu pour l'occasion — nommer la série de
    TwelveData demanderait d'arbitrer un quatrième nom de règle, ce que ce lot
    ne fait pas et ce que `docs/ohlcv-close-trois-sens.md` laisse ouvert.
    """
    bloc: dict[str, Any] = {
        "default": SOURCE_ADJUSTED_RULE,
        "minor_unit_currencies": sorted(MINOR_UNIT_CURRENCIES),
        "minor_unit_rule": TOTAL_RETURN_RULE,
        "reason": (
            "la source applique le coupon d'une ligne cotée en sous-unité "
            "(pence, cents, agorot) comme s'il était dans l'unité principale : "
            "facteur 100 fois trop petit"
        ),
    }
    if interval is None:
        return bloc

    ajuste = interval in REBUILT_INTERVALS
    # `None` vaut yfinance : c'est la jambe de tête de la famille, et la seule
    # dont la règle soit mesurée. Un appelant qui ne sait pas quelle source a
    # répondu n'est pas un appelant servi par une autre.
    mesuree = source in (None, "yfinance")
    bloc["interval"] = interval
    bloc["minor_unit_applies"] = ajuste and mesuree

    if mesuree:
        if not ajuste:
            bloc["applied"] = UNADJUSTED_RULE
            bloc["applied_reason"] = (
                "`auto_adjust` est SANS EFFET à cette granularité — mesuré sur "
                "RIO.L, 6 538 barres dont 6 portent un dividende, 0 clôture "
                "déplacée — donc aucun ajustement de DIVIDENDE n'a lieu, pour "
                "aucune devise. La série est en revanche ajustée des SPLITS "
                "(rapport 1,0000 à la série quotidienne sur les 426 séances "
                "précédant le 4:1 de CRWD) : ne pas l'en corriger une seconde "
                "fois"
            )
        return bloc

    bloc["applied"] = None
    if source == "twelvedata":
        bloc["applied_unavailable_reason"] = (
            "cette source sert une série ajustée des SPLITS et PAS des "
            "dividendes (mesuré le 2026-09-18, et elle n'expose aucun "
            "paramètre d'ajustement sur le plan gratuit) : ce n'est donc ni la "
            f"règle `{SOURCE_ADJUSTED_RULE}` ni `{UNADJUSTED_RULE}`, et nommer "
            "sa série demanderait d'arbitrer un quatrième nom de règle"
        )
    elif source == "none":
        bloc["applied_unavailable_reason"] = (
            "aucune source n'a répondu : il n'y a pas de série, donc pas de "
            "règle qui s'y applique"
        )
    else:
        bloc["applied_unavailable_reason"] = (
            f"l'ajustement de la jambe `{source}` n'a jamais été mesuré ; "
            "l'affirmer d'après le timeframe servirait une règle supposée"
        )
    return bloc


def _row_day(row: Mapping[str, Any]) -> date | None:
    raw = row.get("Date", row.get("date"))
    if raw is None:
        return None
    try:
        return datetime.fromisoformat(str(raw)[:19]).date()
    except ValueError:
        return None


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def parse_dividends(
    rows: Sequence[Mapping[str, Any]], until: date | None = None
) -> dict[date, float]:
    """Dividendes par date de détachement, depuis les enregistrements `get_history`."""
    out: dict[date, float] = {}
    for row in rows:
        day = _row_day(row)
        amount = _finite(row.get("Dividends"))
        if day is None or amount is None:
            continue
        if amount > 0 and (until is None or day <= until):
            out[day] = amount
    return out


def total_return_factors(
    closes: Mapping[date, float], dividends: Mapping[date, float]
) -> dict[date, float]:
    """Facteur d'ajustement par séance : `niveau rendement total / clôture`.

    Même règle que Yahoo : chaque détachement multiplie toutes les clôtures
    ANTÉRIEURES par `1 − d / clôture de la veille`. Un détachement daté d'un
    jour sans clôture exploitable est porté sur la première séance qui suit :
    l'omettre retirerait un coupon entier de la série, sans signal. Un
    détachement sans clôture antérieure n'a rien à ajuster ; un coupon
    supérieur ou égal à la clôture de la veille est ignoré (facteur ≤ 0).
    """
    days = sorted(closes)
    on_session: dict[date, float] = {}
    for ex_day, amount in dividends.items():
        target = next((d for d in days if d >= ex_day), None)
        if target is not None:
            on_session[target] = on_session.get(target, 0.0) + amount
    factor = 1.0
    out: dict[date, float] = {}
    for index in range(len(days) - 1, -1, -1):
        day = days[index]
        out[day] = factor
        amount = on_session.get(day)
        if amount and index > 0:
            previous = closes[days[index - 1]]
            if previous > 0 and amount < previous:
                factor *= 1.0 - amount / previous
    return out


def total_return_levels(
    closes: Mapping[date, float], dividends: Mapping[date, float]
) -> dict[date, float]:
    """Série de rendement total : `clôture × facteur` (cf. `total_return_factors`).

    Validation (`docs/phase0/risk-performance.md` §2) : recoupe `Adj Close` à
    4,2e-6 près par rendement quotidien sur AAPL, RIO, AIXA.DE et ISDW.L.
    """
    factors = total_return_factors(closes, dividends)
    return {day: closes[day] * factors[day] for day in closes}


def rebuild_adjusted_records(
    raw_rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Enregistrements `auto_adjust=False` → même forme que `auto_adjust=True`.

    Reproduit `yfinance.utils.auto_adjust` avec un facteur RECONSTRUIT :
    `Close` devient le niveau de rendement total, `Open`/`High`/`Low` sont
    multipliés par le même facteur, `Adj Close` disparaît, le reste (volume,
    dividendes, splits) est recopié et l'ordre des clés conservé. Une ligne
    sans clôture exploitable prend le facteur de la séance cotée précédente
    (même régime de coupons), à défaut celui de la suivante.
    """
    closes: dict[date, float] = {}
    for row in raw_rows:
        day = _row_day(row)
        close = _finite(row.get("Close"))
        if day is not None and close is not None and close > 0:
            closes[day] = close
    factors = total_return_factors(closes, parse_dividends(raw_rows))
    quoted = sorted(factors)

    def factor_for(day: date | None) -> float:
        if day is None or not quoted:
            return 1.0
        if day in factors:
            return factors[day]
        before = [d for d in quoted if d < day]
        if before:
            return factors[before[-1]]
        return factors[quoted[0]]

    out: list[dict[str, Any]] = []
    for row in raw_rows:
        factor = factor_for(_row_day(row))
        record: dict[str, Any] = {}
        for key, value in row.items():
            if key == "Adj Close":
                continue
            if key in _PRICE_COLUMNS or key == "Close":
                number = _finite(value)
                record[key] = number * factor if number is not None else value
            else:
                record[key] = value
        out.append(record)
    return out
