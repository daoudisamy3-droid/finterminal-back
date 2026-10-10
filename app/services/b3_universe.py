"""Une ligne d'`universe` bâtie depuis une fiche `GetDetail` de B3 — logique pure.

Aucune E/S : ni réseau, ni base. Le transport et la garde à trois témoins
vivent dans `app/services/b3_listed.py` ; l'orchestration, les compteurs et
l'écriture dans `scripts/refresh_b3_universe.py`. Décision :
`docs/b3-universe.md`. Mesures : `docs/phase0/b3-universe-orphelins.md`.

## Le problème que ce module sert à fermer

Mesuré en production le 2026-10-03 : `cvm_financial_metrics` porte **512**
symboles, dont **180 n'ont AUCUNE ligne dans `universe`** et **157 portent un
ROE exploitable**. Le screener part d'`universe` en LEFT JOIN
(`app/routes/screener.py`, `CVM_JOIN`) : sans ligne d'univers, ces jeux de
ratios sont **structurellement invisibles**, quelle que soit la requête.

## Ce qu'on écrit, et les trois choses qu'on refuse d'écrire

| colonne | valeur | pourquoi |
|---|---|---|
| `symbol` | celui de `cvm_financial_metrics`, tel quel | c'est la clé de jointure du screener ; la changer raterait la cible |
| `name` | `companyName` | 0 vide sur les 177 fiches corroborées — et PAS `tradingName`, qui est un nom de négociation (`AESOPERACOES`) |
| `country` / `exchange` / `mic` | `Brazil` / `SAO` / `BVMF` | la convention mesurée des 754 lignes brésiliennes déjà présentes |
| `delisted` | `False` | `status='A'` et `hasQuotation='S'` sur 177/177 |
| `summary` | `f"{industryClassification}. {activity}"` | du texte libre, qui n'alimente aucun filtre |
| **`sector`** | **`NULL`** | `universe.sector` porte du GICS en anglais et ALIMENTE un filtre servi ; B3 sert sa taxonomie à trois niveaux **en portugais**, et `industryClassificationEng` est `null` 177/177 |
| **`industry`** | **`NULL`** | idem |
| **`market_cap`** | **`NULL`** | c'est une CATÉGORIE textuelle du vocabulaire FinanceDatabase (« Large Cap »…), pas un montant — le montant vit dans `discovery_metrics.market_cap_usd` |

Un `null` se voit ; une valeur dans la mauvaise langue se propage. Coût assumé
et dit dans la doc : ces lignes ne répondront à aucun filtre sectoriel tant
qu'une correspondance B3→GICS n'aura pas été construite — un chantier distinct,
qui demande une table de correspondance et pas une devinette.

## Les suffixes de droit et de reçu sont ÉCRITS, et comptés

Vingt-quatre des 177 lignes portent un suffixe que la convention brésilienne
réserve aux droits et reçus de souscription. **On les écrit**, parce que les
refuser demanderait de classer une ligne **sur son suffixe** — exactement
l'heuristique de libellé que `b3_listed` s'interdit (« un champ écrit par la
place à côté de l'identifiant, jamais une comparaison de libellés »). B3
**déclare** ces codes comme codes de négociation et la garde à trois témoins
les confirme ; les écarter substituerait notre taxonomie à la sienne, sans
témoin. Le chantier les COMPTE et les nomme, et la doc ouvre le point.

`suffix_census` sépare deux ensembles plutôt que d'en élargir un :
`RIGHT_OR_RECEIPT_SUFFIXES` est le recensement **arbitré**, et
`hors_recensement_A5` porte les suffixes que la mesure a trouvés en plus.
Élargir l'ensemble en silence changerait un chiffre publié.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from typing import Any

from app.models.universe import (
    PROVENANCE_B3_LISTED,
    SNAPSHOT_SOURCE_B3,
)
from app.services.b3_listed import detail_confirms_trading_code

__all__ = [
    "B3_COUNTRY",
    "B3_EXCHANGE",
    "B3_MIC",
    "B3_ROOT_LENGTH",
    "REFUS_CODE_NON_DECLARE",
    "REFUS_FICHE_VIDE",
    "RIGHT_OR_RECEIPT_SUFFIXES",
    "build_row",
    "build_summary",
    "class_suffix",
    "is_right_or_receipt",
    "refusal",
    "suffix_census",
    "trading_code",
]

# Convention mesurée des 754 lignes brésiliennes déjà dans `universe`
# (`country='Brazil'`, `exchange='SAO'`, `mic='BVMF'`). On ne réinvente pas un
# vocabulaire dont la table porte déjà un exemplaire.
B3_COUNTRY = "Brazil"
B3_EXCHANGE = "SAO"
B3_MIC = "BVMF"

# Longueur de la racine d'un code de négociation B3. Quatre caractères, puis le
# code de classe. `BBDC10` est donc la classe `10` de `BBDC`, et pas la classe
# `0` de `BBDC1` — le lire autrement rangerait un reçu de souscription parmi
# les actions ordinaires. Mesuré sur les 180 orphelins : 129 codes de 5
# caractères, 51 de 6, aucun autre.
B3_ROOT_LENGTH = 4

# Deux raisons de refus, jamais fondues. L'une dit que B3 n'a RIEN servi,
# l'autre qu'elle a servi autre chose — et seule la seconde a besoin d'être
# relue à la main. Les confondre perdrait celle sur laquelle on agit.
REFUS_FICHE_VIDE = "b3_fiche_vide"
REFUS_CODE_NON_DECLARE = "trading_code_not_declared"

# Les suffixes que la convention brésilienne réserve aux droits et reçus de
# souscription. **Recensement ARBITRÉ, pas une liste à compléter en passant** :
# il porte un chiffre publié (24 lignes sur 177 au 2026-10-03). Un suffixe
# ajouté ici change ce chiffre, donc c'est une décision.
RIGHT_OR_RECEIPT_SUFFIXES: frozenset[str] = frozenset(
    {"9", "10", "12", "13", "14", "98", "99"}
)


def trading_code(symbol: str) -> str:
    """Le code de négociation B3 d'un symbole Yahoo. `AESO3.SA` → `AESO3`.

    Le suffixe `.SA` est une convention de Yahoo, pas un morceau du code.
    """
    return symbol.strip().upper().removesuffix(".SA")


def class_suffix(symbol: str) -> str:
    """Le code de CLASSE : ce qui suit les quatre caractères de la racine.

    `AESO3` → `3`, `BBDC10` → `10`, `CRPG5B` → `5B`. Un code plus court que la
    racine rend une chaîne vide plutôt que de lever : ce module décrit, il
    n'arbitre pas.
    """
    return trading_code(symbol)[B3_ROOT_LENGTH:]


def is_right_or_receipt(symbol: str) -> bool:
    """Le suffixe est-il l'un de ceux que A5 a recensés ? **Une MESURE, pas un
    refus** — la ligne est écrite quoi qu'il arrive, ce booléen ne sert qu'à la
    compter."""
    return class_suffix(symbol) in RIGHT_OR_RECEIPT_SUFFIXES


def suffix_census(symbols: list[str]) -> dict[str, Any]:
    """Le recensement complet des suffixes d'un lot, en TROIS compteurs.

    `par_suffixe` est le détail brut. `droits_recus` applique l'ensemble
    arbitré. `hors_recensement_A5` porte les suffixes que la mesure a trouvés
    **en plus** de cet ensemble sans y appartenir ni être une classe ordinaire
    connue — et il existe parce que la mesure du 2026-10-03 en a trouvé six que
    l'arbitrage n'avait pas nommés, dont `97`, de la même famille `9x` que `98`
    et `99`. Les verser en silence dans `droits_recus` changerait un chiffre
    publié sans que personne l'ait décidé ; les taire cacherait une mesure
    contraire.
    """
    par_suffixe = Counter(class_suffix(symbol) for symbol in symbols)
    droits = sum(
        n for s, n in par_suffixe.items() if s in RIGHT_OR_RECEIPT_SUFFIXES
    )
    hors = {
        s: n
        for s, n in sorted(par_suffixe.items())
        if s not in RIGHT_OR_RECEIPT_SUFFIXES and s not in _CLASSES_ORDINAIRES
    }
    return {
        "par_suffixe": dict(sorted(par_suffixe.items())),
        "droits_recus": droits,
        "hors_recensement_A5": hors,
    }


# Les codes de classe que la convention brésilienne attribue à des ACTIONS et à
# des units : ON (3), PN (4 à 8, éventuellement suffixées d'une lettre de
# série) et unit (11). Ils ne sont pas « acceptés » par cette liste — tout est
# écrit — elle sert seulement à ne pas faire figurer une classe banale dans
# `hors_recensement_A5`, qui existe pour montrer ce que l'arbitrage n'a PAS vu.
_CLASSES_ORDINAIRES: frozenset[str] = frozenset(
    {"3", "4", "5", "6", "7", "8", "11"}
    | {f"{n}{lettre}" for n in "345678" for lettre in "AB"}
)


def refusal(detail: dict[str, Any] | None, symbol: str) -> str | None:
    """La raison de refuser cette ligne, ou `None` si elle est corroborée.

    **Le troisième témoin est obligatoire ET suffisant ici.** Les deux premiers
    (`accepts_supplement`) portent sur la fiche `GetListedSupplementCompany`,
    que ce chantier n'appelle pas : on part d'un `codeCVM` déjà apparié à deux
    autorités par `docs/cvm-bresil.md` §6, pas d'une racine devinée. Ce qu'il
    reste à vérifier est le seul point que l'appariement ne couvre pas — **B3
    déclare-t-elle ce code de NÉGOCIATION ?** — et la mesure du 2026-10-03 le
    confirme : il a refusé exactement les trois lignes que B3 ne déclare pas
    (`AZEV11`, `AZEV12`, `MOVI9`), et aucune autre.

    C'est la classe de défaut `EMBR3`, prise en amont cette fois : une fiche
    peut être parfaitement servie, en 200, avec un `codeCVM` vrai, et ne pas
    porter le code qu'on prétend lui rattacher.
    """
    if not detail:
        return REFUS_FICHE_VIDE
    if not detail_confirms_trading_code(detail, trading_code(symbol)):
        return REFUS_CODE_NON_DECLARE
    return None


def build_summary(detail: dict[str, Any]) -> str | None:
    """`summary` : la classification B3 puis l'activité, dans les mots de B3.

    `summary` est du `Text` libre, rempli sur 1 354 des 1 453 lignes BVMF
    existantes, et **il n'alimente aucun filtre** — c'est ce qui autorise à y
    mettre du portugais là où `sector` l'interdit.

    Un champ absent ne laisse aucune trace : pas de point orphelin, pas de
    `None` sérialisé. Les deux absents ⇒ `None`, jamais une chaîne vide.
    """
    classification = str(detail.get("industryClassification") or "").strip()
    activity = str(detail.get("activity") or "").strip()
    if classification and activity:
        return f"{classification}. {activity}"
    return classification or activity or None


def build_row(
    *, symbol: str, detail: dict[str, Any], today: date
) -> dict[str, Any]:
    """La ligne d'`universe` d'un orphelin corroboré. Toutes les colonnes.

    **Toutes**, y compris celles qui restent `None` : une colonne omise sortirait
    à sa valeur par défaut sans que personne l'ait décidé, et un test compare
    les clés produites à celles de la table.
    """
    name = str(detail.get("companyName") or "").strip() or None
    return {
        "symbol": symbol,
        "name": name,
        # A3 — jamais la taxonomie B3 dans les deux colonnes qui filtrent.
        "sector": None,
        "industry": None,
        "country": B3_COUNTRY,
        # A6 — une CATÉGORIE textuelle qu'aucun champ B3 ne porte. On ne
        # l'invente pas, et le montant vit déjà dans `discovery_metrics`.
        "market_cap": None,
        "exchange": B3_EXCHANGE,
        "mic": B3_MIC,
        "summary": build_summary(detail),
        "delisted": False,
        # A2 — B3 ne date pas son annuaire : la date d'une ligne B3 est celle
        # de son ingestion, et la SOURCE de la date le dit.
        "snapshot_date": today,
        "snapshot_date_source": SNAPSHOT_SOURCE_B3,
        "provenance": PROVENANCE_B3_LISTED,
        # `null`, DÉCIDÉ et pas laissé au défaut. FinanceDatabase ne porte pas
        # ces symboles : cet ingesteur n'a rien observé en amont et ne peut rien
        # confirmer. `null` veut dire « jamais mesuré », jamais « retirée » —
        # et c'est le filtre de provenance du bloc `withdrawn_slices` de
        # `/health` qui garantit que ces 128 lignes n'y entrent pas.
        #
        # Le jour où FinanceDatabase rattraperait ces symboles,
        # `refresh_universe` les upserterait avec sa propre provenance ET sa
        # confirmation : rien à faire ici.
        "upstream_confirmed_at": None,
    }
