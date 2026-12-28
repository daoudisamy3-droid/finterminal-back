"""Lot 3-2a — les activités exclues par MSCI et par S&P, une table par vocabulaire.

Logique pure : ni réseau, ni base. On lui donne un libellé d'industrie et le
vocabulaire d'où il vient ; il rend, pour chaque méthodologie, les activités
exclues que ce libellé désigne, chacune citée avec sa page. Ce n'est pas un
avis : la liste des activités est recopiée des deux PDF déposés, et chaque
rattachement d'un libellé à une activité porte sa raison.

Décision : `docs/filtre-sectoriel-charia.md`, section 3-2a.

## Ce que la Phase 0 et la relecture des PDF ont tranché

- **Une table EXPLICITE par vocabulaire, jamais une règle de chaînes**
  (`docs/phase0/equipe-fonds.md` §5) : 7 libellés communs seulement entre les
  69 de FinanceDatabase (`universe.industry`, `/screener`) et les 89 utilisables
  du screener mondial Yahoo ; une normalisation naïve juste 5 fois sur 12.
- **Les deux listes d'activités ne sont pas les mêmes** (relues le 2026-12-28) :
  MSCI (p. 4-5) exclut la défense, les hôtels, la musique et le cinéma ; S&P
  (p. 6-7) ne cite **ni la défense ni les hôtels**, mais exclut la publicité
  des activités interdites, le cannabis récréatif et le commerce de l'or et de
  l'argent au comptant à terme différé. `Aerospace & Defense` n'est donc
  rattaché qu'à MSCI.
- **Une mine d'or n'est pas « le commerce de l'or à terme différé »** (S&P
  p. 6-7) : `Gold` et `Silver` ne sont rattachés à rien.
- **Deux portées** : `whole` quand le libellé ne désigne que l'activité citée
  (`Banks`, `Tobacco`, `Lodging`) — sous réserve des exceptions publiées,
  servies avec elle (banques islamiques, hôtels des pays à majorité
  musulmane, chaînes d'information) ; `part` quand le libellé regroupe
  l'activité avec d'autres (`Beverages` : sodas et alcool ;
  `Aerospace & Defense` : avions civils et militaires). Une portée `part` ne
  classe pas la société : sa fiche ou son revenu le feront.
- **Un libellé qui ne nomme aucune activité n'est PAS « conforme »** : une
  épicerie vend de l'alcool, un restaurant aussi. Le seuil de 5 % du revenu
  (MSCI p. 4, S&P p. 7) ne se calcule pas depuis une industrie, qui classe et
  ne mesure pas ; la réponse le dit.

Lot 3-2b : le vocabulaire des fiches (`/profile`). Une fiche FMP (30 titres
sur 31 relevés) s'écrit `Banks - Diversified` : table `FMP_PROFILE`, OBSERVÉE
faute de liste publiée lisible. Une fiche yfinance se lit par son `industryKey`
(`yahoo_label_from_key`), qui renvoie au libellé du screener et à sa table.

Lot 3-3a : `/screener` sert 99 industries le 2026-12-28, pas les 69 relevées en
octobre — 45 neuves, d'un second vocabulaire FinanceDatabase. Le vocabulaire
`financedatabase` est l'union des deux relevés (114) ; sans les neuves, une
clause de portée `whole` laissait passer 238 des 2 337 lignes qu'elle doit
retirer côté MSCI sur le périmètre US par défaut.

Lot 3-3c : `fiche_exclusion`, la vérification sur la fiche de chaque ligne du
screener mondial, qui ne sait pas écarter ces industries lui-même.
"""

from __future__ import annotations

import re
from typing import Any

__all__ = [
    "ACTIVITIES",
    "FINANCEDATABASE",
    "FINANCEDATABASE_LABELS",
    "FMP_PROFILE",
    "FMP_PROFILE_LABELS",
    "yahoo_label_from_key",
    "SHAPE_VERSION",
    "VOCABULARIES",
    "YAHOO_SCREENER",
    "YAHOO_SCREENER_EMPTY_LABELS",
    "YAHOO_SCREENER_LABELS",
    "activity_screen",
    "fiche_exclusion",
    "labels_naming",
]

SHAPE_VERSION = 1

MSCI_SOURCE = {
    "document": "docs/sources/msci-islamic-index-series-methodology-2025-12.md",
    "title": "MSCI Islamic Index Series Methodology",
    "version": "December 2025",
    "sha256": "c2fb7c764e5964ebd8f4534f385d18373c376733bf83610402bb6b3746d4eefb",
}
SP_SOURCE = {
    "document": "docs/sources/sp-shariah-indices-methodology-2026-12.md",
    "title": "S&P Shariah Indices Methodology",
    "version": "December 2026",
    "sha256": "7526913493c74e19a158f871da3f8815e1391b3ac7c0688a760038a232f74b1a",
}
SOURCES = {"msci": MSCI_SOURCE, "sp": SP_SOURCE}

