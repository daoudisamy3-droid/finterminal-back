"""Phase 0 de la dette D14-b-2 — un tag standard ajouté à une chaîne, mesuré sur le bulk.

Protocole : `docs/phase0/chaines-bulk.md` (commité avant toute lecture). Deux
temps :

    python -m scripts.measure_chaines_bulk --archive <companyfacts.zip>   # lit, fige
    python -m scripts.measure_chaines_bulk [--json <f>]                    # relit le figé

Hors réseau : l'archive est celle que la SEC publie, téléchargée sur le poste.
Sort en 3 sans rien écrire si elle manque, n'est pas un zip ou n'a aucun membre
`CIK*.json` : une archive absente ne doit jamais se lire « aucun conflit ». Les
séries sont celles de `xbrl_facts` (`build_concept`, `series_for_tag`), les
fonctions mêmes de la route.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any, Iterable, Iterator

from app.services import xbrl_facts

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "chaines-bulk-brut.json"
OUT = DOCS / "chaines-bulk.json"
MOTIVATING_SOURCE = DOCS / "trous-de-queue-brut.json"

#: Protocole §2, fixé avant la lecture.
CANDIDATES = (
    ("C1", "interest_expense", xbrl_facts.IFRS, "InterestExpenseOnBankLoansAndOverdrafts"),
    ("C2", "assets_current", xbrl_facts.IFRS,
     "CurrentAssetsOtherThanAssetsOrDisposalGroupsClassifiedAsHeldForSaleOrAsHeldForDistributionToOwners"),
    ("C3", "liabilities_current", xbrl_facts.IFRS,
     "CurrentLiabilitiesOtherThanLiabilitiesIncludedInDisposalGroupsClassifiedAsHeldForSale"),
    ("C4", "ppe_net", xbrl_facts.IFRS, "PropertyPlantAndEquipmentIncludingRightofuseAssets"),
    ("C5", "accounts_receivable", xbrl_facts.USGAAP, "ReceivablesNetCurrent"),
    ("C6", "long_term_debt", xbrl_facts.USGAAP, "OtherLongTermDebtNoncurrent"),
)
#: Protocole §5 : C5 a été écarté par la v4 sur une mesure ; il doit rester sous le seuil.
WITNESS = "C5"
#: Protocole §4 et §5.
EXACT_ABS = 0.5
GREY_TOL = 0.005
MIN_PAIRS = 30
MIN_ENTITIES = 10
APPEND_EXACT_SHARE = 0.95
APPEND_MAX_UNVERIFIED_SHARE = 0.50
BRIDGE_STABILITY = 0.90
BRIDGE_MIN_ENTITIES = 10

_MEMBER_RE = re.compile(r"^(?:.*/)?CIK(\d{10})\.json$")


class ArchiveError(Exception):
    """L'archive ne peut pas être lue : sortie 3, rien d'écrit."""


# ------------------------------------------------------------------ lecture


def motivating_ciks(path: Path = MOTIVATING_SOURCE) -> set[str]:
    """Protocole §3 : les 23 CIK de D14-b-0 (AIXA n'en a pas), tenus hors du panel neuf."""
    frozen = json.loads(path.read_text(encoding="utf-8"))
    return {str(e["cik"]).zfill(10) for e in frozen["entities"] if e.get("cik")}


def iter_archive(path: Path) -> Iterator[tuple[str, dict[str, Any] | None]]:
    """(CIK, payload) par membre ; un membre illisible rend `None`, jamais un saut muet."""
    if not path.is_file():
        raise ArchiveError(f"archive absente : {path}")
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise ArchiveError(f"pas un zip : {path}") from exc
    with zf:
        members = [(m, _MEMBER_RE.match(m)) for m in zf.namelist()]
        members = [(m, mt.group(1)) for m, mt in members if mt]
        if not members:
            raise ArchiveError(f"aucun membre CIK*.json : {path}")
        for name, cik in members:
            try:
                payload = json.loads(zf.read(name))
            except (ValueError, zipfile.BadZipFile, OSError):
                yield cik, None
                continue
            yield cik, payload if isinstance(payload, dict) else None


def _values(rows: dict[int, dict[str, Any]]) -> dict[int, float]:
    return {year: row["value"] for year, row in rows.items()}


def freeze_entity(facts: dict[str, Any]) -> dict[str, Any] | None:
    """Pour un émetteur : par candidat lisible, la série servie et la candidate.

    `None` si l'émetteur n'a pas de devise de présentation (protocole §3).
    """
    taxonomy, currency = xbrl_facts.profile(facts)
    if not currency:
        return None
    order = xbrl_facts.taxonomy_order(taxonomy)
    all_facts = (facts.get("facts") or {})
    out: dict[str, Any] = {}
    for cid, name, tax, tag in CANDIDATES:
        if tax not in order:
            continue
        concept = xbrl_facts.CONCEPTS[name]
        unit = xbrl_facts.unit_for(concept.kind, currency)
        cand, _ = xbrl_facts.series_for_tag(
            all_facts.get(tax) or {}, tag, concept.period_type, unit, tax, concept.kind)
        if not cand:
            continue
        served, _ = xbrl_facts.build_concept(facts, concept, currency, order)
        out[cid] = {
            "served": {str(r["year"]): r["value"] for r in served},
            "candidate": {str(y): v for y, v in sorted(_values(cand).items())},
        }
    return out


def freeze(entries: Iterable[tuple[str, dict[str, Any] | None]], motivating: set[str]) -> dict[str, Any]:
    counts: Counter[str] = Counter()
    unreadable: list[str] = []
    by_candidate: dict[str, list[dict[str, Any]]] = {c[0]: [] for c in CANDIDATES}
    for cik, facts in entries:
        counts["members"] += 1
        if facts is None:
            unreadable.append(cik)
            continue
        rec = freeze_entity(facts)
        if rec is None:
            counts["no_currency"] += 1
            continue
        counts["read"] += 1
        for cid, series in rec.items():
            by_candidate[cid].append({
                "cik": cik, "name": facts.get("entityName"),
                "motivating": cik in motivating, **series,
            })
    return {
        "protocol": "docs/phase0/chaines-bulk.md",
        "candidates": [{"id": c, "concept": n, "taxonomy": t, "tag": g} for c, n, t, g in CANDIDATES],
        "counts": dict(counts),
        "unreadable": unreadable,
        "entities": by_candidate,
    }


# ------------------------------------------------------------------ mesure


def gap(candidate: float, served: float) -> float:
    """Écart relatif ; `served = 0` : nul si le candidat l'est aussi, sinon infini."""
    if served == 0:
        return 0.0 if candidate == 0 else float("inf")
    return abs(candidate - served) / abs(served)


def is_exact(candidate: float, served: float) -> bool:
    return abs(candidate - served) < EXACT_ABS


def measure_candidate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Protocole §4, sur le panel neuf seulement."""
    pairs = exact = grey = 0
    overlap_entities = 0
    fills_tail = fills_other = fills_unverified = fills_bridge = 0
    stable_base = stable_kept = 0
    for row in rows:
        served = {int(y): v for y, v in row["served"].items()}
        cand = {int(y): v for y, v in row["candidate"].items()}
        common = sorted(set(served) & set(cand))
        flags = [is_exact(cand[y], served[y]) for y in common]
        pairs += len(common)
        exact += sum(flags)
        grey += sum(1 for y, f in zip(common, flags) if not f and gap(cand[y], served[y]) <= GREY_TOL)
        if common:
            overlap_entities += 1
        if len(common) >= 2 and flags[0]:
            stable_base += 1
            stable_kept += all(flags)
        last_served = max(served) if served else None
        filled = [y for y in cand if y not in served]
        for y in filled:
            if last_served is not None and y > last_served:
                fills_tail += 1
            else:
                fills_other += 1
        if not common:
            fills_unverified += len(filled)
        elif all(flags):
            fills_bridge += len(filled)
    fills = fills_tail + fills_other
    return {
        "entities_with_tag": len(rows),
        "overlap_entities": overlap_entities,
        "overlap_pairs": pairs,
        "exact_pairs": exact,
        "exact_share": round(exact / pairs, 4) if pairs else None,
        "grey_pairs": grey,
        "fills": fills,
        "fills_tail": fills_tail,
        "fills_other": fills_other,
        "fills_unverified": fills_unverified,
        "fills_unverified_share": round(fills_unverified / fills, 4) if fills else None,
        "stability_entities": stable_base,
        "stability_share": round(stable_kept / stable_base, 4) if stable_base else None,
        "fills_under_bridge": fills_bridge,
    }


def decide(stats: dict[str, Any]) -> str:
    """Protocole §5, dans l'ordre du tableau."""
    if stats["overlap_pairs"] < MIN_PAIRS or stats["overlap_entities"] < MIN_ENTITIES:
        return "insufficient"
    unverified = stats["fills_unverified_share"]
    if stats["exact_share"] >= APPEND_EXACT_SHARE and (unverified is None or unverified <= APPEND_MAX_UNVERIFIED_SHARE):
        return "append"
    if (stats["stability_entities"] >= BRIDGE_MIN_ENTITIES
            and stats["stability_share"] is not None
            and stats["stability_share"] >= BRIDGE_STABILITY):
        return "bridge"
    return "reject"


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    results = []
    for cand in frozen["candidates"]:
        rows = frozen["entities"].get(cand["id"], [])
        fresh = [r for r in rows if not r["motivating"]]
        stats = measure_candidate(fresh)
        results.append({**cand, **stats, "motivating_entities": len(rows) - len(fresh),
                        "verdict": decide(stats)})
    witness = next(r for r in results if r["id"] == WITNESS)
    witness_ok = witness["exact_share"] is not None and witness["exact_share"] < APPEND_EXACT_SHARE
    adopted = [r["id"] for r in results if r["verdict"] in ("append", "bridge")]
    if not witness_ok:
        verdict = "witness_failed"
    else:
        verdict = "some" if adopted else "none"
    return {
        "counts": frozen["counts"],
        "unreadable": len(frozen["unreadable"]),
        "candidates": results,
        "witness_ok": witness_ok,
        "adopted": adopted,
        "verdict": verdict,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--archive", type=Path, help="companyfacts.zip de la SEC, déjà téléchargé")
    ap.add_argument("--json", type=Path, default=OUT)
    ap.add_argument("--frozen", type=Path, default=FROZEN)
    args = ap.parse_args(argv)
    if args.archive:
        try:
            frozen = freeze(iter_archive(args.archive), motivating_ciks())
        except ArchiveError as exc:
            sys.stdout.write(f"{exc}\n".encode("ascii", "replace").decode("ascii"))
            return 3
        args.frozen.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        sys.stdout.write(f"fige : {frozen['counts'].get('read', 0)} emetteurs lus\n")
    if not args.frozen.exists():
        sys.stdout.write("aucun fichier fige : lancer d'abord --archive\n")
        return 3
    result = measure(json.loads(args.frozen.read_text(encoding="utf-8")))
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    verdicts = " ".join(f"{r['id']}={r['verdict']}" for r in result["candidates"])
    sys.stdout.write(f"verdict {result['verdict']} | {verdicts}\n")
    return 0 if result["verdict"] != "witness_failed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
