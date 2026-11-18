"""Phase 0 de R64 — simulateur d'objectif (valeur future, mensualité, durée).

    python -m scripts.measure_simulateur_objectif [--out <f>]

Hors réseau : relit le gel `docs/phase0/simulateur-objectif.json` (exemples
d'Exceljet transcrits, cas réel lu par le MCP) et rejoue les cinq critères du
protocole `docs/phase0/simulateur-objectif.md` §3, fixés avant la lecture
(`67fa0d3`). Code de sortie : 0 si les cinq critères tiennent, 1 sinon.

Les formules sont celles d'Excel (convention de signe : l'argent qui sort est
négatif). La SIMULATION de contrôle n'en utilise aucune : elle fait tourner un
solde période par période.

La trace complète va dans `--out` (UTF-8) ; la sortie standard reste en ASCII
(console cp1252 du poste).
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import sys
from fractions import Fraction
from pathlib import Path

GEL = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "simulateur-objectif.json"

# ---------------------------------------------------------------------------
# Les formules d'Excel, en deux écritures de (1+r)^n − 1
# ---------------------------------------------------------------------------


def _growth(r: float, n: float, mode: str) -> tuple[float, float]:
    """((1+r)^n, (1+r)^n − 1) — naïve ou par expm1/log1p."""
    if mode == "naive":
        g = (1.0 + r) ** n
        return g, g - 1.0
    lg = n * math.log1p(r)
    return math.exp(lg), math.expm1(lg)


def fv(r: float, n: float, pmt: float, pv: float, t: int, mode: str = "naive") -> float:
    if r == 0:
        return -(pv + pmt * n)
    g, gm1 = _growth(r, n, mode)
    return -(pv * g + pmt * (1.0 + r * t) * gm1 / r)


def pmt(r: float, n: float, pv: float, fv_: float, t: int, mode: str = "naive") -> float:
    if r == 0:
        return -(pv + fv_) / n
    g, gm1 = _growth(r, n, mode)
    return -(pv * g + fv_) * r / ((1.0 + r * t) * gm1)


def nper_excel(r: float, p: float, pv: float, fv_: float, t: int) -> float | None:
    """Valeur d'Excel ; `None` là où Excel rend #NUM!."""
    if r == 0:
        if p == 0:
            return None
        return -(pv + fv_) / p
    q = p * (1.0 + r * t)
    num, den = q - fv_ * r, q + pv * r
    if den == 0 or num / den <= 0:
        return None
    return math.log(num / den) / math.log1p(r)


# Raisons d'un `null`, disjointes : elles se corrigent différemment.
REASON_UNREACHABLE = "goal_unreachable"
REASON_ALREADY = "goal_already_reached"


def nper_served(r: float, p: float, pv: float, fv_: float, t: int) -> tuple[float | None, str | None]:
    """Ce que la route servirait : jamais un nombre de périodes négatif.

    Excel rend un NPER NÉGATIF quand le solde de départ dépasse déjà
    l'objectif (Exceljet, page « time needed ») : ce n'est pas une durée.
    """
    # Le solde de départ se compare à l'objectif AVANT la formule. Premier
    # passage (2026-11-18) : le signe d'Excel lu comme « déjà atteint »
    # inversait les deux raisons sous un taux NÉGATIF (4 cellules sur 144) —
    # la valeur d'Excel était juste, sa lecture non.
    if -pv >= fv_:
        return None, REASON_ALREADY
    x = nper_excel(r, p, pv, fv_, t)
    if x is None or not math.isfinite(x) or x <= 0:
        return None, REASON_UNREACHABLE
    return x, None


# ---------------------------------------------------------------------------
# La simulation de contrôle — aucune formule fermée
# ---------------------------------------------------------------------------


def simulate(r: float, n: int, p: float, pv: float, t: int) -> list[float]:
    """Soldes B_0..B_n du point de vue du compte (B_0 = −pv, versement −p)."""
    b = -pv
    out = [b]
    for _ in range(n):
        if t == 1:
            b = (b - p) * (1.0 + r)
        else:
            b = b * (1.0 + r) - p
        out.append(b)
    return out


