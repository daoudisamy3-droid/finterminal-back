"""Lot 16-0 : quelles tables une piste d'audit peut verrouiller sans rien casser.

Deux mesures, rejouables hors réseau :

1. **Le code** : chaque site d'écriture de `app/` et `scripts/` sur les tables
   du fonds, du comité, du statut halal et des transactions, classé en
   INSERT / UPDATE / DELETE. Une table sans UPDATE ni DELETE dans le code peut
   recevoir un trigger qui les refuse sans qu'aucun chemin ne casse ; une
   table qui en a ne le peut pas, et le site est nommé.
2. **La production** : le nombre de lignes de ces tables, figé par le MCP dans
   `docs/phase0/piste-audit.json`. Une table vide démarre sa chaîne au bloc
   zéro, sans rattrapage.

Le classement des sites est fait par motifs, pas par analyse de flux : une
modification ORM (`setattr` sur une ligne lue, `session.delete(objet)`) n'est
attribuée à une table que si le fichier importe son modèle, et la liste est
imprimée pour être relue à l'oeil. Sortie standard en ASCII (console cp1252).
"""

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "piste-audit.json"

TABLES = {
    "FundProposal": "fund_proposal",
    "FundPosition": "fund_position",
    "FundValuation": "fund_valuation",
    "CommitteeClaim": "committee_claim",
    "CommitteeDraw": "committee_draw",
    "CommitteeClaimDraw": "committee_claim_draw",
    "CommitteeVerdict": "committee_verdict",
    "CommitteeRisk": "committee_risk",
    "CommitteeClaimRisk": "committee_claim_risk",
    "HalalStatus": "halal_status",
    "Transaction": "transactions",
}

_CORE = re.compile(r"\b(insert|update|delete)\((\w+)\)")
_ADD = re.compile(r"\.add\((\w+)\(")
_ORM_MUTATION = re.compile(r"\bsetattr\((existing|tx)\b|\.(delete)\((tx|row)\)")


def scan() -> dict[str, list[tuple[str, str, int]]]:
    """Sites d'écriture par table : (verbe, fichier, ligne)."""
    sites: dict[str, list[tuple[str, str, int]]] = defaultdict(list)
    for folder in ("app", "scripts"):
        for path in sorted((ROOT / folder).rglob("*.py")):
            if path.name.startswith("measure_"):
                continue
            text = path.read_text(encoding="utf-8")
            rel = path.relative_to(ROOT).as_posix()
            imported = [m for m in TABLES if re.search(rf"\b{m}\b", text)]
            for no, line in enumerate(text.splitlines(), 1):
                for verb, model in _CORE.findall(line):
                    if model in TABLES:
                        sites[TABLES[model]].append((verb.upper(), rel, no))
                for model in _ADD.findall(line):
                    if model in TABLES:
                        sites[TABLES[model]].append(("INSERT", rel, no))
                m = _ORM_MUTATION.search(line)
                if m:
                    verb = "DELETE" if m.group(2) else "UPDATE"
                    for model in imported:
                        if model in ("HalalStatus", "Transaction"):
                            sites[TABLES[model]].append((verb + " (ORM)", rel, no))
    return sites


def main() -> int:
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    sites = scan()

    sys.stdout.write("1. Sites d'ecriture dans le code\n")
    lockable = []
    for table in TABLES.values():
        rows = sites.get(table, [])
        verbs = sorted({v.split(" ")[0] for v, _, _ in rows})
        mutable = any(v in ("UPDATE", "DELETE") for v in verbs)
        if not mutable:
            lockable.append(table)
        sys.stdout.write(f"\n  {table} : {', '.join(verbs) or 'aucun'}"
                         f" -> {'MODIFIEE par le code' if mutable else 'ajout seul'}\n")
        for verb, rel, no in rows:
            sys.stdout.write(f"    {verb:<13} {rel}:{no}\n")

    sys.stdout.write(f"\n  ajout seul dans le code : {len(lockable)} table(s) sur {len(TABLES)}\n")
    for table in lockable:
        sys.stdout.write(f"    {table}\n")

    sys.stdout.write("\n2. Lignes en production (fige le %s)\n" % frozen["frozen_at"])
    sys.stdout.write("  fund_proposal   : %d\n" % frozen["fund_proposals(limit=5)"]["rows_available"])
    sys.stdout.write("  committee_claim : %d\n" % frozen["fund_committee(limit=3)"]["rows_available"])
    sys.stdout.write("  fund_book       : %d ligne(s)\n"
                     % frozen["fund_book (relu au lot 15-0, docs/phase0/porte-limites.json)"]["lines"])
    halal = frozen["ticker_halal_status"]
    never = sum(1 for s in halal.values() if s == "never_verified")
    sys.stdout.write(f"  halal_status    : {never}/{len(halal)} lignes detenues jamais verifiees\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
