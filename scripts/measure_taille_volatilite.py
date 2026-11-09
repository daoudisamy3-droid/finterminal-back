"""Phase 0 du lot 9 — la taille 1/σ, ses deux σ, et ses deux plafonds.

    python -m scripts.measure_taille_volatilite --out docs/phase0/taille-volatilite-mesure.md

**LECTURE SEULE.** Le script monte l'application du dépôt et appelle ses
propres routes (`/portfolio/risk`, `/portfolio/summary`) : les σ et les poids
sont donc **exactement ceux que la production sert**, et aucun second calcul de
volatilité n'est écrit ici. Les secteurs viennent de `universe`, par un `SELECT`.
Rien n'est écrit en base, et `transactions` n'est pas touchée.

## Les trois questions que la cellule du lot ne tranche pas

La cellule dit : « 1/σ, plafonds 20 %/ligne et 40 %/secteur, actions entières ;
aucun optimiseur moyenne-variance ». Trois choses manquent pour écrire une ligne
de code, et aucune ne se suppose :

1. **QUEL σ ?** Le payload de `/portfolio/risk` en sert **deux par ligne**, et
   la doctrine du dépôt interdit déjà de les mélanger :
   `positions[].volatility_annualized_pct` porte l'historique PROPRE à chaque
   ligne, la diagonale du bloc empirique porte les séances INTERSECTÉES. Le
   payload lui-même dit que les deux fenêtres s'écartent « jusqu'à 12,07 points
   annualisés ». Deux 1/σ différents, donc deux portefeuilles différents.
2. **Un plafond PAR LIGNE ou PAR SOUS-JACENT ?** Le portefeuille réel porte
   DEUX lignes du même titre (`AIXA` et `AIXA.DE`, que le payload nomme dans
   `lines_sharing_a_quote_ticker`). Un plafond par ligne autorise alors deux
   fois 20 % sur une seule société.
3. **Les deux plafonds laissent-ils seulement un degré de liberté ?** C'est une
   question d'arithmétique, pas d'opinion : avec peu de lignes et un secteur
   concentré, 20 %/ligne et 40 %/secteur peuvent déterminer l'allocation à eux
   seuls, et le 1/σ ne choisirait plus rien.

## Ce que le script mesure

Pour chaque famille de σ et chaque lecture des plafonds : les poids 1/σ bruts,
l'allocation après plafonnement (redistribution itérative, au prorata des 1/σ
restants), le plafond qui MORD, le nombre de passes, et l'écart entre les deux
familles. Puis l'arrondi en actions entières pour un montant donné, et son coût.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import logging
import math
import os
import sys
from typing import Any

logger = logging.getLogger("measure_taille_volatilite")

LINE_CAP = 0.20
SECTOR_CAP = 0.40
#: Le montant servi par défaut aux arrondis : l'ordre type du compte réel, dont
#: la Phase 0 du lot 8 a mesuré qu'aucun n'a dépassé 87 €.
DEFAULT_AMOUNT_EUR = 500.0
ANNUALIZATION = 252

EXIT_OK = 0
EXIT_NO_DATA = 3


def _served_payloads() -> tuple[dict[str, Any], dict[str, Any]]:
    """Les payloads SERVIS par l'application du dépôt, pas une reconstruction."""
    from fastapi.testclient import TestClient

    import app.main as main_module

    with TestClient(main_module.app) as client:
        risk = client.get("/api/v1/portfolio/risk")
        summary = client.get("/api/v1/portfolio/summary")
    if risk.status_code != 200:
        raise SystemExit(f"/portfolio/risk a répondu {risk.status_code}")
    return risk.json(), (summary.json() if summary.status_code == 200 else {})


async def _sectors(symbols: list[str]) -> dict[str, str | None]:
    """Le secteur de chaque symbole dans `universe`, `None` s'il y est absent."""
    from sqlalchemy import text

    from app.db.database import engine

    if engine is None:
        return {s: None for s in symbols}
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text("SELECT symbol, sector FROM universe WHERE symbol = ANY(:s)"),
                {"s": symbols},
            )
        ).all()
    found = {r.symbol: r.sector for r in rows}
    return {s: found.get(s) for s in symbols}


