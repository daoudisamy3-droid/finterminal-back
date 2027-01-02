"""Matière première → industries du screener : une TABLE citée, pas un jugement.

Pour chaque badge de Matières premières, les filtres du screener qui rendent
les sociétés qui la produisent, la transforment ou la distribuent, chacun avec
la phrase PUBLIÉE qui le justifie. Décision écrite de R158 (P22-8), mesurée
dans `docs/phase0/r158-matieres-industries.md` ; le test recompare cette table
au gel de la mesure ligne pour ligne.

Deux sortes de lignes :

- `filtre: "sic"` — une plage de codes SIC de la SEC, citée par son libellé
  dans le fichier `Siccodes48` de Kenneth R. French (déjà repris pour FF48,
  arbitrage `#385`). Elle ne couvre que les déposants SEC (le code SIC n'existe
  pas ailleurs) ; le filtre `sic` du screener est exact, on l'appelle donc
  code par code, et les codes présents sont dans le gel.
- `filtre: "industry"` — une industrie de la colonne `industry`, citée par la
  définition d'une sous-industrie GICS (MSCI, classeur du 17 mars 2023). Le
  screener filtre l'INDUSTRIE, pas la sous-industrie : la ligne rend
  l'industrie ENTIÈRE (`portee`), plus large que la phrase citée.

**Ce que la mesure a tranché.** La colonne `industry` n'est pas GICS : elle
vient de FinanceDatabase, qui déclare son classement « independently
developed ». Les libellés GICS exacts qui y survivent hors de sa liste publiée
sont presque vides (« Metals & Mining » 49 lignes dans le monde, contre 8 451
pour « Mining & Metals ») : ils ne servent jamais de filtre. Et la SEC range
les mineurs de cuivre, de bauxite, de zinc et de fer sous « Metal mining » ou
« Misc metal ores », qui ne nomment aucun métal : les plages qui les nomment
(1010 à 1059) sont vides. D'où les huit badges sans ligne.

`precision` : `nommee` quand la phrase porte le nom de la matière, `famille`
quand elle ne porte qu'un mot de famille (« crops », « grain », « livestock ») —
les sociétés d'une ligne `famille` ne produisent pas forcément CETTE matière.
Aucun verdict : une ligne dit où chercher, pas quelle société choisir.
"""

from __future__ import annotations

from typing import Any

SOURCES: dict[str, dict[str, str]] = {
    "siccodes48": {
        "name": "Kenneth R. French Data Library — Fama-French 48 industries (Siccodes48)",
        "url": "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/Siccodes48.zip",
        "read_on": "2026-11-18",
    },
    "gics_2023": {
        "name": "MSCI — GICS structure and definitions, effective close of 17 March 2023",
        "url": (
            "https://www.msci.com/documents/1296102/29559863/"
            "GICS_structure_and_definitions_effective_close_of_March_17_2023.xlsx"
        ),
        "read_on": "2027-01-02",
    },
}


def _sic(debut: int, fin: int, ff48: str, role: str, precision: str, citation: str) -> dict[str, Any]:
    return {
        "filtre": "sic", "sic_min": debut, "sic_max": fin, "ff48": ff48,
        "role": role, "precision": precision, "portee": "plage",
        "citation": citation, "source": "siccodes48",
    }


def _industrie(industrie: str, sous_industrie: str, role: str, precision: str, citation: str) -> dict[str, Any]:
    return {
        "filtre": "industry", "industry": industrie, "gics_sous_industrie": sous_industrie,
        "role": role, "precision": precision, "portee": "industrie_entiere",
        "citation": citation, "source": "gics_2023",
    }


