"""Phase 0 du lot 10 — le régime macro : ce que le registre porte, et le piège du lissage.

    python -m scripts.measure_regime_macro --out docs/phase0/regime-macro-mesure.md

**LECTURE SEULE.** Aucune base, aucune écriture dans `app/`. Deux mesures hors
réseau (le registre et les dépendances) et une mesure réseau sur l'**export
public de FRED** (`fredgraph.csv`, sans clé — la clé FRED n'existe pas sur le
poste de Daoudi).

## Les trois questions que la cellule du lot ne tranche pas

La cellule dit : « Service `regime.py` : les 4 axes (croissance, inflation,
liquidité, stress) et leurs seuils dans une configuration versionnée. Croissance
par un nowcast `DynamicFactorMQ` de statsmodels sur les séries FRED mensuelles
et le PIB trimestriel. Un Markov à 2 régimes confirme seulement l'axe stress.
**Piège lu dans le code** : les probabilités LISSÉES utilisent toute la série et
voient donc le futur ; toute étiquette historique et tout backtest prennent les
probabilités FILTRÉES. »

1. **Le registre porte-t-il ce que le nowcast demande ?** Il faut des séries
   mensuelles ET un PIB trimestriel. Les 60 séries du registre sont comptées
   par fréquence et par groupe, et chaque candidat est nommé.
2. **De combien les probabilités LISSÉES diffèrent-elles des FILTRÉES ?** Le
   piège est écrit dans la cellule ; il n'est pas chiffré. On ajuste le même
   `MarkovRegression` à 2 régimes et on compte les dates où l'étiquette change
   selon qu'on lit l'une ou l'autre.
3. **Combien de temps coûte un ajustement ?** Une route servie ne peut pas
   ajuster un modèle à la requête si ça dure des secondes.
"""

from __future__ import annotations

import argparse
import io
import logging
import sys
import time
import urllib.request
from typing import Any

import numpy as np

logger = logging.getLogger("measure_regime_macro")

#: L'export public de FRED, SANS clé. C'est le seul chemin disponible sur le
#: poste de Daoudi, où `FRED_API_KEY` n'existe pas.
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"

#: Les séries sur lesquelles le Markov est mesuré. `INDPRO` est le candidat
#: naturel de l'axe croissance ; `NFCI` est l'indice de conditions financières
#: de Chicago, candidat de l'axe stress et déjà dans le registre du dépôt.
MARKOV_SERIES = ("INDPRO", "NFCI")

#: Le seuil d'étiquetage : au-dessus, on dit « régime 1 ». C'est la convention
#: la plus simple, et c'est elle qui rend la comparaison lisible.
LABEL_THRESHOLD = 0.5

EXIT_OK = 0
EXIT_NO_DATA = 3


def _fetch_series(series_id: str) -> list[tuple[str, float]]:
    """Une série FRED, par son export CSV public. Lignes vides écartées."""
    url = FRED_CSV.format(series_id=series_id)
    with urllib.request.urlopen(url, timeout=60) as resp:  # noqa: S310
        text = resp.read().decode("utf-8")
    rows: list[tuple[str, float]] = []
    for line in text.splitlines()[1:]:
        parts = line.split(",")
        if len(parts) < 2:
            continue
        date, raw = parts[0].strip(), parts[1].strip()
        if not raw or raw == ".":
            continue
        try:
            rows.append((date, float(raw)))
        except ValueError:
            continue
    return rows


def registry() -> dict[str, Any]:
    """Ce que le registre du dépôt porte, par fréquence et par groupe."""
    from app.services.macro_extended import EXTENDED_SERIES, GROUPS

    by_frequency: dict[str, int] = {}
    monthly: list[dict[str, str]] = []
    quarterly: list[dict[str, str]] = []
    for key, spec in EXTENDED_SERIES.items():
        by_frequency[spec.frequency] = by_frequency.get(spec.frequency, 0) + 1
        row = {
            "key": key,
            "series_id": spec.series_id,
            "group": spec.group,
            "label": spec.label,
        }
        if spec.frequency == "monthly":
            monthly.append(row)
        elif spec.frequency == "quarterly":
            quarterly.append(row)
    gdp = [
        r
        for r in quarterly
        if "PIB" in r["label"] or r["series_id"].startswith("GDP")
    ]
    return {
        "series_total": len(EXTENDED_SERIES),
        "by_frequency": by_frequency,
        "groups": {g: len(v) for g, v in GROUPS.items()},
        "monthly": monthly,
        "quarterly": quarterly,
        "gdp_series": gdp,
    }


