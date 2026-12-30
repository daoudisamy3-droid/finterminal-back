"""Phase 0 du lot « contribution de chaque ligne au risque » — sondes rejouables.

    python -m scripts.measure_risk_contribution fixtures --out <f>
    python -m scripts.measure_risk_contribution servi    --out <f> --payload <f>
    python -m scripts.measure_risk_contribution prod     --out <f> [--json <f>]
    python -m scripts.measure_risk_contribution all      --out <f> --payload <f>

**LECTURE SEULE.** Aucun `INSERT`, aucun `UPDATE`, aucun `create_all`, aucune
écriture ailleurs que dans les fichiers passés en `--out` / `--json`.
`fixtures` et `servi` ne touchent pas au réseau ; `prod` n'émet qu'un seul
`GET` sur l'API déjà déployée.

Sous-mesure **positionnelle**, sans `--mesure` : c'est la convention des deux
plus gros `measure_*` du dépôt (`measure_roic_wacc_spread`,
`measure_working_capital_universe`), et une septième convention de ligne de
commande n'apporterait rien.

Les mesures rejouées sont celles de `docs/phase0/portfolio-risk-contribution.md` ;
la décision qu'elles justifient est dans `docs/portfolio-risk-contribution.md`.

**Il existe parce qu'un chiffre publié doit pouvoir être refait.** Les
pourcentages servis par `risk.RISK_CONTRIBUTION_NOTE`, par la docstring du
module, par la description de la route `/portfolio/risk` et par celle de
l'outil MCP `portfolio_risk` sortent d'ici, et
`tests/test_risk_contribution.py::test_every_risk_contribution_figure_SERVED
_has_its_MEASUREMENT` refuse qu'un chiffre y apparaisse sans se retrouver
littéralement dans le document de mesure.

Trois sous-mesures, et elles ne mesurent pas la même chose
----------------------------------------------------------

`fixtures` — HORS RÉSEAU, sur les séries réelles figées de
             `tests/fixtures/risk/`. Rejoue `covariance_block` tel qu'il est
             écrit, dans les deux bases, sur deux compositions : deux lignes
             (EOG, AIXA) et **trois** lignes (EOG, AIXA, AIXA.DE), la seconde
             reproduisant le doublon de cotation du portefeuille réel — les
             deux dernières lisent la MÊME série, parce que
             `resolve_quote_ticker` rend `AIXA.DE` pour les deux. Mesure
             l'écart de recomposition, la somme des parts, le rang, le
             comportement de `np.linalg.inv`, l'écart entre les deux fenêtres
             de volatilité et la linéarité de la fusion de deux colonnes.

`servi`    — HORS RÉSEAU, depuis un payload `/portfolio/risk` **déjà
             enregistré** (`--payload`). Reconstruit Σ par
             `ρ_ij × σ_i × σ_j` depuis ce que la réponse EXPOSE, refait la
             décomposition à la main et la confronte au bloc
             `risk_contribution` servi. C'est la sonde qui prouve qu'un
             consommateur peut refaire le calcul — et qui mesure dans quels
             cas il ne peut pas.

`prod`     — le même, en allant chercher le payload. **Un seul `GET`.** Exige
             `FINTERMINAL_API_KEY` dans l'environnement (ou `--key`) ; la clé
             n'est JAMAIS écrite dans la trace.

**Le payload de `/portfolio/risk` est NOMINATIF** (quantités et valeurs de
marché du porteur) : `--json` l'écrit où l'appelant le demande, et ce fichier
n'a rien à faire dans le dépôt. La trace `--out`, elle, ne porte que des poids
et des pourcentages.

**Toute la trace va dans un fichier UTF-8** (`--out`), jamais dans un `print` :
la console Windows est en cp1252. Même motif que `scripts/measure_devise_dcf.py`.
"""

from __future__ import annotations

