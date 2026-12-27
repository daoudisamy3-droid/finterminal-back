"""Référentiel d'instruments hors ligne, depuis FinanceDatabase (R106).

Mesures et arbitrages : `docs/phase0/r106-referentiel-hors-ligne.md`.
Source amont mesurée et retenue 19/20 par R105 :
`docs/parallele/veille/P15-FinanceDatabase.md`.

MODULE PUR : il reçoit les octets d'un fichier `compression/<classe>.bz2` déjà
téléchargé et rend des lignes normalisées. Aucun réseau, aucune base.

**Zéro paquet ajouté : `bz2` et `csv` de la bibliothèque standard suffisent**, et
c'est mesuré (C1). Le paquet pip `financedatabase` reste INTERDIT — 32 paquets,
Polars, et un conflit `yfinance>=1.6` contre notre épingle `yfinance<0.3`. Les
jumeaux `.parquet` sont plus petits sur les actions (13,7 Mo contre 19,6) mais
coûteraient un paquet de lecture : l'écart de poids ne paie pas une dépendance.

Ce que la mesure du 2026-12-27 a établi, et que ce module applique :

- **sept classes, 306 223 lignes**, et les `.bz2` sont à jour **au symbole près**
  avec les CSV vivants de `database/` (vérifié sur quatre classes, 0 écart) :
  ce n'est pas une archive figée ;
- **l'ISIN n'existe que dans DEUX classes** — actions et ETF. Les cinq autres
  n'ont pas la colonne, et un indice ou une devise n'a pas d'ISIN par nature ;
- **la colonne `delisted` existe dans ces deux mêmes classes**, et elle change le
  chiffre qu'on annonce : l'ISIN couvre **79,6 %** des actions toutes lignes
  confondues mais **86,1 % des vivantes** et seulement **55,5 % des radiées**,
  pour **26 318 actions radiées sur 123 555 (21,3 %)**. Un référentiel qui sert
  les radiées sans le dire répond « ce symbole existe » pour 26 318 symboles qui
  ne cotent plus.

**UN RÉFÉRENTIEL PROMET CE QU'IL CONTIENT, PAS CE QU'IL COUVRE.** Donc l'absence
d'ISIN sort toujours avec SA raison, et les trois raisons ne se confondent pas :
une classe sans colonne, un symbole sans valeur, et — côté appelant — un symbole
absent du référentiel. Aucun ISIN n'est calculé, deviné ni complété depuis une
autre source : un ISIN faux ressemble trait pour trait à un ISIN juste.
"""

import bz2
import csv
import io
from collections.abc import Iterator
from typing import Any

#: Les sept classes publiées par FinanceDatabase, mesurées le 2026-12-27.
CLASSES: tuple[str, ...] = (
    "equities",
    "etfs",
    "funds",
    "indices",
    "cryptos",
    "currencies",
    "moneymarkets",
)

#: Les deux seules classes dont le fichier porte une colonne `isin`.
CLASSES_AVEC_ISIN: frozenset[str] = frozenset({"equities", "etfs"})

#: Les deux seules classes dont le fichier porte une colonne `delisted`.
CLASSES_AVEC_RADIATION: frozenset[str] = frozenset({"equities", "etfs"})

#: Ce que la source N'A PAS, et qui laisse deux des six classes de R12 ouvertes.
#: À écrire plutôt que de laisser croire que R12 est close : `database/` ne porte
#: ni contrats à terme ni obligations — vérifié, sept entrées et aucune des deux.
CLASSES_ABSENTES_DE_LA_SOURCE: tuple[str, ...] = ("futures", "bonds")

#: Les trois raisons d'un ISIN nul, distinctes par construction.
ISIN_CLASSE_SANS_COLONNE = "asset_class_has_no_isin_in_source"
ISIN_SYMBOLE_SANS_VALEUR = "source_has_no_isin_for_this_symbol"
ISIN_HORS_REFERENTIEL = "symbol_absent_from_offline_reference"

#: Le nombre de colonnes attendu par classe. Un fichier qui en change est un
#: changement de contrat amont, et il doit se voir plutôt que se deviner.
COLONNES_ATTENDUES: dict[str, int] = {
    "equities": 24,
    "etfs": 11,
    "funds": 9,
    "indices": 8,
    "cryptos": 7,
    "currencies": 6,
    "moneymarkets": 6,
}


class ContratAmontChange(ValueError):
    """Le fichier amont n'a plus la forme mesurée : on refuse de deviner."""


def _texte(octets: bytes) -> str:
    """Décompresse et décode en UTF-8, sans repli silencieux.

    Les sept classes sont en UTF-8, mesuré. Un repli en `latin-1` rendrait des
    noms abîmés qui ressemblent à des noms justes — exactement ce qu'on refuse
    ailleurs pour l'ISIN.
    """
    try:
        return bz2.decompress(octets).decode("utf-8")
    except UnicodeDecodeError as exc:  # pragma: no cover - contrat amont
        raise ContratAmontChange(f"fichier non UTF-8 : {exc}") from exc


def _vide(valeur: Any) -> bool:
    return not str(valeur or "").strip()


