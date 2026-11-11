"""Phase 0 du lot 11c-2b — la reconstruction pence tranche-t-elle comme la source ?

    python -m scripts.measure_comite_pence

Le comité tranche un rendement total par le RAPPORT de deux clôtures de la
série `1day` (`committee_resolution.resolve_total_return`). Sur une ligne
cotée en sous-unité (GBp, ZAc, ILA), cette série n'est pas celle de la source :
elle est RECONSTRUITE depuis `Close` et `Dividends`
(`total_return.rebuild_adjusted_records`). La garde de 11c-2a la refusait tant
que deux propriétés n'étaient pas vérifiées sur elle :

1. `fenetre`   — le rapport ne dépend pas de la FENÊTRE lue. Le facteur d'une
                 séance est le produit des coupons POSTÉRIEURS : une fenêtre
                 qui commence plus tôt ajoute des coupons ANTÉRIEURS, qui ne
                 touchent aucune des deux séances. Mesuré sur les points servis
                 par le MCP, `6mo` contre `1y` (le second porte un coupon de
                 plus, le 2026-03-05).
2. `futur`     — le rapport ne dépend pas du JOUR de la relecture. Un coupon
                 détaché APRÈS la séance de fin multiplie les deux clôtures par
                 le même facteur. Simulé sur la vraie fonction, à valeur connue.
3. `unite`     — le coupon est appliqué en pence sur une clôture en pence, et
                 non cent fois trop faiblement (le défaut de la source). Lu sur
                 la séance qui précède le détachement : la clôture brute qui en
                 sort doit être un cours, pas un nombre à six décimales.

Données figées : `docs/phase0/comite-pence.json` (la session ne joint pas
l'API de production, doctrine). Aucun appel réseau.

Codes de sortie : 0 les trois tiennent, 2 l'une est fausse, 1 le reste.
"""

from __future__ import annotations

import json
import math
import sys
from datetime import date
from pathlib import Path

from app.services.total_return import total_return_levels

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs" / "phase0" / "comite-pence.json"

BASE = date(2026, 7, 15)
END = date(2026, 10, 15)


def _closes(window: dict) -> dict[date, float]:
    return {date.fromisoformat(d): float(c) for d, c in window["clotures"].items()}


def main() -> int:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    six, one = (_closes(data["fenetres"][k]) for k in ("6mo", "1y"))
    ok = True

    # 1. fenêtre : les mêmes séances portent les mêmes niveaux, au bit près.
    common = sorted(set(six) & set(one))
    differ = [d for d in common if six[d] != one[d]]
    ratio6 = six[END] / six[BASE] - 1.0
    ratio1 = one[END] / one[BASE] - 1.0
    print(f"[fenetre] {len(common)} seances communes, {len(differ)} differentes")
    print(f"[fenetre] rendement total {BASE} -> {END} : 6mo {ratio6 * 100:.6f} %, "
          f"1y {ratio1 * 100:.6f} %")
    ok &= not differ and ratio6 == ratio1

    # 2. futur : un coupon fictif APRÈS la fin ne déplace pas le rapport.
    raw = {BASE: 6866.0, date(2026, 8, 12): 7525.0, date(2026, 8, 13): 7166.0,
           END: 6776.0, date(2026, 11, 9): 6416.0}
    known = {date(2026, 8, 13): 156.6618}
    before = total_return_levels(raw, known)
    after = total_return_levels(raw, {**known, date(2026, 11, 9): 200.0})
    r_before = before[END] / before[BASE]
    r_after = after[END] / after[BASE]
    print(f"[futur] rapport avant {r_before:.12f}, apres coupon fictif {r_after:.12f}")
    ok &= math.isclose(r_before, r_after, rel_tol=0.0, abs_tol=1e-12)

    # 3. unité : la clôture servie la veille du détachement vaut brut − coupon.
    served = one[date(2026, 8, 12)]
    coupon = data["fenetres"]["1y"]["dividendes"]["2026-08-13"]
    implied_raw = served + coupon  # c × (1 − d/c) = c − d
    wrong_raw = served / (1.0 - coupon / 100.0 / (served + coupon))  # coupon /100
    print(f"[unite] cloture brute impliquee {implied_raw:.4f} p "
          f"(coupon en pence) ; avec le defaut source elle vaudrait {wrong_raw:.4f}")
    ok &= math.isclose(implied_raw, round(implied_raw), abs_tol=1e-6)

    print("verdict :", "les trois tiennent" if ok else "AU MOINS UNE PROPRIETE EST FAUSSE")
    return 0 if ok else 2


if __name__ == "__main__":  # pragma: no cover
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        print(f"mesure en echec : {e}")
        sys.exit(1)
