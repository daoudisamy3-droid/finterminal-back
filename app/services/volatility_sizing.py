"""Taille selon la volatilité — 1/σ, deux plafonds, et le montant plancher (lot 9).

`CLAUDE.md` n'est pas versionné : les décisions de ce module sont dans
`docs/phase0/taille-volatilite.md`, ses mesures dans
`docs/phase0/taille-volatilite-mesure.md` (rejouables par
`python -m scripts.measure_taille_volatilite`, qui monte l'application et appelle
ses propres routes).

ARITHMÉTIQUE, jamais un conseil. Le module rend des POIDS CIBLES et le montant
en dessous duquel ils ne sont pas exprimables. Il ne dit pas d'acheter, il ne
classe aucune ligne, et il n'invente aucune valeur absente.

**AUCUN OPTIMISEUR MOYENNE-VARIANCE** (cellule du lot), et aucune corrélation :
le poids d'une ligne ne dépend que de SA volatilité et des plafonds.

QUATRE DÉCISIONS QUE LA MESURE A IMPOSÉES
-----------------------------------------

**1. Le σ est celui PROPRE à chaque ligne**, pas celui des séances
intersectées, et `sigma_source` le dit dans le payload. Mesuré : la fenêtre
intersectée est fixée par la ligne la plus COURTE — 466 séances à cause de
`TTAN` quand `RIO` en porte 1 254 — et les deux σ s'écartent de **+11,44 points
annualisés** sur AIXA, **−10,02** sur TMDX, soit près de 3 points de poids
cible. Surtout : un σ intersecté dépend des AUTRES lignes, donc ajouter une
ligne étrangère déplacerait la cible de toutes les autres. Le prix est nommé :
ces σ ne sont pas ceux qui composent la volatilité du portefeuille servie par
`/risk`.

**2. Les plafonds se lisent par SOUS-JACENT, jamais par ligne.** Le
portefeuille réel porte deux lignes du même titre (`AIXA` et `AIXA.DE`), et
`AIXA` est absente d'`universe`, donc sans secteur par son ticker de
portefeuille. Mesuré : lus par ligne, les plafonds laissent le secteur
Information Technology atteindre **47,98 %** sans que rien ne le signale. C'est
le même axe que `by_quote_ticker` du bloc de contribution au risque, qui existe
parce que l'axe par ligne « peut MASQUER une concentration sans la fausser ».

**3. Les deux plafonds peuvent RETOURNER le 1/σ, et ça se sert.** Mesuré sur le
portefeuille réel : une fois `RIO`, `EOG` et le secteur IT figés, le résidu n'a
qu'une destination et `TMDX`, **la ligne la plus volatile** (72,55 %), passe de
10,28 % à son plafond de 20,00 %. Le payload nomme donc les plafonds qui mordent
(`binding`), le nombre de passes, et le poids avant/après. Aucune correction
automatique, aucun assouplissement : ce sont les plafonds de la cellule.

**4. Le montant PLANCHER est servi, et les actions entières restent un bloc à
part.** Mesuré à 500 € : **3 lignes sur 6 reçoivent zéro action**, 205 € sont
investis sur 500, et la dérive de poids atteint 20,77 %. Le plancher —
`max(prix / poids cible)` — vaut **736 €**, soit 8,5 fois le plus gros ordre que
le compte réel ait passé (87 €, lot 8a). Servir un panier d'actions entières
comme s'il réalisait la cible serait le faux vert que ce dépôt refuse partout :
c'est le même rôle que `break_even_amount_eur` sur la fiche d'ordre — dire à
partir de combien ce serait possible, pas seulement que ce ne l'est pas.
"""

from __future__ import annotations

import math
from typing import Any, Mapping

