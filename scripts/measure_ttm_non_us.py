"""Phase 0 — ce que `Ticker.ttm_income_stmt` et `Ticker.ttm_cashflow` servent VRAIMENT.

**LECTURE SEULE.** Aucun moteur SQLAlchemy, aucun `create_all`, aucune écriture :
la mesure ne touche que Yahoo, via la même session `curl_cffi` que
`YFinanceService` (`impersonate="chrome124"`), pour que ce qui est mesuré soit ce
que le back verra.

La case de l'arborescence disait : « Testé sur RIO.L : fonctionne là où la SEC ne
répond pas. » C'est vrai, et ce n'est pas suffisant pour servir un chiffre. Un
agrégat glissant n'est servable que si l'on sait **sur quelle fenêtre** il porte,
**dans quelle devise**, et **s'il agrège vraiment des périodes publiées** plutôt
que de recopier le dernier exercice sous une étiquette plus récente. Les quatre
sous-mesures ci-dessous répondent à ces trois questions, dans cet ordre.

    python -m scripts.measure_ttm_non_us panel     --out <fichier> [--json <fichier>]
    python -m scripts.measure_ttm_non_us reconcile --out <fichier> [--json <fichier>]
    python -m scripts.measure_ttm_non_us refus     --out <fichier> [--json <fichier>]
    python -m scripts.measure_ttm_non_us all       --out <fichier> [--json <fichier>]

Mode **POSITIONNEL** (`panel`, pas `--panel`), comme `measure_devise_dcf` et
`measure_screener_hors_us`, les deux plus gros `measure_*` du dépôt.

`panel` interroge les deux attributs sur un panel NOMMÉ (cf. `PANEL`) et compte
qui répond, combien de colonnes, à quelle date d'arrêté, combien de lignes, et
lesquels des 19 concepts de FLUX du dépôt sont atteignables. Il relève aussi les
deux devises (`financialCurrency`, `currency`) sans jamais les convertir, vérifie
que le LIBELLÉ qui porte un concept est le même dans le cadre intermédiaire, et
mesure quelle OPÉRATION recompose la colonne TTM — somme ou moyenne — au lieu de
la supposer.

`reconcile` est la sous-mesure qui DÉCIDE. Elle LIT d'abord le rythme de
publication dans les colonnes intermédiaires (`quarterly_income_stmt`,
`quarterly_cashflow`) — trimestriel ou semestriel, jamais déduit du suffixe du
symbole —, construit la fenêtre de douze mois que l'arrêté TTM implique, et ne
conclut que si TOUTES ses périodes sont présentes. Six verdicts, et ils ne valent
pas la même chose :

- `somme_verifiee` — la fenêtre est complète et sa somme égale la colonne TTM.
  L'agrégat est réel, la fenêtre est connue : le chiffre est servable AVEC sa
  preuve.
- `somme_divergente` — la fenêtre est complète et la somme NE colle PAS. C'est
  le seul verdict qui accuse la source.
- `aucun_interim` — le dépôt n'a aucune période intermédiaire pour contrôler.
  Le chiffre peut être juste ; on ne peut pas le dire. C'est le cas des
  émetteurs semestriels dont Yahoo ne sert aucun cadre trimestriel.
- `interims_en_retard` — le dernier intérim connu est ANTÉRIEUR à l'arrêté TTM :
  la colonne TTM est plus FRAÎCHE que les états qui permettraient de la
  vérifier.
- `trou_dans_la_grille` — une période de la fenêtre manque. Sommer les autres
  donnerait un nombre plausible qui ne serait pas douze mois.
- `poste_absent_du_ttm` — la ligne n'est pas dans le cadre TTM.

Orthogonalement, chaque cellule porte `egal_annuel` : la colonne TTM égale-t-elle
le dernier exercice annuel ? Quand l'exercice vient de clore, c'est NORMAL et ce
n'est pas une faute — mais le TTM n'apporte alors rien que le chemin annuel ne
serve déjà.

`refus` mesure ce que rendent les symboles qui ne sont pas des actions
d'émetteur (ETF, indice, paire), et un symbole inconnu, parce que la convention
du dépôt exige des refus NOMMÉS et DISJOINTS plutôt qu'un 500 ou un zéro.

**Budget sortant, à connaître avant de lancer, Yahoo n'ayant pas de limiteur
ici** : `panel` émet au plus 2 requêtes par symbole (le bloc `fundamentals` de
`timeseries` est mutualisé par objet `Ticker` entre annuel, trimestriel et TTM,
et `.info` en émet une), `reconcile` réutilise le même objet et n'en émet donc
pas de nouvelle par poste. Le compteur est posé SUR la session et le nombre
réellement émis est écrit dans la sortie — compté, pas supposé.

**Toute sortie part dans un fichier UTF-8**, jamais dans un `print` de console :
la console Windows est en cp1252 et un nom d'émetteur hors cp1252 lèverait
`UnicodeEncodeError` au milieu d'un run, c'est-à-dire entre la mesure et sa
lecture.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import warnings
from datetime import date, timedelta
from pathlib import Path
from typing import Any

warnings.filterwarnings("ignore")

import yfinance as yf  # noqa: E402
from curl_cffi import requests as curl_requests  # noqa: E402

from app.services.xbrl_facts import CONCEPTS, DURATION  # noqa: E402
from app.services.yf_fundamentals import YF_LINES  # noqa: E402

logger = logging.getLogger("measure_ttm_non_us")

REPO = Path(__file__).resolve().parents[1]

#: Panel NOMMÉ et DIMENSIONNÉ. Trois strates, et elles ne servent pas à la même
#: chose : les cotations locales hors US sont le sujet, les ADR et les US sont le
#: CONTRÔLE (si le TTM se comportait mal partout, ce ne serait pas un sujet hors
#: US), et les non-actions sont là pour mesurer le refus.
PANEL_HORS_US: tuple[str, ...] = (
    # Royaume-Uni — cotation en sous-unité (GBp) pour plusieurs
    "RIO.L", "SHEL.L", "TSCO.L", "BARC.L", "GSK.L", "DGE.L", "AZN.L",
    # Zone euro
    "AIXA.DE", "SAP.DE", "SIE.DE", "VOXR.DE", "ASML.AS", "MC.PA", "TTE.PA",
    "ENEL.MI", "IBE.MC",
    # Europe hors euro
    "NESN.SW", "NOVO-B.CO", "ERIC-B.ST",
    # Asie-Pacifique
    "7203.T", "6758.T", "2330.TW", "005930.KS", "RELIANCE.NS", "BHP.AX",
    "CBA.AX", "1398.HK",
    # Amérique latine, Afrique, Proche-Orient
    "PETR4.SA", "VALE3.SA", "SOL.JO", "LUMI.TA",
)
#: ADR et cotations US d'émetteurs étrangers : la publication n'est pas
#: américaine, le dépôt SEC existe parfois (20-F), la cotation est en USD.
PANEL_ADR: tuple[str, ...] = ("SAP", "NVO", "RIO", "TM", "SHEL")
#: Contrôle américain. Sans lui, un défaut général du TTM passerait pour un
#: défaut du hors US.
PANEL_US: tuple[str, ...] = ("AAPL", "EOG", "MSFT", "KO", "INTC", "JPM", "WMT")
#: Non-actions, et un symbole inconnu : la strate du REFUS.
PANEL_REFUS: tuple[str, ...] = ("SPY", "^GSPC", "EURUSD=X", "BTC-USD", "ZZZZNOTAREALTICKER.XX")

PANEL: tuple[str, ...] = PANEL_HORS_US + PANEL_ADR + PANEL_US

#: Les 19 concepts de FLUX du dépôt. Les 18 autres sont des concepts d'INSTANT
#: (bilan) : ils n'ont pas de version glissante, et `Ticker` n'expose d'ailleurs
#: aucun `ttm_balance_sheet`. C'est une borne de la source, pas un choix.
FLOW_CONCEPTS: tuple[str, ...] = tuple(
    name for name, concept in CONCEPTS.items() if concept.period_type == DURATION
)

#: Postes confrontés par `reconcile`. Choisis parce qu'ils sont présents sur
#: 48/48 cotations du panel annuel (cf. `app/services/yf_fundamentals.py`) : un
#: poste rare ne mesurerait que sa rareté.
RECONCILE_LINES: tuple[str, ...] = (
    "Total Revenue",
    "Net Income",
    "Operating Cash Flow",
    "Capital Expenditure",
)

#: Postes dont l'OPÉRATION de recomposition est mesurée (somme contre moyenne).
#: Les nombres d'actions sont des moyennes de période ; le BPA est un quotient
#: dont rien ne dit a priori s'il se somme. On mesure au lieu de supposer.
AGGREGATION_LINES: tuple[str, ...] = (
    "Basic Average Shares",
    "Diluted Average Shares",
    "Diluted EPS",
    "Basic EPS",
)

#: Tolérance RELATIVE de la réconciliation. 0,5 % : Yahoo arrondit ses postes au
#: million sur certaines places, et une somme de quatre arrondis dérive. Au-delà,
#: ce n'est plus un arrondi.
TOLERANCE = 0.005

#: Tolérance en JOURS pour reconnaître qu'une colonne intermédiaire est bien la
#: période attendue. Yahoo NORMALISE ses arrêtés en fin de mois (mesuré : AAPL
#: clôture son trimestre un samedi de fin juin et la colonne dit `2026-06-30`),
#: et un émetteur peut décaler son arrêté de quelques jours d'un exercice à
#: l'autre. 20 jours sépare sans ambiguïté deux arrêtés trimestriels (91 jours).
JOURS_TOLERANCE = 20


# ---------------------------------------------------------------------------
# frontière pandas


def _rows_of(df: Any) -> dict[str, dict[str, float | None]]:
    """DataFrame yfinance -> `{libellé: {date: valeur}}`, NaN devenus `None`."""
    out: dict[str, dict[str, float | None]] = {}
    if df is None or getattr(df, "empty", True):
        return out
    for label in df.index:
        cells: dict[str, float | None] = {}
        for column in df.columns:
            raw = df.loc[label, column]
            try:
                value = float(raw)
            except (TypeError, ValueError):
                value = None
            if value is not None and value != value:  # NaN
                value = None
            cells[str(column)[:10]] = value
        out[str(label)] = cells
    return out


def _columns_of(df: Any) -> list[str]:
    if df is None or getattr(df, "empty", True):
        return []
    return [str(c)[:10] for c in df.columns]


def _grab(ticker: Any, attr: str) -> tuple[Any, str | None]:
    """L'attribut, ou l'exception NOMMÉE. On ne confond pas vide et levée."""
    try:
        return getattr(ticker, attr), None
    except Exception as exc:  # noqa: BLE001 — on MESURE l'exception
        return None, f"{type(exc).__name__}: {exc}"


class _Counted:
    """Compteur de requêtes posé SUR la session, pour compter au lieu de supposer."""

    def __init__(self) -> None:
        self.session = curl_requests.Session(impersonate="chrome124")
        self.n = 0
        self._get = self.session.get

        def counted_get(*args: Any, **kwargs: Any) -> Any:
            self.n += 1
            return self._get(*args, **kwargs)

        self.session.get = counted_get  # type: ignore[method-assign]

    def close(self) -> None:
        try:
            self.session.close()
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
# collecte : un seul passage réseau par symbole, partagé par les sous-mesures


def _collect(symbol: str, counter: _Counted) -> dict[str, Any]:
    """Tout ce qu'on sait d'un symbole, en un objet `Ticker` et un passage."""
    rec: dict[str, Any] = {"symbol": symbol}
    ticker = yf.Ticker(symbol, session=counter.session)

    for key, attr in (
        ("ttm_income", "ttm_income_stmt"),
        ("ttm_cashflow", "ttm_cashflow"),
        ("q_income", "quarterly_income_stmt"),
        ("q_cashflow", "quarterly_cashflow"),
        ("a_income", "income_stmt"),
        ("a_cashflow", "cashflow"),
    ):
        frame, raised = _grab(ticker, attr)
        rec[key] = {
            "raised": raised,
            "columns": _columns_of(frame),
            "rows": _rows_of(frame),
        }

    info, raised = _grab(ticker, "info")
    meta = info if isinstance(info, dict) else {}
    rec["info"] = {
        "raised": raised,
        "financialCurrency": meta.get("financialCurrency"),
        "currency": meta.get("currency"),
        "exchange": meta.get("exchange"),
        "quoteType": meta.get("quoteType"),
        "longName": meta.get("longName") or meta.get("shortName"),
    }
    # `ttm_balance_sheet` n'existe pas sur `Ticker` : on le CONSTATE ici plutôt
    # que de l'affirmer dans un document.
    rec["has_ttm_balance_attr"] = hasattr(ticker, "ttm_balance_sheet")
    return rec


# ---------------------------------------------------------------------------
# panel


def _flow_labels_reachable(rec: dict[str, Any]) -> dict[str, str | None]:
    """Pour chacun des 19 concepts de flux : le libellé TTM qui le porte, ou None.

    On réutilise `YF_LINES` — le mapping DÉJÀ mesuré du chemin annuel — au lieu
    d'en écrire un second. Si le vocabulaire TTM de Yahoo était différent de son
    vocabulaire annuel, cette mesure le dirait en rendant des `None`.
    """
    frames = {
        "income": rec["ttm_income"]["rows"],
        "cashflow": rec["ttm_cashflow"]["rows"],
        "balance": {},
    }
    out: dict[str, str | None] = {}
    for name in FLOW_CONCEPTS:
        line = YF_LINES.get(name)
        found: str | None = None
        if line is not None and line.labels:
            rows = frames.get(line.statement) or {}
            for label in line.labels:
                cells = rows.get(label)
                if isinstance(cells, dict) and any(v is not None for v in cells.values()):
                    found = label
                    break
        out[name] = found
    return out


def measure_panel(records: dict[str, dict[str, Any]], emitted: int) -> tuple[list[str], dict[str, Any]]:
    lines: list[str] = []
    struct: dict[str, Any] = {"strates": {}, "par_symbole": {}, "requetes_emises": emitted}

    lines.append("## panel — qui répond, sur quelle fenêtre, dans quelle devise")
    lines.append("")
    lines.append(f"Requêtes sortantes réellement émises (comptées sur la session) : {emitted}")
    lines.append("")

    strates = (
        ("hors US (cotations locales)", PANEL_HORS_US),
        ("ADR / cotations US d'émetteurs étrangers", PANEL_ADR),
        ("contrôle US", PANEL_US),
    )
    for label, symbols in strates:
        ok_i = ok_c = 0
        for sym in symbols:
            rec = records.get(sym)
            if not rec:
                continue
            if rec["ttm_income"]["columns"]:
                ok_i += 1
            if rec["ttm_cashflow"]["columns"]:
                ok_c += 1
        lines.append(
            f"- **{label}** — {len(symbols)} symboles : "
            f"`ttm_income_stmt` répond sur {ok_i}/{len(symbols)}, "
            f"`ttm_cashflow` sur {ok_c}/{len(symbols)}"
        )
        struct["strates"][label] = {
            "n": len(symbols),
            "ttm_income_ok": ok_i,
            "ttm_cashflow_ok": ok_c,
        }
    lines.append("")

    lines.append("### Détail par symbole")
    lines.append("")
    lines.append(
        "| symbole | place | arrêté TTM revenu | n col. | lignes RÉS | lignes FLUX "
        "| devise publi. | devise cotation | flux atteints /19 |"
    )
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for sym in PANEL:
        rec = records.get(sym)
        if not rec:
            continue
        cols_i = rec["ttm_income"]["columns"]
        reach = _flow_labels_reachable(rec)
        n_reach = sum(1 for v in reach.values() if v)
        info = rec["info"]
        arrete = cols_i[0] if cols_i else "—"
        raised = rec["ttm_income"]["raised"] or rec["ttm_cashflow"]["raised"]
        lines.append(
            f"| `{sym}` | {info.get('exchange') or '—'} | {arrete} | {len(cols_i)} "
            f"| {len(rec['ttm_income']['rows'])} | {len(rec['ttm_cashflow']['rows'])} "
            f"| {info.get('financialCurrency') or '—'} "
            f"| {info.get('currency') or '—'} | {n_reach} |"
        )
        struct["par_symbole"][sym] = {
            "exchange": info.get("exchange"),
            "ttm_income_columns": cols_i,
            "ttm_cashflow_columns": rec["ttm_cashflow"]["columns"],
            "n_rows_income": len(rec["ttm_income"]["rows"]),
            "n_rows_cashflow": len(rec["ttm_cashflow"]["rows"]),
            "financialCurrency": info.get("financialCurrency"),
            "currency": info.get("currency"),
            "flow_concepts_reached": n_reach,
            "flow_labels": reach,
            "raised": raised,
            "has_ttm_balance_attr": rec["has_ttm_balance_attr"],
        }
    lines.append("")

    # --- le nombre de colonnes ---------------------------------------------
    multi = {
        s: r["ttm_income"]["columns"]
        for s, r in records.items()
        if s in PANEL and len(r["ttm_income"]["columns"]) > 1
    }
    lines.append("### Combien de colonnes")
    lines.append("")
    lines.append(
        f"Symboles dont `ttm_income_stmt` rend plus d'UNE colonne : {len(multi)} "
        f"sur {len(PANEL)}."
    )
    if multi:
        for sym, cols in sorted(multi.items()):
            lines.append(f"- `{sym}` : {cols}")
    lines.append("")
    struct["colonnes_multiples"] = multi

    # --- devises -----------------------------------------------------------
    diverge = [
        s
        for s in PANEL
        if (r := records.get(s))
        and r["info"].get("financialCurrency")
        and r["info"].get("currency")
        and r["info"]["financialCurrency"] != r["info"]["currency"]
    ]
    known = [
        s
        for s in PANEL
        if (r := records.get(s))
        and r["info"].get("financialCurrency")
        and r["info"].get("currency")
    ]
    lines.append("### Devise")
    lines.append("")
    lines.append(
        "Le cadre TTM de Yahoo **ne porte aucune devise** : ni dans l'index, ni "
        "dans les colonnes, ni dans un attribut du DataFrame. La devise de "
        "PUBLICATION ne peut venir que de `info['financialCurrency']`, c'est-à-dire "
        "du MÊME champ que le chemin annuel, avec la même limite : **une seule "
        "devise par émetteur, sans dimension par période.**"
    )
    lines.append("")
    lines.append(
        f"Divergence devise de publication / devise de cotation : "
        f"{len(diverge)} sur {len(known)} symboles où les deux sont connues."
    )
    for sym in diverge:
        r = records[sym]
        lines.append(
            f"- `{sym}` : publie en {r['info']['financialCurrency']}, "
            f"cote en {r['info']['currency']}"
        )
    lines.append("")
    struct["devise_divergente"] = diverge
    struct["devise_connue"] = known

    # --- le libellé TTM est-il le MÊME dans le cadre intermédiaire ? --------
    lines.append("### Le libellé qui porte un concept est-il le même dans l'intermédiaire ?")
    lines.append("")
    lines.append(
        "La fenêtre ne se vérifie qu'en comparant la MÊME ligne de part et "
        "d'autre : sommer un « Net Income » trimestriel pour contrôler un "
        "« Net Income Common Stockholders » TTM comparerait deux grandeurs. "
        "Quand le libellé retenu côté TTM manque dans un cadre intermédiaire "
        "PLEIN, le refus doit donc porter un nom à lui — et surtout pas celui "
        "de l'émetteur semestriel, qui n'a aucun cadre du tout."
    )
    lines.append("")
    meme = vide = divergent = 0
    ecarts: list[str] = []
    for sym in PANEL:
        rec = records.get(sym)
        if not rec:
            continue
        for name in FLOW_CONCEPTS:
            line = YF_LINES.get(name)
            if line is None or not line.labels:
                continue
            ttm_rows = rec[f"ttm_{'income' if line.statement == 'income' else 'cashflow'}"]["rows"]
            q_rows = rec[f"q_{'income' if line.statement == 'income' else 'cashflow'}"]["rows"]
            ttm_label = next((lb for lb in line.labels if lb in ttm_rows), None)
            if ttm_label is None:
                continue
            if not q_rows:
                vide += 1
                continue
            q_label = next((lb for lb in line.labels if lb in q_rows), None)
            if q_label == ttm_label:
                meme += 1
            else:
                divergent += 1
                ecarts.append(
                    f"`{sym}` / `{name}` : TTM `{ttm_label}`, intermédiaire "
                    + (f"`{q_label}`" if q_label else "AUCUN libellé de la chaîne")
                )
    total_cellules = meme + vide + divergent
    lines.append(f"| cas | cellules |")
    lines.append("|---|---|")
    lines.append(f"| même libellé de part et d'autre | {meme} sur {total_cellules} |")
    lines.append(f"| cadre intermédiaire ABSENT (émetteur semestriel) | {vide} sur {total_cellules} |")
    lines.append(f"| cadre PLEIN, libellé différent ou absent | {divergent} sur {total_cellules} |")
    lines.append("")
    for item in ecarts:
        lines.append(f"- {item}")
    lines.append("")
    struct["libelles"] = {
        "meme": meme,
        "cadre_absent": vide,
        "divergent": divergent,
        "total": total_cellules,
        "ecarts": ecarts,
    }

    # --- quelle OPÉRATION recompose la colonne TTM ? ------------------------
    lines.append("### Somme ou MOYENNE ? L'opération qui recompose la colonne TTM")
    lines.append("")
    lines.append(
        "Tous les postes ne se recomposent pas par une somme. Un nombre d'actions "
        "servi par Yahoo est DÉJÀ une moyenne de période : le sommer sur quatre "
        "trimestres rend exactement quatre fois le bon chiffre. Servi sous un "
        "statut « la somme diverge », ce serait accuser la source d'une erreur qui "
        "serait la nôtre. On mesure donc les deux opérations, poste par poste."
    )
    lines.append("")
    lines.append("| symbole | poste | TTM | somme | écart somme | moyenne | écart moyenne | opération |")
    lines.append("|---|---|---|---|---|---|---|---|")
    tally_agg: dict[str, int] = {}
    details_agg: list[dict[str, Any]] = []
    for sym in PANEL:
        rec = records.get(sym)
        if not rec:
            continue
        for label in AGGREGATION_LINES:
            ttm_cells = (rec["ttm_income"]["rows"].get(label) or {})
            q_cells = {
                k: v for k, v in (rec["q_income"]["rows"].get(label) or {}).items()
                if v is not None
            }
            live = {k: v for k, v in ttm_cells.items() if v is not None}
            if not live or not q_cells:
                continue
            end_text = max(live)
            value = live[end_text]
            end = _as_date(end_text)
            cadence = _cadence_months(list(q_cells))
            if end is None or cadence is None:
                continue
            total = 0.0
            complete = True
            for wanted in _expected_ends(end, cadence):
                best = None
                best_gap = JOURS_TOLERANCE + 1
                for k in q_cells:
                    d = _as_date(k)
                    if d is None:
                        continue
                    gap = abs((d - wanted).days)
                    if gap < best_gap:
                        best_gap, best = gap, k
                if best is None:
                    complete = False
                    break
                total += q_cells[best]
            if not complete:
                continue
            n = 12 // cadence
            mean = total / n
            gs = abs(total - value) / max(abs(total), abs(value)) if max(abs(total), abs(value)) else 0.0
            gm = abs(mean - value) / max(abs(mean), abs(value)) if max(abs(mean), abs(value)) else 0.0
            if gs <= TOLERANCE:
                op = "**SOMME**"
                tally_agg[f"{label} -> somme"] = tally_agg.get(f"{label} -> somme", 0) + 1
            elif gm <= TOLERANCE:
                op = "**MOYENNE**"
                tally_agg[f"{label} -> moyenne"] = tally_agg.get(f"{label} -> moyenne", 0) + 1
            else:
                op = "ni l'une ni l'autre"
                tally_agg[f"{label} -> ni l'une ni l'autre"] = (
                    tally_agg.get(f"{label} -> ni l'une ni l'autre", 0) + 1
                )
            lines.append(
                f"| `{sym}` | `{label}` | {value:,.4f} | {total:,.4f} | {gs:.2%} "
                f"| {mean:,.4f} | {gm:.2%} | {op} |"
            )
            details_agg.append(
                {
                    "symbol": sym,
                    "line": label,
                    "ttm": value,
                    "sum": total,
                    "gap_sum": gs,
                    "mean": mean,
                    "gap_mean": gm,
                    "operation": op,
                }
            )
    lines.append("")
    lines.append("Récapitulatif :")
    lines.append("")
    for key, n in sorted(tally_agg.items()):
        lines.append(f"- `{key}` : {n}")
    lines.append("")
    struct["agregation"] = {"tally": tally_agg, "details": details_agg}

    # --- concepts jamais atteints ------------------------------------------
    lines.append("### Les 19 concepts de flux, et ceux que le TTM n'atteint jamais")
    lines.append("")
    lines.append(
        "Les 37 concepts du dépôt se partagent en **19 de FLUX** (`period_type` "
        "`duration`) et **18 d'INSTANT** (bilan). Un agrégat glissant n'existe que "
        "pour les premiers, et `Ticker` n'expose aucun `ttm_balance_sheet` : "
        f"`hasattr(Ticker, 'ttm_balance_sheet')` vaut "
        f"{records[PANEL[0]]['has_ttm_balance_attr'] if records.get(PANEL[0]) else '?'}."
    )
    lines.append("")
    lines.append("| concept | atteint sur n symboles / " + str(len(PANEL)) + " |")
    lines.append("|---|---|")
    per_concept: dict[str, int] = {}
    for name in FLOW_CONCEPTS:
        n = sum(
            1
            for s in PANEL
            if (r := records.get(s)) and _flow_labels_reachable(r).get(name)
        )
        per_concept[name] = n
        lines.append(f"| `{name}` | {n} |")
    lines.append("")
    struct["concepts_flux"] = per_concept
    jamais = [k for k, v in per_concept.items() if v == 0]
    lines.append(
        f"Concepts de flux atteints sur **AUCUN** symbole du panel : {len(jamais)}"
        + (f" — {', '.join(jamais)}" if jamais else "")
    )
    lines.append("")
    return lines, struct


# ---------------------------------------------------------------------------
# reconcile — la sous-mesure qui décide


def _latest(cells: dict[str, float | None]) -> tuple[str | None, float | None]:
    live = {k: v for k, v in cells.items() if v is not None}
    if not live:
        return None, None
    key = max(live)
    return key, live[key]


def _close(a: float, b: float) -> bool:
    if a == b:
        return True
    scale = max(abs(a), abs(b))
    if scale == 0:
        return False
    return abs(a - b) / scale <= TOLERANCE


def _as_date(text: str) -> date | None:
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _cadence_months(columns: list[str]) -> int | None:
    """Rythme de publication LU dans les colonnes, jamais déduit du suffixe.

    Rend 3 (trimestriel) ou 6 (semestriel) selon l'écart MÉDIAN entre deux
    colonnes consécutives. Un émetteur qui ne publie rien entre deux exercices
    rend `None` — et c'est une réponse, pas un échec : elle dit que le dépôt n'a
    aucune période intermédiaire pour contrôler l'agrégat.
    """
    dates = sorted(d for d in (_as_date(c) for c in columns) if d is not None)
    if len(dates) < 2:
        return None
    gaps = sorted(
        (dates[i + 1] - dates[i]).days for i in range(len(dates) - 1)
    )
    median = gaps[len(gaps) // 2]
    if 60 <= median <= 120:
        return 3
    if 150 <= median <= 210:
        return 6
    return None


def _expected_ends(ttm_end: date, cadence: int) -> list[date]:
    """Les arrêtés que la fenêtre de douze mois DOIT couvrir, à reculons."""
    out = [ttm_end]
    year, month = ttm_end.year, ttm_end.month
    for _ in range(12 // cadence - 1):
        month -= cadence
        while month <= 0:
            month += 12
            year -= 1
        # Fin de mois : Yahoo normalise ses arrêtés ainsi (mesuré).
        if month == 12:
            end = date(year, 12, 31)
        else:
            end = date(year, month + 1, 1) - timedelta(days=1)
        out.append(end)
    return out


def _verdict_for(rec: dict[str, Any], line: str, statement: str) -> dict[str, Any]:
    """Confronte la colonne TTM d'un poste à la FENÊTRE de douze mois attendue.

    La première écriture de cette mesure essayait des sommes de 4, 2, 3 puis 1
    périodes et retenait la première qui collait. Elle produisait des verdicts
    FAUX dans les deux sens : une somme de 4 colonnes dont l'une manque n'est
    pas une fenêtre de douze mois même quand elle tombe juste, et un émetteur
    semestriel n'a pas quatre trimestres à sommer. On lit donc d'abord le RYTHME
    dans les colonnes, on construit la fenêtre attendue, et on ne conclut que si
    toutes ses périodes sont présentes.
    """
    ttm_rows = rec[f"ttm_{statement}"]["rows"]
    q_rows = rec[f"q_{statement}"]["rows"]
    a_rows = rec[f"a_{statement}"]["rows"]

    ttm_end_text, ttm_value = _latest(ttm_rows.get(line) or {})
    if ttm_value is None:
        return {"verdict": "poste_absent_du_ttm", "ttm": None, "ttm_end": ttm_end_text}

    out: dict[str, Any] = {"ttm": ttm_value, "ttm_end": ttm_end_text}

    # Le dernier exercice annuel, relevé dans tous les cas : il dit si le TTM
    # n'apporte rien de plus que le chemin annuel déjà servi.
    a_end, a_value = _latest(a_rows.get(line) or {})
    out["annuel"] = a_value
    out["annuel_end"] = a_end
    out["egal_annuel"] = bool(a_value is not None and _close(a_value, ttm_value))

    interims = {
        when: value
        for when, value in (q_rows.get(line) or {}).items()
        if value is not None
    }
    out["interims_disponibles"] = len(interims)
    out["interims_dates"] = sorted(interims, reverse=True)

    ttm_end = _as_date(ttm_end_text or "")
    if not interims or ttm_end is None:
        out["verdict"] = "aucun_interim"
        return out

    cadence = _cadence_months(list(interims))
    out["cadence_mois"] = cadence
    if cadence is None:
        out["verdict"] = "cadence_illisible"
        return out

    plus_recent = max(d for d in (_as_date(k) for k in interims) if d is not None)
    if (ttm_end - plus_recent).days > JOURS_TOLERANCE:
        out["verdict"] = "interims_en_retard"
        out["dernier_interim"] = plus_recent.isoformat()
        return out

    # Appariement de chaque période attendue, à la tolérance en jours.
    total = 0.0
    manquantes: list[str] = []
    utilisees: list[str] = []
    for wanted in _expected_ends(ttm_end, cadence):
        best_key: str | None = None
        best_gap = JOURS_TOLERANCE + 1
        for key in interims:
            d = _as_date(key)
            if d is None:
                continue
            gap = abs((d - wanted).days)
            if gap < best_gap:
                best_gap, best_key = gap, key
        if best_key is None:
            manquantes.append(wanted.isoformat())
        else:
            total += interims[best_key]
            utilisees.append(best_key)
    out["periodes_attendues"] = 12 // cadence
    out["periodes_utilisees"] = utilisees
    out["periodes_manquantes"] = manquantes
    if manquantes:
        out["verdict"] = "trou_dans_la_grille"
        return out

    out["somme"] = total
    out["ecart_relatif"] = (
        abs(total - ttm_value) / max(abs(total), abs(ttm_value))
        if max(abs(total), abs(ttm_value))
        else 0.0
    )
    out["verdict"] = "somme_verifiee" if _close(total, ttm_value) else "somme_divergente"
    return out


def measure_reconcile(records: dict[str, dict[str, Any]]) -> tuple[list[str], dict[str, Any]]:
    lines: list[str] = []
    struct: dict[str, Any] = {"par_symbole": {}, "verdicts": {}}

    lines.append("## reconcile — la colonne TTM agrège-t-elle vraiment des périodes publiées ?")
    lines.append("")
    lines.append(
        "Méthode : le RYTHME de publication est lu dans les colonnes "
        "intermédiaires (écart médian : 3 mois = trimestriel, 6 mois = "
        "semestriel), la fenêtre de douze mois que l'arrêté TTM implique est "
        f"construite, chaque période est appariée à plus ou moins {JOURS_TOLERANCE} "
        "jours, et la somme n'est comparée que si la fenêtre est COMPLÈTE, à "
        f"{TOLERANCE:.1%} relatif près."
    )
    lines.append("")

    tally: dict[str, int] = {}
    for sym in PANEL:
        rec = records.get(sym)
        if not rec:
            continue
        per_line: dict[str, Any] = {}
        for line in RECONCILE_LINES:
            statement = "income" if line in ("Total Revenue", "Net Income") else "cashflow"
            v = _verdict_for(rec, line, statement)
            per_line[line] = v
            tally[v["verdict"]] = tally.get(v["verdict"], 0) + 1
        struct["par_symbole"][sym] = per_line

    lines.append("### Verdicts, toutes cellules (symbole x poste) confondues")
    lines.append("")
    total = sum(tally.values())
    lines.append("| verdict | n | sur |")
    lines.append("|---|---|---|")
    for verdict, n in sorted(tally.items(), key=lambda kv: -kv[1]):
        lines.append(f"| `{verdict}` | {n} | {total} |")
    lines.append("")
    struct["verdicts"] = tally
    struct["verdicts_total"] = total

    verifiees = tally.get("somme_verifiee", 0)
    lines.append(
        f"**La fenêtre de douze mois est PROUVÉE sur {verifiees} cellules sur "
        f"{total}.** Les autres ne sont pas fausses : elles sont INVÉRIFIABLES "
        "sur les sources du dépôt, et c'est une information différente, qui doit "
        "être servie différemment."
    )
    lines.append("")

    lines.append("### Verdict par symbole et par poste")
    lines.append("")
    lines.append(
        "| symbole | arrêté TTM | rythme lu | Total Revenue | Net Income "
        "| Operating Cash Flow | Capital Expenditure |"
    )
    lines.append("|---|---|---|---|---|---|---|")
    abrege = {
        "somme_verifiee": "**prouvé**",
        "somme_divergente": "**DIVERGE**",
        "aucun_interim": "aucun intérim",
        "interims_en_retard": "intérims en retard",
        "trou_dans_la_grille": "trou",
        "cadence_illisible": "rythme illisible",
        "poste_absent_du_ttm": "absent",
    }
    for sym in PANEL:
        per = struct["par_symbole"].get(sym)
        if not per:
            continue
        rev = per["Total Revenue"]
        cadence = rev.get("cadence_mois")
        cells = [
            abrege.get(per[line]["verdict"], per[line]["verdict"])
            for line in RECONCILE_LINES
        ]
        lines.append(
            f"| `{sym}` | {rev.get('ttm_end') or '-'} "
            f"| {str(cadence) + ' mois' if cadence else '-'} | "
            + " | ".join(cells)
            + " |"
        )
    lines.append("")

    # --- les cellules INVÉRIFIABLES, cause par cause ------------------------
    for verdict, titre, pourquoi in (
        (
            "somme_divergente",
            "La fenêtre est complète et la somme NE colle PAS",
            "C'est le seul verdict qui accuse la source : la colonne TTM n'est "
            "pas la somme des périodes que Yahoo sert lui-même.",
        ),
        (
            "aucun_interim",
            "Aucune période intermédiaire pour contrôler",
            "Yahoo ne sert AUCUN cadre intermédiaire pour ces émetteurs. La "
            "colonne TTM existe et peut être juste : le dépôt n'a aucun moyen de "
            "le dire.",
        ),
        (
            "interims_en_retard",
            "Le TTM est plus FRAIS que les intérims",
            "La colonne TTM porte un arrêté postérieur au dernier intérim servi. "
            "Rien ne permet de la recomposer.",
        ),
        (
            "trou_dans_la_grille",
            "Une période de la fenêtre manque",
            "Sommer les périodes restantes donnerait un nombre plausible qui ne "
            "couvrirait pas douze mois.",
        ),
        ("cadence_illisible", "Le rythme n'est pas lisible dans les colonnes", ""),
    ):
        cells_v = [
            (sym, line, v)
            for sym, per in struct["par_symbole"].items()
            for line, v in per.items()
            if v["verdict"] == verdict
        ]
        lines.append(f"### {titre} — {len(cells_v)} cellule(s) sur {total}")
        lines.append("")
        if pourquoi:
            lines.append(pourquoi)
            lines.append("")
        for sym, line, v in cells_v:
            detail = ""
            if verdict == "somme_divergente":
                detail = (
                    f", somme des {v.get('periodes_attendues')} périodes "
                    f"{v.get('periodes_utilisees')} = {v['somme']:.0f} "
                    f"(écart {v.get('ecart_relatif', 0):.2%})"
                )
            elif verdict == "interims_en_retard":
                detail = f", dernier intérim au {v.get('dernier_interim')}"
            elif verdict == "trou_dans_la_grille":
                detail = f", manque {v.get('periodes_manquantes')}"
            lines.append(
                f"- `{sym}` / `{line}` : TTM {v['ttm']:.0f} au {v.get('ttm_end')}{detail}"
            )
        lines.append("")
        struct[verdict] = [f"{s}/{l}" for s, l, _ in cells_v]

    # --- le TTM apporte-t-il quelque chose de plus que l'annuel ? -----------
    lines.append("### Quand le TTM n'apporte rien de plus que le chemin annuel")
    lines.append("")
    lines.append(
        "`egal_annuel` : la colonne TTM égale le dernier exercice annuel. Quand "
        "l'exercice vient de clore, c'est ARITHMÉTIQUEMENT NORMAL — la fenêtre "
        "glissante et l'exercice coïncident — et ce n'est pas une faute de la "
        "source. Mais `/fundamentals/long` sert déjà ce chiffre : le TTM n'y "
        "ajoute rien, et un lecteur qui croit lire une donnée plus fraîche se "
        "trompe."
    )
    lines.append("")
    egaux = [
        (sym, line, v)
        for sym, per in struct["par_symbole"].items()
        for line, v in per.items()
        if v.get("egal_annuel")
    ]
    par_sym: dict[str, list[str]] = {}
    for sym, line, _v in egaux:
        par_sym.setdefault(sym, []).append(line)
    lines.append(
        f"{len(egaux)} cellule(s) sur {total}, réparties sur {len(par_sym)} "
        f"symbole(s) sur {len(PANEL)}."
    )
    lines.append("")
    for sym, postes in sorted(par_sym.items()):
        per = struct["par_symbole"][sym]
        ends = {per[p].get("annuel_end") for p in postes}
        lines.append(
            f"- `{sym}` : {len(postes)} poste(s) sur {len(RECONCILE_LINES)}, "
            f"exercice clos au {', '.join(sorted(e for e in ends if e))}, "
            f"arrêté TTM {per[postes[0]].get('ttm_end')}"
        )
    lines.append("")
    struct["egal_annuel"] = par_sym

    # --- l'arrêté TTM est-il un arrêté d'intérim PUBLIÉ ? -------------------
    lines.append("### L'arrêté servi par le TTM est-il une date d'arrêté PUBLIÉE ?")
    lines.append("")
    lines.append(
        "Si la date de colonne du TTM ne figure dans AUCUNE colonne intermédiaire, "
        "c'est une date normalisée par Yahoo, pas un arrêté d'émetteur — et elle "
        "ne doit pas être servie comme tel."
    )
    lines.append("")
    hors_interim: list[str] = []
    for sym in PANEL:
        rec = records.get(sym)
        per = struct["par_symbole"].get(sym)
        if not rec or not per:
            continue
        end = per["Total Revenue"].get("ttm_end")
        q_cols = set(rec["q_income"]["columns"])
        if end and q_cols and end not in q_cols:
            hors_interim.append(
                f"`{sym}` : TTM au {end}, intérims {sorted(q_cols, reverse=True)[:4]}"
            )
    lines.append(
        f"Symboles dont l'arrêté TTM n'est PAS une colonne intermédiaire : "
        f"{len(hors_interim)} sur {len(PANEL)}"
    )
    for item in hors_interim:
        lines.append(f"- {item}")
    lines.append("")
    struct["arrete_hors_interim"] = hors_interim
    return lines, struct


# ---------------------------------------------------------------------------
# refus


def measure_refus(counter: _Counted) -> tuple[list[str], dict[str, Any]]:
    lines: list[str] = []
    struct: dict[str, Any] = {}
    lines.append("## refus — ce que rendent les symboles qui ne sont pas une action d'émetteur")
    lines.append("")
    lines.append(
        "La convention du dépôt exige des refus NOMMÉS et DISJOINTS. Un attribut qui "
        "LÈVE et un attribut qui rend un cadre VIDE n'appellent pas la même réponse : "
        "le premier passe par `_classify_error`, le second doit être tranché par "
        "l'appelant."
    )
    lines.append("")
    lines.append("| symbole | `ttm_income_stmt` | `ttm_cashflow` | `quoteType` |")
    lines.append("|---|---|---|---|")
    for sym in PANEL_REFUS:
        rec = _collect(sym, counter)
        def _state(block: dict[str, Any]) -> str:
            if block["raised"]:
                return f"LÈVE `{block['raised'][:70]}`"
            if not block["columns"]:
                return "cadre VIDE"
            return f"{len(block['rows'])} lignes, {block['columns']}"

        lines.append(
            f"| `{sym}` | {_state(rec['ttm_income'])} | {_state(rec['ttm_cashflow'])} "
            f"| {rec['info'].get('quoteType') or '—'} |"
        )
        struct[sym] = {
            "ttm_income_raised": rec["ttm_income"]["raised"],
            "ttm_income_columns": rec["ttm_income"]["columns"],
            "ttm_cashflow_raised": rec["ttm_cashflow"]["raised"],
            "ttm_cashflow_columns": rec["ttm_cashflow"]["columns"],
            "info_raised": rec["info"]["raised"],
            "quoteType": rec["info"].get("quoteType"),
        }
    lines.append("")
    return lines, struct


# ---------------------------------------------------------------------------


MESURES = ("panel", "reconcile", "refus")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mesure", choices=list(MESURES) + ["all"])
    parser.add_argument("--out", required=True, help="fichier de trace UTF-8")
    parser.add_argument("--json", dest="json_out", default="", help="mesure structurée")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    wanted = list(MESURES) if args.mesure == "all" else [args.mesure]
    counter = _Counted()
    out_lines: list[str] = [
        f"# Mesure — TTM hors US (`ttm_income_stmt`, `ttm_cashflow`)",
        "",
        f"Lancé le {date.today().isoformat()} depuis `{REPO.name}`, "
        f"sous-mesure(s) : {args.mesure}.",
        f"Sonde : `scripts/measure_ttm_non_us.py` — "
        f"`python -m scripts.measure_ttm_non_us {args.mesure} --out <fichier>`.",
        "",
    ]
    struct: dict[str, Any] = {"mesure": args.mesure, "date": date.today().isoformat()}

    records: dict[str, dict[str, Any]] = {}
    if "panel" in wanted or "reconcile" in wanted:
        for i, sym in enumerate(PANEL, 1):
            logger.info("[%d/%d] %s", i, len(PANEL), sym)
            try:
                records[sym] = _collect(sym, counter)
            except Exception as exc:  # noqa: BLE001
                logger.warning("%s : %s", sym, exc)
                struct.setdefault("collecte_echouee", {})[sym] = f"{type(exc).__name__}: {exc}"

    try:
        if "panel" in wanted:
            lines, block = measure_panel(records, counter.n)
            out_lines += lines
            struct["panel"] = block
        if "reconcile" in wanted:
            lines, block = measure_reconcile(records)
            out_lines += lines
            struct["reconcile"] = block
        if "refus" in wanted:
            lines, block = measure_refus(counter)
            out_lines += lines
            struct["refus"] = block
    finally:
        counter.close()

    out_lines += [
        "",
        f"Requêtes sortantes totales comptées sur la session : {counter.n}.",
        "",
    ]

    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    logger.info("trace déposée dans %s", target)

    if args.json_out:
        j = Path(args.json_out)
        j.parent.mkdir(parents=True, exist_ok=True)
        j.write_text(
            json.dumps(struct, ensure_ascii=False, indent=1, default=str), encoding="utf-8"
        )
        logger.info("mesure structurée déposée dans %s", j)
    return 0


if __name__ == "__main__":
    sys.exit(main())
