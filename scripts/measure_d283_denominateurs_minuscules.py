"""D283 - les denominateurs minuscules de `shares_change_pct`.

Rejouable. Lit la SEC par `SEC_LIMITER` (deux cadres seulement : le nombre
d'actions de cloture de l'exercice et celui du precedent) et la table
`universe` en SELECT seul, puis fait tourner le calcul SERVI sur ces donnees
reelles : on ne compare pas une regle a une idee de la regle.

    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe \
        -m scripts.measure_d283_denominateurs_minuscules
"""

from __future__ import annotations

import asyncio
import sys

ANNEE = 2024
# Les quatre premieres sont celles de D278, reprises telles quelles pour que
# les deux mesures se comparent.
REFERENCES = (-50.0, -10.0, 0.0, 1.0, 5.0, 10.0, 25.0, 50.0, 100.0)
MINIMUM_SECTEUR = 20  # le seuil DEJA servi par `sector_comparison`


async def cadres(annee: int):
    from app import config
    from app.cache import Cache
    from app.services.edgar import EDGARService
    from app.services import relative_value, sec_frames

    cache = Cache()
    edgar = EDGARService(config.SEC_EDGAR_USER_AGENT, cache)
    try:
        maintenant, a1 = await relative_value._coalesced_frame(
            edgar, "shares_outstanding_end", "shares", sec_frames.instant_period(annee)
        )
        avant, a2 = await relative_value._coalesced_frame(
            edgar, "shares_outstanding_end", "shares",
            sec_frames.instant_period(annee - 1),
        )
        cik_to_ticker = await relative_value._cik_to_ticker(edgar)
    finally:
        await edgar.close()
    return maintenant, avant, cik_to_ticker, a1 + a2


async def secteurs(symboles):
    from sqlalchemy import select
    from app.db.database import AsyncSessionLocal
    from app.models.universe import Universe

    if AsyncSessionLocal is None:
        print("  DATABASE_URL absente : pas de decoupage sectoriel", file=sys.stderr)
        return {}
    async with AsyncSessionLocal() as session:
        lignes = (
            await session.execute(
                select(Universe.symbol, Universe.sector).where(
                    Universe.symbol.in_(sorted(symboles)),
                    Universe.sector.isnot(None),
                )
            )
        ).all()
    return {s: sec for s, sec in lignes}