#: Les plafonds de la cellule du lot. Ils ne sont pas réglables : les relever
#: serait un arbitrage de fond, qui n'est pas du ressort de ce module.
#: v2 — la forme de `/portfolio/sizing`. v1 nommait en `_eur` des montants en
#: dollars (`price_eur` d'EOG = 158,32, son cours en USD, dette D15) : les
#: champs du panier n'ont plus de suffixe de devise, `base_currency` la porte.
#: Version DOCUMENTAIRE : ce payload
#: n'est pas caché, la constante n'entre dans aucune clé, et on la bumpe pour
#: dater un changement de contrat (même convention que `SUMMARY_SHAPE_VERSION`).
SIZING_SHAPE_VERSION = "v2"

LINE_CAP = 0.20
SECTOR_CAP = 0.40

#: Le σ retenu, nommé dans le payload (décision 1).
SIGMA_SOURCE = "position_own_history_annualized"

REASON_NO_SIGMA = "no_volatility"
REASON_NO_PRICE = "no_price"
REASON_NO_SECTOR = "sector_unknown"


def _group_weights(
    weights: Mapping[str, float], groups: Mapping[str, str | None]
) -> dict[str, float]:
    out: dict[str, float] = {}
    for name, w in weights.items():
        key = groups.get(name)
        if key is None:
            continue
        out[key] = out.get(key, 0.0) + w
    return out


def allocate(
    sigma_pct: Mapping[str, float],
    sectors: Mapping[str, str | None],
    underlying: Mapping[str, str] | None = None,
    line_cap: float = LINE_CAP,
    sector_cap: float = SECTOR_CAP,
) -> dict[str, Any]:
    """Poids 1/σ plafonnés, par redistribution itérative au prorata des 1/σ.

    Fonction pure. `sigma_pct` est la volatilité annualisée en POURCENT, par
    ligne ; `sectors` le secteur de chaque ligne, déjà résolu **par symbole de
    cotation** ; `underlying` le symbole de cotation de chaque ligne, qui porte
    le plafond de ligne (décision 2) — à défaut, la ligne est son propre
    sous-jacent.

    À chaque passe : on normalise les poids libres sur le budget restant, on
    fige ceux qui franchissent un plafond, et on recommence. Un secteur inconnu
    n'est soumis à aucun plafond de secteur : son poids est COMPTÉ et nommé dans
    `uncapped_sector_weight`, jamais silencieusement laissé libre.
    """
    usable = {
        n: s for n, s in sigma_pct.items() if isinstance(s, (int, float)) and s > 0
    }
    refused = {
        n: REASON_NO_SIGMA for n in sigma_pct if n not in usable
    }
    under = {n: (underlying or {}).get(n, n) for n in usable}
    inverse = {n: 1.0 / usable[n] for n in usable}
    total = sum(inverse.values())
    raw = {n: v / total for n, v in inverse.items()} if total else {}

    fixed: dict[str, float] = {}
    binding: list[str] = []
    passes = 0
    while True:
        passes += 1
        free = [n for n in usable if n not in fixed]
        if not free:
            break
        budget = 1.0 - sum(fixed.values())
        pool = sum(inverse[n] for n in free)
        if pool <= 0 or budget <= 0:
            for n in free:
                fixed[n] = 0.0
            break
        current = {n: budget * inverse[n] / pool for n in free}

        # Plafond de LIGNE, lu par sous-jacent : deux lignes du même titre
        # partagent un seul plafond, et il se répartit entre elles au prorata.
        by_under: dict[str, list[str]] = {}
        for n in free:
            by_under.setdefault(under[n], []).append(n)
        over = [
            u
            for u, members in by_under.items()
            if sum(current[n] for n in members) > line_cap + 1e-12
        ]
        if over:
            u = over[0]
            members = by_under[u]
            already = sum(v for n, v in fixed.items() if under[n] == u)
            share = max(line_cap - already, 0.0)
            pool_u = sum(inverse[n] for n in members)
            for n in members:
                fixed[n] = share * inverse[n] / pool_u if pool_u else 0.0
            binding.append(f"line:{u}")
            continue

        groups: dict[str, list[str]] = {}
        for n in free:
            sector = sectors.get(n)
            if sector is not None:
                groups.setdefault(sector, []).append(n)
        over_sector = [
            g
            for g, members in groups.items()
            if sum(current[n] for n in members) > sector_cap + 1e-12
        ]
        if over_sector:
            g = over_sector[0]
            members = groups[g]
            already = sum(v for n, v in fixed.items() if sectors.get(n) == g)
            share = max(sector_cap - already, 0.0)
            pool_g = sum(inverse[n] for n in members)
            for n in members:
                fixed[n] = share * inverse[n] / pool_g if pool_g else 0.0
            binding.append(f"sector:{g}")
            continue

        fixed.update(current)
        break

    unknown = sorted(n for n in usable if sectors.get(n) is None)
    return {
        "sigma_source": SIGMA_SOURCE,
        "line_cap": line_cap,
        "sector_cap": sector_cap,
        "weights": {n: round(fixed.get(n, 0.0), 8) for n in usable},
        "weights_before_caps": {n: round(v, 8) for n, v in raw.items()},
        "binding": binding,
        "passes": passes,
        "by_sector": {
            k: round(v, 8) for k, v in _group_weights(fixed, sectors).items()
        },
        "by_underlying": {
            k: round(v, 8) for k, v in _group_weights(fixed, under).items()
        },
        # Le trou, NOMMÉ : ces lignes n'entrent dans aucun plafond de secteur.
        "lines_without_sector": unknown,
        "uncapped_sector_weight": round(sum(fixed.get(n, 0.0) for n in unknown), 8),
        "lines_refused": refused,
    }