CORRESPONDANCES: dict[str, tuple[dict[str, Any], ...]] = {
    "petrole_wti": (
        _sic(1310, 1319, "Oil", "production", "nommee",
             "Crude petroleum & natural gas"),
        _sic(2900, 2912, "Oil", "transformation", "nommee",
             "Petroleum refining"),
    ),
    "brent": (
        _sic(1310, 1319, "Oil", "production", "nommee",
             "Crude petroleum & natural gas"),
        _sic(2900, 2912, "Oil", "transformation", "nommee",
             "Petroleum refining"),
    ),
    "gaz_us": (
        _sic(1310, 1319, "Oil", "production", "nommee",
             "Crude petroleum & natural gas"),
        _sic(4920, 4922, "Util", "distribution", "nommee",
             "Natural gas transmission"),
        _sic(4923, 4923, "Util", "distribution", "nommee",
             "Natural gas transmission & distribution"),
        _sic(4924, 4925, "Util", "distribution", "nommee",
             "Natural gas distribution"),
        _industrie("Gas Utilities", "55102010", "distribution", "famille",
                   "Companies whose main charter is to distribute and transmit natural and manufactured gas"),
    ),
    "gaz_europe": (
        _sic(1310, 1319, "Oil", "production", "nommee",
             "Crude petroleum & natural gas"),
        _sic(4920, 4922, "Util", "distribution", "nommee",
             "Natural gas transmission"),
        _sic(4923, 4923, "Util", "distribution", "nommee",
             "Natural gas transmission & distribution"),
        _sic(4924, 4925, "Util", "distribution", "nommee",
             "Natural gas distribution"),
        _industrie("Gas Utilities", "55102010", "distribution", "famille",
                   "Companies whose main charter is to distribute and transmit natural and manufactured gas"),
    ),
    "charbon": (
        _sic(1200, 1299, "Coal", "production", "nommee",
             "Bituminous coal and lignite mining"),
    ),
    "or": (
        _sic(1040, 1049, "Gold", "production", "nommee",
             "Gold & silver ores"),
    ),
    "argent": (
        _sic(1040, 1049, "Gold", "production", "nommee",
             "Gold & silver ores"),
    ),
    "ble": (
        _sic(100, 199, "Agric", "production", "famille",
             "Agricultural production - crops"),
        _sic(2040, 2046, "Food", "transformation", "famille",
             "Flour and other grain mill products"),
        _industrie("Food Products", "30202010", "production", "famille",
                   "Includes crop growers, owners of plantations"),
    ),
    "mais": (
        _sic(100, 199, "Agric", "production", "famille",
             "Agricultural production - crops"),
        _sic(2040, 2046, "Food", "transformation", "famille",
             "Flour and other grain mill products"),
        _industrie("Food Products", "30202010", "production", "famille",
                   "Includes crop growers, owners of plantations"),
    ),
    "riz": (
        _sic(100, 199, "Agric", "production", "famille",
             "Agricultural production - crops"),
        _sic(2040, 2046, "Food", "transformation", "famille",
             "Flour and other grain mill products"),
        _industrie("Food Products", "30202010", "production", "famille",
                   "Includes crop growers, owners of plantations"),
    ),
    "soja": (
        _sic(100, 199, "Agric", "production", "famille",
             "Agricultural production - crops"),
        _industrie("Food Products", "30202010", "production", "famille",
                   "Includes crop growers, owners of plantations"),
    ),
    "orge": (
        _sic(100, 199, "Agric", "production", "famille",
             "Agricultural production - crops"),
        _sic(2040, 2046, "Food", "transformation", "famille",
             "Flour and other grain mill products"),
        _industrie("Food Products", "30202010", "production", "famille",
                   "Includes crop growers, owners of plantations"),
    ),
    "cafe": (
        _sic(100, 199, "Agric", "production", "famille",
             "Agricultural production - crops"),
        _industrie("Food Products", "30202010", "production", "famille",
                   "Includes crop growers, owners of plantations"),
    ),
    "cacao": (
        _sic(100, 199, "Agric", "production", "famille",
             "Agricultural production - crops"),
        _industrie("Food Products", "30202010", "production", "famille",
                   "Includes crop growers, owners of plantations"),
    ),
    "sucre": (
        _sic(100, 199, "Agric", "production", "famille",
             "Agricultural production - crops"),
        _sic(2060, 2063, "Food", "transformation", "nommee",
             "Sugar and confectionery products"),
        _industrie("Food Products", "30202010", "production", "famille",
                   "Includes crop growers, owners of plantations"),
    ),
    "coton": (
        _sic(100, 199, "Agric", "production", "famille",
             "Agricultural production - crops"),
        _sic(2200, 2269, "Txtls", "transformation", "famille",
             "Textile mill products"),
        _industrie("Food Products", "30202010", "production", "famille",
                   "Includes crop growers, owners of plantations"),
    ),
    "huile_de_palme": (
        _sic(100, 199, "Agric", "production", "famille",
             "Agricultural production - crops"),
        _sic(2070, 2079, "Food", "transformation", "famille",
             "Fats and oils"),
        _industrie("Food Products", "30202010", "production", "famille",
                   "Includes crop growers, owners of plantations"),
    ),
    "huile_de_soja": (
        _sic(2070, 2079, "Food", "transformation", "famille",
             "Fats and oils"),
    ),
    "huile_de_colza": (
        _sic(2070, 2079, "Food", "transformation", "famille",
             "Fats and oils"),
    ),
    "boeuf": (
        _sic(200, 299, "Agric", "production", "famille",
             "Agricultural production - livestock"),
        _sic(2010, 2019, "Food", "transformation", "famille",
             "Meat products"),
        _industrie("Food Products", "30202030", "transformation", "famille",
                   "Producers of packaged foods including dairy products, fruit juices, meats, poultry"),
    ),
    "porc": (
        _sic(200, 299, "Agric", "production", "famille",
             "Agricultural production - livestock"),
        _sic(2010, 2019, "Food", "transformation", "famille",
             "Meat products"),
        _industrie("Food Products", "30202030", "transformation", "famille",
                   "Producers of packaged foods including dairy products, fruit juices, meats, poultry"),
    ),
    "volaille": (
        _sic(200, 299, "Agric", "production", "famille",
             "Agricultural production - livestock"),
        _sic(2010, 2019, "Food", "transformation", "famille",
             "Meat products"),
        _industrie("Food Products", "30202030", "transformation", "nommee",
                   "Producers of packaged foods including dairy products, fruit juices, meats, poultry"),
    ),
    "uree": (
        _sic(2870, 2879, "Chems", "transformation", "famille",
             "Agriculture chemicals"),
        _industrie("Chemicals", "15101030", "transformation", "famille",
                   "Producers of fertilizers, pesticides, potash or other agriculture-related chemicals"),
    ),
    "phosphates": (
        _sic(2870, 2879, "Chems", "transformation", "famille",
             "Agriculture chemicals"),
        _industrie("Chemicals", "15101030", "transformation", "famille",
                   "Producers of fertilizers, pesticides, potash or other agriculture-related chemicals"),
    ),
    "potasse": (
        _sic(2870, 2879, "Chems", "transformation", "famille",
             "Agriculture chemicals"),
        _industrie("Chemicals", "15101030", "transformation", "nommee",
                   "Producers of fertilizers, pesticides, potash or other agriculture-related chemicals"),
    ),
}

