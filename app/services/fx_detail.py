"""Une devise en détail, sur les taux de référence de la BCE (R89-2d).

Mesures : `docs/phase0/detail-devise.md` (R89-2), `detail-devise-bce.md`
(R89-2b) et `aller-retour-deux-sources.md` (R89-2c). Module PUR : il reçoit les
fixings déjà lus contre l'euro, la route `/markets/forex/{pair}` les lit.

Le calcul est celui de `app/services/market_detail.py`, partagé avec les
secteurs et les indices. Ce module ne porte que ce qui DIFFÈRE, et chaque
différence est une mesure.

## 1. La source : la BCE, pas Yahoo

R89-2 a refusé Yahoo : depuis 2011 sa « clôture » d'une paire est son cours
d'ouverture (95 à 100 % des séances par an), et août 2008 y est rangé jour et
mois inversés (12 allers-retours). R89-2b a mesuré la BCE sur les dix paires :
7 166 fixings de 1999-01-04 à 2026-12-28, deux trous seulement (fermetures
TARGET du 1999-12-31 et du 2001-12-31), six chocs sur six datés le jour même
(EUR/CHF -14,40 % le 2015-01-15, là où Yahoo le met le 16 ; le « -14,41 » de
R89-2b est un double arrondi de -14,4047).

## 1 bis. La lecture : la série entière, sans bornes de dates

Mesuré le 2026-12-29 en livrant cette route : la même série demandée de 1999 à
la veille met **16 à 41 s** à froid (CSV comme JSON), au-delà des 30 s du
client ; demandée SANS borne, **0,95 à 1,66 s**. Les 1 à 2,85 s de R89-2b
étaient pris sur l'adresse sans borne. D'où `EcbClient.get_reference_history`.
Relu le même jour par la route sur les dix paires : 0 écart au gel de R89-2b
(fixings, sauts, suites figées, baisses dans les deux sens), 92 268 octets au
plus lourd (AUD/USD).

**Un fixing indicatif n'est pas un cours négociable** : la base le dit, et elle
dit aussi qu'aucun portage de taux n'est compté (tenir des dollars rapporte le
taux du dollar, que ce rendement ignore).

## 2. Les croisements : le même jour, jamais comblés

La BCE publie chaque devise pour 1 EUR. Quatre paires se lisent directement,
six par croisement : X/Y = (Y pour 1 EUR) / (X pour 1 EUR). Un croisement
n'existe qu'aux dates où les deux jambes ont une valeur ; une date à une seule
jambe est comptée (`one_leg_dates`), jamais remplie par la veille.

## 3. Deux blocs de baisses

Une paire n'a pas de sens d'investisseur privilégié : la baisse de l'euro face
au dollar et celle du dollar face à l'euro sont deux questions. R89-2b (C4) : les
dix paires montrent plus de 5 points d'écart entre les deux sens (USD/CAD 5,8,
USD/CHF 30,8). D'où `drawdown` (la devise de base) ET `drawdown_inverse` (la
devise de cotation), calculés par le même code.

## 4. Les sauts : nommés, jamais qualifiés

R89-2b a trouvé un aller-retour BCE réel (USD/CHF 2008-12-18, Fed du 16/12) que
la règle de R89-2 prenait pour un défaut. R89-2c a mesuré la règle « confirmé
par une seconde source » sur un panel neuf : non adoptée (trois aller-retours
dits confirmés que l'arbitre FRED dit faux). Décision fixée d'avance : chaque
variation d'un fixing au suivant au-delà de 5 % est servie avec sa date, **sans
dire marché ni défaut**, et aucun point d'une source officielle n'est retiré.

## 5. Les suites figées : nommées, sans coupure

R89-2b (B6) : deux suites d'au moins cinq fixings identiques, toutes deux sur
EUR/CHF et dans le plancher de la BNS (2011-09-06 au 2015-01-15). La coupure de
R89-1 (actions, indices) ne s'applique donc pas : la suite est servie et nommée.

Aucun classement, aucun mot de jugement : des nombres datés.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from app.services.market_detail import MONTH_DEFINITION, compute, drawdown_section

__all__ = [
    "BASIS", "JUMP_PCT", "PANEL", "SEASONALITY_NOTE",
    "SOURCE", "STALE_RUN", "build", "cross", "jumps", "legs", "stale_runs",
]

SOURCE = "ecb"

#: Les dix paires de `YAHOO_FOREX`, aucune écartée (R89-2b, B0 à B3). Écrites
#: en clair, sans le `=X` de Yahoo, et épinglées par test à leur source.
PANEL: dict[str, tuple[str, str]] = {
    "EURUSD": ("EUR", "USD"), "GBPUSD": ("GBP", "USD"), "USDJPY": ("USD", "JPY"),
    "USDCHF": ("USD", "CHF"), "USDCAD": ("USD", "CAD"), "AUDUSD": ("AUD", "USD"),
    "NZDUSD": ("NZD", "USD"), "EURGBP": ("EUR", "GBP"), "EURJPY": ("EUR", "JPY"),
    "EURCHF": ("EUR", "CHF"),
}

#: R89-2 (C3), repris tel quel par R89-2b et R89-2c.
JUMP_PCT = 5.0
#: R89-2 (C2) et R89-2b (B6).
STALE_RUN = 5

BASIS = (
    "taux de référence BCE (14 h 15, Francfort), sans portage de taux : un "
    "fixing indicatif, pas un cours négociable"
)

JUMP_RULE = (
    "variation d'un fixing au suivant au-delà de 5 %, servie telle quelle avec "
    "sa date ; elle n'est qualifiée ni de mouvement de marché ni de défaut de "
    "source (R89-2c : la règle à deux sources n'a pas été adoptée)"
)

STALE_RULE = (
    "au moins cinq fixings consécutifs identiques ; nommés, l'historique n'est "
    "jamais coupé"
)

SEASONALITY_NOTE = (
    "Moyennes passées, mois par mois du calendrier. Mesuré le 2026-12-29 sur les "
    "dix paires (fixings BCE depuis 1999), au seuil de 5 % : aucune ne s'écarte "
    "du hasard. Ils ne disent rien du prochain mois."
)


def legs(symbol: str) -> list[str]:
    """Les devises à lire contre l'euro pour une paire du panel, dans l'ordre."""
    return [c for c in PANEL[symbol] if c != "EUR"]


def cross(
    symbol: str, fixings: dict[str, dict[str, float]]
) -> tuple[list[tuple[date, float]], int]:
    """(date, cours de la paire) triés ; nombre de dates où une seule jambe existe.

    `fixings[devise]` : `{date ISO: devise pour 1 EUR}`, la forme de
    `EcbClient.get_reference_rates`. X/Y = (Y pour 1 EUR) / (X pour 1 EUR).
    """
    base, quote = PANEL[symbol]
    if base == "EUR":
        rows = [(date.fromisoformat(d), v) for d, v in fixings[quote].items()]
        return sorted(rows), 0
    if quote == "EUR":  # aucune paire du panel aujourd'hui ; gardé pour l'inverse
        rows = [(date.fromisoformat(d), 1 / v) for d, v in fixings[base].items()]
        return sorted(rows), 0
    b, q = fixings[base], fixings[quote]
    both = b.keys() & q.keys()
    rows = [(date.fromisoformat(d), q[d] / b[d]) for d in both]
    return sorted(rows), len(b.keys() ^ q.keys())


def jumps(rows: list[tuple[date, float]]) -> list[dict[str, Any]]:
    """Chaque variation d'un fixing au suivant au-delà de JUMP_PCT, datée."""
    out = []
    for k in range(1, len(rows)):
        move = (rows[k][1] / rows[k - 1][1] - 1) * 100
        if abs(move) > JUMP_PCT:
            out.append({
                "date": rows[k][0].isoformat(),
                "previous_date": rows[k - 1][0].isoformat(),
                "change_pct": round(move, 4),
            })
    return out