def water_fill(
    inverse_sigma: dict[str, float],
    line_cap: float,
    groups: dict[str, str | None],
    group_cap: float,
    underlying: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Appelle l'allocation du SERVICE : jamais deux avis sur la même règle.

    **La première version de ce script portait sa propre copie, et elle
    divergeait** : elle plafonnait par LIGNE et ne groupait que les secteurs par
    sous-jacent, là où la décision 2 porte sur les DEUX plafonds. Deux lignes du
    même titre recevaient donc deux fois 20 %. Mesurer avec une autre règle que
    celle qu'on sert est la pire forme de faux vert.
    """
    from app.services.volatility_sizing import allocate

    sigma_pct = {n: 1.0 / v for n, v in inverse_sigma.items()}
    res = allocate(
        sigma_pct, groups, underlying=underlying,
        line_cap=line_cap, sector_cap=group_cap,
    )
    return {
        "weights": res["weights"],
        "passes": res["passes"],
        "binding": res["binding"],
        "sum": sum(res["weights"].values()),
        "by_sector": res["by_sector"],
        "by_underlying": res["by_underlying"],
        "lines_without_sector": res["lines_without_sector"],
    }


def whole_share_rounding(
    weights: dict[str, float], prices_eur: dict[str, float], amount: float
) -> dict[str, Any]:
    """Ce que les actions ENTIÈRES coûtent à la cible, ligne par ligne."""
    rows = []
    invested = 0.0
    for name, w in weights.items():
        price = prices_eur.get(name)
        if not price:
            rows.append({"line": name, "target_pct": w, "shares": None, "reason": "no_price"})
            continue
        target = w * amount
        shares = math.floor(target / price)
        spent = shares * price
        invested += spent
        rows.append(
            {
                "line": name,
                "target_pct": w,
                "target_eur": target,
                "price_eur": price,
                "shares": shares,
                "spent_eur": spent,
                "weight_after_pct": None,
            }
        )
    for r in rows:
        if r.get("spent_eur") is not None and invested > 0:
            r["weight_after_pct"] = r["spent_eur"] / invested
    # **LE MONTANT PLANCHER.** Pour qu'une ligne reçoive au moins une action, il
    # faut `poids × montant >= prix`. Le plancher de l'allocation est donc le
    # MAXIMUM de `prix / poids` sur les lignes à poids non nul : en dessous, au
    # moins une ligne reçoit zéro action et l'allocation n'est pas exprimable.
    floors = {
        name: prices_eur[name] / w
        for name, w in weights.items()
        if w > 0 and prices_eur.get(name)
    }
    return {
        "amount_eur": amount,
        "invested_eur": invested,
        "uninvested_eur": amount - invested,
        "lines": rows,
        "min_amount_per_line_eur": floors,
        "min_amount_eur": max(floors.values()) if floors else None,
        "zero_share_lines": [r["line"] for r in rows if r.get("shares") == 0],
        "max_weight_drift_pct": max(
            (abs(r["weight_after_pct"] - r["target_pct"]) for r in rows if r.get("weight_after_pct") is not None),
            default=None,
        ),
    }


def _sigma_families(risk: dict[str, Any]) -> dict[str, dict[str, float]]:
    """Les DEUX σ annualisés par ligne, tels que le payload les sert."""
    own = {
        p["ticker"]: (p.get("volatility_annualized_pct") or {}).get("native")
        for p in risk.get("positions", [])
    }
    block = risk.get("portfolio", {}).get("volatility_daily_pct_by_ticker", {}) or {}
    intersected = {
        k: (v * math.sqrt(ANNUALIZATION) if isinstance(v, (int, float)) else None)
        for k, v in block.items()
    }
    return {
        "propre": {k: v for k, v in own.items() if isinstance(v, (int, float)) and v > 0},
        "intersectee": {k: v for k, v in intersected.items() if isinstance(v, (int, float)) and v > 0},
    }


def render(m: dict[str, Any]) -> str:
    out = io.StringIO()
    w = out.write
    w("# Mesure — la taille 1/σ, ses deux σ et ses deux plafonds (lot 9)\n\n")
    w(
        "`python -m scripts.measure_taille_volatilite`, lecture seule, sur les "
        "payloads SERVIS par l'application du dépôt.\n\n"
    )
    w(f"- `as_of` du bloc risque : **{m['as_of']}**, {m['lines']} lignes\n")
    w(f"- plafonds essayés : **{LINE_CAP:.0%} par ligne**, **{SECTOR_CAP:.0%} par secteur**\n\n")
    w("## 1. Les deux σ, ligne par ligne\n\n")
    w("| ligne | secteur | σ propre (ann.) | σ intersectée (ann.) | écart (pts) |\n")
    w("|---|---|---:|---:|---:|\n")
    for name in m["names"]:
        a = m["sigma"]["propre"].get(name)
        b = m["sigma"]["intersectee"].get(name)
        gap = f"{b - a:+.2f}" if a is not None and b is not None else "—"
        w(
            f"| `{name}` | {m['sectors'].get(name) or '**inconnu**'} | "
            f"{a:.2f} % | {b:.2f} % | {gap} |\n"
        )
    w("\n## 2. Les allocations, par famille de σ et par lecture des plafonds\n\n")
    for key, run in m["runs"].items():
        w(f"### {key}\n\n")
        w(f"- plafonds qui mordent : **{', '.join(run['binding']) or 'aucun'}** ")
        w(f"({run['passes']} passe(s), somme {run['sum']:.6f})\n\n")
        w("| ligne | 1/σ brut | après plafonds |\n|---|---:|---:|\n")
        for name in m["names"]:
            raw = run["raw"].get(name)
            fin = run["weights"].get(name)
            w(
                f"| `{name}` | {raw:.2%} | {fin:.2%} |\n"
                if raw is not None and fin is not None
                else f"| `{name}` | — | — |\n"
            )
        w("\n")
    w("## 3. Actions entières\n\n")
    r = m["rounding"]
    w(
        f"Montant {r['amount_eur']:.0f} €, prix de clôture `as_of` convertis : "
        f"**{r['invested_eur']:.2f} € investis**, "
        f"**{r['uninvested_eur']:.2f} € non investis**"
    )
    if r["max_weight_drift_pct"] is not None:
        w(f", dérive maximale de poids **{r['max_weight_drift_pct']:.2%}**")
    w(".\n\n")
    if r.get("zero_share_lines"):
        w(
            f"**{len(r['zero_share_lines'])} ligne(s) sur {len(r['lines'])} "
            f"reçoivent ZÉRO action** : {', '.join('`' + n + '`' for n in r['zero_share_lines'])}.\n\n"
        )
    if r.get("min_amount_eur"):
        w(
            f"**Montant plancher de cette allocation : {r['min_amount_eur']:.0f} €** — "
            "en dessous, au moins une ligne reçoit zéro action, donc l'allocation "
            "n'est pas exprimable en actions entières. Par ligne : "
            + ", ".join(
                f"`{n}` {v:.0f} €"
                for n, v in sorted(r["min_amount_per_line_eur"].items(), key=lambda kv: -kv[1])
            )
            + ".\n\n"
        )
    w("| ligne | cible | prix | actions | dépensé | poids après |\n|---|---:|---:|---:|---:|---:|\n")
    for line in r["lines"]:
        if line.get("shares") is None:
            w(f"| `{line['line']}` | {line['target_pct']:.2%} | — | — | — | — |\n")
            continue
        w(
            f"| `{line['line']}` | {line['target_pct']:.2%} | {line['price_eur']:.2f} | "
            f"{line['shares']} | {line['spent_eur']:.2f} | {line['weight_after_pct']:.2%} |\n"
        )
    return out.getvalue()


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="")
    parser.add_argument("--amount", type=float, default=DEFAULT_AMOUNT_EUR)
    args = parser.parse_args(argv)

    if os.environ.get("FINTERMINAL_API_KEY"):
        raise SystemExit(
            "FINTERMINAL_API_KEY exportée : le client de test traverserait le "
            "contrôle d'accès. Relancer avec `env -u FINTERMINAL_API_KEY`."
        )

    logger.info("Appel des routes servies…")
    risk, summary = _served_payloads()
    positions = risk.get("positions", [])
    if not positions:
        logger.error("aucune position servie")
        return EXIT_NO_DATA
    names = [p["ticker"] for p in positions]

    sigma = _sigma_families(risk)
    shared = risk.get("lines_sharing_a_quote_ticker", {}) or {}
    quote_of = {p["ticker"]: p.get("quote_ticker") for p in positions}

    logger.info("Secteurs depuis universe…")
    by_symbol = asyncio.run(_sectors(sorted({*names, *quote_of.values()})))
    # Par LIGNE : le secteur du ticker du portefeuille, tel que `load_sector_map`
    # le résout aujourd'hui. Par SOUS-JACENT : celui du symbole de cotation.
    sectors_line = {n: by_symbol.get(n) for n in names}
    sectors_quote = {n: by_symbol.get(quote_of.get(n) or n) for n in names}

    runs: dict[str, Any] = {}
    for fam, sig in sigma.items():
        inv = {n: 1.0 / s for n, s in sig.items()}
        total = sum(inv.values())
        raw = {n: v / total for n, v in inv.items()}
        for label, groups, under in (
            ("plafonds par ligne", sectors_line, {n: n for n in inv}),
            ("plafonds par sous-jacent", sectors_quote, quote_of),
        ):
            res = water_fill(inv, LINE_CAP, groups, SECTOR_CAP, underlying=under)
            res["raw"] = raw
            runs[f"σ {fam} — {label}"] = res

    prices_eur = {}
    for p in positions:
        mv, qty = p.get("market_value_usd"), p.get("quantity")
        if p.get("currency") == "EUR" and p.get("close_native"):
            prices_eur[p["ticker"]] = float(p["close_native"])
        elif mv and qty:
            prices_eur[p["ticker"]] = float(mv) / float(qty)
    # L'arrondi porte sur l'allocation DÉCIDÉE (décisions 1 et 2) : σ propre et
    # plafonds par sous-jacent. Arrondir une allocation qu'on ne sert pas
    # mesurerait le plancher d'un portefeuille imaginaire.
    decided = runs["σ propre — plafonds par sous-jacent"]
    rounding = whole_share_rounding(decided["weights"], prices_eur, args.amount)

    measure = {
        "as_of": risk.get("as_of"),
        "lines": len(positions),
        "names": names,
        "sigma": sigma,
        "sectors": sectors_quote,
        "sectors_by_line": sectors_line,
        "shared_quote_tickers": shared,
        "runs": runs,
        "rounding": rounding,
        "summary_served": bool(summary),
    }
    trace = render(measure)
    if args.out:
        io.open(args.out, "w", encoding="utf-8", newline="").write(trace)
        io.open(args.out.replace(".md", ".json"), "w", encoding="utf-8", newline="").write(
            json.dumps(measure, ensure_ascii=False, indent=2, default=str)
        )
        logger.info("Trace écrite dans %s", args.out)
    else:
        sys.stdout.write(trace)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