import argparse
import json
import math
import os
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from app.services.risk import (
    ANNUALIZATION_FACTOR,
    RECOMPOSITION_TOLERANCE_RELATIVE,
    annualized_volatility_pct,
    convert_to_eur,
    convert_to_usd,
    covariance_block,
    simple_returns,
)
from scripts._acces_api import en_tete_proprietaire

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "risk"
DEFAULT_BASE = "https://finterminal-back-production.up.railway.app"

# Le doublon de cotation du portefeuille réel, rejoué sur les fixtures : les
# deux lignes lisent la même série parce que `resolve_quote_ticker` rend
# `AIXA.DE` pour `AIXA` comme pour `AIXA.DE`.
QUOTE_BY_TICKER = {"EOG": "EOG", "AIXA": "AIXA.DE", "AIXA.DE": "AIXA.DE"}


# --- Entrées hors réseau -----------------------------------------------------


def _fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _closes(name: str) -> dict[date, float]:
    return {date.fromisoformat(k): v for k, v in _fixture(name)["closes"].items()}


def _rates() -> dict[str, float]:
    return _fixture("ecb_eurusd.json")["rates"]


# --- Sous-mesure 1 : les fixtures -------------------------------------------


def _euler_by_hand(block: dict[str, Any]) -> dict[str, Any]:
    """Refait la décomposition depuis ce que le BLOC EXPOSE, pas depuis Σ.

    C'est le chemin d'un consommateur de l'API. Il n'est pas toujours
    praticable : la diagonale de `correlation` reste `null` sur une ligne de
    variance nulle, et le produit `ρ × σ × σ` sort alors en `nan`.
    """
    usable = block["tickers"]
    weights = np.array([block["weights"][t] for t in usable], dtype=float)
    sigma = np.array(
        [block["volatility_daily_pct_by_ticker"][t] / 100 for t in usable], dtype=float
    )
    rho = np.array(
        [[np.nan if v is None else v for v in row] for row in block["correlation"]],
        dtype=float,
    )
    covariance = rho * np.outer(sigma, sigma)
    served = block["volatility"]["daily_pct"] / 100
    variance = float(weights @ covariance @ weights)
    sigma_p = math.sqrt(variance) if variance > 0 else float("nan")
    marginal = (covariance @ weights) / sigma_p
    contribution = weights * marginal
    return {
        "tickers": usable,
        "weights": weights,
        "covariance": covariance,
        "served": served,
        "sigma_p": sigma_p,
        "marginal": marginal,
        "contribution": contribution,
        "share": contribution / sigma_p,
        "has_nan": bool(np.isnan(covariance).any()),
    }


