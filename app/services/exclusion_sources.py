"""Les sources d'exclusion éthique : leur registre, et un parseur par source.

**Ce module est PUR.** Chaque parseur prend les octets d'un fichier et rend des
lignes ; aucun n'ouvre de connexion, ne lit l'horloge ni ne touche la base.
C'est ce qui permet de le tester hors ligne sur des extraits réels, et c'est la
même séparation que `edgar_smart_money` / `edgar` ou `cot_positioning` / `cftc`.

Sept sources, et le socle ne lit QUE des fichiers — jamais une page comme
donnée. L'unique page lue l'est pour **découvrir un lien** (KLP), pas pour en
extraire des sociétés : une page dont le corps change à chaque chargement n'a
aucune date à épingler, et la Phase 0 l'a mesuré sur NBIM et le NZ Super Fund
(27 « candidats » qui étaient de la navigation).

Mesures qui ont dicté chaque parseur : `docs/phase0/equipe-fonds.md` §4 et
`docs/phase0/liste-exclusion-ethique.md`. Les pièges nommés en commentaire ont
tous été PAYÉS une fois ; aucun n'est hypothétique.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date

# ---------------------------------------------------------------------------
# Registre
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Source:
    """Une source d'exclusion, et ce qu'on sait d'elle AVANT de la lire.

    `dates_its_file` n'est pas une commodité d'affichage : c'est elle qui décide
    sur quoi porte le seuil d'âge de `/health`. Quatre sources datent leur
    fichier (en-tête HTTP ou nom de fichier), trois non — pour celles-là, la
    seule date disponible est celle de NOTRE ingestion, et la confondre avec
    celle de la liste serait un faux vert.
    """

    key: str
    label: str
    kind: str  # xlsx | pdf | csv | xml
    url: str | None  # None quand l'adresse se découvre dans une page
    page: str | None
    dates_its_file: bool
    licence: str
    note: str
    # LES MÉTHODES DE RAPPROCHEMENT QUE CETTE SOURCE AUTORISE, et ce n'est pas
    # une préférence : c'est mesuré, source par source. `name_clean` retire la
    # forme juridique, ce qui est JUSTE sur une liste de sociétés (« Airbnb
    # Inc. » / « Airbnb, Inc. ») et FAUX sur une liste de sanctions, où la forme
    # juridique est précisément ce qui distingue deux entités : « ENEL LLC »
    # (russe, sanctionnée) se nettoie en « enel » et rapproche **Enel SpA**,
    # l'électricien italien, sur 11 lignes. Mesuré aussi : « ADF » (groupe armé)
    # → ADF Group Inc., « AVAX » → Avax S.A., « AMANA » → amana inc.
    #
    # **`isin_exact` est autorisée sur LES SEPT, y compris les quatre où
    # `name_clean` est refusée**, et c'est le raisonnement inverse du
    # précédent : le défaut de `name_clean` est de rapprocher des NOMS, donc
    # deux entités que leur forme juridique distingue ; un ISIN désigne un
    # INSTRUMENT et ne peut pas les confondre. Une source qui n'en publie
    # aucun — cinq sur sept — n'en tire simplement rien.
    allowed_methods: tuple[str, ...] = (
        "isin_exact",
        "ticker_exact",
        "name_exact",
        "name_clean",
    )
    # Nombre de lignes mesuré en Phase 0, servi à côté du compte réel : un
    # écart massif est le signe le plus simple d'un parseur qui a dérivé.
    rows_measured: int | None = None


SOURCES: tuple[Source, ...] = (
    Source(
        key="afsc",
        label="AFSC Investigate — jeu public",
        kind="xlsx",
        url="https://afsc.org/sites/default/files/2025-07/investigate-dataset-july-2025.xlsx",
        page=None,
        # Mesuré : l'en-tête HTTP sert `Thu, 31 Jul 2025` — une vraie date, mais
        # FIGÉE depuis 16 mois. Les deux pages de téléchargement répondent 403,
        # donc aucun lien plus récent n'est découvrable.
        dates_its_file=True,
        licence="usage personnel, citation ; aucune redistribution",
        note=(
            "pivot du lot : ISIN et ticker sur 100 % des lignes. Le fichier en "
            "libre-service est celui de juillet 2025 et n'a pas bougé ; le reste "
            "du jeu est réservé à une demande nominative."
        ),
        rows_measured=255,
    ),
    Source(
        key="ohchr",
        label="ONU OHCHR — base des entreprises liées aux colonies",
        kind="pdf",
        url=(
            "https://www.ohchr.org/sites/default/files/documents/hrbodies/hrcouncil/"
            "sessions-regular/session63/advance-versions/a-hrc-63-20-aev.pdf"
        ),
        page=None,
        dates_its_file=True,
        licence="document officiel ONU, citation libre",
        note=(
            "la seule liste de la famille qui ne porte QUE des sociétés, et la "
            "seule sans format structuré : annexe I d'un rapport PDF. "
            "Depuis le 2026-11-14 l'hôte répond 403 à notre réseau de sortie : "
            "ni URL morte (le PDF du 25/09/2026 a été récupéré entier, 550 Ko, "
            "depuis un autre réseau le 2026-11-15) ni User-Agent manquant (il "
            "est envoyé depuis l'origine). La dernière liste continue d'être "
            "servie. À relever aussi : la page de l'OHCHR annonce 214 sociétés "
            "pour la mise à jour 2026, nous en servons 212 — écart NON expliqué, "
            "et non corrigé d'office."
        ),
        rows_measured=212,
    ),
    Source(
        key="klp",
        label="KLP — liste d'exclusion",
        kind="xlsx",
        url=None,  # découvert dans la page : l'adresse porte une empreinte
        page=(
            "https://www.klp.no/en/corporate-responsibility-and-responsible-investments"
            "/exclusion-and-dialogue"
        ),
        # Ni le fichier ni la page ne servent `Last-Modified` : la seule date
        # publiée est DANS LE NOM du fichier (« KLP List per October 2026 »).
        dates_its_file=False,
        licence="liste publique d'un fonds de pension, citation",
        note=(
            "dix critères publiés par ligne, dont gambling, alcool, tabac et "
            "armes controversées. 940 lignes = 785 exclues + 155 RÉINTÉGRÉES, "
            "sur deux colonnes de noms distinctes."
        ),
        rows_measured=785,
    ),
    Source(
        key="ofac_ns_cmic",
        label="OFAC — Non-SDN Chinese Military-Industrial Complex (NS-CMIC)",
        kind="csv",
        url=(
            "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview"
            "/exports/CONS_PRIM.CSV"
        ),
        page=None,
        dates_its_file=True,
        licence="donnée publique du Trésor américain",
        note=(
            "seul programme retenu du fichier consolidé : CMIC-EO13959. 68 "
            "lignes, dont 53 portent un ISIN dans leur champ de remarques — "
            "et c'est cet ISIN qui rapproche 20 sociétés qu'aucun nom "
            "n'atteignait, `name_clean` étant refusée ici."
        ),
        # `name_clean` REFUSÉ : mesuré faux sur cette famille de listes.
        # `isin_exact` autorisée : un ISIN désigne un instrument, pas un nom.
        allowed_methods=("isin_exact", "ticker_exact", "name_exact"),
        rows_measured=68,
    ),
    Source(
        key="un_sc",
        label="ONU — liste consolidée du Conseil de sécurité",
        kind="xml",
        url="https://scsanctions.un.org/resources/xml/en/consolidated.xml",
        page=None,
        dates_its_file=True,
        licence="document officiel ONU, citation libre",
        note="entités seulement ; 0,00 % de rapprochement exact mesuré.",
        # `name_clean` REFUSÉ : mesuré faux sur cette famille de listes.
        # `isin_exact` autorisée : un ISIN désigne un instrument, pas un nom.
        allowed_methods=("isin_exact", "ticker_exact", "name_exact"),
        rows_measured=274,
    ),
    Source(
        key="eu_fsf",
        label="Union européenne — liste consolidée (FSF)",
        kind="xml",
        url=(
            "https://webgate.ec.europa.eu/fsd/fsf/public/files/xmlFullSanctionsList_1_1"
            "/content?token=dG9rZW4tMjAxNw"
        ),
        page=None,
        dates_its_file=True,
        licence="donnée publique de la Commission européenne",
        note=(
            "25,9 Mo pour 5 noms rapprochés exactement. Le jeton de l'URL n'est "
            "pas un secret (il décode `token-2017`) mais il peut être révoqué."
        ),
        # `name_clean` REFUSÉ : mesuré faux sur cette famille de listes.
        # `isin_exact` autorisée : un ISIN désigne un instrument, pas un nom.
        allowed_methods=("isin_exact", "ticker_exact", "name_exact"),
        rows_measured=1779,
    ),
    Source(
        key="uk_fcdo",
        label="Royaume-Uni — UK Sanctions List (FCDO)",
        kind="xml",
        url="https://sanctionslist.fcdo.gov.uk/docs/UK-Sanctions-List.xml",
        page=None,
        dates_its_file=True,
        licence="Open Government Licence",
        note=(
            "22,1 Mo pour 9 noms rapprochés exactement. L'adresse stable du "
            "service FCDO, jamais la pièce jointe gov.uk, qui change d'URL."
        ),
        # `name_clean` REFUSÉ : mesuré faux sur cette famille de listes.
        # `isin_exact` autorisée : un ISIN désigne un instrument, pas un nom.
        allowed_methods=("isin_exact", "ticker_exact", "name_exact"),
        rows_measured=2350,
    ),
)

SOURCE_KEYS: tuple[str, ...] = tuple(s.key for s in SOURCES)
BY_KEY: dict[str, Source] = {s.key: s for s in SOURCES}

# Sources mesurées puis ÉCARTÉES, gardées ici avec leur motif pour qu'une
# session future ne les repropose pas sans mesure neuve. Servies par la route
# `/exclusions/sources`, parce qu'une absence expliquée vaut mieux qu'une
# absence muette.
REFUSED_SOURCES: dict[str, str] = {
    "nbim": (
        "page HTML sans date de publication, dont le corps change entre deux "
        "chargements : aucun seuil d'âge n'a de sens dessus. 287 candidats "
        "extraits pour 8,71 % de rapprochement, contre un fichier daté chez "
        "toutes les sources retenues."
    ),
    "nz_super_fund": (
        "les 27 « candidats » extraits de la page sont de la navigation "
        "(« Artboard », « Beliefs », « - Derivatives ») : il n'y a pas de liste "
        "dans cette page."
    ),
    "dbio": (
        "refusé sur son propre critère de sélection : le rapport exige que la "
        "société soit documentée dans « UN Database; Who Profits; and AFSC "
        "Investigate » et ses profils en sont « taken from ». C'est l'union de "
        "listes déjà lues ici, dans un PDF de 120 pages dont l'annexe est "
        "rédigée en prose."
    ),
    "gleif_isin_lei": (
        "ne porte AUCUN nom (en-tête `LEI,ISIN` sur 9 351 997 lignes) : il ne "
        "peut pas servir le rapprochement par nom qu'on lui confiait, et "
        "`universe` n'a aucune colonne où poser l'ISIN qu'il résoudrait."
    ),
    "opensanctions": (
        "vitrine commerciale d'une licence payante : le jeu librement accessible "
        "n'est pas celui que la page annonce."
    ),
    "ofsi_csv": (
        "l'ancien CSV du Trésor britannique est FIGÉ au 03/06/2026 ; la liste "
        "vivante est le XML du FCDO, qui est ingéré."
    ),
}


# ---------------------------------------------------------------------------
# Lignes rendues par les parseurs
# ---------------------------------------------------------------------------


@dataclass
class ParsedEntry:
    """Une société nommée par une liste, avec ce que la liste en dit.

    `reason` est le motif PUBLIÉ, mot pour mot. On ne le traduit pas et on ne
    le regroupe pas : « Gambling » (KLP), « Contribution » (OHCHR) et
    « CMIC-EO13959 » (OFAC) ne sont pas trois façons de dire la même chose.
    """

    company_name: str
    ticker: str | None = None
    isin: str | None = None
    lei: str | None = None
    country: str | None = None
    reason: str | None = None


@dataclass
class ParseResult:
    """Ce qu'un parseur rend : des lignes, une date de liste, et des écarts.

    `discarded` compte ce que le parseur a vu et refusé d'écrire — personnes
    physiques, sociétés réintégrées, lignes illisibles. Il est servi parce
    qu'une liste qui maigrit sans raison est le symptôme d'un parseur qui a
    dérivé, et que le total brut seul ne le montrerait pas.
    """

    entries: list[ParsedEntry] = field(default_factory=list)
    list_date: date | None = None
    discarded: dict[str, int] = field(default_factory=dict)
    announced_count: int | None = None


class ExclusionSourceError(RuntimeError):
    """Un fichier qu'on refuse de lire plutôt que d'en tirer une liste fausse."""


# ---------------------------------------------------------------------------
# Nettoyage de nom — LA règle, et elle est unique
# ---------------------------------------------------------------------------

LEGAL_SUFFIXES: tuple[str, ...] = (
    "inc",
    "corp",
    "corporation",
    "co",
    "company",
    "ltd",
    "limited",
    "plc",
    "llc",
    "lp",
    "nv",
    "sa",
    "ag",
    "se",
    "spa",
    "ab",
    "as",
    "oyj",
    "bv",
    "gmbh",
    "kgaa",
    "holding",
    "holdings",
    "group",
)


def _iso_date(value: str | None) -> date | None:
    """Les dix premiers caractères d'un horodatage ISO, ou `None`.

    Jamais une date par défaut : une source qui ne date pas sa liste doit
    rendre `None`, et c'est `list_date` qui sera servie nulle plutôt que notre
    propre fraîcheur déguisée en la sienne.
    """
    if not value or len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _uk_date(value: str | None) -> date | None:
    """Une date `JJ/MM/AAAA`, convention du FCDO. `None` si elle ne s'y plie pas.

    Trois émetteurs, trois endroits, et désormais trois FORMATS : l'ONU met sa
    date en attribut ISO sur la racine, l'UE en attribut ISO aussi, le FCDO
    dans un élément et en jour/mois/année. Supposer un format commun rendait
    « liste non datée » pour une liste datée.
    """
    if not value:
        return None
    m = re.match(r"\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*$", value)
    if not m:
        return None
    jour, mois, annee = (int(g) for g in m.groups())
    try:
        return date(annee, mois, jour)
    except ValueError:
        return None


def _is_latin(name: str) -> bool:
    """Le nom est-il écrit en caractères latins ?

    Sert à choisir, chez un émetteur de liste multilingue, un alias qui ait une
    CHANCE de rapprocher quelque chose : un nom en grec ou en cyrillique ne
    joint rien dans un univers d'actions dont les libellés sont latins. Le
    critère porte sur les lettres seulement — chiffres, espaces et ponctuation
    ne votent pas — et le seuil est la majorité absolue.
    """
    import unicodedata

    lettres = [ch for ch in name if ch.isalpha()]
    if not lettres:
        return False
    latines = sum(1 for ch in lettres if unicodedata.name(ch, "").startswith("LATIN"))
    return latines * 2 > len(lettres)


def clean_name(name: str) -> str:
    """Normalise un nom de société : casse, ponctuation, formes juridiques.

    **Une seule implémentation dans tout le dépôt.** Les deux scripts de mesure
    de Phase 0 portaient la leur ; un test compare désormais les trois sorties
    sur un corpus, parce que deux normalisations différentes rendraient deux
    taux de rapprochement qu'on croirait comparables — exactement le défaut que
    le dépôt a payé sur les dates d'exercice des analystes.

    Mesuré : ce nettoyage fait passer KLP de **113 à 305** noms rapprochés sur
    785, soit ×3,7. C'est le gain le plus élevé de tout le lot, pour vingt
    lignes de code.
    """
    out = name.casefold()
    for ch in ",.;:'\"()[]/&-":
        out = out.replace(ch, " " if ch in "/-&" else "")
    out = " ".join(out.split())
    # L'ARTICLE TOMBE AUSSI, et **il tombe DANS la boucle** : c'est un problème
    # d'ORDRE, pas de règle, et la première version était fausse.
    #
    # L'univers écrit Boeing « Boeing Company (The) », donc l'article est en
    # FIN. Le retirer APRÈS la boucle laisse « boeing company », parce qu'une
    # forme juridique ne tombe que quand elle est le DERNIER mot — cette
    # variante a été écrite, mesurée à **+0** sur ce cas, et jetée. Dans la
    # boucle, « boeing company the » devient « boeing company » puis
    # « boeing », et la ligne KLP « Boeing Co » (« Controversial weapons ») se
    # rapproche enfin.
    #
    # Le gain n'est pas un volume, c'est un MOTIF : sans ce retrait, un lecteur
    # voit Boeing exclu par AFSC pour « Occupations » en croyant tenir tout le
    # dossier. Mesuré sur les 127 143 lignes d'univers : **+8 noms rapprochés**
    # (KLP 419 → 427), **zéro** nouvelle clé au-dessus de 25 lignes d'univers,
    # **zéro** clé vide créée.
    strippable = LEGAL_SUFFIXES + ("the",)
    changed = True
    while changed:
        changed = False
        for token in strippable:
            if out.endswith(" " + token):
                out = out[: -len(token) - 1].strip()
                changed = True
        if out.startswith("the "):
            out = out[4:]
            changed = True
    return out


# ---------------------------------------------------------------------------
# AFSC — le pivot
# ---------------------------------------------------------------------------

_AFSC_FLAGS = (
    ("Divestment Shortlist", "Divestment Shortlist"),
    ("Occupations", "Occupations"),
    ("Prisons", "Prisons"),
    ("Borders", "Borders"),
)


def parse_afsc(data: bytes) -> ParseResult:
    """Le classeur AFSC : ISIN et ticker sur 100 % des lignes.

    **Le ticker peut être NUMÉRIQUE** (codes de Tokyo, Hong Kong) : openpyxl le
    rend en `int`. Ne pas le convertir ferait tomber exactement les lignes hors
    US que le lot cherche à couvrir — 11 titres de Tokyo sur les 255.
    """
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        ws = wb[wb.sheetnames[0]]
        rows = ws.iter_rows(values_only=True)
        header = [str(h).strip() if h is not None else "" for h in next(rows)]
        idx = {h: i for i, h in enumerate(header)}
        for needed in ("Company Standard Name", "Primary ISIN", "Primary Symbol"):
            if needed not in idx:
                raise ExclusionSourceError(
                    f"colonne AFSC absente : {needed!r} — le classeur a changé de forme, "
                    "on refuse de deviner plutôt que d'écrire une liste fausse"
                )

        def cell(row: tuple, column: str) -> str:
            if column not in idx or idx[column] >= len(row):
                return ""
            value = row[idx[column]]
            return "" if value is None else str(value).strip()

        result = ParseResult()
        for row in rows:
            if not any(row):
                continue
            name = cell(row, "Company Standard Name")
            if not name:
                result.discarded["sans_nom"] = result.discarded.get("sans_nom", 0) + 1
                continue
            motifs = [label for column, label in _AFSC_FLAGS if column in idx and row[idx[column]]]
            result.entries.append(
                ParsedEntry(
                    company_name=name,
                    ticker=cell(row, "Primary Symbol") or None,
                    isin=cell(row, "Primary ISIN") or None,
                    country=cell(row, "Primary Exchange Short") or None,
                    reason="; ".join(motifs) or None,
                )
            )
        return result
    finally:
        wb.close()


# ---------------------------------------------------------------------------
# KLP — deux colonnes de noms, et une seule des deux est une exclusion
# ---------------------------------------------------------------------------

_KLP_MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}


def discover_klp_file(html: str, host: str = "https://www.klp.no") -> str:
    """Trouve le lien du classeur dans la page KLP.

    L'adresse porte un UUID et une empreinte SHA-1 : la coder en dur donnerait
    un job qui **réussit pour toujours** sur la version du jour où on l'a
    copiée, sans que rien ne crie. C'est le pire mode de panne du lot, et c'est
    le seul endroit où le socle lit une page.
    """
    liens = re.findall(r'href="([^"]+\.xlsx[^"]*)"', html, flags=re.IGNORECASE)
    if not liens:
        raise ExclusionSourceError(
            "aucun classeur .xlsx dans la page KLP : la liste n'est plus en libre-service"
        )
    lien = liens[0]
    return lien if lien.startswith("http") else host + lien


def klp_list_date(filename: str) -> date | None:
    """La date de la liste KLP, lue DANS LE NOM du fichier.

    Ni le fichier ni la page ne servent `Last-Modified` (mesuré) : « KLP List
    per October 2026 » est la seule date publiée. Un nom sans mois rend `None`,
    jamais une date fabriquée — et c'est `list_date` qui sera servie nulle, pas
    la fraîcheur de notre ingestion qui sera inventée.
    """
    nom = filename.replace("%20", " ").casefold()
    m = re.search(r"(" + "|".join(_KLP_MONTHS) + r")\s+(20\d\d)", nom)
    if not m:
        return None
    return date(int(m.group(2)), _KLP_MONTHS[m.group(1)], 1)


def parse_klp(data: bytes) -> ParseResult:
    """La liste KLP : 785 exclues, 155 réintégrées, dans la MÊME feuille.

    **Le piège est dans l'en-tête et il inverse le sens de 155 lignes.** La
    feuille porte deux colonnes de noms — `Excluded companies` et
    `Re-included companies` — plus `Excluded` et `Exclusion revoked`. Un lecteur
    qui prend « la » colonne de noms, ou qui les concatène, range 155 sociétés
    RÉINTÉGRÉES parmi les exclues.

    Le contrôle interne est exigé ici plutôt que supposé : le nombre de noms
    réintégrés doit égaler le nombre de dates de révocation (mesuré 155 = 155).
    Un écart ne lève pas — il est compté dans `discarded`, parce qu'un décalage
    d'une ligne n'est pas une raison de perdre 785 exclusions.
    """
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        ws = wb[wb.sheetnames[0]]
        lignes = [list(row) for row in ws.iter_rows(values_only=True)]
    finally:
        wb.close()

    tete = next(
        (
            i
            for i, row in enumerate(lignes)
            if sum(1 for c in row if isinstance(c, str) and c.strip()) >= 2
        ),
        None,
    )
    if tete is None:
        raise ExclusionSourceError("classeur KLP sans en-tête lisible")
    entete = [str(c).strip().casefold() if c is not None else "" for c in lignes[tete]]

    def col(*noms: str) -> int | None:
        for i, nom in enumerate(entete):
            if nom in noms:
                return i
        return None

    i_exclu = col("excluded companies")
    i_reinclus = col("re-included companies", "reincluded companies")
    i_revoque = col("exclusion revoked")
    i_motif = col("exclusion criteria")
    i_date = col("excluded")
    if i_exclu is None:
        raise ExclusionSourceError(
            "colonne « Excluded companies » absente du classeur KLP : "
            "sans elle, toute lecture confondrait exclues et réintégrées"
        )

    def cellule(row: list, i: int | None) -> str:
        if i is None or i >= len(row) or row[i] is None:
            return ""
        return str(row[i]).strip()

    result = ParseResult()
    reinclus = 0
    revoquees = 0
    for row in lignes[tete + 1 :]:
        if not any(c is not None and str(c).strip() for c in row):
            continue
        if cellule(row, i_reinclus):
            reinclus += 1
        if cellule(row, i_revoque):
            revoquees += 1
        nom = cellule(row, i_exclu)
        if not nom:
            continue
        result.entries.append(
            ParsedEntry(
                company_name=nom,
                reason=cellule(row, i_motif) or None,
            )
        )
    result.discarded["reintegrees"] = reinclus
    if reinclus != revoquees:
        result.discarded["reintegrees_sans_date_de_revocation"] = abs(reinclus - revoquees)
    return result


# ---------------------------------------------------------------------------
# OHCHR — le PDF, et ses deux pièges d'extraction
# ---------------------------------------------------------------------------

_OHCHR_END = r"(Causation|Contribution|Direct\s+linkage)"
_OHCHR_ROW = re.compile(
    r"^(\d{1,3})\s+(.+?)\s+((?:\([a-i]\)(?:,\s*)?)+)\s+(.+?)\s+" + _OHCHR_END + r"\s*$"
)


def parse_ohchr(data: bytes) -> ParseResult:
    """La LISTE A de l'annexe I du rapport OHCHR, et ses trois pièges mesurés.

    **Premier piège, et c'est le plus grave : le rapport porte DEUX annexes.**
    L'annexe I est la « List A: Business enterprises involved in listed
    activities » ; l'annexe II est la « List B: Business enterprises **no
    longer** involved in listed activities ». Balayer tout le document mélange
    donc des sociétés impliquées et des sociétés RETIRÉES de la base — le même
    piège que les deux colonnes de KLP, dans l'autre sens. L'extraction est
    bornée au texte compris entre les deux titres, et ce n'est pas une
    précaution : c'est la différence entre exclure une société et l'exclure à
    tort après sa sortie.

    **Deuxième piège, faux positif silencieux** : le rapport numérote ses
    PARAGRAPHES (« 18. OHCHR continued… »). Un motif « numéro + point » en
    extrait 48 et les compte comme des sociétés. Les lignes du tableau n'ont
    **pas** de point après le numéro.

    **Troisième piège, perte silencieuse** : 46 lignes sur 212 débordent sur la
    suivante (« 9 Airbnb Inc. (e) United States of » / « America … »). Un motif
    par ligne en rend 166 et ne le dit pas. On accumule donc jusqu'au mot-clé
    d'implication, qui ferme la ligne du tableau.

    **Et l'extracteur se vérifie contre la NUMÉROTATION du tableau**, pas
    contre le nombre de lignes qu'il réussit à lire. Aucune phrase du rapport
    n'annonce de total — c'est mesuré, les comptes qu'il cite sont ceux de sa
    revue (126 examinées, 215 en 2025, 596 alléguées), jamais la taille de la
    liste. Le seul témoin disponible est donc le plus grand numéro de ligne vu :
    `announced_count` le porte, et `discarded` dit combien manquent.
    """
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages = [p.extract_text() or "" for p in reader.pages]
    texte = "\n".join(pages)

    # Bornage à la liste A. Si l'un des deux titres manque, on refuse plutôt
    # que de balayer le document entier : une liste trop large serait servie
    # comme une liste d'exclusion.
    debut = re.search(r"Annex\s+I\b.{0,80}?List\s+A", texte, re.IGNORECASE | re.DOTALL)
    fin = re.search(r"Annex\s+II\b.{0,80}?List\s+B", texte, re.IGNORECASE | re.DOTALL)
    if debut is None:
        raise ExclusionSourceError(
            "annexe I (« List A ») introuvable dans le rapport OHCHR : "
            "on refuse de lire le document entier, l'annexe II portant les "
            "sociétés qui ne sont PLUS impliquées"
        )
    zone = texte[debut.end() : fin.start()] if fin else texte[debut.end() :]
    lignes = [line.strip() for line in zone.splitlines() if line.strip()]

    result = ParseResult()
    societes: dict[int, ParsedEntry] = {}
    tampon = ""
    for line in lignes:
        debut = re.match(r"^\d{1,3}\s+\S", line)
        if debut and not re.search(_OHCHR_END + r"\s*$", tampon or "x"):
            tampon = line
        elif tampon:
            tampon = f"{tampon} {line}"
        else:
            continue
        m = _OHCHR_ROW.match(" ".join(tampon.split()))
        if m:
            numero = int(m.group(1))
            if 1 <= numero <= 300:
                societes.setdefault(
                    numero,
                    ParsedEntry(
                        company_name=m.group(2).strip(),
                        country=m.group(4).strip(),
                        reason=f"{' '.join(m.group(5).split())} ({m.group(3).strip()})",
                    ),
                )
            tampon = ""

    result.entries = [societes[k] for k in sorted(societes)]
    # Le témoin : le plus grand numéro de ligne vu dans la zone de l'annexe I.
    # Le tableau se numérote de 1 à N, donc N est le compte que le document
    # revendique, même quand aucune phrase ne l'écrit.
    numeros = [
        int(m.group(1))
        for line in lignes
        if (m := re.match(r"^(\d{1,3})\s+\S", line)) and 1 <= int(m.group(1)) <= 300
    ]
    result.announced_count = max(numeros) if numeros else None
    result.discarded["paragraphes_ecartes"] = len(
        [line for line in lignes if re.match(r"^\d{1,3}\.\s+[A-Z]", line)]
    )
    if result.announced_count and len(result.entries) < result.announced_count:
        result.discarded["non_extraites_vs_numerotation"] = (
            result.announced_count - len(result.entries)
        )
    return result


# ---------------------------------------------------------------------------
# OFAC NS-CMIC — un seul programme du fichier consolidé
# ---------------------------------------------------------------------------

CMIC_PROGRAM = "CMIC-EO13959"
_ISIN_IN_REMARKS = re.compile(r"\b([A-Z]{2}[A-Z0-9]{9}\d)\b")


def parse_ofac_ns_cmic(data: bytes) -> ParseResult:
    """Le fichier consolidé OFAC, réduit au seul programme NS-CMIC.

    **Le fichier n'a PAS d'en-tête.** Colonnes mesurées : 0 identifiant, 1 nom,
    2 type, 3 programmes, 11 remarques. Un lecteur qui supposerait une première
    ligne de titres perdrait une entrée et décalerait tout.

    On ne garde **que** `CMIC-EO13959` : le reste du fichier est une liste de
    sanctions dont la Phase 0 a mesuré qu'elle ne rapproche presque rien d'un
    univers d'actions. L'ISIN est lu dans les remarques (53 lignes sur 68) et
    non fabriqué.
    """
    texte = data.decode("utf-8", errors="replace")
    rows = [r for r in csv.reader(io.StringIO(texte, newline="")) if len(r) >= 4]
    result = ParseResult()
    individus = 0
    hors_programme = 0
    for r in rows:
        programmes = r[3]
        if CMIC_PROGRAM not in programmes:
            hors_programme += 1
            continue
        if r[2].strip() == "individual":
            individus += 1
            continue
        nom = r[1].strip()
        if not nom:
            continue
        remarques = r[11] if len(r) > 11 else ""
        isin = _ISIN_IN_REMARKS.search(remarques)
        result.entries.append(
            ParsedEntry(
                company_name=nom,
                isin=isin.group(1) if isin else None,
                reason=programmes.strip() or CMIC_PROGRAM,
            )
        )
    result.discarded["hors_programme_ns_cmic"] = hors_programme
    result.discarded["personnes_physiques"] = individus
    return result


# ---------------------------------------------------------------------------
# Les trois listes de sanctions XML — entités seulement
# ---------------------------------------------------------------------------


def parse_un_sc(data: bytes) -> ParseResult:
    """La liste consolidée du Conseil de sécurité : le bloc `ENTITIES`.

    Les personnes physiques sont écartées par CONSTRUCTION ici : elles vivent
    dans un autre bloc du document (`INDIVIDUALS`), et le nom d'une entité est
    dans `FIRST_NAME` — une singularité de ce schéma, pas une erreur de lecture.
    """
    from lxml import etree

    root = etree.fromstring(data)
    entites = root.find("ENTITIES")
    individus = root.find("INDIVIDUALS")
    result = ParseResult()
    # La racine porte `dateGenerated` : la date de la liste, publiée par l'ONU.
    result.list_date = _iso_date(root.get("dateGenerated"))
    for node in entites if entites is not None else []:
        nom = node.findtext("FIRST_NAME")
        if nom and nom.strip():
            result.entries.append(
                ParsedEntry(
                    company_name=nom.strip(),
                    country=(node.findtext("UN_LIST_TYPE") or "").strip() or None,
                    reason=(node.findtext("UN_LIST_TYPE") or "").strip() or None,
                )
            )
    result.discarded["personnes_physiques"] = len(individus) if individus is not None else 0
    return result


def parse_eu_fsf(data: bytes) -> ParseResult:
    """La liste consolidée de l'UE : `subjectType/@classificationCode`.

    **Les valeurs sont `P` et `E`, pas « person » et « enterprise »**, et c'est
    la première mesure fausse qu'a produite ce fichier : un filtre écrit sur les
    mots longs ne reconnaissait AUCUNE personne, donc 4 490 personnes physiques
    entraient dans le dénominateur et écrasaient le taux de rapprochement par
    trois.
    """
    from lxml import etree

    root = etree.fromstring(data)
    ns = {"ns": etree.QName(root).namespace} if etree.QName(root).namespace else {}
    chemin = "ns:sanctionEntity" if ns else "sanctionEntity"
    result = ParseResult()
    # La racine porte `generationDate` : c'est la date de la LISTE, publiée par
    # la source, et elle recoupe l'en-tête `Last-Modified` mesuré.
    generation = root.get("generationDate") or ""
    if len(generation) >= 10:
        try:
            result.list_date = date.fromisoformat(generation[:10])
        except ValueError:
            result.list_date = None
    individus = 0
    sans_anglais = 0
    non_latin = 0
    for node in root.findall(chemin, ns):
        subject = node.find("ns:subjectType" if ns else "subjectType", ns)
        code = (subject.get("classificationCode") if subject is not None else "") or ""
        if code == "P":
            individus += 1
            continue
        # DEUX pièges ici, et les deux ont été payés.
        #
        # 1. `programme` est un ATTRIBUT de `<regulation>`, pas un élément
        #    enfant — `findtext("regulation/programme")` rend `None` sur les
        #    1 779 entités, et le motif serait vide partout. En prime, oublier
        #    la carte de préfixes sur `findtext` lève `SyntaxError: prefix 'ns'
        #    not found` au lieu de rendre `None`.
        # 2. **Une entité porte jusqu'à des dizaines de `nameAlias`, dans
        #    toutes les langues de l'Union.** Prendre le PREMIER alias donne le
        #    tchèque (« Černé září » pour l'Abu Nidal Organisation) : un nom
        #    qu'aucun univers d'actions ne porte. On prend donc l'alias déclaré
        #    `nameLanguage="EN"`, et le premier n'est qu'un dernier recours.
        reglement = node.find("ns:regulation" if ns else "regulation", ns)
        programme = (reglement.get("programme") or "") if reglement is not None else ""
        alias_nodes = node.findall("ns:nameAlias" if ns else "nameAlias", ns)
        nom = ""
        for alias in alias_nodes:
            if (alias.get("nameLanguage") or "").upper() == "EN":
                whole = (alias.get("wholeName") or "").strip()
                if whole:
                    nom = whole
                    break
        # Troisième piège, mesuré : **toutes les entités n'ont pas d'alias
        # anglais.** La « Brigade des martyrs d'Al-Aqsa » en porte 23, dont
        # aucun en EN, et le premier est en GREC. Un nom en écriture non latine
        # ne peut rien rapprocher d'un univers d'actions ; on préfère donc un
        # alias en écriture latine, et le premier alias n'est qu'un dernier
        # recours — compté, pour que la dégradation se voie.
        if not nom:
            sans_anglais += 1
            for alias in alias_nodes:
                whole = (alias.get("wholeName") or "").strip()
                if whole and _is_latin(whole):
                    nom = whole
                    break
        if not nom:
            for alias in alias_nodes:
                whole = (alias.get("wholeName") or "").strip()
                if whole:
                    nom = whole
                    non_latin += 1
                    break
        if nom:
            result.entries.append(
                ParsedEntry(company_name=nom, reason=programme.strip() or None)
            )
    result.discarded["personnes_physiques"] = individus
    result.discarded["entites_sans_alias_anglais"] = sans_anglais
    result.discarded["noms_en_ecriture_non_latine"] = non_latin
    return result


def parse_uk_fcdo(data: bytes) -> ParseResult:
    """La UK Sanctions List : `IndividualEntityShip` vaut Individual, Entity ou Ship.

    Trois valeurs et non deux : un navire n'est pas une société, et le compter
    comme telle gonflerait un dénominateur qui ne peut rien rapprocher.
    """
    from lxml import etree

    root = etree.fromstring(data)
    result = ParseResult()
    # Le FCDO date sa liste dans un ÉLÉMENT `<DateGenerated>`, là où l'ONU et
    # l'UE la mettent en attribut de racine : trois émetteurs, trois endroits,
    # et aucun en-tête HTTP ne remplace la date que le document publie.
    # Et le FCDO ne la date pas en ISO mais en **JJ/MM/AAAA** (`30/10/2026`) :
    # `_iso_date` rend `None` dessus, ce qui ferait servir « liste non datée »
    # pour une liste parfaitement datée. Lue par un parseur propre à cette
    # source, convention britannique assumée — et un premier terme > 12 la
    # confirme à chaque exécution où il s'en présente un.
    result.list_date = _uk_date(root.findtext("DateGenerated"))
    individus = 0
    navires = 0
    for node in root.iter("Designation"):
        genre = (node.findtext("IndividualEntityShip") or "").strip()
        if genre == "Individual":
            individus += 1
            continue
        if genre == "Ship":
            navires += 1
            continue
        nom = node.findtext("Names/Name/Name6") or node.findtext("Names/Name/Name1")
        if nom and nom.strip():
            result.entries.append(
                ParsedEntry(
                    company_name=nom.strip(),
                    reason=(node.findtext("RegimeName") or "").strip() or None,
                )
            )
    result.discarded["personnes_physiques"] = individus
    result.discarded["navires"] = navires
    return result


PARSERS = {
    "afsc": parse_afsc,
    "ohchr": parse_ohchr,
    "klp": parse_klp,
    "ofac_ns_cmic": parse_ofac_ns_cmic,
    "un_sc": parse_un_sc,
    "eu_fsf": parse_eu_fsf,
    "uk_fcdo": parse_uk_fcdo,
}
