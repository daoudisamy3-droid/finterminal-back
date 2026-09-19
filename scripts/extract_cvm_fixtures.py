"""Fige des fixtures RÉELLES de la CVM, depuis une archive déjà téléchargée.

    python -m scripts.extract_cvm_fixtures --archives-dir ./cvm_dfp

**Aucun réseau** : le script lit des archives locales. Quand une extraction peut
se passer du réseau, elle doit — une fixture qui exige un appel sortant se périme
le jour où la source tombe.

Écrit `tests/fixtures/cvm/<nom>.json`. Les ré-extraire **fait bouger les nombres
attendus** de `tests/test_cvm_facts.py`, et c'est voulu : un nombre attendu qui
ne bouge pas quand la donnée bouge ne teste rien.

CHAQUE ÉMETTEUR PROTÈGE UNE DÉCISION NOMMÉE
-------------------------------------------
Ajouter un CNPJ ici sans dire quelle décision il garde, c'est ajouter du poids
sans ajouter de garde.

| émetteur | décision protégée |
|---|---|
| Petrobras | le plus gros bilan de BVMF, échelle `MIL`, périmètre consolidé |
| Vale | publie aussi en dollars — la fixture dit que la CVM sert des RÉAUX |
| Itaú Unibanco | **plan de comptes BANCAIRE** : `2.07` pour les capitaux propres, `3.06` pour l'impôt. C'est l'émetteur qui casse tout mapping par code seul |
| Bradesco | seconde banque, et son `3.08` est « Resultado Líquido das Operações Descontinuadas » là où l'industriel y met l'impôt |
| Banco do Brasil | CNPJ servi par B3 comme `191` — le zéro-remplissage à 14 chiffres |
| Alpargatas | industriel de référence, deux classes d'actions (ON et PN) |
"""

from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import cvm_facts  # noqa: E402
from scripts.refresh_cvm_bresil import (  # noqa: E402
    index_name,
    statement_name,
    stream_csv,
    vintage_of,
)

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "cvm"

# Nombre de lignes LIBRES conservées par (état, périmètre). Elles ne prouvent
# qu'une chose — que `ST_CONTA_FIXA != 'S'` est refusé — et huit la prouvent
# aussi bien que dix-huit mille.
FREE_FORM_SAMPLES = 8

# CNPJ → (nom court, décision protégée). Les CNPJ viennent de l'annuaire B3,
# jamais d'une recherche de nom (cf. `docs/phase0/cvm-bresil.md`).
PANEL: dict[str, tuple[str, str]] = {
    "33000167000101": ("petrobras", "le plus gros bilan de BVMF, échelle MIL"),
    "33592510000154": ("vale", "publie aussi en USD — la CVM sert des réaux"),
    "60872504000123": ("itau", "plan BANCAIRE : équité en 2.07, impôt en 3.06"),
    "60746948000112": ("bradesco", "plan bancaire : 3.08 n'est pas l'impôt"),
    "00000000000191": ("banco_do_brasil", "CNPJ servi `191` par B3"),
    "61079117000105": ("alpargatas", "industriel de référence, ON et PN"),
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives-dir", type=Path, required=True)
    parser.add_argument(
        "--vintages", default="2024,2025",
        help="millésimes à figer, séparés par des virgules",
    )
    args = parser.parse_args(argv)

    FIXTURES.mkdir(parents=True, exist_ok=True)
    years = [int(y) for y in args.vintages.split(",") if y.strip()]

    written: list[str] = []
    for year in years:
        path = args.archives_dir / f"dfp_cia_aberta_{year}.zip"
        if not path.exists():
            raise SystemExit(f"archive absente : {path}")
        with zipfile.ZipFile(path) as bundle:
            assert vintage_of(bundle) == year
            payload: dict[str, Any] = {"vintage": year, "index": [], "statements": {}}
            for row in stream_csv(bundle, index_name(year)):
                if cvm_facts.normalize_cnpj(row["CNPJ_CIA"]) in PANEL:
                    payload["index"].append(row)
            for statement in cvm_facts.STATEMENTS:
                for scope in cvm_facts.SCOPES:
                    kept: list[dict[str, str]] = []
                    free_form_samples = 0
                    for row in stream_csv(
                        bundle, statement_name(statement, scope, year)
                    ):
                        if cvm_facts.normalize_cnpj(row["CNPJ_CIA"]) not in PANEL:
                            continue
                        if row["ST_CONTA_FIXA"] == "S":
                            # Tous les comptes STANDARDISÉS du panel, mappés ou
                            # non : c'est ce qui permet au test de vérifier que
                            # les couples non énumérés sont REFUSÉS, et pas
                            # seulement que les couples connus passent.
                            kept.append(row)
                        elif free_form_samples < FREE_FORM_SAMPLES:
                            # Quelques lignes LIBRES, et pas toutes : elles ne
                            # servent qu'à prouver le rejet. En garder 18 000
                            # pèserait 5,6 Mo pour démontrer la même chose —
                            # quatre fois le plus gros dossier de fixtures du
                            # dépôt, pour zéro garde de plus.
                            kept.append(row)
                            free_form_samples += 1
                    payload["statements"][f"{statement}_{scope}"] = kept
        target = FIXTURES / f"dfp_{year}.json"
        # Pas d'indentation : elle triplait le poids du dossier sans rien
        # ajouter à la lisibilité d'un fichier qu'on interroge par code.
        target.write_text(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        written.append(f"{target.name} : {len(payload['index'])} lignes d'index, "
                       f"{sum(len(v) for v in payload['statements'].values())} faits")

    manifest = {
        cnpj: {"nom": name, "decision_protegee": why}
        for cnpj, (name, why) in PANEL.items()
    }
    (FIXTURES / "panel.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    for line in written:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