def _report_block(label: str, block: dict[str, Any]) -> list[str]:
    out = [f"", f"--- {label} ---"]
    contribution = block["risk_contribution"]
    recomposition = contribution["recomposition"]
    out.append(f"n_sessions                        : {block['n_sessions']}")
    out.append(f"volatilite SERVIE, quotidienne %  : {block['volatility']['daily_pct']!r}")
    out.append(f"volatilite SERVIE, annualisee %   : {block['volatility']['annualized_pct']!r}")
    out.append("")
    out.append(
        f"{'ligne':10s} {'poids %':>10s} {'sigma_i %':>12s} {'MCTR %':>14s} "
        f"{'contrib %':>14s} {'part %':>10s} {'part/poids':>11s}"
    )
    for ticker, row in contribution["by_ticker"].items():
        if row["degraded_reason"] is not None:
            out.append(f"{ticker:10s} REFUS : {row['degraded_reason']}")
            continue
        out.append(
            f"{ticker:10s} {row['weight']*100:10.4f} {row['volatility_daily_pct']:12.6f} "
            f"{row['marginal_daily_pct']:14.6f} {row['contribution_daily_pct']:14.6f} "
            f"{row['percent_of_total']:10.4f} "
            f"{row['percent_of_total']/(row['weight']*100):11.4f}"
        )
    out.append("")
    out.append("par SYMBOLE DE COTATION (second axe, meme total) :")
    for quote, row in contribution["by_quote_ticker"].items():
        if row["degraded_reason"] is not None:
            out.append(f"  {quote:10s} {row['lines']} ligne(s) REFUS : {row['degraded_reason']}")
            continue
        out.append(
            f"  {quote:10s} {row['lines']} ligne(s) {row['tickers']} "
            f"poids {row['weight']*100:8.4f} %  MCTR {row['marginal_daily_pct']:10.6f} %  "
            f"part {row['percent_of_total']:8.4f} %"
        )
    out.append("")
    out.append("RECOMPOSITION (le controle qui compte) :")
    out.append(f"  somme des contributions      : {recomposition['sum_contribution_daily_pct']!r}")
    out.append(f"  volatilite SERVIE            : {recomposition['served_volatility_daily_pct']!r}")
    out.append(f"  ECART (pt de % quotidien)    : {recomposition['gap_daily_pct']:+.6e}")
    out.append(f"  ECART relatif                : {recomposition['gap_relative']:+.6e}")
    out.append(f"  tolerance relative           : {recomposition['tolerance_relative']:.1e}")
    out.append(f"  dans la tolerance            : {recomposition['within_tolerance']}")
    out.append(f"  somme des parts %            : {recomposition['sum_percent_of_total']!r}")
    out.append(f"  ecart a 100 %                : {recomposition['sum_percent_of_total_gap']:+.6e}")
    out.append(
        "  somme des parts EXACTEMENT 100.0 : "
        f"{recomposition['sum_percent_of_total'] == 100.0}"
    )
    conditioning = contribution["conditioning"]
    out.append("")
    out.append("CONDITIONNEMENT :")
    out.append(f"  lignes / rang                : {conditioning['lines']} / {conditioning['rank']}")
    out.append(f"  rang plein                   : {conditioning['full_rank']}")
    out.append(f"  plus petite valeur propre    : {conditioning['smallest_eigenvalue']:+.6e}")
    out.append(f"  plus grande valeur propre    : {conditioning['largest_eigenvalue']:+.6e}")

    by_hand = _euler_by_hand(block)
    out.append("")
    out.append("REFAIT A LA MAIN depuis ce que le bloc EXPOSE (rho x sigma x sigma) :")
    out.append(f"  Sigma porte un nan           : {by_hand['has_nan']}")
    if not by_hand["has_nan"]:
        served_contribution = np.array(
            [
                contribution["by_ticker"][t]["contribution_daily_pct"] / 100
                for t in block["tickers"]
            ]
        )
        out.append(
            "  ecart max main / servi       : "
            f"{float(np.abs(by_hand['contribution'] - served_contribution).max()):.6e}"
        )
        out.append(
            "  sigma_p refait - sigma_p servi: "
            f"{by_hand['sigma_p'] - by_hand['served']:+.6e}"
        )
        try:
            inverse = np.linalg.inv(by_hand["covariance"])
            identity = np.eye(len(block["tickers"]))
            out.append(
                "  np.linalg.inv NE LEVE PAS, erreur max de inv@cov - I = "
                f"{float(np.abs(inverse @ by_hand['covariance'] - identity).max()):.6e}"
            )
        except np.linalg.LinAlgError as e:
            out.append(f"  np.linalg.inv LEVE : {e}")
    return out