def stale_runs(rows: list[tuple[date, float]]) -> list[dict[str, Any]]:
    """Chaque suite d'au moins STALE_RUN fixings identiques : début, fin, longueur."""
    runs, start = [], 0
    for i in range(1, len(rows) + 1):
        if i == len(rows) or rows[i][1] != rows[start][1]:
            if i - start >= STALE_RUN:
                runs.append({
                    "first": rows[start][0].isoformat(),
                    "last": rows[i - 1][0].isoformat(),
                    "fixings": i - start,
                    "value": round(rows[start][1], 6),
                })
            start = i
    return runs


def build(symbol: str, fixings: dict[str, dict[str, float]]) -> dict[str, Any] | None:
    """Le bloc `data` de la route ; `None` si aucun fixing n'est lisible.

    Pas de `partial_last` : un fixing publié est définitif, il n'existe pas de
    séance « en cours » à écarter.
    """
    base, quote = PANEL[symbol]
    rows, one_leg = cross(symbol, fixings)
    bars = [{"date": d.isoformat(), "close": v} for d, v in rows]
    c = compute(symbol, bars, None, SEASONALITY_NOTE, SOURCE)
    if c is None:
        return None
    first = rows[0][1]
    # La baisse ne dépend pas de l'échelle : la base 100 de l'inverse est donc
    # au premier fixing, comme celle du cours.
    inverse = drawdown_section({d: first / v * 100 for d, v in rows}, SOURCE)
    return {
        "symbol": c["symbol"],
        "pair": f"{base}/{quote}",
        "base_currency": base,
        "quote_currency": quote,
        "quote_unit": f"{quote} pour 1 {base}",
        "construction": (
            "lu directement à la BCE" if "EUR" in (base, quote) else
            f"croisement le même jour : ({quote} pour 1 EUR) / ({base} pour 1 EUR), "
            "jamais comblé"
        ),
        "one_leg_dates": one_leg,
        "first_session": c["first_session"],
        "as_of": c["as_of"],
        "sessions": c["sessions"],
        "dropped_rows": c["dropped_rows"],
        "basis": BASIS,
        "month_definition": MONTH_DEFINITION,
        "level": c["level"],
        "monthly_returns": c["monthly_returns"],
        "running_month": c["running_month"],
        "rolling_returns": c["rolling_returns"],
        "drawdown": {"of": f"{base} exprimé en {quote}", **c["drawdown"]},
        "drawdown_inverse": {"of": f"{quote} exprimé en {base}", **inverse},
        "jumps": {"rule": JUMP_RULE, "items": jumps(rows)},
        "stale_runs": {"rule": STALE_RULE, "items": stale_runs(rows)},
        "seasonality": c["seasonality"],
        "distribution": c["distribution"],
        "related": {"recent_quotes": "/api/v1/markets/forex"},
    }