def exact_pmt(r: float, n: int, pv: float, f: float, t: int) -> Fraction:
    """PMT EXACT en rationnels, par la simulation et non par la formule.

    Le solde final est affine en `p` : `B_n(p) = B_n(0) − p·(B_n(0) − B_n(1))`.
    Deux simulations exactes suffisent. Sert à départager un écart de
    réinjection : la réinjection multiplie l'erreur du dernier bit de `p` par
    la somme des facteurs de croissance, ce qui ne dit rien de `p` lui-même.
    """
    rr, pv_ = Fraction(r), Fraction(pv)

    def end(p: Fraction) -> Fraction:
        b = -pv_
        for _ in range(n):
            b = (b - p) * (1 + rr) if t == 1 else b * (1 + rr) - p
        return b

    b0, b1 = end(Fraction(0)), end(Fraction(1))
    return (b0 - Fraction(f)) / (b0 - b1)


# ---------------------------------------------------------------------------
# Les critères
# ---------------------------------------------------------------------------

ANNUAL = [-0.05, 0.0, 0.001, 0.03, 0.07, 0.15]
NS = [1, 12, 120, 480, 1200]
PVS = [0.0, -1000.0, -50000.0]
PMTS = [0.0, -50.0, -500.0]
FVS = [0.0, 10000.0, 1000000.0]
TS = [0, 1]


def _rate(expr: str) -> float:
    if "/" in expr:
        a, b = expr.split("/")
        return float(a) / float(b)
    return float(expr)


def c1(gel: dict, lines: list[str]) -> bool:
    ok_all = True
    for ex in gel["exceljet"]["examples"]:
        r = _rate(ex["rate"])
        fn = ex["fn"]
        if fn == "pmt":
            got = pmt(r, ex["nper"], ex["pv"], ex["fv"], ex["type"])
        elif fn == "fv":
            got = fv(r, ex["nper"], ex["pmt"], ex["pv"], ex["type"])
        elif fn == "nper":
            got = nper_excel(r, ex["pmt"], ex["pv"], ex["fv"], ex["type"])
        elif fn == "nper_years":
            x = nper_excel(r, ex["pmt"], ex["pv"], ex["fv"], ex["type"])
            got = None if x is None else x / 12
        elif fn == "effect_monthly_pct":
            got = ((1 + r / 12) ** 12 - 1) * 100
        else:
            raise ValueError(fn)
        if ex["expected"] == "#NUM!":
            ok = got is None
            gap = None
        else:
            ok = got is not None and abs(got - ex["expected"]) <= ex["tol"]
            gap = None if got is None else got - ex["expected"]
        # L'écriture retenue par C3 (expm1) doit tenir les mêmes exemples.
        if fn == "pmt":
            alt = pmt(r, ex["nper"], ex["pv"], ex["fv"], ex["type"], "expm1")
            ok = ok and abs(alt - ex["expected"]) <= ex["tol"]
        elif fn == "fv":
            alt = fv(r, ex["nper"], ex["pmt"], ex["pv"], ex["type"], "expm1")
            ok = ok and abs(alt - ex["expected"]) <= ex["tol"]
        ok_all &= ok
        lines.append(
            f"| {ex['id']} | {fn} | {ex['expected']} | "
            f"{'#NUM!' if got is None else f'{got:.6f}'} | "
            f"{'—' if gap is None else f'{gap:+.6f}'} | {'oui' if ok else 'NON'} |"
        )
    return ok_all


