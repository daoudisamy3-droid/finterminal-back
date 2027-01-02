"""Énergie EIA (pétrole, gaz) — logique pure, sans réseau.

Client : `app/services/eia.py`. Décision : `docs/eia-energy.md`.
Mesures : `docs/phase0/eia-energy.md`.

DEUX CHEMINS, ET ILS NE COÛTENT PAS LA MÊME CHOSE
-------------------------------------------------
1. **Les rapports hebdomadaires, SANS CLÉ.** `ir.eia.gov` sert les tableaux du
   *Weekly Petroleum Status Report* en CSV (`table{n}.csv`) et le *Weekly
   Natural Gas Storage Report* en CSV (`ngs/wngsr.csv`). Mesuré le 2026-09-17 :
   HTTP 200 sans clé, 0,33 à 0,40 s, 2,3 à 8,4 Ko par tableau. C'est le chemin
   par défaut : il sert la quasi-totalité de ce que cet endpoint promet.
2. **L'API v2, AVEC clé** (`EIA_API_KEY`). Elle apporte **l'historique**, donc
   l'écart à la moyenne 5 ans côté PÉTROLE. Absente ⇒ le bloc `seasonal` sort
   `unavailable`, le reste vit.

   **D302 (2026-12-31) : pour le PÉTROLE, la v2 est devenue le chemin
   principal.** Les CSV `wpsr/table{1,2,4}.csv` rendent 403 depuis le
   2026-12-20 (le gaz, même hôte, passe). La semaine servie se relit dans les
   historiques v2 (`build_petroleum_series_from_v2`), le CSV reste en repli.

L'ÉCART À LA MOYENNE 5 ANS N'EST PAS SYMÉTRIQUE ENTRE LES DEUX RAPPORTS
-----------------------------------------------------------------------
Le rapport GAZ le publie lui-même — colonne « 5-Year (2021-25) Average »,
mesurée présente dans `wngsr.csv`. Aucune clé, aucun calcul, aucune fenêtre à
reconstruire : on relaie la moyenne de l'EIA et on lui ajoute l'écart en Bcf,
qui est de l'arithmétique.

Le rapport PÉTROLE ne le publie PAS : vérifié sur les 12 tableaux CSV servis
(`table1` à `table9`, `table11`, `table12`, `table14`), aucun ne porte de
colonne de moyenne pluriannuelle — ils comparent à la semaine précédente, à
l'an dernier et à l'année d'avant, rien de plus. La moyenne 5 ans côté pétrole
demande donc un historique, donc l'API v2, donc une clé. C'est la seule
fonctionnalité de ce chantier qui en dépend, et elle est nommée comme telle.

CE QUI EST ÉCARTÉ, ET POURQUOI
------------------------------
- **Le *Short-Term Energy Outlook* (STEO) : ÉCARTÉ.** Ce sont des PRÉVISIONS de
  modèle, et le dépôt vient d'écarter `GDPNOW` pour exactement cette raison.
  Servir une prévision à côté de stocks mesurés, même étiquetée, met deux
  natures de chiffre dans le même payload — et le lecteur retient le chiffre,
  pas l'étiquette (doctrine `governance`). Le jour où elles entrent, c'est par
  une route à elles, jamais dans un bloc de ce payload.
- **La production par bassin (Permian) : ÉCARTÉE pour l'instant.** Elle vivait
  dans le *Drilling Productivity Report* ; sans clé, rien de ce qui est servi
  par `ir.eia.gov` ne la porte, et son chemin v2 ne pouvait pas être vérifié
  sans clé. Une route dont on n'a pas mesuré le nom n'est pas une route, c'est
  une hypothèse.
- **`psw09.xls` (le classeur complet du WPSR) : ÉCARTÉ, sur mesure.** 8,91 Mo,
  **41,9 s** de téléchargement mesurées, un 302 vers une URL CloudFront signée,
  et un format BIFF8 (`Composite Document File V2`) qu'`openpyxl` ne lit pas —
  il faudrait ajouter `xlrd` aux dépendances. Les CSV donnent la même semaine
  en 0,35 s et 17 Ko au total.

AUCUN SIGNAL SUR UN TITRE
-------------------------
`portfolio_links` dit quelles lignes du portefeuille sont adossées au pétrole
ou au gaz, exactement comme `cot_positioning` expose `yahoo_symbol`. Un niveau
de stocks n'est pas un avis sur EOG : le lien est un lien, pas une inférence.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from app.config_portfolio import (
    PORTFOLIO_COMMODITY_MAPPING,
    commodity_display_name,
)

# --- Encodage ---------------------------------------------------------------
#
# LES CSV DE `ir.eia.gov` NE SONT PAS EN UTF-8, et le défaut est fatal, pas
# cosmétique. Mesuré le 2026-09-17 : `table1.csv` et `table2.csv` portent
# l'octet 0x96 (tiret demi-cadratin en windows-1252), et `bytes.decode("utf-8")`
# lève `UnicodeDecodeError` dessus — le tableau entier est perdu pour un
# caractère de ponctuation. `table4.csv` est pur ASCII, donc un décodage UTF-8
# « marche » sur lui : c'est exactement le genre d'erreur qui passe les tests
# écrits sur le seul tableau qu'on a regardé.
#
# cp1252 et non latin-1 : le classeur du même rapport se déclare
# `Code page: 1252` (`file psw09.xls`). Les deux décodent 0x96, mais en
# caractères différents (U+2013 contre U+0096, un contrôle) — on prend celui
# que la source annonce.
CSV_ENCODING = "cp1252"

# Le tiret demi-cadratin que l'EIA met à la place d'un pourcentage sans objet
# (une variation de stock qui change de signe). CE N'EST PAS ZÉRO — doctrine
# `null != 0`.
_NOT_APPLICABLE_MARKS = ("–", "—", "-", "--", "")


def _norm_stub(raw: str) -> str:
    """Normalise un libellé de ligne WPSR.

    Retire le numéro de renvoi (`(7)     Net Imports` -> `Net Imports`) et
    écrase les espaces multiples. Le numéro est retiré parce qu'il renumérote
    d'une révision à l'autre du rapport, là où le libellé est stable.
    """
    text = re.sub(r"^\s*\(\d+\)\s*", "", raw or "")
    return re.sub(r"\s+", " ", text).strip()


def parse_number(raw: Any) -> float | None:
    """Nombre WPSR/WNGSR -> `float`. `None` sur un marqueur « sans objet ».

    Les séparateurs de milliers sont des virgules DANS un champ déjà entre
    guillemets (`"1,536.205"`), donc le module `csv` les rend tels quels.
    """
    if raw is None:
        return None
    text = str(raw).strip().replace(",", "").replace("\xa0", "")
    if text in _NOT_APPLICABLE_MARKS or not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _parse_short_date(raw: str) -> date | None:
    """En-tête de colonne WPSR (`9/11/26`) -> date. `None` si ce n'en est pas une."""
    text = (raw or "").strip()
    for fmt in ("%m/%d/%y", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


# --- Structure des tableaux WPSR -------------------------------------------


@dataclass(frozen=True)
class WpsrColumns:
    """Colonnes datées d'un en-tête WPSR, dans l'ordre où elles apparaissent."""

    current: int
    previous: int
    year_ago: int
    current_date: date
    previous_date: date
    year_ago_date: date


def read_header_columns(header: list[str]) -> WpsrColumns | None:
    """Positions des trois premières colonnes DATÉES d'un en-tête WPSR.

    L'invariant MESURÉ sur les 12 tableaux servis : les trois premières
    colonnes datées d'un en-tête sont, dans cet ordre, la semaine courante, la
    semaine précédente et la semaine d'il y a un an. Les positions varient
    d'un tableau à l'autre (1/2/5 sur `table1`, 2/3/5 sur `table2`, 1/2/4 sur
    `table4`) parce que les colonnes `Difference` et `Percent Change` ne sont
    pas au même endroit — c'est l'ORDRE des dates qui est stable, jamais leur
    index.

    Garde indispensable : plusieurs en-têtes répètent la date courante plus
    loin pour ouvrir un bloc de moyennes sur 4 semaines. Si la troisième date
    n'est pas strictement ANTÉRIEURE à la deuxième, l'en-tête n'est pas celui
    qu'on croit et on rend `None` plutôt qu'une moyenne de 4 semaines servie
    sous l'étiquette « il y a un an ».
    """
    dated: list[tuple[int, date]] = []
    for idx, cell in enumerate(header):
        parsed = _parse_short_date(cell)
        if parsed is not None:
            dated.append((idx, parsed))
        if len(dated) == 3:
            break
    if len(dated) < 3:
        return None
    (i0, d0), (i1, d1), (i2, d2) = dated
    if not (d0 > d1 > d2):
        return None
    return WpsrColumns(i0, i1, i2, d0, d1, d2)


@dataclass(frozen=True)
class WpsrTable:
    """Un `table{n}.csv` découpé : ses en-têtes et ses lignes indexées."""

    number: int
    columns: WpsrColumns
    rows: dict[tuple[str, ...], list[str]]
    duplicate_keys: tuple[tuple[str, ...], ...]


def parse_wpsr_table(number: int, text: str, stub_depth: int) -> WpsrTable | None:
    """Découpe un tableau WPSR. `None` si aucun en-tête daté n'est lisible.

    `stub_depth` est le nombre de colonnes de libellé (1 sur `table4`, 2 sur
    `table1` et `table2`).

    UN TABLEAU PEUT PORTER PLUSIEURS EN-TÊTES. `table1` en a deux : le bloc
    des stocks, puis le bloc du bilan offre/demande, avec des positions de
    colonnes différentes. On garde le PREMIER en-tête lisible et on n'indexe
    que les lignes qui le suivent jusqu'à l'en-tête suivant, quand un seul
    bloc est demandé — sinon deux blocs de géométries différentes seraient lus
    avec la même grille de colonnes.

    LES CLÉS PEUVENT ÊTRE AMBIGUËS, et c'est mesuré : sur `table2`, les cinq
    lignes `East Coast (PADD 1)` … `West Coast (PADD 5)` se répètent à
    l'identique sous quatre sections (`Crude Oil Inputs`, `Gross Inputs`,
    `Operable Capacity`, `Percent Utilization`). Un couple
    (section, libellé) ne les distingue donc PAS. Aucune métrique servie ici
    n'est une ligne PADD, mais les doublons sont nommés dans `duplicate_keys`
    plutôt que tranchés en silence : le premier gagne, et on peut le voir.
    """
    blocks: list[tuple[WpsrColumns, list[list[str]]]] = []
    current: tuple[WpsrColumns, list[list[str]]] | None = None
    for row in csv.reader(io.StringIO(text)):
        if not row:
            continue
        if row[0].strip().upper() == "STUB_1":
            columns = read_header_columns(row)
            if columns is None:
                current = None
                continue
            current = (columns, [])
            blocks.append(current)
            continue
        if current is not None:
            current[1].append(row)

    if not blocks:
        return None

    rows: dict[tuple[str, ...], list[str]] = {}
    duplicates: list[tuple[str, ...]] = []
    columns = blocks[0][0]
    for block_columns, block_rows in blocks:
        # Un bloc daté autrement que le premier n'est PAS réaligné : ses
        # valeurs porteraient les dates du payload sans être celles-là. Les
        # deux blocs de `table1` portent les mêmes trois dates (mesuré) ; la
        # garde existe pour le jour où ce ne sera plus vrai.
        if (
            block_columns.current_date,
            block_columns.previous_date,
            block_columns.year_ago_date,
        ) != (columns.current_date, columns.previous_date, columns.year_ago_date):
            continue
        for row in block_rows:
            if len(row) <= stub_depth:
                continue
            key = tuple(_norm_stub(row[i]) for i in range(stub_depth))
            if not key[0]:
                continue
            if key in rows:
                if key not in duplicates:
                    duplicates.append(key)
                continue
            # Chaque bloc a sa géométrie : on réaligne la ligne sur les
            # colonnes de SON en-tête avant de l'indexer.
            rows[key] = _realign(row, block_columns, columns)
    return WpsrTable(number, columns, rows, tuple(duplicates))


def _realign(row: list[str], src: WpsrColumns, dst: WpsrColumns) -> list[str]:
    """Recopie les trois valeurs datées d'une ligne aux indices de `dst`."""
    if (src.current, src.previous, src.year_ago) == (
        dst.current,
        dst.previous,
        dst.year_ago,
    ):
        return row
    size = max(dst.current, dst.previous, dst.year_ago) + 1
    out = [""] * size
    for src_idx, dst_idx in (
        (src.current, dst.current),
        (src.previous, dst.previous),
        (src.year_ago, dst.year_ago),
    ):
        if src_idx < len(row):
            out[dst_idx] = row[src_idx]
    return out


# --- Métriques pétrole servies ----------------------------------------------
#
# LISTE EXPLICITE, comme les contrats du COT. Chaque entrée a été relevée dans
# le rapport du 2026-09-16 (semaine au 2026-09-11) ; l'unité vient du rapport
# lui-même, JAMAIS de l'API (cf. `V2_SCALE_TO_REPORT` et le piège du facteur
# 1 000 plus bas).
#
# Ce qui a guidé la sélection — un investisseur long terme, pas un
# intervenant intraday :
#
# - **Stocks de brut commercial, Cushing, essence, distillats.** Le niveau des
#   stocks par rapport à sa normale saisonnière est la variable qui explique la
#   courbe des prix à terme (report / déport), donc le prix que touche un
#   producteur sur plusieurs trimestres. Cushing est servi à part parce que
#   c'est le point de livraison du WTI : c'est là que se forme la base du
#   contrat, et un Cushing bas y produit des tensions que le total américain ne
#   montre pas.
# - **Production domestique et importations nettes.** L'offre. C'est la seule
#   mesure hebdomadaire publique de la production américaine.
# - **Taux d'utilisation des raffineries.** Il dit si un mouvement de stocks de
#   brut vient de la demande des raffineurs ou d'autre chose — sans lui, une
#   baisse de stocks de brut et une hausse d'utilisation se lisent comme deux
#   informations quand c'est la même.
# - **SPR et total hors SPR.** La réserve stratégique est une décision
#   POLITIQUE, pas un signal de marché : elle est servie parce qu'elle explique
#   les écarts du total, et elle est séparée du commercial pour qu'on ne les
#   additionne jamais par inadvertance.
#
# CE QUI EST VOLONTAIREMENT ABSENT de cette liste, et c'est du bruit de
# trading : les « products supplied » hebdomadaires (une demande estimée qui se
# révise fortement), les stocks par PADD autres que Cushing, les ajustements de
# bilan (ligne 16 du tableau 1, +577 puis -888 kb/j d'une semaine à l'autre —
# un résidu comptable, pas une grandeur physique).

ROUTE_STOCKS = "petroleum/stoc/wstk"
ROUTE_WEEKLY_SUPPLY = "petroleum/sum/sndw"

# NOMS DE ROUTE v2 VÉRIFIÉS le 2026-11-28, la clé posée en production : les sept
# séries sont servies par ces deux routes et leurs moyennes 5 ans égalent, à
# 0,001 près et sur 264 observations chacune, celles recalculées sur
# l'historique public sans clé (`docs/phase0/eia-saisonnier.md`).
V2_ROUTE_VERIFIED = True

# Facteur qui ramène l'unité de l'API v2 à celle du RAPPORT. Le piège est réel
# et mesuré : la fiche EIA de `WCESTUS1` dit « Thousand Barrels », le tableau 4
# du même rapport sert `423.429` — soit des MILLIONS de barils. Un écart à la
# moyenne 5 ans calculé sans cette conversion serait faux d'un facteur 1 000,
# et il aurait l'air d'un chiffre (423 429 barils d'écart, c'est plausible).
V2_SCALE_TO_REPORT = 0.001

UNIT_MILLION_BARRELS = "million barrels"
UNIT_THOUSAND_BARRELS_PER_DAY = "thousand barrels per day"
UNIT_PERCENT = "percent"


@dataclass(frozen=True)
class PetroleumMetric:
    key: str
    block: str
    label: str
    table: int
    stub: tuple[str, ...]
    unit: str
    # Identifiant de série de l'API v2, VÉRIFIÉ sur la fiche EIA de la série
    # (`dnav/pet/hist/LeafHandler.ashx?s=<id>&f=W`, dont le titre nomme la
    # série et son unité). `None` = pas d'historique servi pour cette ligne.
    v2_series: str | None
    v2_route: str | None
    v2_scale: float


PETROLEUM_METRICS: tuple[PetroleumMetric, ...] = (
    PetroleumMetric(
        "crude_commercial", "stocks",
        "Stocks de brut commercial, hors réserve stratégique",
        4, ("Commercial (Excluding SPR)",), UNIT_MILLION_BARRELS,
        "WCESTUS1", ROUTE_STOCKS, V2_SCALE_TO_REPORT,
    ),
    PetroleumMetric(
        "crude_cushing", "stocks",
        "Stocks de brut à Cushing (Oklahoma), point de livraison du WTI",
        4, ("Cushing",), UNIT_MILLION_BARRELS,
        "W_EPC0_SAX_YCUOK_MBBL", ROUTE_STOCKS, V2_SCALE_TO_REPORT,
    ),
    PetroleumMetric(
        "gasoline", "stocks", "Stocks d'essence (total)",
        4, ("Total Motor Gasoline",), UNIT_MILLION_BARRELS,
        "WGTSTUS1", ROUTE_STOCKS, V2_SCALE_TO_REPORT,
    ),
    PetroleumMetric(
        "distillate", "stocks", "Stocks de distillats (gazole, fioul domestique)",
        4, ("Distillate Fuel Oil",), UNIT_MILLION_BARRELS,
        "WDISTUS1", ROUTE_STOCKS, V2_SCALE_TO_REPORT,
    ),
    PetroleumMetric(
        "crude_spr", "stocks",
        "Réserve stratégique de pétrole (SPR) — décision publique, pas un flux de marché",
        4, ("SPR",), UNIT_MILLION_BARRELS, None, None, 1.0,
    ),
    PetroleumMetric(
        "total_ex_spr", "stocks",
        "Stocks totaux de brut et de produits, hors SPR",
        4, ("Total Stocks (Excluding SPR)",), UNIT_MILLION_BARRELS,
        None, None, 1.0,
    ),
    PetroleumMetric(
        "domestic_production", "supply",
        "Production domestique de brut",
        1, ("Crude Oil Supply", "Domestic Production"),
        UNIT_THOUSAND_BARRELS_PER_DAY, "WCRFPUS2", ROUTE_WEEKLY_SUPPLY, 1.0,
    ),
    PetroleumMetric(
        "crude_net_imports", "supply",
        "Importations nettes de brut (SPR comprise)",
        1, ("Crude Oil Supply", "Net Imports (Including SPR)"),
        UNIT_THOUSAND_BARRELS_PER_DAY, "WCRNTUS2", ROUTE_WEEKLY_SUPPLY, 1.0,
    ),
    PetroleumMetric(
        "net_imports_total", "supply",
        "Importations nettes de brut et de produits pétroliers",
        1, ("Net Imports of Crude and Petroleum Products", "Total"),
        UNIT_THOUSAND_BARRELS_PER_DAY, None, None, 1.0,
    ),
    PetroleumMetric(
        "refinery_utilization", "refining",
        "Taux d'utilisation de la capacité de raffinage opérable",
        2, ("Refiner Inputs and Utilization", "Percent Utilization"),
        UNIT_PERCENT, "WPULEUS3", ROUTE_WEEKLY_SUPPLY, 1.0,
    ),
)
PETROLEUM_METRIC_KEYS: tuple[str, ...] = tuple(m.key for m in PETROLEUM_METRICS)
PETROLEUM_BLOCKS: tuple[str, ...] = ("stocks", "supply", "refining")
BLOCK_LABELS: dict[str, str] = {
    "stocks": "Stocks",
    "supply": "Offre (production, importations nettes)",
    "refining": "Raffinage",
}

# Tableaux réellement téléchargés, et leur profondeur de libellé. Trois et pas
# douze : `table4` porte tous les stocks servis, Cushing compris, en 2,3 Ko ;
# `table1` le bilan offre/demande ; `table2` le raffinage. `table1` porte aussi
# des stocks, mais SANS Cushing — d'où `table4` et non `table1` pour ce bloc.
WPSR_TABLES: dict[int, int] = {1: 2, 2: 2, 4: 1}
WPSR_TABLE_URL = "table{number}.csv"

# --- Gaz : régions du WNGSR -------------------------------------------------

GAS_REGIONS: tuple[tuple[str, str, str], ...] = (
    ("East", "east", "Est"),
    ("Midwest", "midwest", "Midwest"),
    ("Mountain", "mountain", "Montagnes Rocheuses"),
    ("Pacific", "pacific", "Pacifique"),
    ("South Central", "south_central", "Centre-Sud"),
    ("Salt", "south_central_salt", "Centre-Sud — cavités salines"),
    ("Nonsalt", "south_central_nonsalt", "Centre-Sud — hors cavités salines"),
    ("Total", "lower_48", "48 États contigus (total)"),
)
_GAS_REGION_BY_LABEL = {label: (key, fr) for label, key, fr in GAS_REGIONS}

# Le nombre de cellules numériques attendues par ligne de région, MESURÉ :
# stocks courants, stocks de la semaine précédente, variation nette, flux
# implicite, stocks d'il y a un an, % d'écart à l'an dernier, moyenne 5 ans,
# % d'écart à la moyenne 5 ans.
GAS_VALUES_PER_REGION = 8

_RELEASED_RE = re.compile(
    r"Released:\s*(?P<released>[A-Z][a-z]+ \d{1,2}, \d{4})"
    r"(?:\s*at\s*(?P<time>[\d:]+\s*[ap]\.?m\.?))?"
    r".*?Week Ending\s*(?P<period>[A-Z][a-z]+ \d{1,2}, \d{4})",
    re.IGNORECASE | re.DOTALL,
)
_NEXT_RELEASE_RE = re.compile(
    r"Next Release:\s*(?P<next>[A-Z][a-z]+ \d{1,2}, \d{4})", re.IGNORECASE
)
_FIVE_YEAR_RE = re.compile(r"5-Year\s*\((?P<window>[\d\-]+)\)\s*Average", re.IGNORECASE)


def _parse_long_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return datetime.strptime(raw.strip(), "%B %d, %Y").date()
    except ValueError:
        return None


def parse_gas_storage(text: str) -> dict[str, Any] | None:
    """`ngs/wngsr.csv` -> payload de stocks de gaz. `None` si illisible.

    LA DATE DE PUBLICATION EST DANS LE FICHIER, pas déduite. La troisième
    ligne dit littéralement « Released: September 17, 2026 at 10:30 a.m.
    (eastern time) for the Week Ending September 11, 2026 », et la quatrième
    annonce la publication suivante. C'est la source la plus fiable de
    fraîcheur du dépôt sur ce chantier : ni un en-tête HTTP, ni une règle de
    calendrier reconstituée, mais la date que l'EIA écrit elle-même.
    """
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return None
    flat = "\n".join(",".join(r) for r in rows[:8])

    released_match = _RELEASED_RE.search(flat)
    next_match = _NEXT_RELEASE_RE.search(flat)
    window_match = _FIVE_YEAR_RE.search(flat)

    period_end = _parse_long_date(
        released_match.group("period") if released_match else None
    )
    if period_end is None:
        return None

    regions: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        if not row:
            continue
        label = _norm_stub(row[0])
        entry = _GAS_REGION_BY_LABEL.get(label)
        if entry is None or entry[0] in seen:
            continue
        key, french = entry
        values = [parse_number(c) for c in row[1:] if str(c).strip() != ""]
        seen.add(key)
        if len(values) != GAS_VALUES_PER_REGION or any(v is None for v in values):
            regions.append(
                {
                    "key": key,
                    "label": french,
                    "eia_label": label,
                    "status": "unavailable",
                    "unavailable_reason": "unexpected_column_layout",
                }
            )
            continue
        stocks, previous, net_change, implied_flow, year_ago, year_pct, five, five_pct = values
        regions.append(
            {
                "key": key,
                "label": french,
                "eia_label": label,
                "status": "ok",
                "unit": "billion cubic feet",
                "stocks": stocks,
                "previous": previous,
                "net_change_1w": net_change,
                "implied_flow_1w": implied_flow,
                "year_ago": year_ago,
                "change_1y_pct": year_pct,
                # La moyenne 5 ans est celle de l'EIA, RELAYÉE. L'écart en Bcf
                # est le seul chiffre que nous ajoutons, et c'est une
                # soustraction.
                "five_year_average": five,
                "deviation_vs_five_year": round(stocks - five, 3),
                "deviation_vs_five_year_pct": five_pct,
            }
        )

    if not regions:
        return None
    return {
        "report": "weekly_natural_gas_storage_report",
        "period_end": period_end.isoformat(),
        "released_date": (
            _parse_long_date(released_match.group("released")).isoformat()
            if released_match and _parse_long_date(released_match.group("released"))
            else None
        ),
        "released_time_et": (
            (released_match.group("time") or "").strip() or None
            if released_match
            else None
        ),
        "next_release_date": (
            _parse_long_date(next_match.group("next")).isoformat()
            if next_match and _parse_long_date(next_match.group("next"))
            else None
        ),
        "five_year_window": window_match.group("window") if window_match else None,
        "regions": regions,
    }


# --- Construction du payload pétrole ----------------------------------------


def _change(
    current: float | None, previous: float | None
) -> tuple[float | None, float | None, str | None]:
    """Variation absolue, variation relative, et la raison d'un `null`.

    Le pourcentage est CALCULÉ et non recopié de la colonne `Percent Change`
    du rapport. Les deux concordent — vérifié sur les métriques servies, écart
    maximal mesuré **0,05 point** (`tests/test_eia_energy.py`) — mais recopier
    une colonne obligerait à deviner sa position dans des géométries d'en-tête
    différentes, et elles ne mesurent PAS la même chose d'un tableau à
    l'autre : sur `table1` la première colonne `Percent Change` est l'écart à
    la semaine précédente, sur `table4` c'est l'écart à l'an dernier. Un
    pourcentage recopié serait juste dans un tableau et faux dans l'autre.
    `(a - b) / b` ne dépend d'aucune géométrie.

    LE POURCENTAGE EST `null` SUR UNE BASE NÉGATIVE, jamais un chiffre. Les
    importations nettes de brut et de produits valent **-3 740** kb/j (les
    États-Unis exportent net) : le quotient est mathématiquement défini, et sa
    lecture est inversée — passer de -3 797 à -3 740, c'est exporter MOINS, et
    le quotient sort à **-1,5 %**, qui se lit comme une baisse. C'est la même
    règle que les fonds propres négatifs du screener, où deux signes se
    compensent pour produire un ROE positif sur une perte. L'EIA elle-même met
    un tiret dans cette colonne sur ses lignes de variation de stocks : on met
    `null`, avec la raison.
    """
    if current is None or previous is None:
        return None, None, "missing_term"
    delta = round(current - previous, 4)
    if previous == 0:
        return delta, None, "zero_base"
    if previous < 0:
        return delta, None, "negative_base"
    return delta, round(100.0 * delta / previous, 2), None


def build_petroleum_series(
    tables: dict[int, WpsrTable],
    metrics: Iterable[PetroleumMetric] = PETROLEUM_METRICS,
) -> dict[str, dict[str, Any]]:
    """Une entrée par métrique, indexée par sa clé. Aucune exception levée."""
    out: dict[str, dict[str, Any]] = {}
    for metric in metrics:
        base: dict[str, Any] = {
            "key": metric.key,
            "label": metric.label,
            "unit": metric.unit,
            "wpsr_table": metric.table,
            "wpsr_row": " / ".join(metric.stub),
        }
        table = tables.get(metric.table)
        if table is None:
            out[metric.key] = {
                **base,
                "status": "unavailable",
                "unavailable_reason": "table_unreachable",
            }
            continue
        row = table.rows.get(metric.stub)
        if row is None:
            out[metric.key] = {
                **base,
                "status": "unavailable",
                "unavailable_reason": "row_not_found",
            }
            continue
        cols = table.columns
        value = parse_number(row[cols.current]) if cols.current < len(row) else None
        previous = parse_number(row[cols.previous]) if cols.previous < len(row) else None
        year_ago = parse_number(row[cols.year_ago]) if cols.year_ago < len(row) else None
        if value is None:
            out[metric.key] = {
                **base,
                "status": "unavailable",
                "unavailable_reason": "value_unreadable",
            }
            continue
        out[metric.key] = _served_entry(metric, base, value, previous, year_ago)
    return out


def _served_entry(
    metric: PetroleumMetric,
    base: dict[str, Any],
    value: float,
    previous: float | None,
    year_ago: float | None,
) -> dict[str, Any]:
    """Une série servie, quelle que soit son origine (CSV du WPSR ou API v2)."""
    change_1w, change_1w_pct, week_reason = _change(value, previous)
    change_1y, change_1y_pct, year_reason = _change(value, year_ago)
    # D268 : une série DÉJÀ EN POURCENT n'a pas de variation EN POURCENT.
    #
    # `refinery_utilization` est un taux d'utilisation, donc `change_1w_pct`
    # était un « pourcentage d'un pourcentage ». Mesuré sur le relevé réel
    # enregistré en §7 de `docs/phase0/eia-energy.md` — 96,8 % contre 97,8 %
    # la semaine d'avant et 93,3 % un an avant :
    #
    #     change_1w : −1,02 % servi pour −1,00 POINT
    #     change_1y : +3,75 % servi pour +3,50 POINTS
    #
    # Le piège de la semaine est que les deux nombres se RESSEMBLENT
    # (−1,02 contre −1,0), donc l'erreur est presque invisible ; sur l'année
    # elle vaut 0,25 point. Et le défaut de fond est pire que l'écart : un
    # « % d'un % » DÉPEND DU NIVEAU, pas la variation en points. La même
    # hausse de 1,0 point sort à +1,67 % depuis 60 %, +1,25 % depuis 80 % et
    # +1,03 % depuis 96,8 % — le même mouvement physique sous trois chiffres,
    # donc un chiffre qui n'est pas comparable avec lui-même dans le temps.
    #
    # Règle du dépôt, appliquée ici sur un troisième chemin :
    # `build_enriched_indicator(is_rate_like=True)` sert la variation
    # ABSOLUE et met la relative à `null`. On la dérive de `metric.unit`,
    # jamais d'une seconde liste à tenir en phase — c'est la leçon du
    # registre de `macro_extended` et des trois dictionnaires de `fred.py`.
    if metric.unit == UNIT_PERCENT:
        change_1w_pct = change_1y_pct = None
        week_reason = year_reason = "rate_like_change_is_in_points"
    return {
        **base,
        "status": "ok",
        "value": value,
        "previous": previous,
        "change_1w": change_1w,
        "change_1w_pct": change_1w_pct,
        "change_1w_pct_unavailable_reason": week_reason,
        "year_ago": year_ago,
        # D268 : la variation annuelle ABSOLUE était calculée puis JETÉE
        # (`_, change_1y_pct, ...`). Mettre la relative à `null` sans elle
        # aurait laissé la ligne sans aucune variation d'un an — le vide à
        # la place d'un chiffre faux, quand le chiffre juste était déjà là.
        "change_1y": change_1y,
        "change_1y_pct": change_1y_pct,
        "change_1y_pct_unavailable_reason": year_reason,
    }


# --- D302 : la semaine servie depuis l'API v2 -------------------------------
#
# Mesuré le 2026-12-28 : `ir.eia.gov/wpsr/table1.csv` rend 403 (page de
# blocage de 12 194 octets) quand `ngs/wngsr.csv`, le MÊME hôte, rend 200. Ce
# n'est ni le réseau ni la clé : le chemin CSV du rapport pétrole est refusé, et
# on ne déguise pas le client pour passer. La v2, à clé, sert les mêmes séries
# (`WCESTUS1` au 2026-12-18 en production, la semaine même du rapport gaz).
#
# L'en-tête CSV donnait en une ligne la semaine, la précédente et celle d'il y
# a un an. Ici on les relit dans l'historique, À DATE EXACTE : 7 jours, puis
# 364 jours — l'écart que le rapport lui-même met entre ses colonnes (semaine
# au 2026-09-11, « il y a un an » au 2025-09-12). Une date absente est `null`,
# jamais la semaine voisine.
V2_PREVIOUS_DAYS = 7
V2_YEAR_AGO_DAYS = 364


def build_petroleum_series_from_v2(
    histories: dict[str, list[tuple[date, float]] | None],
    metrics: Iterable[PetroleumMetric] = PETROLEUM_METRICS,
) -> tuple[date | None, dict[str, dict[str, Any]]]:
    """`(semaine servie, séries)` depuis les historiques v2 (unité du rapport).

    La semaine servie est la plus récente que porte au moins une série. Une
    série qui ne la porte pas sort `week_missing` : la servir à sa propre
    dernière date mettrait deux semaines sous un seul `period_end`.
    `(None, {})` si aucun historique n'a répondu.

    Les trois métriques sans identifiant v2 (`crude_spr`, `total_ex_spr`,
    `net_imports_total`) sortent `no_v2_series`. On ne les reconstitue PAS par
    addition de composantes : la doctrine de la section l'interdit (cinq
    régions de gaz additionnées donnent le total au Bcf près, toutes
    additionnées 2,32 fois le stock réel).
    """
    metrics = tuple(metrics)
    by_metric: dict[str, dict[date, float]] = {
        m.key: dict(histories[m.key])
        for m in metrics
        if histories.get(m.key)
    }
    if not by_metric:
        return None, {}
    week = max(max(obs) for obs in by_metric.values())
    previous_week = week - timedelta(days=V2_PREVIOUS_DAYS)
    year_ago_week = week - timedelta(days=V2_YEAR_AGO_DAYS)

    out: dict[str, dict[str, Any]] = {}
    for metric in metrics:
        base: dict[str, Any] = {
            "key": metric.key,
            "label": metric.label,
            "unit": metric.unit,
            # La ligne du rapport ne dit plus d'où vient le chiffre : `null`,
            # et l'identifiant de série prend sa place.
            "wpsr_table": None,
            "wpsr_row": None,
            "eia_series_id": metric.v2_series,
        }
        if metric.v2_series is None:
            out[metric.key] = {
                **base,
                "status": "unavailable",
                "unavailable_reason": "no_v2_series",
            }
            continue
        observations = by_metric.get(metric.key)
        if observations is None:
            out[metric.key] = {
                **base,
                "status": "unavailable",
                "unavailable_reason": "series_unreachable",
            }
            continue
        value = observations.get(week)
        if value is None:
            out[metric.key] = {
                **base,
                "status": "unavailable",
                "unavailable_reason": "week_missing",
            }
            continue
        out[metric.key] = _served_entry(
            metric,
            base,
            value,
            observations.get(previous_week),
            observations.get(year_ago_week),
        )
    return week, out


# --- Moyenne 5 ans (API v2) -------------------------------------------------
#
# Fenêtre saisonnière : la moyenne des observations tombant dans une fenêtre de
# +/- `SEASONAL_WINDOW_DAYS` autour de la MÊME semaine calendaire, sur les cinq
# années précédentes.
#
# POURQUOI UNE FENÊTRE ET PAS LA « MÊME SEMAINE » : les semaines du WPSR sont
# indexées sur le vendredi et glissent d'une année à l'autre ; exiger la date
# exacte rendrait la moyenne nulle une année sur deux. +/- 7 jours attrape
# DEUX relevés hebdomadaires par année (trois quand la date tombe un vendredi),
# moyennés par année avant la moyenne des années. Ce n'est pas la moyenne 5 ans
# que l'EIA publie elle-même (elle n'en publie pas dans ce rapport) : la règle
# est dite dans `method`.
SEASONAL_WINDOW_DAYS = 7
SEASONAL_YEARS = 5
# Sous 4 des 5 années, la moyenne n'est PAS servie. Une « moyenne 5 ans » sur
# deux années est un chiffre qui ne dit pas ce que son nom promet.
SEASONAL_MIN_YEARS = 4


def seasonal_average(
    observations: list[tuple[date, float]],
    target: date,
    years: int = SEASONAL_YEARS,
    window_days: int = SEASONAL_WINDOW_DAYS,
) -> dict[str, Any]:
    """Moyenne saisonnière autour de `target` sur les `years` années passées.

    `observations` est une liste (date, valeur) dans n'importe quel ordre.
    Rend toujours un dict : `status` dit s'il y a une valeur, et pourquoi pas.
    """
    by_year: dict[int, list[float]] = {}
    for obs_date, value in observations:
        for offset in range(1, years + 1):
            year = target.year - offset
            try:
                anchor = target.replace(year=year)
            except ValueError:  # 29 février
                anchor = target.replace(year=year, day=28)
            if abs((obs_date - anchor).days) <= window_days:
                by_year.setdefault(year, []).append(value)
                break
    if len(by_year) < SEASONAL_MIN_YEARS:
        return {
            "status": "unavailable",
            "unavailable_reason": "insufficient_history",
            "years_used": len(by_year),
            "years_required": SEASONAL_MIN_YEARS,
        }
    per_year = {y: sum(v) / len(v) for y, v in by_year.items()}
    average = sum(per_year.values()) / len(per_year)
    return {
        "status": "ok",
        "average": round(average, 4),
        "years_used": len(per_year),
        "window": f"{min(per_year)}-{max(per_year)}",
        "window_days": window_days,
    }


def build_seasonal_block(
    series: dict[str, dict[str, Any]],
    histories: dict[str, list[tuple[date, float]] | None],
    period_end: date,
) -> dict[str, Any]:
    """Bloc `seasonal` : écart de chaque métrique à sa moyenne 5 ans."""
    out: dict[str, Any] = {}
    for metric in PETROLEUM_METRICS:
        if metric.v2_series is None:
            continue
        entry: dict[str, Any] = {
            "key": metric.key,
            "eia_series_id": metric.v2_series,
            "eia_route": metric.v2_route,
        }
        history = histories.get(metric.key)
        current = (series.get(metric.key) or {}).get("value")
        if history is None:
            out[metric.key] = {
                **entry,
                "status": "unavailable",
                "unavailable_reason": "series_unreachable",
            }
            continue
        if current is None:
            out[metric.key] = {
                **entry,
                "status": "unavailable",
                "unavailable_reason": "current_value_missing",
            }
            continue
        computed = seasonal_average(history, period_end)
        if computed["status"] != "ok":
            out[metric.key] = {**entry, **computed}
            continue
        average = computed["average"]
        out[metric.key] = {
            **entry,
            "status": "ok",
            "unit": metric.unit,
            "five_year_average": average,
            "five_year_window": computed["window"],
            "window_days": computed["window_days"],
            "years_used": computed["years_used"],
            "deviation": round(current - average, 4),
            "deviation_pct": (
                round(100.0 * (current - average) / average, 2) if average else None
            ),
            "observations": len(history),
        }
    return out


# --- Rattachement au portefeuille -------------------------------------------
#
# Symboles Yahoo des sous-jacents que chaque rapport éclaire. Les mêmes que
# ceux de `PORTFOLIO_COMMODITY_MAPPING`, donc le lien est celui que le
# portefeuille déclare déjà — jamais une seconde table à tenir à jour.
PETROLEUM_YAHOO_SYMBOLS: tuple[str, ...] = ("CL=F", "BZ=F")
GAS_YAHOO_SYMBOLS: tuple[str, ...] = ("NG=F",)


def portfolio_links(symbols: Iterable[str]) -> list[dict[str, Any]]:
    """Lignes du portefeuille adossées à ces sous-jacents.

    AUCUN SIGNAL. On dit quel titre est exposé à quelle matière, parce que
    c'est un FAIT déclaré dans `PORTFOLIO_COMMODITY_MAPPING` ; on ne dit pas
    ce qu'un niveau de stocks vaudrait pour ce titre. Même contrat que
    `yahoo_symbol` sur le positionnement CFTC.
    """
    wanted = list(symbols)
    out: list[dict[str, Any]] = []
    for ticker, mapped in sorted(PORTFOLIO_COMMODITY_MAPPING.items()):
        matched = [s for s in wanted if s in mapped]
        if not matched:
            continue
        out.append(
            {
                "portfolio_ticker": ticker,
                "commodities": [
                    {"yahoo_symbol": s, "label": commodity_display_name(s)}
                    for s in matched
                ],
            }
        )
    return out


# --- Fraîcheur --------------------------------------------------------------
#
# Les deux rapports sont hebdomadaires, à heure annoncée par l'EIA elle-même :
# WPSR le MERCREDI 10:30 ET, WNGSR le JEUDI 10:30 ET. Le second l'écrit dans
# son propre fichier (« Released: September 17, 2026 at 10:30 a.m. (eastern
# time) »), ce qui vérifie la règle plutôt que de la supposer. Le premier ne
# l'écrit pas : son `Last-Modified` du 2026-09-16 (mercredi) 13:36 UTC est
# relayé tel quel et n'est PAS converti en « 10:30 ET », qui serait une heure
# reconstruite.
PETROLEUM_RELEASE = {
    "weekday": "wednesday",
    "time_et": "10:30",
    "frequency": "weekly",
    "source": "eia.gov/petroleum/supply/weekly",
}
GAS_RELEASE = {
    "weekday": "thursday",
    "time_et": "10:30",
    "frequency": "weekly",
    "source": "ir.eia.gov/ngs/ngs.html",
}


# --- Le PROCHAIN rapport pétrole (R169) -------------------------------------
#
# Le gaz LIT sa prochaine date (`next_release_date`, écrite par l'EIA). Le
# pétrole n'en écrit aucune : elle se DÉDUIT, donc `origin: "rule"`, jamais
# présentée comme publiée. Mercredi 10:30 ET, sauf les semaines que la page
# « Weekly Petroleum Status Report Schedule » de l'EIA liste en exception.
# Mesuré à R166 (`docs/phase0/p22-eia-agenda.md`) : la règle « un férié fédéral
# du lundi au mercredi → jeudi 12:00 » retrouve ces 12 exceptions sans une de
# trop ; au gaz, la même sorte de règle en rate 3 sur 12 (deuil national,
# veille de Noël fermée par décret). On sert donc la LISTE publiée, pas la
# règle des fériés : une fermeture décrétée n'est dans aucun calendrier légal.
# Clé : le vendredi qui clôt la semaine ; valeur : date, heure ET, motif.
# Transcrit de `docs/sources/eia-wpsr-calendrier-2026-12-19.md`.
PETROLEUM_SCHEDULE_EXCEPTIONS: dict[date, tuple[date, str, str]] = {
    date(2026, 1, 16): (date(2026, 1, 22), "12:00", "Martin Luther King Jr. Day"),
    date(2026, 2, 13): (date(2026, 2, 19), "12:00", "President's Day"),
    date(2026, 5, 22): (date(2026, 5, 28), "12:00", "Memorial Day"),
    date(2026, 9, 4): (date(2026, 9, 10), "12:00", "Labor Day"),
    date(2026, 10, 9): (date(2026, 10, 15), "12:00", "Columbus Day"),
    date(2026, 11, 6): (date(2026, 11, 12), "12:00", "Veterans Day"),
    date(2027, 1, 15): (date(2027, 1, 21), "12:00", "Martin Luther King Jr. Day"),
    date(2027, 2, 12): (date(2027, 2, 18), "12:00", "President's Day"),
    date(2027, 5, 28): (date(2027, 6, 3), "12:00", "Memorial Day"),
    date(2027, 7, 2): (date(2027, 7, 8), "12:00", "Independence Day"),
    date(2027, 9, 3): (date(2027, 9, 9), "12:00", "Labor Day"),
    date(2027, 10, 8): (date(2027, 10, 14), "12:00", "Columbus Day"),
    date(2028, 1, 14): (date(2028, 1, 20), "12:00", "Martin Luther King Jr. Day"),
}
# La page vivante rend 403 depuis le poste (Akamai, relu le 2027-01-02) : la
# liste vient de la copie de la Wayback Machine du 2026-12-19, et le dit.
# Au-delà de la dernière exception listée, la page ne dit plus rien : on ne
# prolonge pas la liste, la date sort `null` (à relire chaque automne).
PETROLEUM_SCHEDULE_SOURCE = {
    "url": "https://www.eia.gov/petroleum/supply/weekly/schedule.php",
    "read_from": "web.archive.org, copie du 2026-12-19",
    "read_on": "2027-01-02",
    "sha256": "a24acb74780b88384340e529622b8453c27da7eb120c2db59b23ca63c4921ac1",
    "covers_until": "2028-01-20",
}
_PETROLEUM_STANDARD_TIME_ET = "10:30"
_NEW_YORK = ZoneInfo("America/New_York")


def _petroleum_release_of(week_ending: date) -> tuple[date, str, str | None]:
    listed = PETROLEUM_SCHEDULE_EXCEPTIONS.get(week_ending)
    if listed is not None:
        return listed
    return week_ending + timedelta(days=5), _PETROLEUM_STANDARD_TIME_ET, None


def next_petroleum_release(now: datetime) -> dict[str, Any]:
    """Date et heure ET du prochain WPSR après `now` (aware), déduites.

    Une sortie à l'heure pile est comptée comme passée.
    """
    now_et = now.astimezone(_NEW_YORK)
    today = now_et.date()
    # Le vendredi d'il y a une semaine au moins : son rapport peut encore
    # être à venir (jeudi 12:00 d'une semaine à férié).
    week_ending = today - timedelta(days=(today.weekday() - 4) % 7 + 7)
    while True:
        release, time_et, holiday = _petroleum_release_of(week_ending)
        hour, minute = (int(part) for part in time_et.split(":"))
        moment = datetime(
            release.year, release.month, release.day, hour, minute, tzinfo=_NEW_YORK
        )
        if moment > now_et:
            break
        week_ending += timedelta(days=7)
    base = {
        "origin": "rule",
        "rule": (
            "mercredi 10:30 ET, sauf les semaines que le calendrier publié "
            "par l'EIA liste en exception (jour férié : jeudi 12:00 ET)"
        ),
        "schedule": PETROLEUM_SCHEDULE_SOURCE,
    }
    if release > date.fromisoformat(PETROLEUM_SCHEDULE_SOURCE["covers_until"]):
        return {
            "date": None,
            "time_et": None,
            "week_ending": None,
            "holiday": None,
            "unavailable_reason": "schedule_not_transcribed",
            **base,
        }
    return {
        "date": release.isoformat(),
        "time_et": time_et,
        "week_ending": week_ending.isoformat(),
        "holiday": holiday,
        **base,
    }


def http_date_to_iso(raw: str | None) -> str | None:
    """`Last-Modified` HTTP -> ISO 8601 UTC. `None` si illisible."""
    if not raw:
        return None
    try:
        parsed = datetime.strptime(raw.strip(), "%a, %d %b %Y %H:%M:%S GMT")
    except ValueError:
        return None
    return parsed.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def age_in_days(period_end: str | None, today: date) -> int | None:
    if not period_end:
        return None
    try:
        return (today - date.fromisoformat(period_end)).days
    except ValueError:
        return None
