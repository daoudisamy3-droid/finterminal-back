"""R164 (P22-14) : les douze contrats de R159 servis par `/markets/commodities/{symbol}`.

Critères fixés AVANT la lecture (poussés dans le premier commit de la branche),
sur les séances figées par R159 (`mesures/contrats-yahoo/*.csv`, lues par
`python -m scripts.measure_p22_contrats_yahoo --fetch`) et le classeur du Pink
Sheet (`--fetch` ici, l'adresse servie par `commodities_pink_sheet` le
2027-01-02) :

- C1 appariement : chaque `pink_key` non nulle des treize symboles neufs est une
  série du classeur lu. Une clé absente est une erreur de libellé : sortie 1.
- C2 servi : pour les onze symboles à série continue, `build` rend
  `detail_unavailable_reason: null`, `first_session` égale au premier cours de
  R159 et `as_of` au plus tard à son dernier cours.
- C3 taille : l'enveloppe de la route (`source`, `adjustment_rule`, `data`), au
  format SERVI (JSON compact), pèse au plus 204 800 octets. Conséquence fixée
  d'avance : un symbole au-delà n'entre pas dans le panel, il est nommé.
- C4 cacao et coton : aucune lecture Yahoo, `detail_unavailable_reason:
  "no_continuous_series"`, les échéances datées nommées, et la référence
  mensuelle servie (non vide).
- C5 aucun aller-retour muet : chaque aller-retour d'un contrat neuf porte une
  `note` non nulle (aucun calendrier de fin de cotation n'est lu pour eux).

Sorties : 0 si les cinq passent, 1 si l'un tombe, 3 si une entrée manque (rien
d'écrit). `--freeze` écrit `docs/phase0/r164-contrats-servis.json`.
"""

from __future__ import annotations

import csv
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services import commodity_detail as D  # noqa: E402
from app.services import pink_sheet as ps  # noqa: E402
from app.services.total_return import adjustment_rule_block  # noqa: E402

SEANCES = ROOT / "mesures" / "contrats-yahoo"
DOSSIER = ROOT / "mesures" / "r164"
CLASSEUR = DOSSIER / "CMO-Historical-Data-Monthly.xlsx"
R159 = ROOT / "docs" / "phase0" / "p22-contrats-yahoo.json"
FREEZE = ROOT / "docs" / "phase0" / "r164-contrats-servis.json"
#: `source_url` servi par `commodities_pink_sheet` le 2027-01-02 (édition du 2026-12-02).
PINK_URL = (
    "https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/"
    "related/CMO-Historical-Data-Monthly.xlsx"
)
PLAFOND = 204_800


def fetch() -> int:
    DOSSIER.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(PINK_URL, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            CLASSEUR.write_bytes(r.read())
    except OSError as e:
        sys.stdout.write(f"classeur illisible : {type(e).__name__}\n")
        return 3
    sys.stdout.write(f"classeur : {CLASSEUR.stat().st_size} octets\n")
    return 0


def _seances(symbol: str) -> list[dict]:
    with (SEANCES / f"{symbol.replace('=', '_')}.csv").open(encoding="utf-8") as f:
        return [{"Date": r["date"], "Close": float(r["close"])} for r in csv.DictReader(f) if r["close"]]


def _r159() -> dict[str, dict]:
    gel = json.loads(R159.read_text("utf-8"))
    return {c["symbole"]: c for m in gel["matieres"] for c in m["candidats"]}


def mesurer() -> tuple[dict, bool]:
    parsed = ps.parse_workbook(CLASSEUR.read_bytes())
    if parsed is None:
        raise FileNotFoundError(CLASSEUR)
    r159 = _r159()
    neufs = [s for s in D.PANEL if s not in D.FIRST_NINE]
    c1 = {s: D.PANEL[s]["pink_key"] in parsed["series"] for s in neufs if D.PANEL[s]["pink_key"]}
    lignes, ok = [], all(c1.values())
    for s in neufs:
        ref = D.reference_block(s, parsed)
        if s in D.NO_CONTINUOUS:
            data = D.build(s, None, None, ref)
            c4 = (
                data["detail_unavailable_reason"] == "no_continuous_series"
                and bool(data["dated_contracts"]["measured"])
                and ref["unavailable_reason"] is None and ref["n"] > 0
            )
            ok &= c4
            lignes.append({"symbol": s, "C4": c4, "reference_n": ref.get("n"),
                           "reference_unit": ref.get("unit")})
            continue
        bars = _seances(s)
        data = D.build(s, bars, None, ref)
        corps = {"source": "yfinance", "adjustment_rule": adjustment_rule_block("1d", "yfinance"), "data": data}
        taille = len(json.dumps(corps, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        g = r159[s]
        c2 = (
            data["detail_unavailable_reason"] is None
            and data["first_session"] == g["premier_cours"]
            and data["as_of"] <= g["dernier_cours"]
        )
        events = data["round_trips"]["events"]
        c5 = all(e["note"] for e in events)
        c3 = taille <= PLAFOND
        ok &= c2 and c3 and c5
        lignes.append({
            "symbol": s, "C2": c2, "C3": c3, "C5": c5, "bytes": taille,
            "first_session": data["first_session"], "as_of": data["as_of"],
            "sessions": data["sessions"], "round_trips": [[e["date"], e["move_pct"], e["next_move_pct"]] for e in events],
            "reference_key": ref.get("key"), "reference_n": ref.get("n"),
            "reference_unavailable_reason": ref["unavailable_reason"],
        })
    return {
        "mesure_le": "2027-01-02",
        "classeur": {"url": PINK_URL, "updated_on": parsed.get("updated_on")},
        "plafond_octets": PLAFOND,
        "C1": c1,
        "symboles": lignes,
        "passe": ok,
    }, ok


def main() -> int:
    if "--fetch" in sys.argv:
        return fetch()
    if not CLASSEUR.exists() or not SEANCES.exists():
        sys.stdout.write("entree absente : lancer --fetch ici et dans measure_p22_contrats_yahoo\n")
        return 3
    resultat, ok = mesurer()
    for ligne in resultat["symboles"]:
        sys.stdout.write(json.dumps({k: v for k, v in ligne.items() if k != "round_trips"}) + "\n")
    sys.stdout.write(f"C1 {resultat['C1']}\npasse : {ok}\n")
    if "--freeze" in sys.argv:
        FREEZE.write_text(json.dumps(resultat, ensure_ascii=False, indent=1) + "\n", "utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