# Badges sans aucune phrase publiée qui les nomme ET un filtre peuplé : leur
# graphique « entreprises » reste grisé, avec cette raison, jamais rempli.
SANS_CORRESPONDANCE: dict[str, str] = {
    "cuivre": "plage SIC 1020-1029 vide : la SEC range ces mineurs sous 1000 ou 1090",
    "aluminium": "plage SIC 1050-1059 vide : la SEC range ces mineurs sous 1000 ou 1090",
    "zinc": "plage SIC 1030-1039 vide : la SEC range ces mineurs sous 1000 ou 1090",
    "minerai_de_fer": "plage SIC 1010-1019 vide : la SEC range ces mineurs sous 1000 ou 1090",
    "nickel": "aucun libellé SIC ni aucune définition GICS ne nomme le nickel",
    "lithium": "aucun libellé SIC ni aucune définition GICS ne nomme le lithium",
    "palladium": "aucun libellé SIC ni aucune définition GICS ne nomme le palladium",
    "platine": "seule la sous-industrie GICS « Precious Metals & Minerals » le nomme, "
               "et son industrie « Metals & Mining » n'est pas un filtre servi (49 lignes)",
}


def correspondances(badge: str) -> tuple[dict[str, Any], ...] | None:
    """Les lignes d'un badge, ou `None` s'il n'en a aucune (raison dans `SANS_CORRESPONDANCE`)."""
    return CORRESPONDANCES.get(badge)