# Les activités, recopiées des PDF (anglais d'origine, extraits par `pypdf` le
# 2026-12-28). `page` = numéro imprimé en pied de page.
_MSCI_ISLAMIC_FI = (
    "Islamic Financial Institutions (as defined in Appendix 3) will not be "
    "subject to the Business Activity Screening (p. 4, §2)"
)
ACTIVITIES: dict[str, dict[str, dict[str, Any]]] = {
    "msci": {
        "alcohol": {
            "pages": [4],
            "text": "Alcohol: distillers, vintners and producers of alcoholic beverages, "
                    "including producers of beer and malt liquors, owners and operators of bars and pubs.",
            "exceptions": [],
        },
        "tobacco": {
            "pages": [4],
            "text": "Tobacco: cigarettes and other tobacco products manufacturers and retailers; "
                    "this also includes manufacture and retail of cannabis or cannabis related products "
                    "except those used for medical or pharmaceutical purpose.",
            "exceptions": ["cannabis used for medical or pharmaceutical purpose (p. 4)"],
        },
        "pork": {
            "pages": [4],
            "text": "Pork related products: companies involved in the manufacture and retail of pork products.",
            "exceptions": [],
        },
        "conventional_financial_services": {
            "pages": [4, 5],
            "text": "Conventional Financial Services: commercial banks involved in retail banking, "
                    "corporate lending, investment banking; companies involved in mortgage and mortgage "
                    "related services; providers of financial services, including insurance, capital "
                    "markets and specialized finance; credit agencies; stock exchanges; specialty "
                    "boutiques; consumer finance services, including personal credit, credit cards, "
                    "lease financing, travel-related money services and pawn shops; financial "
                    "institutions primarily engaged in investment management, related custody and "
                    "securities fee-based services; companies operating mutual funds, closed-end funds "
                    "and unit investment trusts; financial institutions primarily engaged in investment "
                    "banking and brokerage services, including equity and debt underwriting, mergers and "
                    "acquisitions; securities lending and advisory services institutions; and insurance "
                    "and reinsurance brokerage firms, including companies providing property, casualty, "
                    "life disability, indemnity or supplemental health insurance.",
            "exceptions": [_MSCI_ISLAMIC_FI],
        },
        "defense_weapons": {
            "pages": [5],
            "text": "Defense / Weapons: manufacturers of military aerospace and defense equipment, "
                    "parts or products, including defense electronics and space equipment.",
            "exceptions": [],
        },
        "gambling_casino": {
            "pages": [5],
            "text": "Gambling / Casino: owners and operators of casinos and gaming facilities, "
                    "including companies providing lottery and betting services.",
            "exceptions": [],
        },
        "music": {
            "pages": [5],
            "text": "Music: producers and distributors of music and musical instruments, owners and "
                    "operators of radio broadcasting systems.",
            "exceptions": [],
        },
        "hotels": {
            "pages": [5],
            "text": "Hotels: owners and operators of hotels.",
            "exceptions": [
                "Companies operating hotels in predominantly Islamic countries that offer Sharia "
                "compliant activities are not part of the prohibited exposure (p. 5, note 7)"
            ],
        },
        "cinema": {
            "pages": [5],
            "text": "Cinema: companies engaged in the production, distribution and screening of movies "
                    "and television shows, owners and operators of television broadcasting systems and "
                    "providers of cable or satellite television services.",
            "exceptions": [],
        },
        "adult_entertainment": {
            "pages": [5],
            "text": "Adult Entertainment: owners and operators of adult entertainment products and "
                    "activities; this also includes companies that offer online dating services through "
                    "the ownership and operation of websites or mobile applications that facilitate "
                    "profile-based matchmaking with the goal of developing romantic or sexual "
                    "relationships while matrimonial services are not considered.",
            "exceptions": ["matrimonial services are not considered (p. 5)"],
        },
    },
    "sp": {
        "advertising": {
            "pages": [6],
            "text": "Advertising: Advertisers of pork, alcohol, gambling, tobacco, conventional "
                    "financial services, and all other non-Islamic activities; Advertising means and "
                    "modes which contravene the tenets of Islam.",
            "exceptions": [],
        },
        "music_pornography_adult_entertainment": {
            "pages": [6],
            "text": "Music, Pornography & Adult Entertainment: Producers, promotors, broadcasters and "
                    "marketers, publishers of all types of adult entertainment/pornographic/explicit "
                    "content. Games containing adult themes. Music content – videos or audio, cinemas, "
                    "conventional movies and shows.",
            "exceptions": [
                "News Channels, Newspapers, Sports Channels, Children's Channels, "
                "Educational Channels (p. 6)"
            ],
        },
        "alcohol": {
            "pages": [6],
            "text": "Alcohol (Brewers, distillers, packagers, wholesalers, transporters, and sellers).",
            "exceptions": [],
        },
        "financial_services": {
            "pages": [6],
            "text": "Financial Services, except: Islamic Banks, Islamic Financial Institutions, "
                    "Islamic Insurance Companies.",
            "exceptions": [
                "Islamic Banks, Islamic Financial Institutions, Islamic Insurance Companies: Shariah "
                "Supervisory Board, all products Islamic, all investments Islamic, passes "
                "accounting-based screens (p. 6)"
            ],
        },
        "gambling": {"pages": [6], "text": "Gambling", "exceptions": []},
        "pork": {"pages": [6], "text": "Pork related activities", "exceptions": []},
        "tobacco": {
            "pages": [6],
            "text": "Tobacco and electronic cigarettes/vaping products, including tobacco alternative "
                    "products meant for consumption as tobacco.",
            "exceptions": [],
        },
        "recreational_cannabis": {
            "pages": [6, 7],
            "text": "Recreational cannabis, including products derived from cannabis used recreationally.",
            "exceptions": [
                "Cannabis-based products which are produced, sold and consumed under medical "
                "supervision for health reasons (p. 7)"
            ],
        },
        "gold_silver_deferred_trading": {
            "pages": [6, 7],
            "text": "Trading of gold and silver as cash on deferred basis.",
            "exceptions": [],
        },
    },
}

