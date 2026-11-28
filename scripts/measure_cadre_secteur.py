"""D75-0 : dans quel cadre `frames` la SEC range-t-elle un exercice, selon sa cloture ?

    python -m scripts.measure_cadre_secteur --archive mesures/companyfacts.zip

Lit l'archive `companyfacts.zip` de la SEC (hors depot) et ecrit
`docs/phase0/cadre-secteur.json`. Aucun reseau.

Ecrit AVANT la lecture. On ne lit que les tags des chaines `us-gaap` que la
comparaison au secteur demande (`SECTOR_CONCEPTS` de `relative_value`) :
- DUREE : chaque fait de 350-400 j portant un `frame` annuel `CYaaaa`. On
  range le couple (mois et jour de cloture, `aaaa` - annee de la cloture) et on
  confronte quatre regles candidates : annee de la cloture (le code actuel),
  annee du milieu de l'exercice, annee de (cloture - 182 j), annee qui porte
  le plus de jours de l'exercice (egalite : annee de la cloture) ; une
  cinquieme, ajoutee apres la premiere lecture et dite comme telle : annee
  precedente si la cloture tombe avant le 30 juin ;
- INSTANT : chaque fait sans `start` portant un `frame` `CYaaaaQnI`. On range
  (mois de la date, decalage d'annee, trimestre) et on confronte la regle
  « fin de trimestre civil la plus proche ».
Une regle n'est retenue que si elle explique au moins 99,5 % des faits ; sinon
la sortie le dit et rien ne se code.
Controle : `TTAN` (CIK 1638826), exercice clos le 2026-01-31, doit sortir en
`CY2025` (relu le 2026-11-28 sur la meme archive) ; sinon sortie 3.
"""
import argparse
import json
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from app.services.relative_value import SECTOR_CONCEPTS
from app.services.xbrl_facts import CONCEPTS, _is_annual_duration
from scripts.measure_year_ago_revenue import FIRST_PEERS, HELD_AND_WATCHED

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "phase0" / "cadre-secteur.json"
TICKERS = ROOT / "mesures" / "company_tickers_exchange.json"
THRESHOLD = 0.995
CONTROL = (1638826, "2026-01-31", 2025)
EXTRA = ["CRWD", "NVDA", "MSFT", "AAPL", "WMT", "COST", "ORCL"]


def _d(text):
    return date.fromisoformat(text)


def rule_end(start, end):
    return end.year


def rule_middle(start, end):
    return (start + (end - start) / 2).year


def rule_minus_182(start, end):
    return (end - timedelta(days=182)).year


def rule_most_days(start, end):
    first = date(end.year, 1, 1)
    in_end_year = (end - first).days + 1
    in_before = (first - start).days
    return end.year - 1 if in_before > in_end_year else end.year


def rule_before_june_30(start, end):
    # Ajoutee apres la premiere lecture : aucune des quatre premieres regles
    # n'atteignait le seuil, et toutes butaient sur les clotures du 30 juin.
    return end.year - 1 if (end.month, end.day) < (6, 30) else end.year


RULES = {
    "end_year": rule_end,
    "end_before_june_30": rule_before_june_30,
    "middle_year": rule_middle,
    "end_minus_182_days": rule_minus_182,
    "year_with_most_days": rule_most_days,
}


def nearest_quarter(day):
    """(annee, trimestre) de la fin de trimestre civil la plus proche."""
    ends = []
    for year in (day.year - 1, day.year, day.year + 1):
        for q, (m, d) in enumerate(((3, 31), (6, 30), (9, 30), (12, 31)), start=1):
            ends.append((abs((date(year, m, d) - day).days), year, q))
    _, year, q = min(ends)
    return year, q


