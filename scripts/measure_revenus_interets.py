"""D237 : le chiffre d'affaires des emetteurs a interets, servi sous le mauvais tag.

    python -m scripts.measure_revenus_interets --fetch   # fige le panel (reseau SEC)
    python -m scripts.measure_revenus_interets           # relit le gel

Symptome releve a D236-2 le 2026-12-20 : le chemin SEC sert a `AXP` 41,3 Md$
en 2025 sous `RevenueFromContractWithCustomerExcludingAssessedTax`, quand
l'emetteur publie 72,2 Md$ de revenus nets d'interets. La chaine de
`CONCEPTS["revenues"]` porte `RevenuesNetOfInterestExpense` EN DERNIER, donc
le tag des contrats clients gagne alors qu'il ne couvre pas les interets.

Lecture par le chemin du depot (`EDGARService.get_company_facts`), donc par
`SEC_LIMITER`. Aucun `httpx.get` direct vers sec.gov.
"""
import argparse
import os
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

OUT = ROOT / "docs" / "phase0" / "revenus-interets.json"
BRUT = ROOT / "docs" / "phase0" / "revenus-interets-brut.json"

# --------------------------------------------------------------------------
# CRITERES, ECRITS AVANT TOUTE LECTURE
# --------------------------------------------------------------------------
# Le seuil vient de la ligne de file : « depasse de plus de 10 % le tag retenu ».
SEUIL = 0.10

# Temoin : un emetteur non financier DOIT sortir `aligne`. S'il sort en ecart,
# la sonde est fausse et AUCUNE conclusion n'est tiree du panel.
TEMOIN = "XOM"

# Verdicts possibles, fixes d'avance :
#   aligne          -- aucun tag alternatif, ou ecart <= 10 %
#   ecart_nir       -- `RevenuesNetOfInterestExpense` depasse de plus de 10 %
#   ecart_revenues  -- `Revenues` depasse de plus de 10 % (ne DEVRAIT pas arriver :
#                      `Revenues` est en TETE de chaine ; si cela arrive, c'est la
#                      chaine elle-meme qui est cassee, et c'est un constat a part)
#   non_mesurable   -- aucun exercice servi pour `revenues`
VERDICTS = ("aligne", "ecart_nir", "ecart_revenues", "non_mesurable")

# La regle candidate n'est PAS « les banques prennent tel tag » : aucune regle
# publiee ne le dit, et la ligne de file l'interdit explicitement. Elle est
# arithmetique et se verifie sur le panel : `RevenuesNetOfInterestExpense` est,
# par definition us-gaap, le total des revenus NET des charges d'interets, donc
# un SUR-ENSEMBLE du revenu des contrats clients chez un emetteur a interets.
# Le reordonnancement n'est justifie que si, PARTOUT ou les deux tags existent,
# NIR >= contrats -- sans une seule exception. Une exception suffit a refuser.
#
# Et il ne sera retenu que si AUCUN non-financier du panel ne change de valeur.

EMETTEURS_A_INTERETS = [
    "AXP",   # American Express -- le cas releve
    "COF",   # Capital One
    "DFS",   # Discover
    "SYF",   # Synchrony
    "ALLY",  # Ally
    "BFH",   # Bread Financial
    "SOFI",  # SoFi
    "JPM", "BAC", "C", "WFC", "GS", "MS",
]
NON_FINANCIERS = ["XOM", "AAPL", "KO", "MSFT", "CAT"]
PANEL = EMETTEURS_A_INTERETS + NON_FINANCIERS

CONTRATS = (
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
)
NIR = "RevenuesNetOfInterestExpense"


async def _fetch(symbols: list[str]) -> dict:
    from app.cache import Cache
    from app.services.edgar import EDGARService

    cache = Cache()
    service = EDGARService(os.environ["SEC_EDGAR_USER_AGENT"], cache)
    out: dict = {}
    try:
        for symbol in symbols:
            try:
                facts = await service.get_company_facts(symbol)
                # TROISIEME PORTE DU SERVICE, que ma premiere sonde sautait,
                # et qui a fait echouer mon propre temoin : quand le CIK de la
                # table ne publie aucun compte, le service cherche le CIK
                # DECLARANT (docstring de get_fundamentals_long, gate 3).
                # `XOM` pointe sur une holding de 2115436 sans aucun 10-K ;
                # le vrai Exxon est 34088 et sert 17 exercices. Court-circuiter
                # la resolution, c'est mesurer un AUTRE emetteur.
                if not _points(facts):
                    res = await service.resolve_reporting_cik(symbol, facts)
                    if res and res.get("cik"):
                        facts = await service.get_company_facts_by_cik(res["cik"])
                        print(f"  {symbol}: CIK substitue -> {res['cik']}", flush=True)
            except Exception as e:  # noqa: BLE001
                out[symbol] = {"erreur": f"{type(e).__name__}: {e}"}
                print(f"  {symbol}: erreur {type(e).__name__}", flush=True)
                continue
            out[symbol] = _trim(facts)
            print(f"  {symbol}: lu", flush=True)
    finally:
        await service.close()
    return out