def measure_fixtures() -> list[str]:
    rates = _rates()
    eog_native = _closes("closes_EOG.json")
    aixa_native = _closes("closes_AIXA_DE.json")
    eog_usd, _ = convert_to_usd(eog_native, "USD", rates)
    aixa_usd, _ = convert_to_usd(aixa_native, "EUR", rates)
    eog_eur, _ = convert_to_eur(eog_native, "USD", rates)
    aixa_eur, _ = convert_to_eur(aixa_native, "EUR", rates)

    usd = {"EOG": simple_returns(eog_usd), "AIXA": simple_returns(aixa_usd)}
    eur = {"EOG": simple_returns(eog_eur), "AIXA": simple_returns(aixa_eur)}
    usd_3 = {**usd, "AIXA.DE": simple_returns(aixa_usd)}
    eur_3 = {**eur, "AIXA.DE": simple_returns(aixa_eur)}
    weights_2 = {"EOG": 0.6, "AIXA": 0.4}
    weights_3 = {"EOG": 0.5, "AIXA": 0.3, "AIXA.DE": 0.2}

    out = ["=" * 78, "SOUS-MESURE `fixtures` — hors reseau, series reelles du depot", "=" * 78]
    out += _report_block(
        "DEUX LIGNES, base USD (EOG 0,6 / AIXA 0,4)",
        covariance_block(usd, weights_2, ["EOG", "AIXA"], QUOTE_BY_TICKER),
    )
    out += _report_block(
        "DEUX LIGNES, base EUR",
        covariance_block(eur, weights_2, ["EOG", "AIXA"], QUOTE_BY_TICKER),
    )
    three_usd = covariance_block(
        usd_3, weights_3, ["EOG", "AIXA", "AIXA.DE"], QUOTE_BY_TICKER
    )
    out += _report_block(
        "TROIS LIGNES, base USD — DOUBLON DE COTATION, matrice singuliere",
        three_usd,
    )
    out += _report_block(
        "TROIS LIGNES, base EUR — DOUBLON DE COTATION",
        covariance_block(eur_3, weights_3, ["EOG", "AIXA", "AIXA.DE"], QUOTE_BY_TICKER),
    )

    # --- La FUSION ne deplace rien : linearite d'une somme ponderee ---------
    merged = covariance_block(usd, {"EOG": 0.5, "AIXA": 0.5}, ["EOG", "AIXA"])
    out += [
        "",
        "--- LA FUSION DE DEUX COLONNES IDENTIQUES NE DEPLACE RIEN ---",
        "Trois lignes (AIXA 0,3 + AIXA.DE 0,2, meme serie) contre deux lignes (AIXA 0,5).",
        f"  sigma_p trois lignes         : {three_usd['volatility']['daily_pct']!r}",
        f"  sigma_p deux lignes fusionne : {merged['volatility']['daily_pct']!r}",
        "  ecart                        : "
        f"{three_usd['volatility']['daily_pct'] - merged['volatility']['daily_pct']:+.6e}",
        "  part du GROUPE AIXA.DE (3 lignes) : "
        f"{three_usd['risk_contribution']['by_quote_ticker']['AIXA.DE']['percent_of_total']!r}",
        "  part de la LIGNE AIXA (2 lignes)  : "
        f"{merged['risk_contribution']['by_ticker']['AIXA']['percent_of_total']!r}",
        "  MCTR du GROUPE (3 lignes)         : "
        f"{three_usd['risk_contribution']['by_quote_ticker']['AIXA.DE']['marginal_daily_pct']!r}",
        "  MCTR de la LIGNE (2 lignes)       : "
        f"{merged['risk_contribution']['by_ticker']['AIXA']['marginal_daily_pct']!r}",
        "  -> le doublon ne FAUSSE pas le risque, il le MASQUE : deux lignes de",
        "     poids moyen portent une part que ni l'une ni l'autre n'annonce.",
    ]

    # --- Les DEUX fenetres de volatilite ------------------------------------
    block = covariance_block(usd, weights_2, ["EOG", "AIXA"])
    own_window = {
        "EOG": annualized_volatility_pct(usd["EOG"]),
        "AIXA": annualized_volatility_pct(usd["AIXA"]),
    }
    out += [
        "",
        "--- PIEGE 1 : DEUX FENETRES DE VOLATILITE, ET UNE SEULE FERME ---",
        f"  intersection du bloc         : {block['n_sessions']} seances",
        f"  fenetre propre EOG / AIXA    : {len(usd['EOG'])} / {len(usd['AIXA'])} rendements",
    ]
    for ticker in block["tickers"]:
        annual = block["volatility_daily_pct_by_ticker"][ticker] * math.sqrt(
            ANNUALIZATION_FACTOR
        )
        out.append(
            f"  {ticker:8s} diag(cov) annualise {annual!r}  "
            f"fenetre propre {own_window[ticker]!r}  "
            f"ecart {annual - own_window[ticker]:+.6f} pt"
        )
    weights = np.array([block["weights"][t] for t in block["tickers"]])
    rho = np.array(block["correlation"], dtype=float)
    sigma_own = np.array(
        [own_window[t] / 100 / math.sqrt(ANNUALIZATION_FACTOR) for t in block["tickers"]]
    )
    covariance_mixed = rho * np.outer(sigma_own, sigma_own)
    sigma_mixed = math.sqrt(float(weights @ covariance_mixed @ weights))
    served = block["volatility"]["daily_pct"] / 100
    marginal_mixed = (covariance_mixed @ weights) / sigma_mixed
    out += [
        f"  sigma_p avec les sigma de LIGNE : {sigma_mixed*100!r} % quotidien",
        f"  sigma_p SERVI                   : {block['volatility']['daily_pct']!r} % quotidien",
        f"  ecart absolu                    : {(sigma_mixed - served)*100:+.6f} pt",
        f"  ecart relatif                   : {(sigma_mixed/served - 1)*100:+.4f} %",
        "  somme w.MCTR (fenetres melangees) - volatilite SERVIE : "
        f"{((weights*marginal_mixed).sum() - served)*100:+.6f} pt",
        f"  tolerance de recomposition      : {RECOMPOSITION_TOLERANCE_RELATIVE:.1e} en relatif",
        "  -> melanger les deux fenetres fait manquer la recomposition de treize",
        "     ordres de grandeur de plus que la tolerance.",
    ]

    # --- La ligne PLATE : 0,0 est une mesure, et l'aller-retour casse -------
    flat = {d: 0.0 for d in usd["EOG"]}
    flat_block = covariance_block(
        {**usd, "FLAT": flat},
        {"EOG": 0.4, "AIXA": 0.3, "FLAT": 0.3},
        ["EOG", "AIXA", "FLAT"],
    )
    flat_row = flat_block["risk_contribution"]["by_ticker"]["FLAT"]
    out += [
        "",
        "--- UNE LIGNE DE VARIANCE NULLE : 0,0 EST UNE MESURE ---",
        f"  part de FLAT                 : {flat_row['percent_of_total']!r}",
        f"  MCTR de FLAT                 : {flat_row['marginal_daily_pct']!r}",
        f"  refus de FLAT                : {flat_row['degraded_reason']!r}",
        "  diagonale de correlation sur FLAT : "
        f"{flat_block['correlation'][flat_block['tickers'].index('FLAT')][flat_block['tickers'].index('FLAT')]!r}",
        "  -> c'est ce `null` de diagonale qui rend l'aller-retour",
        "     `rho x sigma x sigma` IMPRATICABLE pour un consommateur : le",
        "     produit sort en nan et `np.linalg.matrix_rank` leve.",
    ]
    return out