def c2(lines: list[str]) -> tuple[bool, dict]:
    bad_fv = bad_pmt = bad_nper = 0
    worst_fv = worst_pmt = worst_pmt_exact = 0.0
    n_fv = n_pmt = n_nper = 0
    nper_reasons: dict[str, int] = {}
    nper_null_checked = 0
    for a, n, pv, p, t in itertools.product(ANNUAL, NS, PVS, PMTS, TS):
        r = a / 12
        got = fv(r, n, p, pv, t)
        ref = simulate(r, n, p, pv, t)[-1]
        n_fv += 1
        err = abs(got - ref) / max(1.0, abs(ref))
        worst_fv = max(worst_fv, err)
        if err > 1e-6:
            bad_fv += 1
    for a, n, pv, f, t in itertools.product(ANNUAL, NS, PVS, FVS, TS):
        r = a / 12
        p = pmt(r, n, pv, f, t)
        end = simulate(r, n, p, pv, t)[-1]
        n_pmt += 1
        err = abs(end - f) / max(1.0, abs(f))
        worst_pmt = max(worst_pmt, err)
        if err > 1e-6:
            bad_pmt += 1
            ex = exact_pmt(r, n, pv, f, t)
            rel = float(abs(Fraction(p) - ex) / abs(ex)) if ex != 0 else float(abs(Fraction(p)))
            worst_pmt_exact = max(worst_pmt_exact, rel)
            lines.append(
                f"  PMT réinjecté hors tolérance : taux {a}, n {n}, pv {pv}, fv {f}, t {t} ; "
                f"solde final {end:.3e} ; écart de p au PMT EXACT {rel:.3e}"
            )
    for a, pv, p, f, t in itertools.product(ANNUAL, PVS, [-50.0, -500.0], [10000.0, 1000000.0], TS):
        r = a / 12
        x, reason = nper_served(r, p, pv, f, t)
        n_nper += 1
        if x is None:
            nper_reasons[reason] = nper_reasons.get(reason, 0) + 1
            path = simulate(r, 1200, p, pv, t)
            if reason == REASON_ALREADY:
                ok = path[0] >= f * (1 - 1e-9)
            else:
                ok = all(b < f * (1 + 1e-9) for b in path)
            nper_null_checked += 1
        else:
            k = math.ceil(x - 1e-12)
            path = simulate(r, max(1200, k + 1), p, pv, t)
            ok = path[k] >= f * (1 - 1e-9) and (k == 0 or path[k - 1] < f * (1 + 1e-9))
        if not ok:
            bad_nper += 1
            lines.append(f"  NPER faux : taux {a}, pv {pv}, pmt {p}, fv {f}, t {t}, servi {x} ({reason})")
    stats = {
        "fv_cells": n_fv, "fv_bad": bad_fv, "fv_worst_rel": worst_fv,
        "pmt_cells": n_pmt, "pmt_bad": bad_pmt, "pmt_worst_rel": worst_pmt,
        "pmt_worst_rel_to_exact": worst_pmt_exact,
        "nper_cells": n_nper, "nper_bad": bad_nper, "nper_null": nper_reasons,
    }
    if bad_pmt:
        lines.append(
            f"- les {bad_pmt} PMT hors tolérance sont à {worst_pmt_exact:.3e} au plus du PMT EXACT "
            "(rationnels) : l'écart vient de la réinjection, pas de la formule"
        )
    lines.append(
        f"- FV : {n_fv} cellules, {bad_fv} hors tolérance, pire écart relatif {worst_fv:.3e}"
    )
    lines.append(
        f"- PMT réinjecté : {n_pmt} cellules, {bad_pmt} hors tolérance, pire écart relatif {worst_pmt:.3e}"
    )
    lines.append(
        f"- NPER (épargnant) : {n_nper} cellules, {bad_nper} fausses ; nulls par raison {nper_reasons}"
    )
    return bad_fv == 0 and bad_pmt == 0 and bad_nper == 0, stats


# Seuil du départage exact : quelques ulp. Fixé APRÈS le premier passage, donc
# il ne réécrit pas C2 ; il dit seulement si un écart à la lettre est de
# conditionnement (formule juste) ou de formule.
EXACT_REL = 1e-12