def main() -> None:
    from app.services.relative_valuation import (
        SMALL_DENOMINATOR_SHARES, _quantile, percentile_of,
    )

    maintenant, avant, cik_to_ticker, appels = asyncio.run(cadres(ANNEE))
    print(f"=== Cadre {ANNEE} : {appels} appels SEC, "
          f"{len(maintenant)} emetteurs a t, {len(avant)} a t-1 ===")

    # La variation SERVIE, formule de `_ratios_by_cik`, recopiee nulle part
    # ailleurs que dans cette mesure.
    variation: dict[int, float] = {}
    petit: set[int] = set()
    for cik, now in maintenant.items():
        before = avant.get(cik)
        if before is None or before <= 0:
            continue
        variation[cik] = 100.0 * (now - before) / before
        if before < SMALL_DENOMINATOR_SHARES:
            petit.add(cik)
    print(f"population servie : {len(variation)} emetteurs, "
          f"dont {len(petit)} a moins d'un million d'actions a t-1 "
          f"({100.0 * len(petit) / len(variation):.2f} %)")

    besoin = {cik_to_ticker[c] for c in variation if c in cik_to_ticker}
    par_symbole = asyncio.run(secteurs(besoin))

    entiere: dict[str, list[float]] = {}
    restreinte: dict[str, list[float]] = {}
    for cik, v in variation.items():
        t = cik_to_ticker.get(cik)
        s = par_symbole.get(t) if t else None
        if s is None:
            continue
        entiere.setdefault(s, []).append(v)
        if cik not in petit:
            restreinte.setdefault(s, []).append(v)
    for d in (entiere, restreinte):
        for vals in d.values():
            vals.sort()

    print(f"\n=== {len(entiere)} secteurs, "
          f"{sum(len(v) for v in entiere.values())} emetteurs sectorises ===")

    # --- C2 : la servabilite ---
    print("\n--- C2 : combien de secteurs gardent vingt emetteurs ? ---")
    print(f"{'secteur':34}{'entiere':>9}{'restreinte':>12}{'perdus':>8}  servable")
    servables = 0
    for s in sorted(entiere, key=lambda k: -len(entiere[k])):
        n, r = len(entiere[s]), len(restreinte.get(s, []))
        ok = r >= MINIMUM_SECTEUR
        servables += ok and n >= MINIMUM_SECTEUR
        print(f"{s[:33]:34}{n:>9}{r:>12}{n - r:>8}  {'oui' if ok else 'NON'}")
    assez = sum(1 for s in entiere if len(entiere[s]) >= MINIMUM_SECTEUR)
    print(f"\nsecteurs d'au moins {MINIMUM_SECTEUR} emetteurs : {assez}")
    print(f"dont la population restreinte en garde {MINIMUM_SECTEUR} : {servables}")
    print(f"C2 ({servables} >= 8 ?) : {'TIENT' if servables >= 8 else 'TOMBE'}")

    # --- C1 : l'ampleur ---
    print("\n--- C1 : ecart de percentile par secteur et par variation ---")
    entete = f"{'secteur':30}" + "".join(f"{r:>+8.0f}%" for r in REFERENCES)
    print(entete)
    pire = 0.0
    pire_ou = ""
    for s in sorted(entiere, key=lambda k: -len(entiere[k])):
        if len(entiere[s]) < MINIMUM_SECTEUR or len(restreinte.get(s, [])) < MINIMUM_SECTEUR:
            continue
        ligne = f"{s[:29]:30}"
        for r in REFERENCES:
            a = percentile_of(entiere[s], r)
            b = percentile_of(restreinte[s], r)
            e = b - a
            ligne += f"{e:>+9.2f}"
            if abs(e) > abs(pire):
                pire, pire_ou = e, f"{s} a {r:+.0f} %"
        print(ligne)
    print(f"\necart le plus fort : {pire:+.2f} point ({pire_ou})")
    print(f"C1 (|{pire:.2f}| > 5,0 ?) : {'TIENT' if abs(pire) > 5.0 else 'TOMBE'}")

    # --- C3 : la contagion aux quartiles ---
    print("\n--- C3 : quartiles et mediane, des deux cotes ---")
    print(f"{'secteur':30}{'q1':>10}{'q1 r':>10}{'med':>10}{'med r':>10}"
          f"{'q3':>10}{'q3 r':>10}{'d med':>9}")
    pire_med = 0.0
    pire_med_ou = ""
    for s in sorted(entiere, key=lambda k: -len(entiere[k])):
        if len(entiere[s]) < MINIMUM_SECTEUR or len(restreinte.get(s, [])) < MINIMUM_SECTEUR:
            continue
        a, b = entiere[s], restreinte[s]
        m1, m2 = _quantile(a, 0.5), _quantile(b, 0.5)
        d = (m2 or 0.0) - (m1 or 0.0)
        if abs(d) > abs(pire_med):
            pire_med, pire_med_ou = d, s
        print(f"{s[:29]:30}{_quantile(a, 0.25):>10.2f}{_quantile(b, 0.25):>10.2f}"
              f"{m1:>10.2f}{m2:>10.2f}{_quantile(a, 0.75):>10.2f}"
              f"{_quantile(b, 0.75):>10.2f}{d:>+9.2f}")
    print(f"\nmediane : ecart le plus fort {pire_med:+.2f} point ({pire_med_ou})")
    print(f"C3 (|{pire_med:.2f}| > 2,0 ?) : "
          f"{'TIENT (les quartiles sont concernes)' if abs(pire_med) > 2.0 else 'TOMBE'}")

    # --- la population entiere, hors secteur, pour recouper D278 ---
    print("\n--- Recoupement D278 : la distribution servie, toutes societes ---")
    tout = sorted(variation.values())
    gros = sorted(v for c, v in variation.items() if c not in petit)
    for nom, serie in (("entiere", tout), ("restreinte", gros)):
        print(f"{nom:12} n={len(serie):>5}  p1={_quantile(serie, 0.01):>12.2f}"
              f"  p5={_quantile(serie, 0.05):>10.2f}"
              f"  med={_quantile(serie, 0.5):>8.2f}"
              f"  p95={_quantile(serie, 0.95):>10.2f}"
              f"  p99={_quantile(serie, 0.99):>12.2f}  max={serie[-1]:>16.2f}")


if __name__ == "__main__":
    main()
