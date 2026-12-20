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
    from app.services.cache import Cache
    from app.services.edgar import EDGARService

    cache = Cache(None)
    service = EDGARService(cache)
    out: dict = {}
    try:
        for symbol in symbols:
            try:
                facts = await service.get_company_facts(symbol)
            except Exception as e:  # noqa: BLE001
                out[symbol] = {"erreur": f"{type(e).__name__}: {e}"}
                print(f"  {symbol}: erreur {type(e).__name__}", flush=True)
                continue
            out[symbol] = _trim(facts)
            print(f"  {symbol}: lu", flush=True)
    finally:
        await service.close()
    return out


def _trim(facts: dict) -> dict:
    """Ne garde que les tags de revenus : une archive entiere pese jusqu'a 7,5 Mo."""
    gaap = (facts or {}).get("facts", {}).get("us-gaap", {})
    garde = ("Revenues", "SalesRevenueNet", "OperatingRevenue", NIR, *CONTRATS)
    return {
        "entityName": (facts or {}).get("entityName"),
        "cik": (facts or {}).get("cik"),
        "us-gaap": {t: gaap[t] for t in garde if t in gaap},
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
    print("relecture du gel : le juge vit dans scripts/judge_revenus_interets.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