REVENUE_TOLERANCE = {
    "served": False,
    "msci": {"pages": [4], "text": "directly active in, or derive more than 5% of their revenue (cumulatively)"},
    "sp": {"pages": [7], "text": "Operating Business Non-Permissible Income (including all Interest Incomes) "
                                "/ Total Business Income < 5%"},
    "reason": "industry_label_classifies_does_not_measure_revenue",
}

# --- Les vocabulaires ------------------------------------------------------

#: `universe.industry` : les 69 industries GICS de FinanceDatabase, relevées
#: en base le 2026-10-25 (`docs/phase0/equipe-fonds-mesures.json`).
_FINANCEDATABASE_2026_10: frozenset[str] = frozenset({
    "Aerospace & Defense", "Air Freight & Logistics", "Airlines", "Auto Components",
    "Automobiles", "Banks", "Beverages", "Biotechnology", "Building Products",
    "Capital Markets", "Chemicals", "Commercial Services & Supplies",
    "Communications Equipment", "Construction & Engineering", "Construction Materials",
    "Consumer Finance", "Containers & Packaging", "Distributors",
    "Diversified Consumer Services", "Diversified Financial Services",
    "Diversified Telecommunication Services", "Electrical Equipment", "Electric Utilities",
    "Electronic Equipment, Instruments & Components", "Energy Equipment & Services",
    "Entertainment", "Equity Real Estate Investment Trusts (REITs)", "Food Products",
    "Food & Staples Retailing", "Gas Utilities", "Health Care Equipment & Supplies",
    "Health Care Providers & Services", "Health Care Technology",
    "Hotels, Restaurants & Leisure", "Household Durables", "Household Products",
    "Independent Power and Renewable Electricity Producers", "Industrial Conglomerates",
    "Insurance", "Interactive Media & Services", "Internet & Direct Marketing Retail",
    "IT Services", "Leisure Products", "Life Sciences Tools & Services", "Machinery",
    "Marine", "Media", "Metals & Mining", "Mortgage Real Estate Investment Trusts (REITs)",
    "Multiline Retail", "Multi-Utilities", "Oil, Gas & Consumable Fuels",
    "Paper & Forest Products", "Personal Products", "Pharmaceuticals",
    "Professional Services", "Real Estate Management & Development", "Road & Rail",
    "Semiconductors & Semiconductor Equipment", "Software", "Specialty Retail",
    "Technology Hardware, Storage & Peripherals", "Textiles, Apparel & Luxury Goods",
    "Thrifts & Mortgage Finance", "Tobacco", "Trading Companies & Distributors",
    "Transportation Infrastructure", "Water Utilities", "Wireless Telecommunication Services",
})

#: Lot 3-3a — `screener_options` servait 99 industries le 2026-12-28, dont ces
#: 45 que le relevé d'octobre n'avait pas (`docs/phase0/filtre-sectoriel-screener.json`) :
#: FinanceDatabase écrit désormais une partie de l'univers dans un second
#: vocabulaire, et c'est lui qui porte le gros des lignes (périmètre US par
#: défaut : « Hospitality & Leisure » 109 lignes contre 4 pour « Hotels,
#: Restaurants & Leisure », « Mortgage REITs » 103 contre 5). Quinze libellés
#: d'octobre ne sont plus servis (dont « Thrifts & Mortgage Finance ») ; ils
#: restent dans le vocabulaire, une ligne radiée pouvant encore les porter.
_FINANCEDATABASE_2026_12_NEW: frozenset[str] = frozenset({
    "Apparel & Luxury Goods", "Auto Parts", "Building Materials", "Commercial Services",
    "Computers & Hardware", "Conglomerates", "Consumer Lending", "Consumer Services",
    "Diversified REITs", "Electronic Components & Instruments", "Fixed & Integrated Telecom",
    "Freight & Logistics", "General & Online Retail", "Grocery & Drug Retail",
    "Health Care Providers", "Health Care REITs", "Hospitality & Leisure", "Hotel REITs",
    "Industrial Distribution & Rental", "Industrial REITs", "Internet Media & Services",
    "Life Science Tools", "Medical Devices & Supplies", "Mining & Metals", "Mortgage Finance",
    "Mortgage REITs", "Networking & Communications Equipment", "Office REITs",
    "Oil, Gas & Fuels", "Oilfield Services & Equipment", "Packaging", "Paper & Wood Products",
    "Payments & Specialty Finance", "Personal Care", "Power Producers & Renewables",
    "Rail & Road Transport", "Real Estate Development & Services", "Residential REITs",
    "Retail REITs", "Semiconductors & Chip Equipment", "Shipping", "Specialty REITs",
    "Transport Infrastructure", "Wholesale Distributors", "Wireless Telecom",
})

FINANCEDATABASE_LABELS: frozenset[str] = _FINANCEDATABASE_2026_10 | _FINANCEDATABASE_2026_12_NEW