def markov(series_id: str) -> dict[str, Any]:
    """Filtrées contre lissées, sur la même estimation, et le coût d'un ajustement."""
    from statsmodels.tsa.regime_switching.markov_regression import MarkovRegression

    rows = _fetch_series(series_id)
    if len(rows) < 120:
        return {"series_id": series_id, "error": f"{len(rows)} observations"}
    dates = [d for d, _ in rows]
    values = np.asarray([v for _, v in rows], dtype=float)
    # Sur un indice on modélise la variation, jamais le niveau : un niveau
    # tendanciel ferait trouver au modèle un « régime » qui n'est que la pente.
    if series_id == "INDPRO":
        values = np.diff(np.log(values)) * 100.0
        dates = dates[1:]

    started = time.monotonic()
    model = MarkovRegression(values, k_regimes=2, trend="c", switching_variance=True)
    res = model.fit(disp=False, maxiter=200)
    seconds = time.monotonic() - started

    filtered = np.asarray(res.filtered_marginal_probabilities)[:, 1]
    smoothed = np.asarray(res.smoothed_marginal_probabilities)[:, 1]
    label_f = filtered > LABEL_THRESHOLD
    label_s = smoothed > LABEL_THRESHOLD
    flips = int(np.sum(label_f != label_s))
    gap = np.abs(filtered - smoothed)
    worst = int(np.argmax(gap))
    # Le point qui compte pour une étiquette historique : combien de dates
    # changent de camp, et quel est le pire écart de probabilité.
    return {
        "series_id": series_id,
        "observations": int(values.size),
        "first": dates[0],
        "last": dates[-1],
        "fit_seconds": round(seconds, 3),
        "label_flips": flips,
        "label_flip_pct": round(flips / values.size * 100.0, 2),
        "max_abs_gap": round(float(np.max(gap)), 4),
        "max_abs_gap_date": dates[worst],
        "mean_abs_gap": round(float(np.mean(gap)), 4),
        "gap_over_25pct": int(np.sum(gap > 0.25)),
        "converged": bool(res.mle_retvals.get("converged", False)),
    }


def render(m: dict[str, Any]) -> str:
    out = io.StringIO()
    w = out.write
    reg = m["registry"]
    w("# Mesure — le régime macro : le registre, et le prix du lissage (lot 10)\n\n")
    w("`python -m scripts.measure_regime_macro`, lecture seule.\n\n")
    w("## 1. Ce que le registre porte\n\n")
    w(f"**{reg['series_total']} séries**, par fréquence : ")
    w(", ".join(f"{k} **{v}**" for k, v in sorted(reg["by_frequency"].items())))
    w(".\n\n")
    w(
        f"**Séries de PIB trimestriel trouvées : {len(reg['gdp_series'])}.**\n\n"
        if reg["gdp_series"]
        else "**AUCUNE série de PIB trimestriel dans le registre.**\n\n"
    )
    w("| clé | identifiant FRED | groupe | libellé |\n|---|---|---|---|\n")
    for r in reg["quarterly"]:
        w(f"| `{r['key']}` | `{r['series_id']}` | {r['group']} | {r['label'][:60]} |\n")
    w("\nLes mensuelles, candidates du nowcast :\n\n")
    w("| clé | identifiant FRED | groupe | libellé |\n|---|---|---|---|\n")
    for r in reg["monthly"]:
        w(f"| `{r['key']}` | `{r['series_id']}` | {r['group']} | {r['label'][:60]} |\n")
    w("\n## 2. Filtrées contre lissées, sur la même estimation\n\n")
    w("| série | observations | ajustement | dates qui CHANGENT de régime | écart max | écart moyen | écarts > 0,25 |\n")
    w("|---|---:|---:|---:|---:|---:|---:|\n")
    for r in m["markov"]:
        if "error" in r:
            w(f"| `{r['series_id']}` | — | — | **{r['error']}** | — | — | — |\n")
            continue
        w(
            f"| `{r['series_id']}` | {r['observations']} | {r['fit_seconds']} s | "
            f"**{r['label_flips']} ({r['label_flip_pct']} %)** | "
            f"{r['max_abs_gap']} le {r['max_abs_gap_date']} | {r['mean_abs_gap']} | "
            f"{r['gap_over_25pct']} |\n"
        )
    w("\n")
    for r in m["markov"]:
        if "error" not in r:
            w(
                f"- `{r['series_id']}` : {r['first']} → {r['last']}, "
                f"convergence {r['converged']}.\n"
            )
    return out.getvalue()


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="")
    args = parser.parse_args(argv)

    logger.info("Registre…")
    reg = registry()
    results = []
    for series_id in MARKOV_SERIES:
        logger.info("Markov sur %s…", series_id)
        try:
            results.append(markov(series_id))
        except Exception as exc:  # noqa: BLE001 — on MESURE l'échec
            results.append({"series_id": series_id, "error": f"{type(exc).__name__}: {exc}"[:160]})
    m = {"registry": reg, "markov": results}
    trace = render(m)
    if args.out:
        io.open(args.out, "w", encoding="utf-8", newline="").write(trace)
        logger.info("Trace écrite dans %s", args.out)
    else:
        sys.stdout.write(trace)
    return EXIT_OK if reg["series_total"] else EXIT_NO_DATA


if __name__ == "__main__":
    sys.exit(main())
