# -*- coding: utf-8 -*-
"""D251 — mesure C1 (collision), C2 (duree d'un vide), C4 (cardinalite).

C3 (volume companyfacts) est dans `d251_mesure_sec.py` : il lit la SEC.
"""
from __future__ import annotations

import itertools
import json
from datetime import date

from app.cache import Cache
from app.config import CACHE_TTL

print("=" * 72)
print("C1 — LA COLLISION (F59)")
print("=" * 72)

# L'identifiant tel que `search_filings_bounded` le construit.
def cid_borne(symbol, query, forms, start, end, offset, ciks):
    return f"{symbol}:{query}:{forms}:{start}:{end}:{offset}:{ciks}:v1"

CIKS = "0000320193"
couples = [
    ("aucune phrase, aucune forme",
     dict(symbol="AAPL", query=None, forms=None, start=None, end=None, offset=0, ciks=CIKS),
     "l'appelant cherche le mot « none »",
     dict(symbol="AAPL", query="none", forms="none", start="none", end="none", offset=0, ciks=CIKS)),
    ("phrase seule, forme absente",
     dict(symbol="AAPL", query="buyback", forms=None, start=None, end=None, offset=0, ciks=CIKS),
     "phrase « buyback », forme « None »",
     dict(symbol="AAPL", query="buyback", forms="None", start="None", end="None", offset=0, ciks=CIKS)),
    ("deux CIK fusionnes, pas de phrase",
     dict(symbol="X", query=None, forms="8-K", start=None, end=None, offset=0, ciks="1,2"),
     "phrase « 8-K:None:None:0:1 », CIK 2",
     dict(symbol="X", query="8-K:None:None:0:1", forms=None, start=None, end=None, offset=2, ciks="")),
]
collisions = 0
for nom_a, a, nom_b, b in couples:
    ca, cb = cid_borne(**a), cid_borne(**b)
    ka = Cache.build_key("edgar", "filings_search_bounded", ca)
    kb = Cache.build_key("edgar", "filings_search_bounded", cb)
    egal = ka == kb
    collisions += egal
    print(f"\n  A = {nom_a}\n      {ka}")
    print(f"  B = {nom_b}\n      {kb}")
    print(f"  --> MEME CLE : {egal}")

# Et la recherche NON bornee, qui ne prend qu'une phrase.
print(f"\n  Collisions trouvees : {collisions} / {len(couples)}")

# Combien de caracteres de l'identifiant sont AMBIGUS ?
print("\n  Cause : les champs sont joints par ':' et aucun n'est echappe.")
print("  'build_key' met en MAJUSCULES, donc 'none' et None se confondent :")
print(f"    build_key('x', 'none') = {Cache.build_key('x', 'none')}")
print(f"    f'{{None}}'.upper()     = {str(None).upper()}")

print()
print("=" * 72)
print("C2 — LA DUREE D'UN VIDE (F67)")
print("=" * 72)
print(f"  TTL applique a un releve Yahoo : CACHE_TTL['fundamentals'] = "
      f"{CACHE_TTL['fundamentals']} s = {CACHE_TTL['fundamentals'] / 86400:.0f} jours")

# Le vide et l'illisible produisent-ils le MEME payload ?
from app.services.yfinance_service import _df_to_dict


class _CadreVide:
    empty = True


class _CadreCasse:
    empty = False

    def to_dict(self, orient):
        raise ValueError("colonne manquante, comme une panne de parse")


vide = _df_to_dict(_CadreVide())
casse = _df_to_dict(_CadreCasse())
absent = _df_to_dict(None)
print(f"  releve VIDE      -> {vide!r}")
print(f"  releve ILLISIBLE -> {casse!r}")
print(f"  releve ABSENT    -> {absent!r}")
print(f"  les trois sont INDISCERNABLES : {vide == casse == absent}")
print("  --> une panne de parse est cachee 7 jours comme « pas de comptes »")

print()
print("=" * 72)
print("C4 — LA CARDINALITE (F38, F45)")
print("=" * 72)

# FRED : l'identifiant d'observations, tel que `get_series_observations` le batit.
from app.services import fred as fred_mod
from app.services.macro_extended import EXTENDED_SERIES

# Les bornes que la route accepte reellement.
UNITS = fred_mod.FRED_UNITS
FREQ = fred_mod.FRED_FREQUENCIES
AGG = fred_mod.FRED_AGGREGATIONS
SERIES_SPECS = EXTENDED_SERIES
print(f"  enumerations FERMEES : units={len(UNITS)}, frequency={len(FREQ)}, agg={len(AGG)}")

# Les dates ne sont bornees que par « debut <= fin » et « debut pas dans le futur ».
# Profondeur reelle d'une serie quotidienne : DGS10 commence en 1962.
jours = (date(2026, 12, 26) - date(1962, 1, 2)).days
couples_dates = jours * (jours + 1) // 2  # tout couple (debut <= fin)
print(f"  dates admissibles sur DGS10 : {jours} jours depuis 1962-01-02")
print(f"  couples (debut, fin) legaux : {couples_dates:,}".replace(",", " "))
limites = 100_000  # 1 -> 100 000
print(f"  valeurs de `limit` legales  : {limites:,}".replace(",", " "))
total_une_serie = couples_dates * limites * max(len(UNITS), 1)
print(f"  identifiants DISTINCTS pour UNE serie : {total_une_serie:.3e}")
print(f"  series au registre : {len(SERIES_SPECS)}")
print(f"  --> le critere C4 (mille) est franchi de {total_une_serie / 1000:.2e} fois")

# Et le poids d'une entree : combien d'octets pese une observation FRED ?
obs = {"realtime_start": "2026-12-26", "realtime_end": "2026-12-26",
       "date": "2026-12-26", "value": "4.21"}
poids = len(json.dumps(obs))
print(f"\n  une observation FRED pese {poids} octets serialises")
for n in (120, 10_000, 100_000):
    print(f"    {n:>7} observations -> {n * poids / 1_048_576:7.2f} Mio")

# BCE : meme question, bornes de la route.
print(f"\n  BCE : `limit` 1..100 000 et `start_period` libre (meme famille)")