#: Les 56 libellés que yfinance déclare et qui rendent 0 ligne en 200 — la
#: même liste que `yahoo_global_screener.INDUSTRIES_DECLARED_BUT_EMPTY`, qu'un
#: test recoupe. Recopiée ici pour que ce module reste pur.
YAHOO_SCREENER_EMPTY_LABELS: frozenset[str] = frozenset({
    "Aerospace Defense", "Airports Air Services", "Banks Diversified",
    "Banks Regional", "Beverages - Brewers", "Beverages - Non-Alcoholic",
    "Beverages - Wineries & Distilleries", "Building Products Equipment",
    "Business Equipment Supplies", "Diagnostics Research",
    "Drug Manufacturers General", "Drug Manufacturers Specialty Generic",
    "Electrical Equipment Parts", "Electronics Computer Distribution",
    "Engineering Construction", "Farm Heavy Construction Machinery",
    "Financial Data Stock Exchanges", "Insurance Diversified", "Insurance Life",
    "Insurance Property Casualty", "Insurance Reinsurance", "Insurance Specialty",
    "Integrated Freight Logistics", "Medical Instruments Supplies",
    "Oil Gas Drilling", "Oil Gas E P", "Oil Gas Equipment Services",
    "Oil Gas Integrated", "Oil Gas Midstream", "Oil Gas Refining Marketing",
    "Pollution Treatment Controls", "Real Estate Development",
    "Real Estate Diversified", "Reit Diversified", "Reit Healthcare Facilities",
    "Reit Hotel Motel", "Reit Industrial", "Reit Mortgage", "Reit Office",
    "Reit Residential", "Reit Retail", "Reit Specialty",
    "Rental Leasing Services", "Scientific Technical Instruments",
    "Security Protection Services", "Semiconductor Equipment Materials",
    "Software Application", "Software Infrastructure",
    "Staffing Employment Services", "Tools Accessories", "Utilities Diversified",
    "Utilities Independent Power Producers", "Utilities Regulated Electric",
    "Utilities Regulated Gas", "Utilities Regulated Water", "Utilities Renewable",
})

#: Les 145 libellés que yfinance déclare pour `/screener/global` : 89
#: utilisables + les 56 vides ci-dessus (`equipe-fonds.md` §5).
YAHOO_SCREENER_LABELS: frozenset[str] = YAHOO_SCREENER_EMPTY_LABELS | frozenset({
    "Advertising Agencies", "Agricultural Inputs", "Airlines", "Aluminum",
    "Apparel Manufacturing", "Apparel Retail", "Asset Management",
    "Auto & Truck Dealerships", "Auto Manufacturers", "Auto Parts", "Biotechnology",
    "Broadcasting", "Building Materials", "Capital Markets", "Chemicals", "Coking Coal",
    "Communication Equipment", "Computer Hardware", "Confectioners", "Conglomerates",
    "Consulting Services", "Consumer Electronics", "Copper", "Credit Services",
    "Department Stores", "Discount Stores", "Education & Training Services",
    "Electronic Components", "Electronic Gaming & Multimedia", "Entertainment",
    "Farm Products", "Financial Conglomerates", "Food Distribution",
    "Footwear & Accessories", "Furnishings, Fixtures & Appliances", "Gambling", "Gold",
    "Grocery Stores", "Health Information Services", "Healthcare Plans",
    "Home Improvement Retail", "Household & Personal Products", "Industrial Distribution",
    "Information Technology Services", "Infrastructure Operations", "Insurance Brokers",
    "Internet Content & Information", "Internet Retail", "Leisure", "Lodging",
    "Lumber & Wood Production", "Luxury Goods", "Marine Shipping",
    "Medical Care Facilities", "Medical Devices", "Medical Distribution",
    "Metal Fabrication", "Mortgage Finance", "Other Industrial Metals & Mining",
    "Other Precious Metals & Mining", "Packaged Foods", "Packaging & Containers",
    "Paper & Paper Products", "Personal Services", "Pharmaceutical Retailers",
    "Publishing", "Railroads", "Real Estate Services", "Recreational Vehicles",
    "Residential Construction", "Resorts & Casinos", "Restaurants", "Semiconductors",
    "Shell Companies", "Silver", "Solar", "Specialty Business Services",
    "Specialty Chemicals", "Specialty Industrial Machinery", "Specialty Retail", "Steel",
    "Telecom Services", "Textile Manufacturing", "Thermal Coal", "Tobacco",
    "Travel Services", "Trucking", "Uranium", "Waste Management",
})

# --- Les tables : libellé -> (méthodologie, activité, portée, raison) -------
#
# Un libellé absent d'une table ne nomme aucune activité de la liste : ce
# n'est PAS un « conforme » (cf. l'en-tête). La raison dit sur quel mot du
# libellé ou de sa définition GICS le rattachement repose.

_W, _P = "whole", "part"
_FIN_M = ("msci", "conventional_financial_services")
_FIN_S = ("sp", "financial_services")


def _fin(why: str) -> tuple[tuple[str, str, str, str], ...]:
    return ((*_FIN_M, _W, why), (*_FIN_S, _W, why))


