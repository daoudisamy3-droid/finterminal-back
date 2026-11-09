"""Phase 0 du lot 7 — ce que Yahoo sert VRAIMENT en initiés et détenteurs hors US.

**LECTURE SEULE.** Aucun moteur SQLAlchemy, aucune écriture : la mesure ne
touche que Yahoo, par la même session `curl_cffi` que `YFinanceService`
(`impersonate="chrome124"`).

La feuille de l'arborescence dit : « Initiés et détenteurs hors US :
major_holders, insider_purchases, insider_roster_holders » (yfinance), au motif
que le Form 4 ne couvre que les US. Trois choses sont à trancher avant une ligne
dans `app/`, et aucune ne se suppose :

1. **Qui répond.** Sur les 31 cotations locales du panel de
   `measure_ttm_non_us` (même panel, une seule définition), combien de fois
   chacun des six attributs rend un cadre non vide — contre les ADR et les US,
   sans quoi un trou général passerait pour un trou hors US.
2. **De quand.** Un détenteur daté de 2023 n'est pas un détenteur. Pour chaque
   cadre daté, la date la plus récente et son âge en jours.
3. **Ce que ça compte.** `insider_purchases` EST le module
   `netSharePurchaseActivity` — lu dans `yfinance/scrapers/holders.py`
   (`_parse_net_share_purchase_activity`) — que l'arborescence a déjà ÉCARTÉ
   SUR MESURE le 24/10/2026 : 0 achat et 0 transaction sur 7 titres hors US
   sur 7. On le re-mesure sur 31 au lieu de le recopier, et on compte à part
   les cadres où il répond avec des ZÉROS : un cadre tout à zéro n'est pas une
   absence d'achats, c'est une absence de source.

**Critères écrits AVANT la mesure**, pour que la décision ne s'ajuste pas au
résultat. Un attribut est `servable` hors US si, sur les cotations locales :
au moins **50 %** rendent un cadre non vide et non nul, ET la médiane de l'âge
de la date la plus récente (pour les cadres datés) est **≤ 400 jours** — un
exercice plus le délai de publication d'un rapport annuel. Sinon `partiel`
(entre 20 % et 50 % de couverture, ou plus vieux) ou `refuse` (sous 20 %).

**Budget sortant** : yfinance tire les sept modules de détenteurs d'un seul
appel `quoteSummary` par `Ticker` (`scrapers/holders.py`, `modules = ...`),
donc environ une requête par symbole, plus l'amorce du crumb. Le compteur est
posé SUR la session et le nombre émis est écrit dans la sortie.

    python -m scripts.measure_inities_hors_us --out <fichier.md> [--json <fichier.json>]

**Mesuré le 2026-11-09 : la session cloud de la routine N'ATTEINT PAS Yahoo**
(`CONNECT tunnel failed, response 403` sur `fc.yahoo.com`,
`query1.finance.yahoo.com`, `query2.finance.yahoo.com`). Ce script se lance
depuis le poste de Daoudi, ou depuis un environnement cloud qui autorise
`*.finance.yahoo.com` et `fc.yahoo.com`.
"""

from __future__ import annotations

import argparse
import json
import logging
import statistics
import sys
import warnings
from datetime import date
from pathlib import Path
from typing import Any

warnings.filterwarnings("ignore")

logger = logging.getLogger("measure_inities_hors_us")

REPO = Path(__file__).resolve().parents[1]

#: Les six attributs mesurés, et la colonne qui DATE chaque ligne quand il y en
#: a une. `major_holders` (pourcentages agrégés) et `insider_purchases`
#: (synthèse sur une période nommée dans l'en-tête) n'ont pas de date par ligne.
ATTRIBUTES: dict[str, str | None] = {
    "major_holders": None,
    "institutional_holders": "Date Reported",
    "mutualfund_holders": "Date Reported",
    "insider_roster_holders": "Latest Transaction Date",
    "insider_transactions": "Start Date",
    "insider_purchases": None,
}

#: Critères de décision, fixés avant la mesure (cf. docstring).
SERVABLE_COVERAGE = 0.50
PARTIAL_COVERAGE = 0.20
MAX_MEDIAN_AGE_DAYS = 400