# --- Sous-mesure 2 : le payload SERVI ---------------------------------------


def measure_served(payload: dict[str, Any]) -> list[str]:
    out = [
        "",
        "=" * 78,
        "SOUS-MESURE `servi` — depuis le payload /portfolio/risk REELLEMENT servi",
        "=" * 78,
        f"shape_version : {payload.get('shape_version')!r}",
        f"as_of         : {payload.get('as_of')!r}",
        f"computed_at   : {payload.get('computed_at')!r}",
        f"lignes partageant un symbole de cotation : "
        f"{payload.get('lines_sharing_a_quote_ticker')!r}",
    ]
    for name in ("portfolio", "portfolio_eur"):
        block = payload.get(name)
        if not block or block.get("degraded_reason") is not None:
            out.append(f"\n--- {name} : REFUS {block and block.get('degraded_reason')!r} ---")
            continue
        if "risk_contribution" not in block:
            # Le payload servi est antérieur à v7 : on refait la décomposition
            # à la main depuis ce qu'il expose, ce qui est précisément la
            # mesure qui a justifié le chantier.
            by_hand = _euler_by_hand(block)
            out += [f"", f"--- {name} : payload SANS `risk_contribution` ---"]
            out.append(f"  Sigma porte un nan           : {by_hand['has_nan']}")
            out.append(f"  sigma_p refait               : {by_hand['sigma_p']*100!r} %")
            out.append(f"  sigma_p SERVI                : {by_hand['served']*100!r} %")
            out.append(
                f"  ecart de reconstruction      : {(by_hand['sigma_p'] - by_hand['served'])*100:+.6e} pt"
            )
            for index, ticker in enumerate(by_hand["tickers"]):
                out.append(
                    f"  {ticker:10s} poids {by_hand['weights'][index]*100:8.4f} %  "
                    f"MCTR {by_hand['marginal'][index]*100:10.6f} %  "
                    f"part {by_hand['share'][index]*100:8.4f} %"
                )
            recomposed = float(by_hand["contribution"].sum())
            out += [
                f"  somme des contributions      : {recomposed*100!r}",
                f"  ECART de recomposition       : {(recomposed - by_hand['served'])*100:+.6e} pt",
                f"  ECART relatif                : {(recomposed - by_hand['served'])/by_hand['served']:+.6e}",
                f"  somme des parts              : {float(by_hand['share'].sum())!r}",
                f"  somme des parts == 1.0       : {float(by_hand['share'].sum()) == 1.0}",
                f"  rang / lignes                : "
                f"{int(np.linalg.matrix_rank(by_hand['covariance']))} / {len(by_hand['tickers'])}",
            ]
            continue
        out += _report_block(f"{name} (servi en v7)", block)
    return out