FINANCEDATABASE: dict[str, tuple[tuple[str, str, str, str], ...]] = {
    "Banks": _fin("banques commerciales : « commercial banks » (MSCI p. 4), « Financial Services » (S&P p. 6)"),
    "Thrifts & Mortgage Finance": _fin("crédit immobilier : « mortgage and mortgage related services » (MSCI p. 4)"),
    "Mortgage Real Estate Investment Trusts (REITs)": _fin(
        "fonds de créances immobilières, rangés par GICS dans les Financials : "
        "« mortgage related services » (MSCI p. 4)"),
    "Capital Markets": _fin("« capital markets », « investment banking and brokerage », « stock exchanges » (MSCI p. 4-5)"),
    "Consumer Finance": _fin("« consumer finance services, including personal credit, credit cards » (MSCI p. 4)"),
    "Diversified Financial Services": _fin("« providers of financial services » (MSCI p. 4)"),
    "Insurance": _fin("« providers of financial services, including insurance » (MSCI p. 4)"),
    "Tobacco": (
        ("msci", "tobacco", _W, "le libellé est l'activité (MSCI p. 4)"),
        ("sp", "tobacco", _W, "le libellé est l'activité (S&P p. 6)"),
    ),
    "Beverages": (
        ("msci", "alcohol", _P, "l'industrie GICS regroupe brasseurs, distillateurs et boissons sans alcool"),
        ("sp", "alcohol", _P, "l'industrie GICS regroupe brasseurs, distillateurs et boissons sans alcool"),
    ),
    "Aerospace & Defense": (
        ("msci", "defense_weapons", _P, "l'industrie regroupe aéronautique civile et matériel militaire"),
    ),
    "Hotels, Restaurants & Leisure": (
        ("msci", "hotels", _P, "sous-industrie GICS « Hotels, Resorts & Cruise Lines »"),
        ("msci", "gambling_casino", _P, "sous-industrie GICS « Casinos & Gaming »"),
        ("sp", "gambling", _P, "sous-industrie GICS « Casinos & Gaming »"),
    ),
    "Equity Real Estate Investment Trusts (REITs)": (
        ("msci", "hotels", _P, "sous-industrie GICS « Hotel & Resort REITs »"),
    ),
    "Entertainment": (
        ("msci", "cinema", _P, "sous-industrie GICS « Movies & Entertainment »"),
        ("msci", "music", _P, "sous-industrie GICS « Movies & Entertainment » (musique enregistrée)"),
        ("sp", "music_pornography_adult_entertainment", _P,
         "« Movies & Entertainment » et « Interactive Home Entertainment » (jeux)"),
    ),
    "Media": (
        ("msci", "cinema", _P, "sous-industries GICS « Broadcasting » et « Cable & Satellite »"),
        ("msci", "music", _P, "sous-industrie GICS « Broadcasting » (radio)"),
        ("sp", "music_pornography_adult_entertainment", _P, "sous-industries GICS « Broadcasting » et « Publishing »"),
        ("sp", "advertising", _P, "sous-industrie GICS « Advertising »"),
    ),
    # --- Le second vocabulaire, servi le 2026-12-28 (lot 3-3a) -------------
    "Consumer Lending": _fin("« consumer finance services, including personal credit » (MSCI p. 4)"),
    "Mortgage Finance": _fin("« mortgage and mortgage related services » (MSCI p. 4)"),
    "Mortgage REITs": _fin("« mortgage related services » (MSCI p. 4)"),
    "Payments & Specialty Finance": (
        ("msci", "conventional_financial_services", _P,
         "« specialized finance », « credit cards » (MSCI p. 4) ; 4 des 5 premières lignes "
         "vues le 2026-12-28 sont des sociétés d'acquisition (SIC 6770)"),
        ("sp", "financial_services", _P,
         "« Financial Services » (S&P p. 6) ; le libellé y joint des sociétés d'acquisition"),
    ),
    "Hotel REITs": (
        ("msci", "hotels", _W, "« owners and operators of hotels » (MSCI p. 5)"),
    ),
    "Hospitality & Leisure": (
        ("msci", "hotels", _P, "« owners and operators of hotels » (MSCI p. 5) ; le libellé y joint "
                               "restaurants et loisirs (ABNB, ARKR vus le 2026-12-28)"),
        ("msci", "gambling_casino", _P, "« gaming facilities » (MSCI p. 5) ; ACEL vu le 2026-12-28"),
        ("msci", "cinema", _P, "« screening of movies » (MSCI p. 5) ; AMC vu le 2026-12-28"),
        ("sp", "gambling", _P, "« Gambling » (S&P p. 6) ; ACEL vu le 2026-12-28"),
        ("sp", "music_pornography_adult_entertainment", _P, "« cinemas » (S&P p. 6) ; AMC vu le 2026-12-28"),
    ),
}

