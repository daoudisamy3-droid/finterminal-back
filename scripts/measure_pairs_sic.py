"""Phase 0 de D30-0 — resserrer les pairs par le code SIC.

Protocole : `docs/phase0/pairs-sic.md` (commité avant ce script et avant la
lecture). Les effectifs viennent du MCP (`ticker_peers`, `screener`,
`ticker_relative_valuation`), transcrits dans `pairs-sic-gel.json` : l'API de
production n'est pas joignable d'un script. Ce script ne fait que relire le gel :

    python -m scripts.measure_pairs_sic

Sans gel, il sort en 3 sans rien écrire.

Chaque effectif du gel compte le sujet lui-même quand il est dans le pool ; le
nombre de PAIRS est donc l'effectif moins un pour les pools qui le contiennent
(I, I∩S4, S4, S3 et F48 contiennent tous le sujet : même industrie, même code,
même groupe, même industrie FF48, et sa capitalisation est dans sa bande).
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Any

from app.services.relative_valuation import peer_comparison

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "pairs-sic-gel.json"
OUT = DOCS / "pairs-sic.json"

#: Protocole §4.
K1_MAX_MEDIAN_SHARE = 0.50
MIN_PEERS = 3
K4_MIN_WITH_SIC = 10


def _s3_count(subject: dict[str, Any]) -> int:
    """Effectif du groupe à 3 chiffres, lu code par code.

    Un code non lu n'est pas compté comme zéro : la borne haute du gel
    (l'industrie FF48 qui contient le groupe entier) est retenue à la place
    quand elle existe, et `s3_exact` le dit.
    """
    return sum(subject["s3_codes"].values())


def _subject_row(subject: dict[str, Any]) -> dict[str, Any]:
    counts = subject["comptes"]
    peers = {k: v - 1 for k, v in counts.items()}
    s3_low = _s3_count(subject) - 1
    s3_exact = not subject.get("s3_non_lus")
    s3_high = s3_low if s3_exact else subject["s3_borne_haute"] - 1
    i_peers = peers["I"]
    share = peers["I_S4"] / i_peers if i_peers > 0 else None
    # La cascade de §4 : S4 si au moins trois pairs, sinon S3, sinon I. F48
    # n'y entre que si K3 le garde — décidé plus bas, sur le panel entier.
    return {
        "symbol": subject["symbol"],
        "sic": subject["sic"],
        "ff48": subject["ff48"],
        "industry": subject["industry"],
        "peers_I": i_peers,
        "peers_I_S4": peers["I_S4"],
        "peers_S4": peers["S4"],
        "peers_S3": s3_low if s3_exact else [s3_low, s3_high],
        "peers_F48": peers["F48"],
        "dedup_check_I": {"screener": i_peers, "ticker_peers": subject["candidates_within_band"]},
        "share_I_sharing_S4": share,
        "s3_le_I": s3_high <= i_peers,
        "f48_le_I": peers["F48"] <= i_peers,
        "_s3_low": s3_low,
    }


def _cascade(row: dict[str, Any], levels: list[str]) -> str:
    for level in levels:
        if level == "sic4" and row["peers_S4"] >= MIN_PEERS:
            return "sic4"
        if level == "sic3" and row["_s3_low"] >= MIN_PEERS:
            return "sic3"
        if level == "ff48" and row["peers_F48"] >= MIN_PEERS:
            return "ff48"
    return "industry"


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    sized = [s for s in frozen["sujets"] if s.get("cap") is not None]
    unsized = [s["symbol"] for s in frozen["sujets"] if s.get("cap") is None]
    rows = [_subject_row(s) for s in sized]
    n = len(rows)

    shares = [r["share_I_sharing_S4"] for r in rows if r["share_I_sharing_S4"] is not None]
    k1_median = statistics.median(shares)
    k2 = sum(r["peers_S4"] >= MIN_PEERS for r in rows)
    k3_s3 = sum(r["s3_le_I"] for r in rows)
    k3_f48 = sum(r["f48_le_I"] for r in rows)
    with_sic = sum(s.get("sic") is not None for s in frozen["sujets"])

    k1 = k1_median < K1_MAX_MEDIAN_SHARE
    k2_pass = k2 * 2 >= n
    keep_s3 = k3_s3 * 2 >= n
    keep_f48 = k3_f48 * 2 >= n
    levels = ["sic4"] + (["sic3"] if keep_s3 else []) + (["ff48"] if keep_f48 else [])
    if not k2_pass:
        levels = levels[1:]
    for r in rows:
        r["cascade_level"] = _cascade(r, levels)
        del r["_s3_low"]

    eog = frozen["releve_eog"]
    s4 = peer_comparison(eog["cible"], eog["pairs_s4"])
    releve = {
        name: {
            "prime_servie_pct": eog["primes_servies"][name],
            "prime_s4_pct": block["premium_pct"],
            "mediane_s4": block["peer_median"],
            "pairs_s4_utilises": len(block["peers_used"]),
        }
        for name, block in s4.items()
    }

    return {
        "lu_le": frozen["lu_le"],
        "n_sujets_avec_taille": n,
        "sujets_sans_taille": unsized,
        "sujets": rows,
        "K1": {"mediane_part_I_partageant_S4": k1_median, "seuil": f"< {K1_MAX_MEDIAN_SHARE}", "passe": k1,
               "parts": {r["symbol"]: r["share_I_sharing_S4"] for r in rows}},
        "K2": {"sujets_S4_au_moins_3": k2, "sur": n, "passe": k2_pass},
        "K3": {"S3_le_I": k3_s3, "F48_le_I": k3_f48, "sur": n, "garde_S3": keep_s3, "garde_F48": keep_f48},
        "K4": {"sujets_avec_sic_lu": with_sic, "sur": len(frozen["sujets"]), "seuil": K4_MIN_WITH_SIC,
               "passe": with_sic >= K4_MIN_WITH_SIC,
               "note": "le SIC des six sujets sans capitalisation n'a pas ete lu : la cascade ne s'y applique pas (ordre historique)"},
        "cascade": levels + ["industry"],
        "fin_de_cascade": {lvl: sum(r["cascade_level"] == lvl for r in rows) for lvl in ["sic4", "sic3", "ff48", "industry"]},
        "releve_eog_primes": releve,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", type=Path, default=OUT)
    args = parser.parse_args(argv)
    if not FROZEN.exists():
        sys.stdout.write("gel absent : rien a mesurer\n")
        return 3
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    result = measure(frozen)
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(
        "K1 mediane {:.3f} passe={} | K2 {}/{} | K3 S3 {} F48 {} | cascade {} | fin {}\n".format(
            result["K1"]["mediane_part_I_partageant_S4"], result["K1"]["passe"],
            result["K2"]["sujets_S4_au_moins_3"], result["K2"]["sur"],
            result["K3"]["S3_le_I"], result["K3"]["F48_le_I"],
            "-".join(result["cascade"]), result["fin_de_cascade"],
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