def whole_shares(
    weights: Mapping[str, float], prices: Mapping[str, float], amount: float
) -> dict[str, Any]:
    """Le panier en actions ENTIÈRES, et tout ce qu'il coûte à la cible.

    Bloc SÉPARÉ des poids cibles (décision 4) : il nomme les lignes à zéro
    action, le non-investi, la dérive de poids, et le montant plancher en
    dessous duquel la cible n'est pas exprimable.
    """
    lines: list[dict[str, Any]] = []
    invested = 0.0
    floors: dict[str, float] = {}
    for name, target in weights.items():
        price = prices.get(name)
        if not isinstance(price, (int, float)) or price <= 0:
            lines.append(
                {
                    "line": name,
                    "target_weight": round(target, 8),
                    "shares": None,
                    "unavailable_reason": REASON_NO_PRICE,
                }
            )
            continue
        if target > 0:
            floors[name] = price / target
        wanted = target * amount
        shares = int(math.floor(wanted / price))
        spent = shares * price
        invested += spent
        lines.append(
            {
                "line": name,
                "target_weight": round(target, 8),
                "target_amount": round(wanted, 2),
                "price": round(float(price), 4),
                "shares": shares,
                "spent": round(spent, 2),
                "weight_after": None,
            }
        )
    for row in lines:
        if row.get("spent") is not None:
            row["weight_after"] = (
                round(row["spent"] / invested, 8) if invested > 0 else None
            )
    drifts = [
        abs(r["weight_after"] - r["target_weight"])
        for r in lines
        if r.get("weight_after") is not None
    ]
    return {
        "amount": amount,
        "invested": round(invested, 2),
        "uninvested": round(amount - invested, 2),
        "zero_share_lines": [r["line"] for r in lines if r.get("shares") == 0],
        "max_weight_drift": round(max(drifts), 8) if drifts else None,
        # Le pendant de `break_even_amount_eur` de la fiche d'ordre : dire à
        # partir de combien la cible devient exprimable.
        "min_amount": round(max(floors.values()), 2) if floors else None,
        "min_amount_per_line": {k: round(v, 2) for k, v in floors.items()},
        "lines": lines,
    }