#: La ligne de `netSharePurchaseActivity` qui porte un STOCK et non une
#: activité. Mesuré le 2026-11-09 : hors US, les trois lignes d'activité sont à
#: zéro ou absentes et celle-ci porte un vrai nombre (1 824 245 sur AIXA.DE,
#: 179 285 008 sur SAP.DE, 238 830 000 sur RIO.L). La compter rendait `ok` sur
#: 29 cotations locales sur 30, donc `servable` sur un attribut qui ne mesure
#: aucun achat hors US — le verdict s'appuyait sur le nombre d'actions détenues.
HOLDING_ROW = "total insider shares held"


def _is_zero_frame(attr: str, frame: Any) -> bool:
    """Un cadre qui RÉPOND mais ne porte que des zéros ou des absences.

    `insider_purchases` rend toujours ses sept lignes d'intitulés : seul le
    contenu des colonnes `Shares` et `Trans` dit s'il y a une mesure, et
    seulement sur les lignes d'ACTIVITÉ (cf. `HOLDING_ROW`).
    `major_holders` rend des pourcentages : tous nuls ou absents = rien.
    """
    if attr == "insider_purchases":
        cols = [c for c in ("Shares", "Trans") if c in frame.columns]
        labels = frame[frame.columns[0]].tolist() if len(frame.columns) else []
        activity = [
            i
            for i, lab in enumerate(labels)
            if not (isinstance(lab, str) and lab.strip().lower() == HOLDING_ROW)
        ]
        values = [frame[c].tolist()[i] for c in cols for i in activity]
    elif attr == "major_holders":
        values = frame["Value"].tolist() if "Value" in frame.columns else []
    else:
        return False
    numbers = []
    for v in values:
        try:
            if v is None or v != v:  # NaN / pd.NA
                continue
            numbers.append(float(v))
        except (TypeError, ValueError):
            continue
    return not any(n != 0.0 for n in numbers)


def summarise(attr: str, frame: Any, error: str | None, today: date) -> dict[str, Any]:
    """Ce qu'un attribut a rendu pour un symbole, sans réseau — testable hors ligne.

    `status` est l'un de : `exception` (levée NOMMÉE), `none`, `empty`,
    `zeros` (répond, mais rien de non nul), `ok`. On ne confond jamais vide et
    levée, ni zéro et absence.
    """
    out: dict[str, Any] = {"status": None, "rows": None, "latest": None, "age_days": None}
    if error is not None:
        out["status"] = "exception"
        out["error"] = error
        return out
    if frame is None:
        out["status"] = "none"
        return out
    if getattr(frame, "empty", True):
        out["status"] = "empty"
        out["rows"] = 0
        return out
    out["rows"] = int(len(frame))
    if _is_zero_frame(attr, frame):
        out["status"] = "zeros"
        return out
    out["status"] = "ok"
    col = ATTRIBUTES.get(attr)
    if col and col in frame.columns:
        dates = [d for d in frame[col].tolist() if d is not None and d == d]
        if dates:
            latest = max(dates)
            latest_date = latest.date() if hasattr(latest, "date") else latest
            out["latest"] = latest_date.isoformat()
            out["age_days"] = (today - latest_date).days
    return out


def verdict(cells: list[dict[str, Any]], dated: bool) -> dict[str, Any]:
    """Le verdict d'un attribut sur une strate, selon les critères fixés d'avance."""
    # Une levée n'est pas une réponse de la source : elle sort du dénominateur.
    # Sans ce retrait, une session coupée de Yahoo concluait `refuse` sur les
    # six attributs — mesuré le 2026-11-09, 258 levées, six faux verdicts.
    answered = [c for c in cells if c["status"] != "exception"]
    n = len(answered)
    ok = [c for c in answered if c["status"] == "ok"]
    coverage = len(ok) / n if n else None
    ages = [c["age_days"] for c in ok if c.get("age_days") is not None]
    median_age = statistics.median(ages) if ages else None
    counts: dict[str, int] = {}
    for c in cells:
        counts[c["status"]] = counts.get(c["status"], 0) + 1
    if coverage is None:
        label = None
    elif coverage < PARTIAL_COVERAGE:
        label = "refuse"
    elif coverage >= SERVABLE_COVERAGE and (
        not dated or (median_age is not None and median_age <= MAX_MEDIAN_AGE_DAYS)
    ):
        label = "servable"
    else:
        label = "partiel"
    return {
        "n": len(cells),
        "answered": n,
        "ok": len(ok),
        "coverage": None if coverage is None else round(coverage, 4),
        "median_age_days": median_age,
        "statuses": counts,
        "verdict": label,
    }