def tags_by_unit():
    out = []
    for concept, _key, unit, kind in SECTOR_CONCEPTS:
        for tag in CONCEPTS[concept].usgaap:
            out.append((tag, unit, kind))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", default=str(ROOT / "mesures" / "companyfacts.zip"))
    args = parser.parse_args()
    tickers = json.loads(TICKERS.read_text(encoding="utf-8"))
    by_ticker = {row[2]: row[0] for row in tickers["data"]}
    panel = {by_ticker[t]: t for t in HELD_AND_WATCHED + FIRST_PEERS + EXTRA if t in by_ticker}
    wanted = tags_by_unit()

    annual = Counter()           # (MM-DD, decalage) -> faits
    agree = Counter()            # regle -> faits expliques
    misses = defaultdict(list)   # regle -> exemples non expliques
    annual_total = 0
    instant = Counter()          # (MM, decalage, trimestre) -> faits
    instant_ok = 0
    instant_total = 0
    instant_misses = []
    panel_rows = defaultdict(dict)
    control_seen = None

    with zipfile.ZipFile(args.archive) as zf:
        for info in zf.infolist():
            if not info.filename.startswith("CIK"):
                continue
            cik = int(info.filename[3:13])
            try:
                facts = json.loads(zf.read(info))
            except ValueError:
                continue
            gaap = (facts.get("facts") or {}).get("us-gaap") or {}
            for tag, unit, kind in wanted:
                for row in ((gaap.get(tag) or {}).get("units") or {}).get(unit) or ():
                    frame = str(row.get("frame") or "")
                    if kind == "annual":
                        if len(frame) != 6 or not frame.startswith("CY"):
                            continue
                        if not _is_annual_duration(row):
                            continue
                        start, end, fy = _d(row["start"]), _d(row["end"]), int(frame[2:])
                        annual_total += 1
                        annual[(row["end"][5:], fy - end.year)] += 1
                        for name, rule in RULES.items():
                            if rule(start, end) == fy:
                                agree[name] += 1
                            elif len(misses[name]) < 6:
                                misses[name].append({"cik": cik, "tag": tag, "start": row["start"],
                                                     "end": row["end"], "frame": frame})
                        if cik in panel and (fy not in panel_rows[cik] or row["end"] > panel_rows[cik][fy]["end"]):
                            panel_rows[cik][fy] = {"start": row["start"], "end": row["end"]}
                        if (cik, row["end"]) == CONTROL[:2]:
                            control_seen = fy
                    else:
                        if not (frame.startswith("CY") and frame.endswith("I") and "Q" in frame):
                            continue
                        end = _d(row["end"])
                        fy, q = int(frame[2:6]), int(frame[7])
                        instant_total += 1
                        instant[(row["end"][5:7], fy - end.year, q)] += 1
                        if nearest_quarter(end) == (fy, q):
                            instant_ok += 1
                        elif len(instant_misses) < 8:
                            instant_misses.append({"cik": cik, "tag": tag, "end": row["end"], "frame": frame})

    if control_seen != CONTROL[2]:
        print("controle TTAN non retrouve en CY2025 :", control_seen)
        sys.exit(3)

    rates = {name: round(agree[name] / annual_total, 6) for name in RULES}
    retained = [name for name, rate in rates.items() if rate >= THRESHOLD]
    by_end = defaultdict(Counter)
    for (md, offset), n in annual.items():
        by_end[md][offset] += n
    # Les clotures ou la SEC n'est pas unanime : c'est la que la regle se lit.
    split = {
        md: dict(c) for md, c in sorted(by_end.items()) if len(c) > 1 and sum(c.values()) >= 20
    }
    month_offset = defaultdict(Counter)
    for (md, offset), n in annual.items():
        month_offset[md[:2]][offset] += n
    instant_by_month = defaultdict(Counter)
    for (m, offset, q), n in instant.items():
        instant_by_month[m][f"{offset:+d}/Q{q}"] += n

    summary = {
        "measured": date.today().isoformat(),
        "archive": Path(args.archive).name,
        "annual_facts_with_frame": annual_total,
        "annual_rule_agreement": rates,
        "annual_rules_retained": retained,
        "annual_rule_misses": {k: v for k, v in misses.items() if k in retained or k == "end_year"},
        "annual_offset_by_end_month": {m: dict(c) for m, c in sorted(month_offset.items())},
        "annual_end_days_split": split,
        "annual_june_july_by_day": {
            md: dict(c) for md, c in sorted(by_end.items()) if md[:2] in ("06", "07")
        },
        "instant_facts_with_frame": instant_total,
        "instant_nearest_quarter_agreement": round(instant_ok / instant_total, 6),
        "instant_by_month": {m: dict(c.most_common()) for m, c in sorted(instant_by_month.items())},
        "instant_misses": instant_misses,
        "panel": {
            panel[cik]: {f"CY{fy}": r for fy, r in sorted(rows.items(), reverse=True)[:3]}
            for cik, rows in sorted(panel_rows.items(), key=lambda kv: panel[kv[0]])
        },
    }
    OUT.write_text(json.dumps(summary, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("ecrit", OUT.name, annual_total, rates, round(instant_ok / instant_total, 6))


if __name__ == "__main__":
    main()