def _points(facts: dict) -> int:
    """Combien d'exercices ANNUELS la chaine des revenus rend sur ces faits.

    La gate 3 du service ne regarde pas si le TAG existe : elle regarde si le
    parse rend une serie. `XOM` porte bien `Revenues`, avec 8 faits TOUS en
    10-Q -- le tag est la, la serie annuelle est vide.
    """
    from app.services.xbrl_facts import CONCEPTS, build_concept

    serie, _ = build_concept(
        {"facts": {"us-gaap": _trim(facts)["us-gaap"]}}, CONCEPTS["revenues"], "USD")
    return len(serie)


def _trim(facts: dict) -> dict:
    """Ne garde que les tags de revenus : une archive entiere pese jusqu'a 7,5 Mo."""
    gaap = (facts or {}).get("facts", {}).get("us-gaap", {})
    garde = ("Revenues", "SalesRevenueNet", "OperatingRevenue", NIR, *CONTRATS)
    return {
        "entityName": (facts or {}).get("entityName"),
        "cik": (facts or {}).get("cik"),
        "us-gaap": {t: gaap[t] for t in garde if t in gaap},
    }


def juger(brut: dict) -> dict:
    """Applique les criteres figes plus haut. Ne lit RIEN au reseau."""
    from dataclasses import replace
    from app.services.xbrl_facts import CONCEPTS, build_concept, series_for_tag

    avant = replace(CONCEPTS["revenues"], usgaap=(
        "Revenues", "SalesRevenueNet", "OperatingRevenue", *CONTRATS, NIR))
    apres = replace(CONCEPTS["revenues"], usgaap=(
        "Revenues", "SalesRevenueNet", "OperatingRevenue", NIR, *CONTRATS))

    verdicts: dict[str, str] = {}
    coex = exceptions = points = changent = 0
    detail: list[dict] = []

    for sym, f in brut.items():
        if "erreur" in f:
            verdicts[sym] = f"erreur : {f['erreur']}"
            continue
        gaap = f["us-gaap"]
        facts = {"facts": {"us-gaap": gaap}}

        # 1. le verdict du dernier exercice, sous la chaine D'AVANT
        serie, _ = build_concept(facts, avant, "USD")
        if not serie:
            verdicts[sym] = "non_mesurable"
        else:
            d = max(serie, key=lambda p: p["year"])
            nirs, _ = series_for_tag(gaap, NIR, avant.period_type, "USD",
                                     kind=avant.kind)
            nir = (nirs.get(d["year"]) or {}).get("value")
            if nir is None:
                verdicts[sym] = "aligne"
            else:
                ecart = (nir - d["value"]) / abs(d["value"]) if d["value"] else 0.0
                verdicts[sym] = ("ecart_nir" if ecart > SEUIL else "aligne")
                detail.append({"symbole": sym, "exercice": d["year"],
                               "tag_retenu": d["tag_used"], "retenu": d["value"],
                               "nir": nir, "ecart": ecart})

        # 2. la regle candidate : NIR >= contrats PARTOUT ou les deux existent
        nirs, _ = series_for_tag(gaap, NIR, avant.period_type, "USD", kind=avant.kind)
        for ctag in CONTRATS:
            cs, _ = series_for_tag(gaap, ctag, avant.period_type, "USD",
                                   kind=avant.kind)
            for an in set(nirs) & set(cs):
                coex += 1
                if nirs[an]["value"] < cs[an]["value"]:
                    exceptions += 1

        # 3. la non-regression : combien de points changent
        a, _ = build_concept(facts, avant, "USD")
        b, _ = build_concept(facts, apres, "USD")
        da = {p["year"]: p["value"] for p in a}
        db = {p["year"]: p["value"] for p in b}
        annees = set(da) | set(db)
        points += len(annees)
        changent += sum(1 for an in annees if da.get(an) != db.get(an))

    return {
        "seuil": SEUIL,
        "temoin": verdicts.get(TEMOIN, "absent"),
        "verdicts": verdicts,
        "coexistences": coex,
        "exceptions": exceptions,
        "points": points,
        "changent": changent,
        "detail": detail,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)

    if args.fetch:
        print(f"lecture de {len(PANEL)} emetteurs par SEC_LIMITER", flush=True)
        brut = asyncio.run(_fetch(PANEL))
        BRUT.write_text(json.dumps(brut, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"gel ecrit : {BRUT}")
        return 0

    if not BRUT.exists():
        print("panel non gele -- lancer avec --fetch depuis le poste", file=sys.stderr)
        return 3

    brut = json.loads(BRUT.read_text(encoding="utf-8"))
    OUT.write_text(json.dumps(juger(brut), indent=1, ensure_ascii=False),
                   encoding="utf-8")
    rapport = juger(brut)
    print(f"temoin {TEMOIN} : {rapport['temoin']}")
    print(f"coexistences NIR/contrats : {rapport['coexistences']}, "
          f"exceptions : {rapport['exceptions']}")
    print(f"points compares : {rapport['points']}, changent : {rapport['changent']}")
    for sym, v in sorted(rapport["verdicts"].items()):
        print(f"  {sym:6} {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