YAHOO_SCREENER: dict[str, tuple[tuple[str, str, str, str], ...]] = {
    "Banks Diversified": _fin("banques : « commercial banks » (MSCI p. 4), « Financial Services » (S&P p. 6)"),
    "Banks Regional": _fin("banques : « commercial banks » (MSCI p. 4), « Financial Services » (S&P p. 6)"),
    "Capital Markets": _fin("« capital markets », « investment banking and brokerage » (MSCI p. 4-5)"),
    "Asset Management": _fin("« investment management », « mutual funds, closed-end funds » (MSCI p. 4-5)"),
    "Credit Services": _fin("« personal credit, credit cards » (MSCI p. 4)"),
    "Mortgage Finance": _fin("« mortgage and mortgage related services » (MSCI p. 4)"),
    "Reit Mortgage": _fin("« mortgage related services » (MSCI p. 4)"),
    "Financial Conglomerates": _fin("« providers of financial services » (MSCI p. 4)"),
    "Financial Data Stock Exchanges": _fin("« credit agencies; stock exchanges » (MSCI p. 4)"),
    "Insurance Brokers": _fin("« insurance and reinsurance brokerage firms » (MSCI p. 5)"),
    "Insurance Diversified": _fin("« providers of financial services, including insurance » (MSCI p. 4)"),
    "Insurance Life": _fin("« providers of financial services, including insurance » (MSCI p. 4)"),
    "Insurance Property Casualty": _fin("« providers of financial services, including insurance » (MSCI p. 4)"),
    "Insurance Reinsurance": _fin("« providers of financial services, including insurance » (MSCI p. 4)"),
    "Insurance Specialty": _fin("« providers of financial services, including insurance » (MSCI p. 4)"),
    "Rental Leasing Services": (
        ("msci", "conventional_financial_services", _P,
         "« lease financing » (MSCI p. 4) ; la location de matériel y est aussi"),
    ),
    "Tobacco": (
        ("msci", "tobacco", _W, "le libellé est l'activité (MSCI p. 4)"),
        ("sp", "tobacco", _W, "le libellé est l'activité (S&P p. 6)"),
    ),
    "Beverages - Brewers": (
        ("msci", "alcohol", _W, "« producers of beer and malt liquors » (MSCI p. 4)"),
        ("sp", "alcohol", _W, "« Brewers » (S&P p. 6)"),
    ),
    "Beverages - Wineries & Distilleries": (
        ("msci", "alcohol", _W, "« distillers, vintners » (MSCI p. 4)"),
        ("sp", "alcohol", _W, "« distillers » (S&P p. 6)"),
    ),
    "Gambling": (
        ("msci", "gambling_casino", _W, "« lottery and betting services » (MSCI p. 5)"),
        ("sp", "gambling", _W, "le libellé est l'activité (S&P p. 6)"),
    ),
    "Resorts & Casinos": (
        ("msci", "gambling_casino", _P, "« owners and operators of casinos » (MSCI p. 5)"),
        ("msci", "hotels", _P, "« owners and operators of hotels » (MSCI p. 5)"),
        ("sp", "gambling", _P, "casinos (S&P p. 6)"),
    ),
    "Lodging": (
        ("msci", "hotels", _W, "« owners and operators of hotels » (MSCI p. 5)"),
    ),
    "Reit Hotel Motel": (
        ("msci", "hotels", _W, "« owners and operators of hotels » (MSCI p. 5)"),
    ),
    "Aerospace Defense": (
        ("msci", "defense_weapons", _P, "l'industrie regroupe aéronautique civile et matériel militaire"),
    ),
    "Broadcasting": (
        ("msci", "cinema", _P, "« television broadcasting systems » (MSCI p. 5)"),
        ("msci", "music", _P, "« radio broadcasting systems » (MSCI p. 5)"),
        ("sp", "music_pornography_adult_entertainment", _P,
         "« broadcasters » (S&P p. 6), hors chaînes d'information, de sport, pour enfants"),
    ),
    "Entertainment": (
        ("msci", "cinema", _P, "« production, distribution and screening of movies » (MSCI p. 5)"),
        ("msci", "music", _P, "« producers and distributors of music » (MSCI p. 5)"),
        ("sp", "music_pornography_adult_entertainment", _P, "« cinemas, conventional movies and shows » (S&P p. 6)"),
    ),
    "Electronic Gaming & Multimedia": (
        ("sp", "music_pornography_adult_entertainment", _P, "« Games containing adult themes » (S&P p. 6)"),
    ),
    "Publishing": (
        ("sp", "music_pornography_adult_entertainment", _P,
         "« publishers of all types of adult entertainment » (S&P p. 6), hors journaux"),
    ),
    "Advertising Agencies": (
        ("sp", "advertising", _P, "« Advertisers of pork, alcohol, gambling, tobacco » (S&P p. 6)"),
    ),
}

# --- Le vocabulaire des fiches (`/profile`) : lot 3-2b -----------------------
#
# FMP sert sa propre orthographe (`Banks - Diversified`, `Medical - Devices`,
# `Gambling, Resorts & Casinos`), ni celle du screener Yahoo ni celle de
# FinanceDatabase. Relevé le 2026-12-28 sur 31 fiches (`docs/phase0/
# filtre-sectoriel-fiches.json`) : 30 sur 31 servies par FMP, 19 libellés. La
# liste COMPLÈTE que FMP publie n'a pas pu être lue (403 sur le site, 401 sur
# l'API sans clé) : ce vocabulaire est OBSERVÉ, pas fermé. Un libellé absent
# rend `null` (« on ne sait pas »), jamais `[]`.
FMP_PROFILE_LABELS: frozenset[str] = frozenset({
    "Aerospace & Defense", "Asset Management", "Banks - Diversified",
    "Beverages - Alcoholic", "Drug Manufacturers - General", "Entertainment",
    "Gambling, Resorts & Casinos", "Industrial Materials", "Insurance - Diversified",
    "Insurance - Life", "Medical - Devices", "Oil & Gas Exploration & Production",
    "Other Precious Metals", "Semiconductors", "Software - Application",
    "Software - Infrastructure", "Steel", "Tobacco", "Travel Lodging",
})

