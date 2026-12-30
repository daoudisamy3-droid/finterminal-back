"""Phase 0 du lot « MIRR à côté du XIRR » — les trois sondes, rejouables.

    python -m scripts.measure_mirr identity    --out <f>
    python -m scripts.measure_mirr sensitivity --out <f>
    python -m scripts.measure_mirr prod        --out <f> [--json <f>]
    python -m scripts.measure_mirr all         --out <f> [--json <f>]

**LECTURE SEULE.** Aucun `INSERT`, aucun `UPDATE`, aucun `create_all`, aucune
écriture ailleurs que dans les fichiers passés en `--out` / `--json`. `prod`
n'émet qu'un `GET` sur l'API déjà déployée ; `identity` et `sensitivity` ne
touchent pas au réseau et lisent la fixture versionnée.

Les mesures rejouées sont celles de `docs/phase0/portfolio-mirr.md` ; la
décision qu'elles justifient est dans `docs/portfolio-mirr.md`.

**Il existe parce qu'un chiffre publié doit pouvoir être refait.** Les
pourcentages servis par la docstring de `app/services/mirr.py`, par les deux
hypothèses de `portfolio_performance.ASSUMPTIONS` et par la description de
l'outil MCP `portfolio_performance` sortent d'ici, et
`tests/test_portfolio_mirr.py::test_every_mirr_figure_SERVED_has_its_MEASUREMENT`
refuse qu'un chiffre y apparaisse sans se retrouver littéralement dans le
document de mesure.

Trois sous-mesures, et elles ne mesurent pas la même chose
----------------------------------------------------------

`identity`    — la PROPRIÉTÉ qui vérifie le module, hors réseau, sur les 46
                transactions versionnées de `tests/fixtures/risk_metrics/`.
                Quand le taux de financement ET le taux de réinvestissement
                valent le XIRR des mêmes flux, **le MIRR vaut le XIRR**. C'est
                la définition du TRI, donc c'est vrai sur n'importe quel jeu
                de flux : la sonde n'a aucune valeur de référence à maintenir.

                C'est aussi ce qui dit ce que l'écart MIRR − XIRR MESURE : la
                distance entre les taux posés et le taux interne. Un module
                qui raterait cette égalité servirait un écart qu'on
                attribuerait à l'hypothèse alors qu'il viendrait du calcul.

`sensitivity` — de combien le MIRR bouge quand chaque hypothèse bouge d'un
                point, hors réseau, sur la même fixture. Les deux taux sont
                déplacés SÉPARÉMENT : ce sont deux hypothèses, et une
                sensibilité jointe cacherait que l'une pèse plus que l'autre.

                Elle mesure aussi la part des flux positifs réellement
                EXPOSÉE à l'hypothèse de réinvestissement — la valeur
                terminale est datée du jour de valorisation, donc elle ne
                capitalise sur rien, et cette part explique pourquoi la
                sensibilité est faible là où l'écart au XIRR est large.

`prod`        — le payload RÉELLEMENT servi par `/portfolio/performance`, avec
                son `money_weighted` complet. C'est la seule sonde qui prouve
                que les trois mesures cohabitent dans une seule réponse, que
                le MIRR lit la MÊME valeur terminale et la MÊME date de
                valorisation que le XIRR, et que l'avertissement d'horizon
                vaut la même chose pour les deux.

                Exige `FINTERMINAL_API_KEY` dans l'environnement (ou `--key`).
                La clé n'est JAMAIS écrite dans la trace.

**Toute la trace va dans un fichier UTF-8** (`--out`), jamais dans un `print` :
une sonde qui écrit sur la sortie standard se fait tronquer par le premier
`head` du lecteur, et ce qui tronque ne doit jamais se trouver entre la mesure
et sa lecture.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from app.services import mirr as mirr_module  # noqa: E402
from app.services.portfolio_engine import typed_portfolio_cash_flows  # noqa: E402
from app.services.xirr import xirr  # noqa: E402
from scripts._acces_api import en_tete_proprietaire

DEFAULT_BASE = "https://finterminal-back-production.up.railway.app"
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "risk_metrics" / "portfolio.json"

# Déplacement appliqué à chaque hypothèse, séparément. UN point, parce que
# c'est le pas de sensibilité que `/dcf` applique déjà à la prime de risque :
# deux sensibilités du dépôt qui se liraient avec deux pas différents
# n'auraient pas le même sens au même nombre.
SHOCK = 0.01


def _fixture_flows() -> tuple[list[tuple[date, float]], float, date]:
    """Flux, valeur terminale et date de valorisation de la fixture versionnée.

    La valeur terminale est le DERNIER point de la courbe de valeur de la
    fixture, et c'est le seul endroit de ce dépôt où elle est prise là : en
    production elle vient de `/summary`, parce que le XIRR l'y prend. Ici on
    mesure une PROPRIÉTÉ du calcul, pas un chiffre servi, et les deux
    lectures la satisfont identiquement.
    """
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    typed, reason, _ = typed_portfolio_cash_flows(payload["transactions"])
    if reason is not None:
        raise SystemExit(f"flux indisponibles dans la fixture : {reason}")
    points = [p for p in payload["history"]["points"] if p.get("value_eur") is not None]
    valuation = date.fromisoformat(points[-1]["date"])
    terminal = float(points[-1]["value_eur"])
    flows = [(when, amount) for when, amount, _ in typed]
    flows.append((valuation, terminal))
    return flows, terminal, valuation


def measure_identity(out: list[str]) -> None:
    flows, terminal, valuation = _fixture_flows()
    out.append("## identity — le MIRR vaut le XIRR quand les deux taux valent le XIRR")
    out.append("")
    out.append(f"fixture            : {FIXTURE.relative_to(REPO_ROOT).as_posix()}")
    out.append(f"flux (valeur terminale comprise) : {len(flows)}")
    out.append(f"valeur terminale   : {terminal!r} EUR")
    out.append(f"date de valorisation : {valuation.isoformat()}")

    rate, reason = xirr(flows)
    out.append(f"XIRR               : {rate!r} (raison : {reason!r})")
    if rate is None:
        out.append("INDÉTERMINÉ — la propriété ne se mesure pas sans taux interne.")
        return

    value, why = mirr_module.mirr(
        flows, finance_rate=rate, reinvestment_rate=rate, valuation_date=valuation
    )
    out.append(f"MIRR(xirr, xirr)   : {value!r} (raison : {why!r})")
    out.append(f"écart absolu       : {abs(value - rate)!r}")
    out.append("")
    out.append(
        "Lecture : l'égalité tient à la précision de la bissection du XIRR. "
        "Elle ne dépend d'aucune valeur de référence, donc elle reste vraie "
        "si la fixture est ré-extraite."
    )
    out.append("")


def measure_sensitivity(out: list[str]) -> None:
    flows, terminal, valuation = _fixture_flows()
    reference, reason = xirr(flows)
    out.append("## sensitivity — un point sur CHAQUE hypothèse, séparément")
    out.append("")
    out.append(f"XIRR de référence  : {reference!r} (raison : {reason!r})")

    # Le taux posé pour la mesure est volontairement BAS : c'est le régime où
    # le MIRR s'écarte le plus du XIRR, donc celui où une sensibilité faible
    # est la plus contre-intuitive et la plus utile à publier.
    base_rate = 0.02
    out.append(f"taux posé (les deux) : {base_rate!r}")

    def run(finance: float, reinvestment: float) -> float | None:
        value, _ = mirr_module.mirr(
            flows,
            finance_rate=finance,
            reinvestment_rate=reinvestment,
            valuation_date=valuation,
        )
        return value

    base = run(base_rate, base_rate)
    out.append(f"MIRR de base       : {base!r}")
    if base is None:
        out.append("INDÉTERMINÉ — pas de sensibilité à mesurer.")
        return

    for label, finance, reinvestment in (
        ("réinvestissement +1 pt", base_rate, base_rate + SHOCK),
        ("réinvestissement -1 pt", base_rate, base_rate - SHOCK),
        ("financement       +1 pt", base_rate + SHOCK, base_rate),
        ("financement       -1 pt", base_rate - SHOCK, base_rate),
    ):
        value = run(finance, reinvestment)
        delta = None if value is None else (value - base) * 100
        out.append(f"{label} : {value!r}  (delta {delta!r} pt)")

    positives = [(when, amount) for when, amount in flows if amount > 0.0]
    total = sum(amount for _, amount in positives)
    exposed = sum(amount for when, amount in positives if when < valuation)
    out.append("")
    out.append(f"flux positifs      : {len(positives)} pour {total!r} EUR")
    out.append(f"dont ANTÉRIEURS à la valorisation : {exposed!r} EUR")
    out.append(
        f"part réellement exposée au réinvestissement : "
        f"{(exposed / total * 100) if total else None!r} %"
    )
    out.append("")
    out.append(
        "Lecture : la valeur terminale est datée du jour de valorisation, "
        "donc elle ne capitalise sur AUCUN jour. L'hypothèse de "
        "réinvestissement ne porte que sur les rentrées antérieures — d'où "
        "une sensibilité faible à côté d'un écart au XIRR large. Les deux "
        "faits sont compatibles et c'est le rapport des deux qui le montre."
    )
    out.append("")


def measure_prod(out: list[str], base: str, key: str | None) -> dict[str, Any] | None:
    import httpx

    out.append("## prod — le payload réellement servi")
    out.append("")
    token = key or os.environ.get("FINTERMINAL_API_KEY")
    if not token:
        out.append("FINTERMINAL_API_KEY absente : sonde non jouée (aucun appel émis).")
        out.append("")
        return None

    url = f"{base.rstrip('/')}/api/v1/portfolio/performance"
    out.append(f"GET {url}")
    try:
        en_tetes = {"X-FinTerminal-Key": token, **en_tete_proprietaire()}
        response = httpx.get(url, headers=en_tetes, timeout=30.0)
    except Exception as error:  # noqa: BLE001 — une sonde ne doit pas lever
        out.append(f"appel impossible : {error!r}")
        out.append("")
        return None

    out.append(f"HTTP {response.status_code}")
    if response.status_code != 200:
        out.append("")
        return None

    payload = response.json()
    money = payload.get("money_weighted") or {}
    risk_free = payload.get("risk_free") or {}
    twr = payload.get("twr") or {}
    out.append(f"shape_version      : {payload.get('shape_version')!r}")
    out.append(f"as_of              : {payload.get('as_of')!r}")
    out.append("")
    out.append("### les trois mesures, dans une seule réponse")
    out.append(f"twr.cumulative_pct  : {twr.get('cumulative_pct')!r}")
    out.append(f"twr.annualized_pct  : {twr.get('annualized_pct')!r}")
    out.append(f"xirr                : {money.get('xirr')!r}")
    out.append(f"mirr                : {money.get('mirr')!r}")
    out.append(f"mirr_vs_xirr_pp     : {money.get('mirr_vs_xirr_pp')!r}")
    out.append("")
    out.append("### le MIRR lit les MÊMES termes que le XIRR")
    for field in (
        "xirr_valuation_date",
        "mirr_valuation_date",
        "xirr_first_cash_flow",
        "mirr_first_cash_flow",
        "xirr_window_days",
        "mirr_window_days",
        "xirr_day_count",
        "mirr_day_count",
        "xirr_horizon_warning",
        "mirr_horizon_warning",
        "terminal_value_eur",
        "mirr_cash_flows",
    ):
        out.append(f"{field:24s}: {money.get(field)!r}")
    out.append("")
    out.append("### l'hypothèse, sourcée et datée")
    out.append(f"mirr_finance_rate       : {money.get('mirr_finance_rate')!r}")
    out.append(f"mirr_reinvestment_rate  : {money.get('mirr_reinvestment_rate')!r}")
    out.append(f"risk_free.mean_annual_pct : {risk_free.get('mean_annual_pct')!r}")
    out.append(f"risk_free.first_date    : {risk_free.get('first_date')!r}")
    out.append(f"risk_free.last_date     : {risk_free.get('last_date')!r}")
    assumption = money.get("mirr_rate_assumption") or {}
    for field in ("series", "name", "author", "source", "day_count", "age_days"):
        out.append(f"assumption.{field:13s}: {assumption.get(field)!r}")
    out.append("")
    out.append(f"coverage.cash_flows     : {(payload.get('coverage') or {}).get('cash_flows')!r}")
    out.append("")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mesure", choices=("identity", "sensitivity", "prod", "all"))
    parser.add_argument("--out", required=True, help="fichier de trace, UTF-8")
    parser.add_argument("--json", dest="json_out", default=None)
    parser.add_argument("--base", default=DEFAULT_BASE)
    parser.add_argument(
        "--key", default=None, help="clé partagée ; par défaut FINTERMINAL_API_KEY"
    )
    args = parser.parse_args()

    out: list[str] = ["# Mesures du lot MIRR", ""]
    payload: dict[str, Any] | None = None
    if args.mesure in ("identity", "all"):
        measure_identity(out)
    if args.mesure in ("sensitivity", "all"):
        measure_sensitivity(out)
    if args.mesure in ("prod", "all"):
        payload = measure_prod(out, args.base, args.key)

    Path(args.out).write_text("\n".join(out) + "\n", encoding="utf-8")
    if args.json_out and payload is not None:
        Path(args.json_out).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )


if __name__ == "__main__":
    main()