def _collect(symbol: str, session: Any, today: date) -> dict[str, Any]:
    import yfinance as yf

    ticker = yf.Ticker(symbol, session=session)
    rec: dict[str, Any] = {}
    for attr in ATTRIBUTES:
        try:
            frame, error = getattr(ticker, attr), None
        except Exception as exc:  # noqa: BLE001 — on MESURE l'exception
            frame, error = None, f"{type(exc).__name__}: {exc}"[:200]
        rec[attr] = summarise(attr, frame, error, today)
    return rec


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, help="fichier de trace UTF-8")
    parser.add_argument("--json", dest="json_out", default="", help="mesure structurée")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    from curl_cffi import requests as curl_requests

    from scripts.measure_ttm_non_us import PANEL_ADR, PANEL_HORS_US, PANEL_US

    strata = {"hors_us": PANEL_HORS_US, "adr": PANEL_ADR, "us": PANEL_US}
    session = curl_requests.Session(impersonate="chrome124")
    sent = {"n": 0}
    raw_get = session.get

    def counted_get(*a: Any, **k: Any) -> Any:
        sent["n"] += 1
        return raw_get(*a, **k)

    session.get = counted_get  # type: ignore[method-assign]

    today = date.today()
    records: dict[str, dict[str, Any]] = {}
    for name, panel in strata.items():
        for sym in panel:
            logger.info("%s %s", name, sym)
            records[sym] = _collect(sym, session, today)

    block: dict[str, Any] = {}
    for name, panel in strata.items():
        block[name] = {
            attr: verdict([records[s][attr] for s in panel], ATTRIBUTES[attr] is not None)
            for attr in ATTRIBUTES
        }

    # Le contrôle US répond toujours quand Yahoo est joignable : s'il ne répond
    # sur AUCUN attribut, c'est la sonde qui est aveugle, pas la source qui est
    # vide. On écrit la trace, sans verdict, et on sort en 3.
    blind = all(v["answered"] == 0 for v in block["us"].values())

    lines = [
        "# Mesure — initiés et détenteurs hors US (yfinance)",
        "",
        f"Lancé le {today.isoformat()}, `python -m scripts.measure_inities_hors_us`. "
        f"Requêtes émises (comptées sur la session) : {sent['n']}.",
        "",
        *(
            [
                "**MESURE IMPOSSIBLE : le contrôle US n'a répondu sur aucun attribut.** "
                "Yahoo n'est pas joignable depuis ce poste ; aucun verdict n'est tiré.",
                "",
            ]
            if blind
            else []
        ),
        "| strate | attribut | ok / n | couverture | âge médian (j) | statuts | verdict |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, attrs in block.items():
        for attr, v in attrs.items():
            lines.append(
                f"| {name} | `{attr}` | {v['ok']}/{v['answered']} | {v['coverage'] if v['coverage'] is not None else '—'} | "
                f"{v['median_age_days'] if v['median_age_days'] is not None else '—'} | "
                f"{json.dumps(v['statuses'], ensure_ascii=False)} | {v['verdict'] or '—'} |"
            )
    lines += ["", "## Par symbole", ""]
    for sym, rec in records.items():
        cells = ", ".join(
            f"{a}={c['status']}" + (f"({c['latest']})" if c.get("latest") else "")
            for a, c in rec.items()
        )
        lines.append(f"- `{sym}` : {cells}")

    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(
                {
                    "date": today.isoformat(),
                    "requests": sent["n"],
                    "source_reachable": not blind,
                    "strata": block,
                    "symbols": records,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    return 3 if blind else 0


if __name__ == "__main__":
    sys.exit(main())