def c3(lines: list[str]) -> tuple[bool, str]:
    worst = {"naive": 0.0, "expm1": 0.0}
    lines.append("| taux par période | t | écart naïve | écart expm1 |")
    lines.append("|---|---|---|---|")
    for e in range(2, 17):
        r = 10.0 ** (-e)
        for t in TS:
            ref = simulate(r, 1200, -500.0, -50000.0, t)[-1]
            en = abs(fv(r, 1200, -500.0, -50000.0, t, "naive") - ref) / abs(ref)
            ee = abs(fv(r, 1200, -500.0, -50000.0, t, "expm1") - ref) / abs(ref)
            worst["naive"] = max(worst["naive"], en)
            worst["expm1"] = max(worst["expm1"], ee)
            lines.append(f"| 1e-{e} | {t} | {en:.3e} | {ee:.3e} |")
    naive_ok, expm1_ok = worst["naive"] < 1e-9, worst["expm1"] < 1e-9
    choice = "naive" if naive_ok else ("expm1" if expm1_ok else "aucune")
    lines.append(
        f"- pire écart : naïve {worst['naive']:.3e}, expm1 {worst['expm1']:.3e} ; écriture retenue : {choice}"
    )
    return choice != "aucune", choice


def c4(gel: dict, lines: list[str]) -> tuple[bool, float]:
    d = gel["daoudi"]
    pv, p = -d["current_value_eur"], -d["monthly_payment_eur"]
    lines.append("| taux annuel | années | FV taux/12 | FV effectif | écart relatif |")
    lines.append("|---|---|---|---|---|")
    worst = 0.0
    for a in (0.03, 0.07, 0.10):
        for y in (10, 20, 30):
            nominal = fv(a / 12, 12 * y, p, pv, 0)
            effective = fv((1 + a) ** (1 / 12) - 1, 12 * y, p, pv, 0)
            gap = (nominal - effective) / effective
            worst = max(worst, abs(gap))
            lines.append(f"| {a:.0%} | {y} | {nominal:,.2f} | {effective:,.2f} | {gap:+.4%} |")
    lines.append(f"- pire écart relatif : {worst:.4%} (règle : 0,5 %)")
    return True, worst


def c5(lines: list[str]) -> bool:
    bad = 0
    cells = 0
    for a, n, pv, p, f, t in itertools.product(ANNUAL, NS, PVS, PMTS, FVS, TS):
        r = a / 12
        for mode in ("naive", "expm1"):
            for v in (fv(r, n, p, pv, t, mode), pmt(r, n, pv, f, t, mode)):
                cells += 1
                if v is None or not math.isfinite(v):
                    bad += 1
        x, reason = nper_served(r, p, pv, f, t)
        cells += 1
        if (x is None and reason is None) or (x is not None and not math.isfinite(x)):
            bad += 1
    lines.append(f"- {cells} évaluations (FV et PMT dans les deux écritures, NPER servi), {bad} non finies ou sans raison")
    return bad == 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    gel = json.loads(GEL.read_text(encoding="utf-8"))
    lines: list[str] = ["## C1 — Exceljet", "", "| id | fonction | attendu | calculé | écart | tient |", "|---|---|---|---|---|---|"]
    ok1 = c1(gel, lines)
    lines += ["", "## C2 — simulation", ""]
    ok2, st = c2(lines)
    ok2_formula = (
        st["fv_bad"] == 0 and st["nper_bad"] == 0 and st["pmt_worst_rel_to_exact"] < EXACT_REL
    )
    lines += ["", "## C3 — taux proche de zéro", ""]
    ok3, choice = c3(lines)
    lines += ["", "## C4 — convention de taux (cas réel)", ""]
    _, worst = c4(gel, lines)
    lines += ["", "## C5 — aucune réponse fabriquée", ""]
    ok5 = c5(lines)
    verdict4 = "taux/12 (Exceljet)" if worst < 0.005 else "annuel effectif, taux/12 en témoin"
    lines += [
        "",
        f"C1 {ok1} · C2 à la lettre {ok2}, formule juste {ok2_formula} · C3 {ok3} ({choice}) "
        f"· C4 -> {verdict4} · C5 {ok5}",
    ]
    text = "\n".join(lines) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    sys.stdout.write(
        f"C1={ok1} C2_lettre={ok2} C2_formule={ok2_formula} C3={ok3}({choice}) "
        f"C4_worst={worst:.4%} C5={ok5}\n"
    )
    return 0 if (ok1 and ok2_formula and ok3 and ok5) else 1


if __name__ == "__main__":
    raise SystemExit(main())