FMP_PROFILE: dict[str, tuple[tuple[str, str, str, str], ...]] = {
    "Banks - Diversified": _fin("banques : « commercial banks » (MSCI p. 4), « Financial Services » (S&P p. 6)"),
    "Asset Management": _fin("« investment management », « mutual funds, closed-end funds » (MSCI p. 4-5)"),
    "Insurance - Diversified": _fin("« providers of financial services, including insurance » (MSCI p. 4)"),
    "Insurance - Life": _fin("« providers of financial services, including insurance » (MSCI p. 4)"),
    "Tobacco": (
        ("msci", "tobacco", _W, "le libellé est l'activité (MSCI p. 4)"),
        ("sp", "tobacco", _W, "le libellé est l'activité (S&P p. 6)"),
    ),
    "Beverages - Alcoholic": (
        ("msci", "alcohol", _W, "brasseurs, distillateurs, viticulteurs : « producers of beer and malt liquors », « distillers, vintners » (MSCI p. 4)"),
        ("sp", "alcohol", _W, "« Brewers », « distillers » (S&P p. 6)"),
    ),
    "Gambling, Resorts & Casinos": (
        ("msci", "gambling_casino", _P, "« owners and operators of casinos » (MSCI p. 5) ; le libellé y joint les complexes hôteliers"),
        ("msci", "hotels", _P, "« owners and operators of hotels » (MSCI p. 5) ; le libellé y joint les casinos"),
        ("sp", "gambling", _P, "casinos (S&P p. 6) ; le libellé y joint les complexes hôteliers"),
    ),
    "Travel Lodging": (
        ("msci", "hotels", _W, "« owners and operators of hotels » (MSCI p. 5)"),
    ),
    "Aerospace & Defense": (
        ("msci", "defense_weapons", _P, "l'industrie regroupe aéronautique civile et matériel militaire"),
    ),
    "Entertainment": (
        ("msci", "cinema", _P, "« production, distribution and screening of movies » (MSCI p. 5)"),
        ("msci", "music", _P, "« producers and distributors of music » (MSCI p. 5)"),
        ("sp", "music_pornography_adult_entertainment", _P, "« cinemas, conventional movies and shows » (S&P p. 6)"),
    ),
}


def yahoo_label_from_key(industry_key: str | None) -> str | None:
    """Le libellé du screener Yahoo que désigne l'`industryKey` d'une fiche yfinance.

    `.info["industry"]` s'écrit `Semiconductor Equipment & Materials` quand le
    screener déclare `Semiconductor Equipment Materials` : seule la CLÉ
    (`semiconductor-equipment-materials`) se recoupe, et c'est le libellé
    du screener en minuscules, tout séparateur remplacé par un tiret. Clé
    inconnue ou absente : `None`, jamais un libellé deviné.
    """
    if not industry_key:
        return None
    return _YAHOO_LABEL_BY_KEY.get(industry_key)


