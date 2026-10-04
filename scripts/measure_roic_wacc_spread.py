"""Phase 0 du lot « écart ROIC − WACC » — les deux sondes, rejouables.

    python -m scripts.measure_roic_wacc_spread panel     --out <f> [--json <f>]
    python -m scripts.measure_roic_wacc_spread fixtures  --out <f>
    python -m scripts.measure_roic_wacc_spread all       --out <f> [--json <f>]

**LECTURE SEULE.** Aucun `INSERT`, aucun `UPDATE`, aucun `create_all`, aucune
écriture ailleurs que dans les fichiers passés en `--out` / `--json`. `panel`
n'émet que des `GET` sur l'API déjà déployée ; `fixtures` ne touche pas au
réseau.

Les mesures rejouées sont celles de `docs/phase0/roic-wacc-spread.md` ; la
décision qu'elles justifient est dans `docs/roic-wacc-spread.md`.

**Il existe parce qu'un chiffre publié doit pouvoir être refait.** Les trois
pourcentages servis par `dcf.VALUE_CREATION_NOTE`, par la docstring du module
et par la description de la route `/cost-of-capital` sortent d'ici, et
`tests/test_dcf.py::test_every_roic_wacc_spread_figure_SERVED_has_its
_MEASUREMENT` refuse qu'un chiffre y apparaisse sans se retrouver
littéralement dans le document de mesure.

Deux sous-mesures, et elles ne mesurent pas la même chose
---------------------------------------------------------

`panel`    — la COUVERTURE et la COMMENSURABILITÉ en production, sur les 14
             cotations nommées de `PANEL` (aucun tirage). Deux appels par
             symbole, `/quality` et `/dcf`, soit **28 appels**. Pour chaque
             émetteur : le ROIC et son taux d'impôt appliqué côté `/quality`,
             le WACC et son taux d'impôt appliqué côté `/dcf`, les deux
             exercices, les deux devises, et l'écart quand les deux jambes
             existent. Puis le décompte des quatre classes — les deux jambes,
             le ROIC seul, le WACC seul, aucune des deux.

             **JPM est dans le panel exprès** : bilan non classé, c'est le
             seul émetteur qui mesure que les deux endpoints refusent AU MÊME
             ENDROIT avec la MÊME raison.

             Exige `FINTERMINAL_API_KEY` dans l'environnement (ou `--key`). La
             clé n'est JAMAIS écrite dans la trace.

`fixtures` — la commensurabilité STRUCTURELLE, hors réseau, sur les
             companyfacts versionnés de `tests/fixtures/`. Rejoue
             `qs.roic(...)["tax_rate_applied"]` et
             `dcf.effective_tax_rate(...)["applied"]` sur la MÊME série et le
             MÊME exercice, et montre que les deux sont le même nombre parce
             que c'est le même calcul écrit deux fois, pas parce que les
             chiffres se ressemblent. Lit `app/services/` tel qu'il est : ses
             résultats suivent le code et bougent quand le code bouge.

**Toute la trace va dans un fichier UTF-8** (`--out`), jamais dans un `print` :
la console Windows est en cp1252 et un nom d'émetteur hors cp1252 lèverait
`UnicodeEncodeError` au milieu d'un run, c'est-à-dire entre la mesure et sa
sauvegarde. Même motif que `scripts/measure_devise_dcf.py`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

DEFAULT_BASE = "https://finterminal-back-production.up.railway.app/api/v1"

# Les 14 cotations du panel de référence, NOMMÉES. 8 US et 6 hors US : la
# couverture de l'écart est structurellement nulle hors US et un panel
# uniquement américain ne l'aurait pas montré.
PANEL: tuple[str, ...] = (
    "AAPL", "MSFT", "EOG", "CRWD", "NVO", "XOM", "JPM", "KO",
    "RIO", "AIXA.DE", "SAP.DE", "SHEL.L", "7203.T", "SU.TO",
)

# Les companyfacts versionnés, et la décision que chacun protège.
FIXTURES: dict[str, str] = {
    "AAPL": "quality/AAPL",   # cas complet us-gaap / USD / 10-K
    "EOG": "dcf/EOG",         # capex sous-tagué
    "RIO": "xbrl/RIO",        # pas de charge d'intérêts ET base d'actions ADR
    "SAP": "xbrl/SAP",        # branche euro du taux sans risque
    "JPM": "quality/JPM",     # bilan non classé : `not_applicable`
}


def _say(out: list[str], line: str = "") -> None:
    out.append(line)


def _pct(part: int, whole: int) -> str:
    """« 28,6 % » — forme française, celle que les textes servis portent."""
    return f"{part * 100 / whole:.1f}".replace(".", ",") + " %"


# ---------------------------------------------------------------------------
# panel — la couverture et la commensurabilité EN PRODUCTION
# ---------------------------------------------------------------------------


def _get(base: str, path: str, key: str) -> tuple[int | None, dict[str, Any]]:
    request = urllib.request.Request(base + path, headers={"X-FinTerminal-Key": key})
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", "replace")
        try:
            return error.code, json.loads(body)
        except ValueError:
            return error.code, {"raw": body[:400]}
    except Exception as error:  # noqa: BLE001 — la trace doit survivre à tout
        return None, {"transport_error": repr(error)}


def measure_panel(base: str, key: str) -> tuple[list[str], dict[str, Any]]:
    out: list[str] = []
    rows: dict[str, dict[str, Any]] = {}

    _say(out, "# Panel — couverture et commensurabilité en production")
    _say(out)
    _say(out, f"Base : `{base}` · {len(PANEL)} cotations · 2 appels chacune.")
    _say(out)

    for symbol in PANEL:
        row: dict[str, Any] = {"symbol": symbol}

        status, payload = _get(base, f"/ticker/{symbol}/quality", key)
        row["quality_http"] = status
        if status == 200:
            data = payload.get("data") or {}
            years = data.get("years") or []
            first = years[0] if years else {}
            block = first.get("roic") or {}
            row.update(
                roic=block.get("value"),
                roic_status=block.get("status"),
                roic_reason=block.get("reason"),
                roic_tax_applied=block.get("tax_rate_applied"),
                quality_fiscal_year=first.get("fiscal_year"),
                quality_currency=data.get("currency"),
            )
        else:
            row["quality_detail"] = payload.get("detail") or payload.get("error")

        status, payload = _get(base, f"/ticker/{symbol}/dcf", key)
        row["dcf_http"] = status
        if status == 200:
            coc = ((payload.get("data") or {}).get("cost_of_capital")) or {}
            wacc = coc.get("wacc") or {}
            tax = coc.get("tax_rate") or {}
            spread = coc.get("value_creation_spread")
            row.update(
                shape_version=coc.get("shape_version"),
                coc_status=coc.get("status"),
                coc_reason=coc.get("reason"),
                wacc=wacc.get("value"),
                wacc_missing=wacc.get("missing_inputs"),
                wacc_sensitivity=wacc.get("sensitivity"),
                dcf_tax_applied=tax.get("applied"),
                dcf_fiscal_year=coc.get("fiscal_year"),
                dcf_currency=coc.get("currency"),
                # `null` tant que cette branche n'est pas déployée : la sonde
                # mesure la PROD, pas la branche. C'est voulu — elle doit
                # pouvoir dire « le champ n'est pas encore servi ».
                served_spread=(spread or {}).get("value") if spread else None,
                served_spread_reason=(spread or {}).get("reason") if spread else None,
                spread_field_present=spread is not None,
            )
        else:
            row["dcf_detail"] = payload.get("detail") or payload.get("error")

        rows[symbol] = row

    # --- 1. Le tableau, émetteur par émetteur -----------------------------
    _say(out, "## 1. Les deux jambes, émetteur par émetteur")
    _say(out)
    _say(out, "| symbole | /quality | ROIC | raison ROIC | /dcf | WACC | "
              "exercice | devise | impôt identique |")
    _say(out, "|---|---|---|---|---|---|---|---|---|")
    for symbol in PANEL:
        row = rows[symbol]
        same_tax = (
            "oui" if (row.get("roic_tax_applied") is not None
                      and row.get("roic_tax_applied") == row.get("dcf_tax_applied"))
            else ("—" if row.get("roic_tax_applied") is None
                  or row.get("dcf_tax_applied") is None else "NON")
        )
        years = (
            str(row.get("quality_fiscal_year"))
            if row.get("quality_fiscal_year") == row.get("dcf_fiscal_year")
            else f"{row.get('quality_fiscal_year')} / {row.get('dcf_fiscal_year')}"
        )
        currencies = (
            str(row.get("quality_currency"))
            if row.get("quality_currency") == row.get("dcf_currency")
            else f"{row.get('quality_currency')} / {row.get('dcf_currency')}"
        )
        _say(out, "| {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
            symbol, row.get("quality_http"),
            "—" if row.get("roic") is None else f"{row['roic']:.6f}",
            row.get("roic_reason") or "—",
            row.get("dcf_http"),
            "—" if row.get("wacc") is None else f"{row['wacc']:.6f}",
            years, currencies, same_tax,
        ))
    _say(out)

    # --- 2. Les quatre classes --------------------------------------------
    both = [s for s in PANEL if rows[s].get("roic") is not None
            and rows[s].get("wacc") is not None]
    roic_only = [s for s in PANEL if rows[s].get("roic") is not None
                 and rows[s].get("wacc") is None]
    wacc_only = [s for s in PANEL if rows[s].get("roic") is None
                 and rows[s].get("wacc") is not None]
    neither = [s for s in PANEL if rows[s].get("roic") is None
               and rows[s].get("wacc") is None]
    total = len(PANEL)

    _say(out, "## 2. La couverture, et c'est le chiffre SERVI")
    _say(out)
    _say(out, f"- les DEUX jambes, donc l'écart : **{len(both)}/{total}** = "
              f"**{_pct(len(both), total)}** — {', '.join(both)}")
    _say(out, f"- le ROIC seul : **{len(roic_only)}/{total}** "
              f"— {', '.join(roic_only) or 'aucun'}")
    _say(out, f"- le WACC seul : **{len(wacc_only)}/{total}** "
              f"— {', '.join(wacc_only) or 'aucun'}")
    _say(out, f"- aucune des deux : **{len(neither)}/{total}** "
              f"— {', '.join(neither) or 'aucun'}")
    _say(out)
    _say(out, f"Couverture du ROIC : **{len(both) + len(roic_only)}/{total}** = "
              f"**{_pct(len(both) + len(roic_only), total)}**. "
              f"Couverture du WACC : **{len(both) + len(wacc_only)}/{total}** = "
              f"**{_pct(len(both) + len(wacc_only), total)}**.")
    _say(out)

    non_us = [s for s in PANEL if "." in s]
    non_us_spread = [s for s in non_us if s in both]
    _say(out, f"Hors US ({len(non_us)} cotations : {', '.join(non_us)}) : "
              f"**{len(non_us_spread)}** portent l'écart. "
              "Structurel, et non accidentel : `/dcf` est derrière la gate US "
              "et `/quality` n'y est plus.")
    _say(out)

    # --- 3. La commensurabilité, sur les émetteurs qui portent les deux ----
    _say(out, "## 3. La commensurabilité, mesurée là où elle compte")
    _say(out)
    agree_tax = agree_year = agree_currency = 0
    for symbol in both:
        row = rows[symbol]
        tax_ok = row.get("roic_tax_applied") == row.get("dcf_tax_applied")
        year_ok = row.get("quality_fiscal_year") == row.get("dcf_fiscal_year")
        ccy_ok = row.get("quality_currency") == row.get("dcf_currency")
        agree_tax += tax_ok
        agree_year += year_ok
        agree_currency += ccy_ok
        _say(out, f"- **{symbol}** · impôt `/quality` "
                  f"`{row.get('roic_tax_applied')}` contre `/dcf` "
                  f"`{row.get('dcf_tax_applied')}` → "
                  f"{'IDENTIQUE' if tax_ok else 'DIVERGENT'} · exercice "
                  f"{'identique' if year_ok else 'DIVERGENT'} · devise "
                  f"{'identique' if ccy_ok else 'DIVERGENTE'} · écart "
                  f"= {row['roic'] - row['wacc']:.6f}")
    _say(out)
    if both:
        _say(out, f"Impôt identique : **{agree_tax}/{len(both)}**. "
                  f"Exercice identique : **{agree_year}/{len(both)}**. "
                  f"Devise identique : **{agree_currency}/{len(both)}**.")
    _say(out)

    # --- 4. Le bilan non classé, des deux côtés ---------------------------
    jpm = rows.get("JPM") or {}
    _say(out, "## 4. Le bilan non classé refuse DES DEUX CÔTÉS")
    _say(out)
    _say(out, f"- `/quality` → statut `{jpm.get('roic_status')}`, raison "
              f"`{jpm.get('roic_reason')}`")
    _say(out, f"- `/dcf` → statut `{jpm.get('coc_status')}`, raison "
              f"`{jpm.get('coc_reason')}`")
    _say(out, "- mêmes deux chaînes : "
              f"**{jpm.get('roic_reason') == jpm.get('coc_reason')}**")
    _say(out)

    # --- 5. L'état du champ en production ---------------------------------
    present = [s for s in PANEL if rows[s].get("spread_field_present")]
    _say(out, "## 5. Le champ `value_creation_spread` en production")
    _say(out)
    _say(out, f"Servi sur **{len(present)}/{total}** des payloads `/dcf` lus. "
              "Zéro signifie que la branche de ce lot n'est pas déployée — la "
              "sonde mesure la production, jamais la copie de travail.")
    _say(out)
    sens = (rows.get("AAPL") or {}).get("wacc_sensitivity")
    _say(out, f"Sensibilité du WACC servie sur AAPL : `{json.dumps(sens)}` — "
              "c'est elle dont l'écart dérive la sienne.")
    _say(out)

    return out, {"rows": rows, "classes": {
        "both": both, "roic_only": roic_only,
        "wacc_only": wacc_only, "neither": neither,
    }}


# ---------------------------------------------------------------------------
# fixtures — la commensurabilité STRUCTURELLE, hors réseau
# ---------------------------------------------------------------------------


def measure_fixtures() -> list[str]:
    from app.services import dcf
    from app.services import quality_scores as qs
    from app.services import xbrl_facts

    root = REPO_ROOT / "tests" / "fixtures"
    out: list[str] = []
    _say(out, "# Fixtures — la commensurabilité est le MÊME CALCUL, pas une coïncidence")
    _say(out)
    _say(out, "Hors réseau. `app/services/` est lu tel qu'il est : ces lignes "
              "suivent le code et bougent avec lui.")
    _say(out)
    _say(out, "`dcf.effective_tax_rate` importe `TAX_RATE_FLOOR` et "
              "`TAX_RATE_CAP` de `quality_scores` — "
              f"[{float(qs.TAX_RATE_FLOOR)} ; {float(qs.TAX_RATE_CAP)}] — et "
              "refait `income_tax / pretax_income` avec le même refus sur un "
              "résultat avant impôt négatif que la ligne `roic`.")
    _say(out)
    _say(out, f"- `dcf.TAX_RATE_FLOOR is qs.TAX_RATE_FLOOR` : "
              f"**{dcf.TAX_RATE_FLOOR is qs.TAX_RATE_FLOOR}**")
    _say(out, f"- `dcf.TAX_RATE_CAP is qs.TAX_RATE_CAP` : "
              f"**{dcf.TAX_RATE_CAP is qs.TAX_RATE_CAP}**")
    _say(out)
    _say(out, "| fixture | exercice | classé | impôt `roic` | impôt `dcf` | "
              "identique | ROIC | raison |")
    _say(out, "|---|---|---|---|---|---|---|---|")

    for symbol, path in FIXTURES.items():
        facts = json.loads((root / f"{path}.json").read_text(encoding="utf-8"))
        fundamentals = xbrl_facts.extract_fundamentals(facts)
        series = qs._Series(fundamentals)
        classified = (series.has_any("assets_current")
                      or series.has_any("liabilities_current"))
        years = sorted(series.values.get("net_income", {}), reverse=True)
        year = years[0] if years else None
        if year is None:
            _say(out, f"| {symbol} | — | {classified} | — | — | — | — "
                      "| aucun exercice |")
            continue
        block = qs.roic(series, year, classified)
        leg_roic = block["tax_rate_applied"]
        leg_dcf = dcf.effective_tax_rate(series, year)["applied"]
        _say(out, "| {} | {} | {} | {} | {} | {} | {} | {} |".format(
            symbol, year, "oui" if classified else "non",
            "—" if leg_roic is None else repr(leg_roic),
            "—" if leg_dcf is None else repr(leg_dcf),
            "—" if (leg_roic is None or leg_dcf is None)
            else ("OUI" if leg_roic == leg_dcf else "NON"),
            "—" if block["value"] is None else f"{block['value']:.6f}",
            block.get("reason") or "—",
        ))
    _say(out)
    _say(out, "L'égalité porte sur le dernier bit (`==` sur des `Decimal`), "
              "pas sur un arrondi d'affichage.")
    _say(out)
    return out


# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mesure", choices=("panel", "fixtures", "all"))
    parser.add_argument("--out", required=True, help="fichier de trace, UTF-8")
    parser.add_argument("--json", dest="json_out", default=None)
    parser.add_argument("--base", default=DEFAULT_BASE)
    parser.add_argument("--key", default=None,
                        help="par défaut : $FINTERMINAL_API_KEY. Jamais écrite dans la trace.")
    args = parser.parse_args(argv)

    lines: list[str] = []
    raw: dict[str, Any] = {}

    if args.mesure in ("panel", "all"):
        key = args.key or os.environ.get("FINTERMINAL_API_KEY") or ""
        if not key:
            parser.error(
                "`panel` exige la clé : $FINTERMINAL_API_KEY ou --key. "
                "Elle se lit avec `railway variables --service finterminal-back --kv`, "
                "en LECTURE SEULE, et ne doit jamais atterrir dans le dépôt."
            )
        panel_lines, raw = measure_panel(args.base, key)
        lines += panel_lines
    if args.mesure in ("fixtures", "all"):
        lines += measure_fixtures()

    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    if args.json_out and raw:
        Path(args.json_out).write_text(
            json.dumps(raw, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    print(f"{len(lines)} lignes ecrites dans {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