def lignes_brutes(classe: str, octets: bytes) -> Iterator[dict[str, str]]:
    """Les lignes du fichier, telles que la source les écrit.

    `csv.field_size_limit` n'est PAS relevé, et c'est mesuré : le champ le plus
    long du lot fait 606 caractères contre une limite par défaut de 131 072. La
    précaution avait été prise d'avance ; la mesure dit qu'elle était inutile, et
    une précaution inutile cache le jour où elle deviendrait nécessaire.
    """
    if classe not in CLASSES:
        raise ValueError(f"classe inconnue : {classe!r}")
    flux = io.StringIO(_texte(octets))
    lecteur = csv.DictReader(flux)
    attendu = COLONNES_ATTENDUES[classe]
    if lecteur.fieldnames is None or len(lecteur.fieldnames) != attendu:
        combien = 0 if lecteur.fieldnames is None else len(lecteur.fieldnames)
        raise ContratAmontChange(
            f"{classe} : {combien} colonnes au lieu de {attendu} mesurées"
        )
    yield from lecteur


def _radiee(classe: str, ligne: dict[str, str]) -> bool | None:
    """`True`, `False`, ou `None` quand la classe ne porte pas l'information.

    `None` et pas `False` : cinq classes ne disent rien de la radiation, et les
    déclarer vivantes serait une affirmation que la source ne fait pas.
    """
    if classe not in CLASSES_AVEC_RADIATION:
        return None
    return str(ligne.get("delisted", "")).strip().lower() == "true"


def _isin(classe: str, ligne: dict[str, str]) -> tuple[str | None, str | None]:
    """L'ISIN et, à défaut, la raison de son absence — jamais une chaîne vide."""
    if classe not in CLASSES_AVEC_ISIN:
        return None, ISIN_CLASSE_SANS_COLONNE
    brut = str(ligne.get("isin", "")).strip()
    if not brut:
        return None, ISIN_SYMBOLE_SANS_VALEUR
    return brut, None


def normaliser(classe: str, ligne: dict[str, str]) -> dict[str, Any]:
    """Une ligne de n'importe quelle classe, sous une forme commune.

    Les colonnes absentes d'une classe sortent à `None`, jamais à `""` : les
    devises n'ont pas de `currency` (elles ont `base_currency` et
    `quote_currency`), les cryptos et le monétaire n'ont pas de `mic`.
    """
    isin, raison = _isin(classe, ligne)
    devise = ligne.get("currency")
    if classe == "currencies":
        devise = ligne.get("quote_currency")
    return {
        "symbol": str(ligne.get("symbol", "")).strip() or None,
        "name": str(ligne.get("name", "")).strip() or None,
        "asset_class": classe,
        "currency": None if _vide(devise) else str(devise).strip(),
        "exchange": None if _vide(ligne.get("exchange")) else str(ligne["exchange"]).strip(),
        "mic": None if _vide(ligne.get("mic")) else str(ligne["mic"]).strip(),
        "isin": isin,
        "isin_unavailable_reason": raison,
        "delisted": _radiee(classe, ligne),
    }


def lire(classe: str, octets: bytes) -> list[dict[str, Any]]:
    """Le fichier d'une classe, normalisé, lignes sans symbole écartées."""
    sorties = []
    for ligne in lignes_brutes(classe, octets):
        normalisee = normaliser(classe, ligne)
        if normalisee["symbol"]:
            sorties.append(normalisee)
    return sorties


def couverture_isin(lignes: list[dict[str, Any]]) -> dict[str, Any]:
    """Le compte d'ISIN, SÉPARÉ entre vivants et radiés.

    C'est la mesure qui a changé le chiffre annoncé par le lot : mélanger les
    deux donne 79,6 % sur les actions, les séparer donne 86,1 % de vivantes et
    55,5 % de radiées. Un seul pourcentage aurait caché les deux.
    """
    sans_colonne = any(
        l["isin_unavailable_reason"] == ISIN_CLASSE_SANS_COLONNE for l in lignes
    )
    vivants = [l for l in lignes if l["delisted"] is not True]
    radies = [l for l in lignes if l["delisted"] is True]

    def _part(sous_ensemble: list[dict[str, Any]]) -> float | None:
        # `None` et pas `0.0` quand la classe n'a PAS la colonne : zero
        # pour cent se lit comme une couverture MESUREE a zero, alors que la
        # question n'a pas de sens. C'est la doctrine `null != 0` du depot,
        # appliquee a la mesure elle-meme et pas seulement a la donnee —
        # et ce module l'enfreignait en servant 0,0 % sur cinq classes.
        if sans_colonne or not sous_ensemble:
            return None
        avec = sum(1 for l in sous_ensemble if l["isin"])
        return round(100 * avec / len(sous_ensemble), 1)

    return {
        "rows": len(lignes),
        "live_rows": len(vivants),
        "delisted_rows": len(radies),
        "isin_pct_live": _part(vivants),
        "isin_pct_delisted": _part(radies),
        "delisted_known": any(l["delisted"] is not None for l in lignes),
        "isin_known": not sans_colonne,
    }