def fetch_prod(base: str, key: str) -> dict[str, Any]:
    """UN SEUL `GET`. La clé part en en-tête et ne sort jamais d'ici."""
    import httpx

    url = f"{base.rstrip('/')}/api/v1/portfolio/risk"
    en_tetes = {"X-FinTerminal-Key": key, **en_tete_proprietaire()}
    response = httpx.get(url, headers=en_tetes, timeout=60.0)
    response.raise_for_status()
    return response.json()


# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mesure", choices=("fixtures", "servi", "prod", "all"))
    parser.add_argument("--out", required=True, help="fichier de trace, UTF-8")
    parser.add_argument(
        "--payload", default=None, help="payload /portfolio/risk deja enregistre"
    )
    parser.add_argument(
        "--json",
        dest="json_out",
        default=None,
        help="ou ecrire le payload recupere par `prod`. NOMINATIF : hors du depot.",
    )
    parser.add_argument("--base", default=DEFAULT_BASE)
    parser.add_argument(
        "--key",
        default=None,
        help="par defaut : $FINTERMINAL_API_KEY. Jamais ecrite dans la trace.",
    )
    args = parser.parse_args(argv)

    lines: list[str] = []
    if args.mesure in ("fixtures", "all"):
        lines += measure_fixtures()

    payload: dict[str, Any] | None = None
    if args.mesure == "prod":
        key = args.key or os.environ.get("FINTERMINAL_API_KEY") or ""
        if not key:
            parser.error(
                "`prod` exige la cle : $FINTERMINAL_API_KEY ou --key. Elle se lit "
                "avec `railway variables --service finterminal-back --kv`, en "
                "LECTURE SEULE, et ne doit jamais atterrir dans le depot."
            )
        payload = fetch_prod(args.base, key)
        if args.json_out:
            Path(args.json_out).write_text(
                json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
            )
    elif args.mesure in ("servi", "all"):
        if not args.payload:
            parser.error("`servi` exige --payload : un payload /portfolio/risk sur disque.")
        payload = json.loads(Path(args.payload).read_text(encoding="utf-8"))

    if payload is not None:
        # Le relais MCP enveloppe la reponse ; l'API, non. On accepte les deux.
        lines += measure_served(payload.get("body", payload))

    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(lines)} lignes ecrites dans {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