def _industry_key(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")


_YAHOO_LABEL_BY_KEY: dict[str, str] = {_industry_key(label): label for label in YAHOO_SCREENER_LABELS}

VOCABULARIES: dict[str, tuple[frozenset[str], dict[str, tuple[tuple[str, str, str, str], ...]]]] = {
    "financedatabase": (FINANCEDATABASE_LABELS, FINANCEDATABASE),
    "yahoo_screener": (YAHOO_SCREENER_LABELS, YAHOO_SCREENER),
    "fmp_profile": (FMP_PROFILE_LABELS, FMP_PROFILE),
}


def _activity(methodology: str, key: str, scope: str, why: str) -> dict[str, Any]:
    a = ACTIVITIES[methodology][key]
    return {
        "activity": key,
        "scope": scope,
        "why": why,
        "pages": list(a["pages"]),
        "text": a["text"],
        "exceptions": list(a["exceptions"]),
    }


def activity_screen(vocabulary: str, label: str) -> dict[str, Any]:
    """Les activités exclues que `label` désigne, MSCI et S&P côte à côte.

    Un libellé inconnu du vocabulaire : `label_known` faux et `activities`
    `null` (on ne sait pas), jamais `[]` (on saurait qu'il n'y a rien).
    """
    if vocabulary not in VOCABULARIES:
        raise ValueError(f"vocabulaire inconnu : {vocabulary!r}")
    labels, table = VOCABULARIES[vocabulary]
    known = label in labels
    matches = table.get(label, ()) if known else ()
    out: dict[str, Any] = {
        "shape_version": SHAPE_VERSION,
        "vocabulary": vocabulary,
        "label": label,
        "label_known": known,
        "reason": None if known else "label_not_in_vocabulary",
    }
    if vocabulary == "yahoo_screener":
        out["label_empty_in_screener"] = (label in YAHOO_SCREENER_EMPTY_LABELS) if known else None
    for methodology in ("msci", "sp"):
        out[methodology] = {
            "source": SOURCES[methodology],
            "activities": [
                _activity(m, key, scope, why)
                for m, key, scope, why in matches if m == methodology
            ] if known else None,
        }
    out["revenue_tolerance"] = REVENUE_TOLERANCE
    out["not_served"] = {
        "overall_status": "a label classifies an industry; the 5% revenue tolerance, the "
                          "financial ratios and the review history decide, none of which is read here",
        "no_activity_named": "an empty list means no listed activity is NAMED by the label, "
                             "not that the company is free of it",
    }
    return out


def fiche_exclusion(methodology: str, fiches: list[dict[str, Any]]) -> tuple[set[str], dict[str, Any]]:
    """Lot 3-3c — la vérification sur la fiche, ligne par ligne, pour le screener mondial.

    `fiches` : une entrée par ligne de la page, dans l'ordre servi —
    `{"symbol", "name", "industry_key", "unreadable_reason"}`. La clé vient de
    `.info["industryKey"]` (`yahoo_label_from_key`), jamais du nom affiché.

    Rend les symboles à retirer (portée `whole`) et le bloc servi. Rien n'est
    retiré en silence : chaque ligne retirée est NOMMÉE avec son libellé, parce
    que l'exception publiée des institutions financières islamiques ne se lit
    pas sur un libellé — mesuré le 2026-12-28 : sur `region=sa`, 8 des 25
    premières lignes sont des `Banks Regional`, dont Al Rajhi (1120.SR),
    Alinma (1150.SR) et Albilad (1140.SR). Une fiche illisible, sans
    industrie ou au libellé inconnu est GARDÉE et nommée, jamais retirée.
    """
    if methodology not in ACTIVITIES:
        raise ValueError(f"méthodologie inconnue : {methodology!r}")
    removed: list[dict[str, Any]] = []
    kept_part: list[dict[str, Any]] = []
    without_industry: list[str] = []
    unknown: list[dict[str, Any]] = []
    unreadable: list[dict[str, Any]] = []
    named: set[str] = set()
    for f in fiches:
        symbol = f["symbol"]
        if f.get("unreadable_reason"):
            unreadable.append({"symbol": symbol, "reason": f["unreadable_reason"]})
            continue
        key = f.get("industry_key")
        if not key:
            without_industry.append(symbol)
            continue
        label = yahoo_label_from_key(key)
        if label is None:
            unknown.append({"symbol": symbol, "industry_key": key})
            continue
        matches = [(k, s) for m, k, s, _w in YAHOO_SCREENER.get(label, ()) if m == methodology]
        whole = sorted({k for k, s in matches if s == _W})
        if whole:
            removed.append({"symbol": symbol, "name": f.get("name"), "label": label, "activities": whole})
            named.update(whole)
        elif matches:
            part = sorted({k for k, _s in matches})
            kept_part.append({"symbol": symbol, "label": label, "activities": part})
            named.update(part)
    block = {
        "methodology": methodology,
        "source": SOURCES[methodology],
        "vocabulary": "yahoo_screener",
        "read_from": "yfinance .info industryKey (fiche de chaque ligne, cache 7 jours)",
        "counted_on": "page",
        "rows_checked": len(fiches),
        "rows_removed": len(removed),
        "rows_kept_part": len(kept_part),
        "rows_kept_without_industry": len(without_industry),
        "rows_kept_label_not_in_vocabulary": len(unknown),
        "rows_kept_fiche_unreadable": len(unreadable),
        "removed": removed,
        "kept_part": kept_part,
        "kept_without_industry": without_industry,
        "kept_label_not_in_vocabulary": unknown,
        "kept_fiche_unreadable": unreadable,
        "activities": {
            key: {
                "pages": list(ACTIVITIES[methodology][key]["pages"]),
                "text": ACTIVITIES[methodology][key]["text"],
                "exceptions": list(ACTIVITIES[methodology][key]["exceptions"]),
            }
            for key in sorted(named)
        },
        "revenue_tolerance": REVENUE_TOLERANCE,
        "not_served": {
            "overall_status": "an industry label classifies; the 5% revenue tolerance, the financial "
                              "ratios and the review history decide, none of which is read here",
            "published_exceptions": "Islamic financial institutions (MSCI p. 4, S&P p. 6) and hotels in "
                                    "predominantly Islamic countries (MSCI p. 5, note 7) are exempt; a label "
                                    "cannot tell them apart, so every removed row is listed in `removed`",
            "kept_rows": "a kept row is NOT compliant: its label names no listed activity as its whole "
                         "business, or names one among others (`part`), or is missing or unreadable",
            "beyond_the_page": "only the rows of this page are checked; `total` and `scope_total` are "
                               "the source's counts BEFORE the check",
        },
    }
    return {r["symbol"] for r in removed}, block


def labels_naming(vocabulary: str, methodology: str, scope: str | None = None) -> list[str]:
    """Les libellés d'un vocabulaire rattachés à au moins une activité de
    `methodology` (portée `whole` ou `part`, ou les deux si `scope` est nul).
    C'est ce que la clause de `/screener` (lot 3-3) lira."""
    if vocabulary not in VOCABULARIES:
        raise ValueError(f"vocabulaire inconnu : {vocabulary!r}")
    if methodology not in ACTIVITIES:
        raise ValueError(f"méthodologie inconnue : {methodology!r}")
    _, table = VOCABULARIES[vocabulary]
    return sorted(
        label for label, matches in table.items()
        if any(m == methodology and (scope is None or s == scope) for m, _k, s, _w in matches)
    )
