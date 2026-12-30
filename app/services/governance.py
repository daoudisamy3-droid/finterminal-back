"""Gouvernance : logique pure de mise en forme du proxy annuel (DEF 14A).

Ce module ne fait AUCUN appel réseau. Il reçoit des objets déjà lus par
`app.services.edgar` et rend des dictionnaires JSON-sérialisables, ce qui le
rend testable sur des fixtures réelles capturées sur EDGAR.

--------------------------------------------------------------------------
CE QUE CE MODULE NE SORT PAS, ET POURQUOI (mesuré sur 20 émetteurs)
--------------------------------------------------------------------------
Trois champs d'edgartools sont volontairement absents du payload. Ils ont
l'air disponibles ; ils ne le sont pas. Ne pas les re-proposer :

- `beneficial_ownership` — rempli sur 7/10 du panel, mais `percent_of_class`
  vaut **exactement 0,50 sur toutes les lignes `director_officer`** d'AAPL et
  de MSFT, et se mêle aux vraies valeurs chez NVDA, RDDT et PLTR. C'est
  l'astérisque « moins de 1 % » du proxy transformé en nombre. Rien ne
  distingue en bande un vrai 0,5 % d'un faux, donc rien n'est servable. Les
  vrais pourcentages de détention vivent dans `/ownership-filings` (13D/13G).

- `audit_fees` — 7/10 rendent un objet, mais **2/10 seulement** portent un
  montant, `auditor_name` est vide sur 6 des 7, et l'unité est ambiguë sans
  marqueur : KO rend 30 587 (des milliers), PLTR 6 611 090 (des dollars).
  Deux émetteurs exploitables et une unité indécidable ne font pas un champ.

- `named_executives` — 1/10 le remplit (AAPL, 26 lignes), et sur ces 26
  lignes `total_comp` et `actually_paid_comp` sont à `None`. Ce n'est pas un
  champ optionnel, c'est un champ vide. La rémunération par dirigeant vient
  de `summary_compensation_table`.

TODO — série pluriannuelle du pay ratio. Elle serait lisible (AAPL : 672 →
650 → 533 sur trois exercices, KO : 1799 → 1980 → 1739) mais chaque exercice
supplémentaire demande de parser un proxy de plus : mesuré, trois dépôts
coûtent 21,8 s sur AAPL, 20,7 s sur RIVN et 18,4 s sur KO, au plafond mural
ou au-dessus. Hors de portée d'un endpoint synchrone ; candidat à une tâche
de fond. En attendant, `pay_vs_performance` porte gratuitement la trajectoire
de rémunération du dirigeant sur toute la profondeur du dépôt.
"""

from __future__ import annotations

import html
import itertools
import math
import re
import threading
import unicodedata
import weakref
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import replace
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, NamedTuple

from app.services import cik_resolution

# Seule forme retenue. Sur 20 émetteurs sondés, aucune autre n'apparaît :
# ni `DEFM14A` (proxy de fusion) ni `DEFR14A` (révision). `DEFA14A` existe
# bien (5 chez JPM, 3 chez BAC) mais ce sont des documents COMPLÉMENTAIRES —
# les parser rendrait un ProxyStatement quasi vide.
PROXY_FORM = "DEF 14A"

# Bornes de sortie. Le proxy est un document annuel : ces plafonds ne mordent
# sur aucun émetteur du panel (max observé : 13 lignes de rémunération chez
# MSFT, 12 administrateurs chez NVDA, 10 résolutions chez MSFT). Ils existent
# pour borner la réponse sur les ~7 700 émetteurs jamais testés.
MAX_COMPENSATION_ROWS = 60
MAX_DIRECTOR_ROWS = 60
MAX_PROPOSALS = 40

# Tolérance de recoupement entre `ceo_compensation` et `peo_total_comp`.
# Serrée : ce sont deux lectures du MÊME chiffre. JPM, le pire cas conforme du
# panel, diverge de 0,03 % (40 644 723 contre 40 632 724) — un arrondi de
# publication. Au-delà, ce n'est plus un arrondi.
CEO_COMP_TOLERANCE = 0.01

# Tolérance sur le recoupement `ratio ≈ ceo / median`. Lâche : le ratio est
# publié arrondi à l'entier, donc un écart de quelques dixièmes de pourcent
# est normal (AAPL : 532,6 recalculé contre 533 publié).
RATIO_TOLERANCE = 0.05

DISCLAIMER = (
    "Données extraites du dernier proxy annuel (DEF 14A) déposé à la SEC, "
    "telles que publiées par l'émetteur. Le pay ratio et la rémunération "
    "portent sur un seul exercice — celui du proxy ; la série pay-vs-performance "
    "porte sur les exercices que ce même dépôt couvre. La politique de trading "
    "des initiés, le calendrier des attributions et la composition des pairs "
    "sont les valeurs balisées par l'émetteur ; non balisé = null, jamais "
    "« non ». Aucun retraitement, aucun classement, aucun avis."
)


def clean_text(value: Any) -> str | None:
    """Texte de proxy → texte affichable, ou None s'il ne reste rien.

    Les documents SEC sont truffés d'espaces insécables et d'apostrophes
    typographiques : edgartools rend littéralement `The\\xa0Vanguard\\xa0Group`
    et `Mr.\\xa0Huffman`. Un nbsp traverse JSON sans bruit et casse la coupure
    de ligne côté front ; une apostrophe U+2019 casse les comparaisons de
    chaînes. On normalise ici, une fois, plutôt que dans chaque composant.

    NFKC réduit aussi les ligatures et les variantes de largeur que certains
    déposants utilisent. La casse et la ponctuation utile sont préservées :
    ce n'est pas une clé de recherche, c'est un libellé.
    """
    if value is None:
        return None
    text = unicodedata.normalize("NFKC", str(value))
    text = text.replace("’", "'").replace("‘", "'")
    text = text.replace("“", '"').replace("”", '"')
    text = text.replace("–", "-").replace("—", "-")
    # NFKC transforme déjà U+00A0 en espace ordinaire ; les autres espaces
    # exotiques (U+2007, U+202F) y survivent parfois.
    text = re.sub(r"\s+", " ", text).strip()
    return text or None


def coerce_money(value: Any) -> float | None:
    """Montant monétaire : Decimal en interne, float en sortie JSON.

    Le zéro est **conservé**, contrairement à `ownership.coerce_disclosed`.
    Les deux règles sortent du même principe « null ≠ 0 », appliqué dans le
    bon sens à chaque fois : un détenteur de bloc à 0 % est un trou de
    parsing, mais un dirigeant à 0 $ de salaire est un fait courant (Jensen
    Huang, Steve Jobs) et l'écraser en `null` effacerait l'information.

    Le passage par `str` avant `Decimal` est obligatoire : edgartools rend des
    `numpy.float64`, et `Decimal(np.float64(1e11))` traîne la poussière
    binaire du float. `Decimal(str(...))` rend la valeur décimale imprimée.
    """
    if value is None:
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not number.is_finite():
        return None
    return float(number)


def coerce_ratio(value: Any) -> float | int | None:
    """Ratio sans unité. Reste entier quand il l'est.

    Le pay ratio n'est pas un montant : lui appliquer `coerce_money` le
    sortirait en `533.0` alors que les 16 émetteurs du panel qui le publient
    le publient entier. Le flottant est conservé pour les rares déposants qui
    arrondissent au dixième — on ne force pas l'entier, on ne l'invente pas
    non plus.
    """
    if value is None:
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not number.is_finite():
        return None
    return int(number) if number == number.to_integral_value() else float(number)


def coerce_int(value: Any) -> int | None:
    """Entier (exercice, numéro de résolution), None si illisible."""
    if value is None:
        return None
    try:
        return int(Decimal(str(value)))
    except (InvalidOperation, TypeError, ValueError):
        return None


def select_proxy(
    submissions: Any, kinds: dict[str, str | None] | None = None
) -> dict[str, Any] | None:
    """Choisit le dernier DEF 14A dans l'index `submissions`, sans réseau.

    `kinds` : ce que disent les documents lus quand l'index ne suffit pas (D203-26), par
    numéro d'accession. Cf. `circulars_to_read`.

    C'est le cœur de la performance de l'endpoint. `Company.get_filings(
    form="DEF 14A")` mesuré à froid coûte 10,8 s sur JPM et jusqu'à 39,6 s —
    au-dessus de tout plafond tenable, donc JPM ne se servirait jamais et son
    cache ne se peuplerait jamais (l'ornière de PR #24). Or `submissions`,
    déjà téléchargé et caché 24 h par `/filings`, porte l'accession qu'il
    nous faut : la sélection retombe à 0,10 s.

    Rend None si le bloc `recent` ne contient aucun proxy. Deux causes très
    différentes, que l'appelant distingue avec `has_extra_pages` :
    l'émetteur n'a jamais déposé de proxy, ou son proxy est sorti de la
    fenêtre glissante de 12 mois de `recent`.
    """
    if not isinstance(submissions, dict):
        return None
    filings = submissions.get("filings")
    recent = filings.get("recent") if isinstance(filings, dict) else None
    if not isinstance(recent, dict):
        return None

    forms = recent.get("form") or []
    dates = recent.get("filingDate") or []
    accessions = recent.get("accessionNumber") or []
    if not (len(forms) == len(dates) == len(accessions)):
        return None

    # `recent` est trié du plus récent au plus ancien : le premier gagne.
    for index, form in enumerate(forms):
        if str(form).strip().upper() != PROXY_FORM:
            continue
        accession = str(accessions[index]).strip()
        if not accession:
            continue
        latest = index
        index = _annual_circular(recent, latest)
        if kinds:
            index = _circular_by_kind(recent, latest, index, kinds)
        accession = str(accessions[index]).strip()
        # Le CIK est celui de la LIGNE quand l'index est fusionné, et ce n'est
        # pas un raffinement : mesuré, la même accession lue avec le CIK de
        # l'en-tête fait échouer CHAQUE champ en `FilingNotFoundError` et rend un
        # payload quasi vide en 0,4 s — rapide, plausible, silencieusement
        # dégradé, sans qu'aucune exception ne remonte. Cf.
        # `docs/phase0/cik-cinq-familles.md` §3.
        line_cik = cik_resolution.row_cik(recent, accession)
        entity = None
        if line_cik is not None:
            # Le nom vit à la RACINE de l'index fusionné, pas dans une colonne :
            # deux valeurs répétées sur un millier de lignes coûtaient 20 Ko et
            # faisaient refuser `/filings` au plafond MCP.
            names = submissions.get(cik_resolution.MERGED_ENTITY_NAMES)
            if isinstance(names, dict):
                entity = names.get(line_cik)
        later = None
        if latest < index:  # D203-18 : écartée, mais nommée
            passed_over = str(accessions[latest]).strip()
            later = {
                "form": PROXY_FORM,
                "filed_date": str(dates[latest]),
                "accession_number": passed_over,
                "edgar_url": edgar_index_url(
                    cik_resolution.row_cik(recent, passed_over) or submissions.get("cik"),
                    passed_over,
                ),
            }
        return {
            "form": str(forms[index]).strip().upper(),
            "filed_date": str(dates[index]),
            "accession_number": accession,
            "cik": coerce_int(line_cik if line_cik is not None else submissions.get("cik")),
            "entity_name": clean_text(
                entity if entity is not None else submissions.get("name")
            ),
            "later_filing": later,
        }
    return None


# D203-18 : une annuelle suit la précédente d'environ un an. Au-delà de 300 jours, la dernière
# circulaire non balisée peut être la nouvelle annuelle (FLNT, 377 jours).
_SAME_CYCLE_DAYS = 300


def _annual_circular(recent: dict[str, Any], latest: int) -> int:
    """La ligne de la circulaire annuelle, quand la dernière DEF 14A n'en est pas une (D203-18).

    Une convocation extraordinaire se dépose sous la même forme que l'annuelle et la cachait :
    la fiche de MOD sortait vide. L'annuelle balise la paie contre la performance, la
    convocation ne balise rien, et l'index le dit (`isInlineXBRL`). Sans la colonne, ou sans
    circulaire balisée dans le même cycle, `latest` reste choisie.

    Un rapport annuel déposé entre les deux clôt un exercice de plus : `latest` peut être la
    nouvelle annuelle, non balisée (ATXG, ELAB, RHEP, VTSI), et l'on servirait l'exercice
    d'avant. Un fonds (dossier 811- ou 814-) ne balise pas de paie mais parfois une
    convocation (OCSL). `docs/phase0/mauvaise-circulaire.md`.
    """
    marks = recent.get("isInlineXBRL") or []
    files = recent.get("fileNumber") or []
    forms, dates = recent["form"], [str(d) for d in recent["filingDate"]]
    if len(marks) != len(forms) or marks[latest]:
        return latest
    if len(files) == len(forms) and str(files[latest]).startswith(("811-", "814-")):
        return latest
    for index, form in enumerate(forms):
        if str(form).strip().upper() not in (PROXY_FORM, "DEFR14A") or not marks[index]:
            continue
        gap = date.fromisoformat(dates[latest]) - date.fromisoformat(dates[index])
        new_year = any(
            str(f).strip().upper() in ("10-K", "10-KT") and dates[index] < d <= dates[latest]
            for f, d in zip(forms, dates)
        )
        return latest if new_year or gap.days > _SAME_CYCLE_DAYS else index
    return latest


# D203-26 : en dehors de la dernière, trois circulaires lues au plus.
_OTHER_CIRCULARS = 3
_ANNUAL_MEETING = re.compile(
    r"annual\s+(?:general\s+)?(?:(?:and|&)\s+(?:special|extraordinary)\s+(?:general\s+)?)?meeting", re.I
)
_SPECIAL_MEETING = re.compile(r"(?:special|extraordinary)\s+(?:general\s+)?meeting", re.I)
_XBRL_HEADER = re.compile(r"<ix:header\b.*?</ix:header>", re.I | re.S)
_PAY_TABLE_TITLE = re.compile(r"summary\s+compensation\s+table", re.I)
# D203-27 : en dessous, et sans tableau de paie, c'est une lettre ou un bulletin (FLNT, 926 signes).
_PARTIAL_CHARS = 20_000
NOT_ANNUAL = ("special", "partial")


def document_text(raw: str) -> str:
    """Le texte nu d'un dépôt, sans balise ni espace en trop.

    L'en-tête masqué d'un document balisé (COHU) précède sa couverture et la cachait (D203-27).
    """
    raw = _XBRL_HEADER.sub(" ", raw)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw))).strip()


def circular_kind(text: str) -> str | None:
    """`annual`, `special`, `partial`, ou None quand le texte ne tranche pas (D203-26, D203-27).

    Une convocation cite souvent le tableau de paie sans le porter (ATYR, TTSH) : ce sont les
    mentions de l'assemblée qui la désignent.
    """
    start = text[:20_000]
    annual, special = len(_ANNUAL_MEETING.findall(start)), len(_SPECIAL_MEETING.findall(start))
    if special > annual:
        return "special"
    if _PAY_TABLE_TITLE.search(text):
        return "annual" if annual else None
    return "partial" if 0 < len(text) < _PARTIAL_CHARS else None


def _doubtful_circulars(recent: dict[str, Any], latest: int) -> list[int]:
    """Les circulaires à lire, la dernière en tête ; vide quand l'index suffit (D203-26).

    Une dernière circulaire balisée n'est relue que si une autre la précède (D203-27) : ce qui
    la suit n'est que sa révision.
    """
    forms, dates = recent["form"], [str(d) for d in recent["filingDate"]]
    marks, files = recent.get("isInlineXBRL") or [], recent.get("fileNumber") or []
    if len(marks) != len(forms):
        return []
    if len(files) == len(forms) and str(files[latest]).startswith(("811-", "814-")):
        return []
    others = [
        i for i, form in enumerate(forms)
        if (i > latest if marks[latest] else i != latest)
        and str(form).strip().upper() in (PROXY_FORM, "DEFR14A")
        and (date.fromisoformat(dates[latest]) - date.fromisoformat(dates[i])).days
        <= _SAME_CYCLE_DAYS
    ]
    if not others:
        return []
    chosen = _annual_circular(recent, latest)
    others.sort(key=lambda i: i != chosen)  # tri stable : celle de l'index, puis les plus récentes
    return [latest, *others[:_OTHER_CIRCULARS]]


def _circular_by_kind(
    recent: dict[str, Any], latest: int, chosen: int, kinds: dict[str, str | None]
) -> int:
    """Le choix de l'index, corrigé par ce que disent les documents lus (D203-26).

    Un rapport annuel glissé entre l'annuelle et la convocation (BENF), une annuelle jamais
    balisée ou une convocation balisée (JAGX) trompaient l'index. On ne quitte la dernière que
    si son texte convoque une assemblée extraordinaire, ou n'est qu'une pièce sans paie (FLNT).
    `docs/phase0/circulaire-lue.md`, `docs/phase0/circulaire-balisee.md`.
    """
    def kind(index: int) -> str | None:
        return kinds.get(str(recent["accessionNumber"][index]).strip())

    if kind(latest) == "annual":
        # INTC, GT : l'index a choisi la révision balisée de la même annuelle, plus complète.
        return chosen if kind(chosen) == "annual" else latest
    if kind(latest) in NOT_ANNUAL:
        for index in _doubtful_circulars(recent, latest)[1:]:
            if kind(index) == "annual":
                return index
    return chosen


def circulars_to_read(submissions: Any) -> list[dict[str, Any]]:
    """Les documents à lire avant de choisir, la dernière circulaire en tête (D203-26)."""
    if select_proxy(submissions) is None:
        return []
    recent = submissions["filings"]["recent"]
    latest = next(
        i for i, form in enumerate(recent["form"])
        if str(form).strip().upper() == PROXY_FORM and str(recent["accessionNumber"][i]).strip()
    )
    documents = recent.get("primaryDocument") or []
    if len(documents) != len(recent["form"]):
        return []
    rows = []
    for index in _doubtful_circulars(recent, latest):
        accession = str(recent["accessionNumber"][index]).strip()
        cik = coerce_int(cik_resolution.row_cik(recent, accession) or submissions.get("cik"))
        if not documents[index] or cik is None:
            continue
        rows.append({
            "accession_number": accession,
            "form": str(recent["form"][index]).strip().upper(),
            "filed_date": str(recent["filingDate"][index]),
            "document_url": f"https://www.sec.gov/Archives/edgar/data/{cik}/"
                            f"{accession.replace('-', '')}/{documents[index]}",
        })
    return rows


def has_extra_pages(submissions: Any) -> bool:
    """Vrai si l'index déborde de `recent` sur des pages supplémentaires.

    Discrimine les deux causes d'un `select_proxy` à None. `recent` couvre une
    fenêtre glissante de 12 mois chez les gros déposants — JPM y tient 25 800
    dépôts sur 69 pages supplémentaires, et n'y garde qu'UN seul DEF 14A. Un
    proxy déposé en retard peut donc en sortir : c'est le seul cas qui
    justifie le repli coûteux par `get_filings`.

    À l'inverse, `ExxonMobil Holdings Corp` (CIK 2115436, sur lequel pointe
    désormais le ticker XOM) a 28 dépôts, zéro page supplémentaire et aucun
    proxy : une holding neuve qui n'en a pas encore déposé. Il n'y a rien à
    chercher plus loin, et le repli serait du gaspillage pur.
    """
    if not isinstance(submissions, dict):
        return False
    filings = submissions.get("filings")
    if not isinstance(filings, dict):
        return False
    return bool(filings.get("files"))


def edgar_index_url(cik: Any, accession: Any) -> str | None:
    """Lien vers la page d'index EDGAR du dépôt.

    Doit TOUJOURS aboutir : c'est le dernier recours du lecteur quand tout le
    reste du parsing a échoué. On vise la page d'index plutôt que le document
    lui-même — elle liste toutes les pièces et survit aux renommages.
    """
    cik_int = coerce_int(cik)
    accession_str = str(accession or "").strip()
    if cik_int is None or not accession_str:
        return None
    return (
        f"https://www.sec.gov/Archives/edgar/data/{cik_int}/"
        f"{accession_str}-index.html"
    )


_PUBLISHED_RATIO = re.compile(
    # D215 : aucun chiffre après le « 1 », sinon « 1:12 » (DASH) et « pages 17
    # to 19 » (C) se lisent « N to 1 » (`docs/phase0/ratio-un.md`).
    r"(\d[\d,]*(?:\.\d+)?)\s*(?::|to\s|-to-)\s*(?:1(?![.,]?\d)|one\b)"
)
# « 1:190 » (WM), « 1-to-474 » (MAR).
_INVERTED_RATIO = re.compile(
    r"(?<![\d.,:])1\s*(?::|to\s|-to-)\s*(\d(?:[\d,]*\d)?(?:\.\d+)?)"
)


# ---------------------------------------------------------------------------
# D250 — BORNER L'ENTRÉE, ET LA MESURE A DÉMENTI MA PREMIÈRE PISTE
#
# L'audit du 2026-12-19 (F14, F16, F17, F22, F23, F28, F30 à F33, F41 à F43,
# F54, F55, F172) range quinze motifs de ce module comme gelant le processus
# sur un DEF 14A piégé. Les numéros de ligne du rapport portent sur le commit
# `70fc5bd` et ne désignent plus rien ici : les motifs ont été retrouvés en les
# CHRONOMÉTRANT, un par un, sur des entrées hostiles de longueur croissante.
#
# Neuf motifs explosent. Le pire, `_SAID_AFTER_TITLE`, met **23 secondes sur
# 400 espaces** — et le `wait_for` de 18 s de `EDGARService` n'arrête pas le
# fil, donc le processus reste pris. Ma propre sonde a d'ailleurs été bloquée
# par ce motif : 800 espaces dépassent 120 secondes.
#
# **MA PREMIÈRE HYPOTHÈSE ÉTAIT FAUSSE, ET LA MESURE L'A DIT.** J'avais désigné
# le `(?!\n\s*\n)` du motif, dont le `\s*` court sur tout le document, et
# écrit la correction `(?!\n[^\S\n]*\n)`. Chronométrée : **26 secondes sur
# 400 espaces**, c'est-à-dire rien de gagné. L'amplificateur est ailleurs — la
# répétition paresseuse `{8,300}?` d'un caractère quelconque, suivie d'un `\s+`
# qui retourne en arrière sur toute la suite d'espaces, soit ~n × 300 × n
# tentatives. Réécrire le motif sans le mesurer aurait livré un correctif qui
# ne corrige rien, sous un commit qui affirme le contraire.
#
# **D'où la correction : on borne l'ENTRÉE, pas les motifs.** Une suite de
# plusieurs espaces horizontaux ne porte aucun sens dans un proxy, et les
# retours à la ligne sont PRÉSERVÉS parce que plusieurs motifs lisent la ligne
# vide comme une frontière de bloc. Mesuré après :
#
#     102 400 espaces -> 1 caractère, 23 000 ms -> 0,001 ms
#     7 cas de texte réel : 7/7 résultats identiques
#
# Un seul geste couvre les neuf motifs, sans en réécrire aucun — donc sans
# risquer de changer ce qu'ils lisent sur les proxies réels, que je ne peux pas
# tous essayer.
# ---------------------------------------------------------------------------
# **On PLAFONNE les suites d'espaces, on ne les écrase pas** — et c'est la
# seconde fois que la mesure dément l'intuition dans ce lot. La version qui
# ramenait toute suite à UN espace a fait tomber deux tests de
# `test_governance.py` : ce module lit « plusieurs espaces » comme une
# FRONTIÈRE DE COLONNE, c'est ainsi qu'il repère l'avis du conseil servi dans
# la colonne voisine d'un intitulé. « Une suite d'espaces ne porte aucun sens
# dans un proxy » était faux.
#
# Huit espaces suffisent à dire « colonne voisine » et coûtent zéro à tous les
# motifs. Une suite de 40 000 devient huit.
MAX_ESPACES_CONSECUTIFS = 8
_SUITES_HORIZONTALES = re.compile(r"[^\S\n]{%d,}" % (MAX_ESPACES_CONSECUTIFS + 1))
# Les RETOURS sont un dixième vecteur, que la première sonde n'avait pas
# essayé : sans borne, `_SAID_AT_END` met **3 345 ms sur 1 000 retours**.
#
# **Mais on les PLAFONNE, on ne les écrase pas**, et trois tests de
# `test_governance.py` ont tranché ce point. La première version ramenait
# toute suite à UNE ligne vide ; trois tests sont tombés, parce que leur
# remplissage (`_FILL`, qui commence et finit par `\n\n`) produit TROIS
# retours quand deux blocs se suivent, et que le lecteur de résolutions
# distingue cette frontière-là. Le correctif supprimait donc de la structure
# que le code LIT — exactement ce que ce lot cherche à éviter.
#
# Huit : au-delà, aucune frontière connue de ce module ne se distingue, et une
# suite bornée à huit coûte zéro quel que soit le motif.
MAX_RETOURS_CONSECUTIFS = 8
_SUITES_DE_RETOURS = re.compile(r"(?:\n[^\S\n]*){%d,}" % (MAX_RETOURS_CONSECUTIFS + 1))

# Un intitulé, une cellule ou un nom au-delà de cette longueur n'est plus un
# intitulé. Le plus long titre de résolution mesuré dans ce dépôt tient en
# moins de 300 caractères, et `_SAID_AFTER_TITLE` borne d'ailleurs le sien à
# 300. Mille laisse dix fois la marge et borne les motifs quadratiques qui
# survivent à la normalisation des espaces — ceux qui explosent sur des suites
# de virgules ou de chiffres, qu'on ne peut pas réduire sans perdre la donnée.
LONGUEUR_MAX_INTITULE = 1000


def sans_suites_d_espaces(text: str) -> str:
    """Réduit les suites d'espaces et de lignes vides. **D250.**

    Sémantiquement neutre sur un proxy, et c'est ce qui la rend préférable à
    une réécriture de motif : elle ne change pas ce que les motifs LISENT.
    """
    if not text:
        return text
    text = _SUITES_HORIZONTALES.sub(" " * MAX_ESPACES_CONSECUTIFS, text)
    return _SUITES_DE_RETOURS.sub("\n" * MAX_RETOURS_CONSECUTIFS, text)


def borner_intitule(text: str) -> str:
    """Coupe un intitulé, une cellule ou un nom. **D250.**

    Pour les motifs quadratiques qui n'explosent PAS sur des espaces mais sur
    des suites de virgules ou de chiffres : on ne peut pas les réduire sans
    perdre de la donnée, donc on borne la longueur.
    """
    text = sans_suites_d_espaces(text)
    return text[:LONGUEUR_MAX_INTITULE] if len(text) > LONGUEUR_MAX_INTITULE else text


def published_ratios(text: str) -> set[float]:
    """Les N des « N to 1 » / « N:1 » et des « 1 to N » / « 1:N » du passage."""
    text = sans_suites_d_espaces(text)  # D250
    found = _PUBLISHED_RATIO.findall(text) + _INVERTED_RATIO.findall(text)
    return {float(n.replace(",", "")) for n in found}


def ratio_in_text(text: str, implied: float) -> bool:
    """Le passage publie-t-il « N to 1 » avec N à 1 % près du rapport impliqué ?"""
    return any(
        abs(n - implied) <= CEO_COMP_TOLERANCE * implied
        for n in published_ratios(text)
    )


# « 15.5 times that of » (HOOD).
_TIMES_RATIO = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s+times\s+that\s+of")


def written_ratios(text: str) -> set[float]:
    """`published_ratios`, plus les « N times that of »."""
    times = {float(n.replace(",", ""))
             for n in _TIMES_RATIO.findall(sans_suites_d_espaces(text))}  # D250
    return published_ratios(text) | times


def repair_ratio(ratio: float, section: str | None) -> tuple[float | None, str | None]:
    """D180 : un ratio lu qui n'est qu'un morceau du nombre publié, et sa raison.

    Les motifs d'edgartools gardent les décimales seules (« 15.5 » lu 5) ou le
    « 1: 1 » de « 1:178 » (USB). Ne touche qu'un ratio entier écrit nulle part ;
    une borne (« less than 0.00001 ») n'est pas une valeur
    (`docs/phase0/ratio-tronque.md`).
    """
    if not section or ratio != int(ratio) or float(ratio) in written_ratios(section):
        return ratio, None
    tails: dict[float, bool] = {}  # nombre publié -> est-ce une borne
    for pattern in (_PUBLISHED_RATIO, _INVERTED_RATIO, _TIMES_RATIO):
        for match in pattern.finditer(section):
            number = match.group(1).replace(",", "")
            if "." in number and int(number.split(".")[1]) == ratio:
                bounded = section[: match.start(1)].rstrip().endswith("less than")
                tails[float(number)] = tails.get(float(number), False) or bounded
    if len(tails) == 1:
        value, bounded = tails.popitem()
        return (None, "published_as_bound") if bounded else (value, None)
    inverted = {float(n.replace(",", "")) for n in _INVERTED_RATIO.findall(section)}
    if ratio == 1 and len(inverted) == 1:
        return inverted.pop(), None
    return ratio, None


def reread_ratio(
    ratio: float, median: float | None, witnesses: list[float], section: str | None
) -> float:
    """D176 : le ratio lu, ou celui que le texte publie quand il est mal lu.

    edgartools prend la première tournure qu'un motif attrape : 17 pour
    « 1,309 to 1 » (C), 3 pour « 11.3:1 » (RDDT), le ratio supplémentaire chez
    AVGO. Il n'est remplacé que s'il n'est écrit nulle part ou s'écarte de plus
    d'un facteur deux de chaque `total / médiane`, et qu'UN seul nombre publié
    est à 1 % de l'un d'eux. Rien n'est calculé (`docs/phase0/ratio-mal-lu.md`).
    """
    if not (section and ratio > 0 and median and median > 0 and witnesses):
        return ratio
    implied = [w / median for w in witnesses]
    published = published_ratios(section)
    if ratio in published and any(0.5 <= q / ratio <= 2 for q in implied):
        return ratio
    matches = {
        n for n in published
        if any(abs(n - q) <= CEO_COMP_TOLERANCE * q for q in implied)
    }
    return matches.pop() if len(matches) == 1 else ratio


MEDIAN_SECTION_CHARS = 8000
# « $ 2,398,755 » ; un appel de note collé (« $111,9052 ») reste dehors.
_WRITTEN_DOLLARS = re.compile(r"\$\s?((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{2})?)")


# D219 : sous ce ratio, une troncature laisserait plus de 5 % de jeu.
_TRUNCATED_RATIO_FLOOR = 20


def written_median(
    ratio: float, witnesses: list[float], section: str | None, truncated: bool = False
) -> float | None:
    """D213 : la médiane que le passage publie, quand edgartools l'a manquée.

    « our median employee's annual total compensation was $127,304 » (TMDX)
    échappe à ses tournures, et chez IBM il prend le salaire de base (48 001) pour
    la médiane publiée (49 630). Un montant voisin du mot « median » est retenu si un
    total du dirigeant, balisé ou écrit dans le passage, divisé par lui redonne le
    ratio publié. Le ratio vérifie, il ne calcule rien ; deux montants possibles =
    aucun (`docs/phase0/mediane-publiee.md`).

    `truncated` (D219) : l'émetteur a coupé les décimales, SOUN publie 28 pour 28,92.
    """
    if not section or not ratio or ratio <= 0:
        return None
    if truncated and (ratio < _TRUNCATED_RATIO_FLOOR or ratio != int(ratio)):
        return None
    text = " ".join(section.split())
    low = text.lower()
    written = [(m, float(m.group(1).replace(",", "")))
               for m in _WRITTEN_DOLLARS.finditer(text)]
    totals = {amount for _, amount in written} | set(witnesses)
    decimals = len(str(ratio).partition(".")[2])
    tolerance = max(CEO_COMP_TOLERANCE * ratio, 0.5 * 10 ** -decimals)
    found = {
        amount for m, amount in written
        if amount > 0
        and "median" in low[max(0, m.start() - 300): m.end() + 100]
        # Un montant ne se vérifie pas par lui-même : A / A = 1 (DASH, « 1:12 » lu 1).
        and any(total != amount and (
            int(total / amount) == ratio if truncated
            else abs(total / amount - ratio) <= tolerance
        ) for total in totals)
    }
    return found.pop() if len(found) == 1 else None


def build_pay_ratio(
    ratio: Any,
    ceo_compensation: Any,
    median_employee_compensation: Any,
    peo_total_comp: Any,
    peo_totals: list[float] | None = None,
    ratio_section: str | None = None,
    executive_totals: list[float] | None = None,
    median_section: str | None = None,
) -> dict[str, Any]:
    """Bloc pay ratio, recoupé avant d'être servi.

    Mesuré sur 20 émetteurs : **4 rendent un couple de valeurs incohérent**.
    Un relais brut afficherait « rémunération du CEO de NVIDIA : 282 050 $ ».

    Deux recoupements, tous deux INTERNES et vérifiables :

    1. `ceo_compensation` contre `peo_total_comp`. Ce sont deux lectures du
       même chiffre, lues par deux chemins différents d'edgartools. Quand
       elles divergent, l'une est fausse et on ne sait pas laquelle : le
       champ sort à `null` avec sa raison. Tue NVDA (282 050 contre
       36 343 830 — le champ CEO contient en réalité la médiane des salariés)
       et CRWD (24 757 914 contre 247 579 143 — un facteur 10 exact).

    2. `ratio` contre `ceo / median`. Tue RDDT, dont le ratio publié de 3 ne
       recoupe pas ses propres composantes (11,3).

    On ne sert JAMAIS un chiffre qu'on sait probablement faux, même flanqué
    d'un avertissement : le lecteur retient le chiffre, pas l'astérisque.

    La limite est assumée : on ne flagge que des désaccords vérifiables, pas
    une impression d'absurdité. Si aucun champ n'en contredit un autre, la
    valeur sort telle qu'elle est déposée — y compris un `peo_total_comp` de
    442 (SMCI). Une heuristique d'invraisemblance supprimerait de la vraie
    donnée sur des émetteurs qu'on ne peut pas tester un par un.

    `peo_totals` (D171) porte les totaux non nuls de CHAQUE dirigeant du
    dernier exercice : `ceo` doit recouper l'un d'eux. Sans lui, le `0` qu'
    edgartools lit chez PODD désarmait la garde, et la médiane des salariés
    (94 703 $) sortait comme rémunération du CEO.

    La médiane sort à `null` (D173) quand le ratio publié et le total du
    dirigeant la contredisent ensemble d'un facteur deux **et** que le passage
    ne publie pas `total / médiane` : ABBV 100 $ au lieu de 169 019, RS
    9 977 089 au lieu de 74 489. Sans la seconde condition, les médianes justes
    d'AVGO, C et RDDT, dont c'est le RATIO qui est mal lu, disparaissaient
    (`docs/phase0/mediane-salarie.md`).

    La médiane que le passage publie et que le ratio vérifie l'emporte (D213,
    `written_median`), lue dans `median_section`, plus long. Si un ratio est servi
    sans elle, la raison n'est jamais vide : `not_read` dit que nous ne l'avons
    pas lue, pas qu'elle n'est pas publiée — le règlement l'impose avec le ratio.
    """
    ratio_value = coerce_ratio(ratio)
    ceo = coerce_money(ceo_compensation)
    median = coerce_money(median_employee_compensation)
    witnesses = [w for w in peo_totals or [coerce_money(peo_total_comp)] if w]

    degraded_reason: str | None = None
    if ceo is not None and witnesses:
        if all(abs(ceo - w) / abs(w) > CEO_COMP_TOLERANCE for w in witnesses):
            ceo = None
            degraded_reason = "ceo_comp_mismatch"

    ratio_reason: str | None = None
    if ratio_value:
        repaired, ratio_reason = repair_ratio(ratio_value, ratio_section)
        ratio_value = coerce_ratio(repaired)
    if ratio_value:
        ratio_value = coerce_ratio(
            reread_ratio(ratio_value, median, witnesses, ratio_section)
        )

    median_reason: str | None = None
    # D202 : une médiane égale au dollar près au total d'un dirigeant servi est
    # une paie de la grille, pas celle d'un salarié (TIPT : 8 215 284 = Barnes
    # 2025, ratio non publié donc aucune autre garde). Retirée, jamais remplacée.
    if median and any(abs(median - t) < 1 for t in executive_totals or []):
        median = None
        median_reason = "executive_total"
    if median and ratio_section and ratio_value and ratio_value > 0 and median and median > 0 and witnesses:
        implied = [w / median for w in witnesses]
        if all(not 0.5 <= q / ratio_value <= 2 for q in implied) and not any(
            ratio_in_text(ratio_section, q) for q in implied
        ):
            median = None
            median_reason = "ratio_mismatch"
    if ratio_value:
        passage = median_section or ratio_section
        written = written_median(ratio_value, witnesses, passage)
        if written is None and median is None:
            written = written_median(ratio_value, witnesses, passage, truncated=True)
        if written and all(abs(written - t) >= 1 for t in executive_totals or []):
            # edgartools coupe les centimes (41 539 pour 41 539,33) : même lecture.
            if median is None or abs(written - median) >= 1:
                median = written
            median_reason = None
        elif median is None:
            median_reason = median_reason or "not_read"

    # `consistent` reste None quand le calcul est impossible — un `false` par
    # défaut accuserait à tort les émetteurs qui ne publient pas de médiane
    # (4 sur les 16 du panel qui ont un ratio).
    consistent: bool | None = None
    if ratio_value and ceo is not None and median:
        consistent = (
            abs(ceo / median - ratio_value) / abs(ratio_value) <= RATIO_TOLERANCE
        )

    return {
        "ratio": ratio_value,
        "ratio_unavailable_reason": ratio_reason,
        "ceo_compensation": ceo,
        "median_employee_compensation": median,
        "median_unavailable_reason": median_reason,
        "consistent": consistent,
        "degraded_reason": degraded_reason,
    }


# Colonnes portées par le tableau `pay_vs_performance` d'edgartools.
_PVP_COLUMNS = (
    "peo_actually_paid_comp",
    "neo_avg_actually_paid_comp",
    "total_shareholder_return",
    "peer_group_tsr",
    "net_income",
    "company_selected_measure_value",
)

# Colonnes portées par le tableau `executive_compensation`, et par LUI SEUL.
# Les deux tableaux sont indexés sur le même `fiscal_year_end` mais ne se
# recouvrent pas : `pay_vs_performance` ne contient que les rémunérations
# « actually paid », jamais les totaux. Les chercher dans le mauvais tableau
# rendait `peo_total_comp` à `null` sur tous les exercices — et c'est
# précisément cette série qui remplace le pay ratio pluriannuel, hors budget
# à 18-22 s pour trois exercices.
_COMPENSATION_TOTALS = ("peo_total_comp", "neo_avg_total_comp")


# D171 : les deux montants du dirigeant, un fait par PERSONNE et par exercice.
_PEO_CONCEPTS = {
    "peo_total_comp": "ecd:PeoTotalCompAmt",
    "peo_actually_paid_comp": "ecd:PeoActuallyPaidCompAmt",
}
_PEO_PERSON_COLUMN = "dim_ecd_IndividualAxis"
# D206 : la moyenne des AUTRES dirigeants, sur les mêmes deux colonnes.
_NEO_AVERAGE_CONCEPTS = {
    "ecd:NonPeoNeoAvgTotalCompAmt": "peo_total_comp",
    "ecd:NonPeoNeoAvgCompActuallyPaidAmt": "peo_actually_paid_comp",
}


# D219 : « dirigeants autres que le directeur général », membre standard de la SEC.
_OTHER_EXECUTIVES = "ecd:NonPeoNeoMember"


def _adjustment_members(people: dict[str | None, dict[str, float]]) -> set[str | None]:
    """Les lignes qui mènent de la paie publiée à la paie versée (D219).

    SOUN les balise comme des dirigeants : -10 054 500 $ de « paie » en 2022. La
    somme le prouve, total + lignes = versé, au dollar près par ligne ; le nom du
    membre n'est pas lu. Mesuré : `docs/phase0/ajustements-pas-patrons.md`.
    """
    whole = [a for a in people.values() if len(a) == len(_PEO_CONCEPTS)]
    lines = {who: sum(a.values()) for who, a in people.items() if len(a) < len(_PEO_CONCEPTS)}
    if len(whole) != 1 or not lines or None in lines:
        return set()
    gap = whole[0]["peo_total_comp"] + sum(lines.values()) - whole[0]["peo_actually_paid_comp"]
    return set(lines) if abs(gap) <= len(lines) else set()


# D219-4 : ce qui, dans un nom de membre, est une civilité ou un rôle et pas une personne.
_ROLE_WORDS = {
    "mr", "ms", "mrs", "dr", "peo", "ceo", "co", "principal", "executive", "officer", "officers",
    "former", "current", "prior", "new", "interim", "first", "second", "third", "one", "two", "three",
}
_NAME_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+")
_ANY_PEO = "ecd:PeoMember"


def _name_words(who: str) -> set[str]:
    """Les mots du nom : `fis:StephaineL.FerrisMember` -> stephaine, l, ferris."""
    words = _NAME_WORD.findall(who.split(":")[-1].removesuffix("Member"))
    return {w.lower() for w in words} - _ROLE_WORDS


def _same_name(one: set[str], other: set[str]) -> bool:
    """Chaque mot de l'un est dans l'autre, une initiale valant le prénom qu'elle ouvre.

    « Daniel Roberts » et « William Roberts » (IREN) restent deux personnes.
    """
    def inside(some: set[str], rest: set[str]) -> bool:
        return all(any(a == b or (1 in (len(a), len(b)) and a[0] == b[0]) for b in rest) for a in some)

    return any(len(w) > 1 for w in one & other) and (inside(one, other) or inside(other, one))


def _is_repeated(
    who: str, amounts: dict[str, float], other: str, others: dict[str, float]
) -> bool:
    """Deux membres aux mêmes montants sont-ils la même personne ?"""
    shared = amounts.keys() & others.keys()
    if not shared or any(abs(amounts[c] - others[c]) > 1 for c in shared):
        return False
    names = [_name_words(who), _name_words(other)]
    if _same_name(*names):
        return True
    # Un rôle ne dit pas de qui il s'agit : il faut les deux montants. Deux rôles
    # peuvent être deux codirecteurs (CCLD), sauf le membre standard de la SEC.
    persons = sum(any(len(w) > 1 for w in words) for words in names)
    return len(shared) == len(_PEO_CONCEPTS) and (
        persons == 1 or (persons == 0 and _ANY_PEO in (who, other))
    )


def _without_repeats(people: dict[str | None, dict[str, float]]) -> dict[str | None, dict[str, float]]:
    """Une personne balisée sous plusieurs membres n'est comptée qu'une fois (D219-4).

    FIS balise `Ms.FerrisMember` et `StephaineL.FerrisMember`, mêmes montants. La
    ligne gardée est la plus complète, puis au nom le plus long. Mesuré :
    `docs/phase0/patron-repete.md`.
    """
    named = sorted(
        (who for who in people if who is not None),
        key=lambda who: (-len(people[who]), who == _ANY_PEO, -len("".join(_name_words(who))), len(who), who),
    )
    kept: list[str] = []
    for who in named:
        if not any(_is_repeated(who, people[who], other, people[other]) for other in kept):
            kept.append(who)
    return {who: a for who, a in people.items() if who is None or who in kept}


def _distinct_peos(
    paid: dict[str | None, dict[str, float]], averages: dict[str, set[float]]
) -> dict[str | None, dict[str, float]]:
    """Les dirigeants réellement distincts d'un exercice (D206).

    Deux lignes balisées ne sont pas deux personnes. GME, MYGN ou ENTX balisent
    le même montant avec et sans membre ; ZBRA et ENTX balisent la moyenne des
    autres dirigeants avec le concept du directeur général. Mesuré :
    `docs/phase0/dirigeant-repete.md`. Deux membres NOMMÉS aux montants égaux
    restent deux : les codirecteurs de RILY sont payés au même dollar.
    """
    people = _without_repeats(paid)
    untagged = people.get(None)
    if untagged:
        # MA balise le total sous Miebach et le versé sans membre : sans colonne
        # commune, ils ne se complètent que si lui seul est nommé.
        completes = len(people) == 2 and not any(
            v in averages.get(c, ()) for c, v in untagged.items()
        )
        for who, amounts in people.items():
            shared = untagged.keys() & amounts.keys()
            if who is not None and (shared or completes) and all(
                abs(untagged[c] - amounts[c]) <= 1 for c in shared  # CCI : 1 $ d'arrondi
            ):
                people[who] = {**untagged, **amounts}
                del people[None]
                break
    # Les DEUX colonnes : une seule égale peut être une coïncidence. Sauf la ligne sans
    # membre qui n'a qu'un montant : RUN y répète la moyenne, cinq exercices (D219-4).
    others = {
        who: amounts for who, amounts in people.items()
        if not all(amounts.get(c) in averages.get(c, ())
                   for c in (amounts if who is None else _PEO_CONCEPTS))
    }
    return others or people


# D219-3 : les mots d'un nom de membre qui désignent la colonne, pas la personne.
_COLUMN_WORDS = re.compile(
    r"Summary|Compensation|Table|Total|Actually|Paid|[Ff]or(?=[A-Z])|[Tt]o(?=[A-Z])"
    r"|\d+|(?<![A-Z])[A-Z](?=[A-Z][a-z]|$)"
)


def _join_halves(people: dict[str | None, dict[str, float]]) -> dict[str | None, dict[str, float]]:
    """Réunit une personne balisée sous deux membres, un par colonne (D219-3).

    GPOR 2025 : `SummaryCompensationTableTotalForPEO32Reinhart` porte le total et
    `CompensationActuallyPaidToPEO3Reinhart` le versé. Rien d'autre que le nom ne
    relie deux montants qui n'ont pas à se ressembler : il est donc lu, et doit
    être identique hors des mots de la colonne. `docs/phase0/personne-coupee.md`.
    """
    halves: dict[str, dict[str, list[str]]] = {}
    for who, amounts in people.items():
        if who is not None and len(amounts) == 1:
            name = _COLUMN_WORDS.sub("", who.split(":")[-1].removesuffix("Member"))
            halves.setdefault(name, {}).setdefault(next(iter(amounts)), []).append(who)
    joined = dict(people)
    for columns in halves.values():
        if len(columns) == len(_PEO_CONCEPTS) and all(len(w) == 1 for w in columns.values()):
            (total,), (paid,) = (columns[c] for c in _PEO_CONCEPTS)
            joined[total] = {**joined[total], **joined.pop(paid)}
            # SOWG balise aussi, sans membre, la différence entre les deux.
            gap = joined[total]["peo_actually_paid_comp"] - joined[total]["peo_total_comp"]
            if any(abs(v - gap) <= 1 for v in joined.get(None, {}).values()):
                del joined[None]
    return joined


def _paid_tagged_as_total(people: dict[str | None, dict[str, float]]) -> set[str | None]:
    """Les personnes au seul total dont la somme est le VERSÉ publié pour toutes (D219-3)."""
    alone = {who: a["peo_total_comp"] for who, a in people.items()
             if who is not None and a.keys() == {"peo_total_comp"}}
    paid = people.get(None, {}).get("peo_actually_paid_comp")
    if len(alone) < 2 or paid is None or abs(sum(alone.values()) - paid) > len(alone):
        return set()
    return set(alone)


def _repair_tagging(
    paid_by_year: dict[str, dict[str | None, dict[str, float]]]
) -> dict[str, dict[str | None, dict[str, float]]]:
    """Remet chaque montant à sa personne et dans sa colonne (D219-3).

    PHUN imprime la paie de chacun sous « Compensation Actually Paid » et la balise
    en paie publiée. 2023 le prouve : 495 700 + 282 551 = 778 251, le versé, et non
    691 361, le total. La preuve d'un exercice vaut pour toute la circulaire.
    """
    years = {key: _join_halves(people) for key, people in paid_by_year.items()}
    moved = {key: _paid_tagged_as_total(people) for key, people in years.items()}
    proven = any(
        who and abs(sum(years[key][w]["peo_total_comp"] for w in who)
                    - years[key][None].get("peo_total_comp", 0)) > len(who)
        for key, who in moved.items()
    )
    if not proven:
        return years
    return {
        key: {who: {"peo_actually_paid_comp": a["peo_total_comp"]} if who in moved[key] else a
              for who, a in people.items()}
        for key, people in years.items()
    }


def _sum_members(people: dict[str | None, dict[str, float]]) -> set[str | None]:
    """Les lignes qui sont la somme de toutes les autres, pas une personne (D219-2).

    PHUN 2025 : Krol 307 417, Chen 177 952, et une ligne sans nom à 485 369. Une
    colonne suffit, au dollar près par ligne ; le nom du membre n'est pas lu.
    Mesuré : `docs/phase0/somme-de-patrons.md`.
    """
    found = set()
    for who, amounts in people.items():
        for column, value in amounts.items():
            others = [a[column] for other, a in people.items() if other != who and a.get(column)]
            if value and len(others) > 1 and abs(sum(others) - value) <= len(others):
                found.add(who)
    return found


def build_peo_years(records: Any) -> dict[str, dict[str, Any]]:
    """Rémunération du dirigeant par exercice, lue personne par personne.

    edgartools garde UN fait par fin d'exercice (`drop_duplicates`) sans
    regarder qui il concerne. Mesuré le 2026-12-14 sur 44 circulaires
    (`docs/phase0/remuneration-dirigeant.md`) : `0` servi chez PODD, V et HD
    (le « — » d'un dirigeant qui n'était pas en poste), et l'un des deux
    montants pris sans le dire les années de transition (AMZN 2021 : 1,7 M$
    pour Bezos, 212,7 M$ pour Jassy).

    Une seule personne non nulle : ses montants. Plusieurs : `null`, et
    `peos` les porte tous — ni somme, ni choix. Une personne SEULE à `0` est
    un fait et le reste. Une répétition ou la moyenne des autres dirigeants
    n'est pas une personne (`_distinct_peos`). La somme publiée de plusieurs
    dirigeants non plus : elle sort dans `peos_combined`, car elle porte parfois
    le seul versé connu (PHUN).
    """
    amounts: dict[str, dict[str | None, dict[str, float]]] = {}
    averages: dict[str, dict[str, set[float]]] = {}
    conflicts: set[str] = set()
    columns = {concept: column for column, concept in _PEO_CONCEPTS.items()}
    for record in records or []:
        concept = record.get("concept") if isinstance(record, dict) else None
        column = columns.get(concept) or _NEO_AVERAGE_CONCEPTS.get(concept)
        end = None if column is None else _present(record.get("period_end"))
        value = None if end is None else coerce_money(_present(record.get("numeric_value")))
        if value is None:
            continue
        key = str(end)[:10]
        if concept in _NEO_AVERAGE_CONCEPTS:
            averages.setdefault(key, {}).setdefault(column, set()).add(value)
            continue
        member = _present(record.get(_PEO_PERSON_COLUMN))
        person = amounts.setdefault(key, {}).setdefault(
            None if member is None else str(member), {}
        )
        known = person.setdefault(column, value)
        # AVGO balise 2 268 000 000 dans le tableau et 2 267 505 200 dans sa
        # note : le même montant, arrondi. Au-delà de 1 %, on ne tranche pas.
        if abs(known - value) > CEO_COMP_TOLERANCE * abs(known):
            conflicts.add(key)

    paid_by_year = _repair_tagging({
        key: {who: a for who, a in people.items() if any(a.values())}
        for key, people in amounts.items()
    })
    # D219 : prouvée sur un exercice, une ligne d'ajustement l'est sur toute la
    # circulaire. Le tableau 2023 de SOUN ne s'additionne pas (81 744 $ d'écart).
    nobody = {_OTHER_EXECUTIVES}.union(*(
        _adjustment_members({w: a for w, a in paid.items() if w != _OTHER_EXECUTIVES})
        for paid in paid_by_year.values()
    ))
    distinct = {
        key: _distinct_peos(
            {who: a for who, a in paid.items() if who not in nobody} or paid,
            averages.get(key, {}),
        )
        for key, paid in paid_by_year.items()
    }
    sums = {key: _sum_members(paid) for key, paid in distinct.items()}
    # Une ligne sans nom prouvée somme l'est sur toute la circulaire (COCP 2023, à
    # 360 $ près). Un nom, jamais : il peut être une vraie personne une autre année.
    untagged = {None}.intersection(*[set().union(*sums.values())])
    years: dict[str, dict[str, Any]] = {}
    for key, people in amounts.items():
        paid = distinct[key]
        combined: dict[str, float] = {}
        # Deux autres lignes au moins : sinon, rien n'est une somme cette année-là.
        joint = paid.keys() & (sums[key] | untagged)
        if len(paid) - len(joint) > 1:
            for who in joint:
                combined.update(paid[who])
            paid = {who: a for who, a in paid.items() if who not in joint}
        year: dict[str, Any] = {
            **dict.fromkeys(_PEO_CONCEPTS), "peos": None,
            "peos_combined": {c: combined.get(c) for c in _PEO_CONCEPTS} if combined else None,
            "peo_unavailable_reason": None,
        }
        if key in conflicts or (len(people) > 1 and not paid):
            year["peo_unavailable_reason"] = "ambiguous_peo"
        elif len(paid) > 1:
            year["peo_unavailable_reason"] = "several_peos"
            year["peos"] = [
                {"executive_member": who, **{c: a.get(c) for c in _PEO_CONCEPTS}}
                for who, a in sorted(paid.items(), key=lambda item: item[0] or "")
            ]
        else:
            year.update(next(iter((paid or people).values())))
        years[key] = year
    return years


# D219-5 : présent sur la seule ligne du tableau principal, jamais dans le détail du calcul.
_MAIN_ROW_CONCEPT = "ecd:TotalShareholderRtnAmt"


def _tagged_pay_rows(tree: Any) -> list[tuple[Any, str, str, str]]:
    """(ligne du tableau, concept, fin de période, membre) des paies de patron et du rendement."""
    contexts: dict[str, tuple[str, str]] = {}
    tags: list[tuple[Any, str, str]] = []
    for node in tree.iter() if tree is not None else ():
        tag = node.tag.lower() if isinstance(node.tag, str) else ""
        if tag.endswith(":context"):
            parts = {n.tag.lower().split(":")[-1]: n.text_content().strip()
                     for n in node.iter() if isinstance(n.tag, str)}
            contexts[node.get("id")] = (parts.get("enddate", "")[:10], parts.get("explicitmember", ""))
        elif tag.endswith("nonfraction") and node.get("name") in (*_PEO_CONCEPTS.values(), _MAIN_ROW_CONCEPT):
            row = next(node.iterancestors("tr"), None)
            if row is not None:
                tags.append((row, node.get("name"), node.get("contextref")))
    return [(row, concept, *contexts.get(context, ("", ""))) for row, concept, context in tags]


def main_table_people(tree: Any) -> dict[tuple[str, str], set[str]]:
    """Par (exercice, colonne), les membres balisés sur la ligne du tableau principal."""
    columns = {concept: column for column, concept in _PEO_CONCEPTS.items()}
    tags = _tagged_pay_rows(tree)
    main = {row for row, concept, *_ in tags if concept == _MAIN_ROW_CONCEPT}
    found: dict[tuple[str, str], set[str]] = {}
    for row, concept, end, member in tags:
        if row in main and concept in columns:
            found.setdefault((end, columns[concept]), set()).add(member)
    return found


def main_row_years(tree: Any) -> dict[tuple[str, str, str | None], str]:
    """Par (date, concept, membre) d'une paie, l'exercice du rendement imprimé sur sa ligne."""
    tags = _tagged_pay_rows(tree)
    ends: dict[Any, set[str]] = {}
    for row, concept, end, _ in tags:
        if concept == _MAIN_ROW_CONCEPT:
            ends.setdefault(row, set()).add(end)
    return {(end, concept, member or None): next(iter(ends[row]))
            for row, concept, end, member in tags
            if concept != _MAIN_ROW_CONCEPT and len(ends.get(row, ())) == 1}


def settle_departures(records: Any, tree: Any) -> tuple[list[dict[str, Any]], set[str]]:
    """Rend à son exercice la paie balisée au jour où un patron est parti (D219-6).

    CAT redonne au 2025-04-30 la paie d'Umpleby, déjà comptée en 2025 ; CACC ne
    balise celle de Booth qu'au 2025-11-12, sur la ligne 2025. Une date n'est
    « hors exercice » que sans rendement ni moyenne des autres dirigeants. Seule la
    ligne principale, ou un montant déjà dans l'exercice, déplace une paie. Rend
    aussi les dates vidées. Mesuré : `docs/phase0/exercice-de-trop.md`.
    """
    records = [r for r in records or [] if isinstance(r, dict)]
    pay: dict[str, list[tuple[int, str, str | None, float]]] = {}
    full: set[str] = set()
    for i, record in enumerate(records):
        concept, end = record.get("concept"), _present(record.get("period_end"))
        value = None if end is None else coerce_money(_present(record.get("numeric_value")))
        if value is None:
            continue
        if concept in _PEO_CONCEPTS.values():
            member = _present(record.get(_PEO_PERSON_COLUMN))
            pay.setdefault(str(end)[:10], []).append(
                (i, concept, None if member is None else str(member), value))
        elif concept in _NEO_AVERAGE_CONCEPTS or concept == _MAIN_ROW_CONCEPT:
            full.add(str(end)[:10])
    stray = {end for end, rows in pay.items() if end not in full and any(v for *_, v in rows)}
    if not full or not stray:
        return records, set()

    printed = main_row_years(tree)
    moved: dict[int, str] = {}
    dropped: set[int] = set()
    settled: list[tuple[str, str, str | None, float]] = []
    for end in stray:
        for i, concept, who, value in pay[end]:
            year = printed.get((end, concept, who))
            if not value or year not in full:
                continue
            others = [j for j, c, w, v in pay.get(year, ()) if (c, w) == (concept, who) and abs(v - value) > 1]
            if others and printed.get((year, concept, who)) == year:
                continue
            moved[i] = year
            settled.append((year, concept, who, value))
            dropped.update(others)
    settled += [(year, c, w, v) for year in full for j, c, w, v in pay.get(year, ()) if j not in dropped]
    emptied = set()
    for end in stray:
        year = min((f for f in full if f > end), default=None)
        near = year is not None and (date.fromisoformat(year) - date.fromisoformat(end)).days <= 366
        left = False
        for i, concept, who, value in pay[end]:
            if i in moved:
                continue
            if not value or (near and any(
                y == year and c == concept and who in (None, w) and abs(v - value) <= 1
                for y, c, w, v in settled
            )):
                dropped.add(i)
            else:
                left = True
        if not left:
            emptied.add(end)
    return [{**r, "period_end": moved[i]} if i in moved else r
            for i, r in enumerate(records) if i not in dropped], emptied


def _one_person_twice(
    one: dict[str, Any], other: dict[str, Any], end: str, main: dict[tuple[str, str], set[str]]
) -> bool:
    """Mêmes montants, et le tableau principal n'en nomme qu'un des deux."""
    names = {one["executive_member"], other["executive_member"]}
    shared = [c for c in _PEO_CONCEPTS if one[c] is not None and other[c] is not None]
    return None not in names and any(one[c] for c in shared) and all(
        abs(one[c] - other[c]) <= 1 and len(names & main.get((end, c), set())) == 1 for c in shared
    )


def _pay_table_says(who: str, total: float | None, end: str, rows: list[dict[str, Any]]) -> bool | None:
    """Le tableau de paie donne-t-il ce total à cette personne ? `None` : il ne tranche pas.

    Toutes ses années comptent : CTRN clôt en janvier 2022 l'exercice que le tableau date de 2021.
    """
    surname = (_NAME_WORD.findall(who.split(":")[-1].removesuffix("Member")) or [""])[-1].lower()
    totals = {r.get("year"): r["total"] for r in rows
              if r.get("total") is not None and surname in _name_words(r.get("name") or "")}
    if total is not None and any(abs(t - total) <= 1 for t in totals.values()):
        return True
    return False if total is not None and int(end[:4]) in totals else None


def drop_borrowed_names(
    peo_years: dict[str, dict[str, Any]], tree: Any, compensation_rows: list[dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    """Une paie balisée sous deux noms n'a qu'un patron (D219-5).

    MQ 2023 balise 600 764 $ au nom de Milotich dans le tableau principal et de
    Gardner dans le détail du calcul : l'un des deux est une erreur de l'émetteur.
    De vrais codirecteurs payés au même dollar sont, eux, deux sur la ligne
    principale (IREN, Rexford). Le nom servi est celui que le tableau de paie ne
    contredit pas, `null` s'il ne tranche pas. `docs/phase0/paie-sous-un-autre-nom.md`.
    """
    if not any(year["peos"] for year in peo_years.values()):
        return peo_years
    main = main_table_people(tree)
    out = {}
    for end, year in peo_years.items():
        kept: list[dict[str, Any]] = []
        for row in year["peos"] or []:
            twin = next((k for k in kept if _one_person_twice(k, row, end, main)), None)
            total = row["peo_total_comp"]
            paid_alike = Counter(
                r.get("year") for r in compensation_rows
                if total and r.get("total") is not None and abs(r["total"] - total) <= 1
            )
            if twin is None or max(paid_alike.values(), default=0) > 1:
                kept.append(dict(row))
                continue
            says = {who: _pay_table_says(who, total, end, compensation_rows)
                    for who in (twin["executive_member"], row["executive_member"])}
            names = [w for w, s in says.items() if s] or [w for w, s in says.items() if s is None]
            twin.update({c: row[c] for c in _PEO_CONCEPTS if twin[c] is None})
            twin["executive_member"] = names[0] if len(names) == 1 else None
        if len(kept) == 1:
            year = {**year, **{c: kept[0][c] for c in _PEO_CONCEPTS},
                    "peos": None, "peo_unavailable_reason": None}
        elif kept:
            year = {**year, "peos": kept}
        out[end] = year
    return out


def _peo_rows(year: dict[str, Any]) -> list[dict[str, Any]]:
    """Les montants de dirigeant d'un exercice, la somme publiée comprise."""
    return (year["peos"] or [year]) + [c for c in [year.get("peos_combined")] if c]


def latest_peo_totals(peo_years: dict[str, dict[str, Any]]) -> list[float]:
    """Totaux non nuls des dirigeants du dernier exercice, témoins du pay ratio."""
    if not peo_years:
        return []
    last = peo_years[max(peo_years)]
    return [row["peo_total_comp"] for row in _peo_rows(last) if row["peo_total_comp"]]


def tagged_peo_totals(peo_years: dict[str, dict[str, Any]]) -> list[float]:
    """Totaux non nuls des dirigeants, tous exercices balisés (D200)."""
    return [row["peo_total_comp"] for year in peo_years.values()
            for row in _peo_rows(year) if row["peo_total_comp"]]


def build_pvp_years(
    records: Any,
    compensation_records: Any = None,
    peo_years: dict[str, dict[str, Any]] | None = None,
    emptied: set[str] | frozenset[str] = frozenset(),
) -> list[dict[str, Any]]:
    """Séries pay-vs-performance, un élément par exercice.

    Le bloc le plus fiable de tout le chantier : rempli sur **19/19** des
    émetteurs du panel qui ont un proxy, et profond de 2 à 5 exercices depuis
    un SEUL dépôt. C'est lui qui donne gratuitement la trajectoire de
    rémunération du dirigeant.

    Les deux tableaux d'edgartools sont fusionnés sur `fiscal_year_end` :
    `pay_vs_performance` porte les rémunérations effectivement versées et les
    mesures de performance, `executive_compensation` porte les totaux. La
    jointure est faite ici plutôt que d'exposer deux blocs quasi identiques
    que le lecteur devrait recoller lui-même.

    La profondeur est celle du dépôt, jamais une profondeur imposée : 5 chez
    les émetteurs établis, 4 chez ALKT, 3 chez CAVA, 2 chez RDDT. Une colonne
    absente sort à `null`, pas à 0. `emptied` : les dates que
    `settle_departures` a vidées, sans autre mesure, ne sont pas des exercices.
    """
    totals: dict[str, dict[str, Any]] = {}
    for row in compensation_records or []:
        if not isinstance(row, dict):
            continue
        key = clean_text(row.get("fiscal_year_end"))
        if key:
            totals[key] = row

    if not records:
        return []
    years: list[dict[str, Any]] = []
    for row in records:
        if not isinstance(row, dict):
            continue
        end = clean_text(row.get("fiscal_year_end"))
        year: dict[str, Any] = {"fiscal_year_end": end, "fiscal_year_end_tagged": None}
        for column in _PVP_COLUMNS:
            year[column] = coerce_money(row.get(column))
        source = totals.get(end or "", {})
        for column in _COMPENSATION_TOTALS:
            year[column] = coerce_money(source.get(column))
        # D171 : la lecture par personne remplace celle d'edgartools, qui n'en
        # garde qu'une au hasard de l'ordre du tableau.
        year.update(
            (peo_years or {}).get((end or "")[:10])
            or {"peos": None, "peos_combined": None, "peo_unavailable_reason": None}
        )
        if (end or "")[:10] in emptied and all(
            year[c] is None for c in (*_PVP_COLUMNS, *_COMPENSATION_TOTALS) if c not in _PEO_CONCEPTS
        ):
            continue
        years.append(year)
    # Ordre chronologique : le tableau d'origine l'est déjà, mais rien ne le
    # garantit sur un émetteur non testé, et une série de valeurs à l'envers
    # se lit comme une tendance inversée.
    years.sort(key=lambda y: y["fiscal_year_end"] or "")
    return years


# D217 : les six montants balisés dont l'échelle se vérifie.
_SCALED_CONCEPTS = {
    "ecd:PeoTotalCompAmt": "peo_total_comp",
    "ecd:PeoActuallyPaidCompAmt": "peo_actually_paid_comp",
    "ecd:NonPeoNeoAvgTotalCompAmt": "neo_avg_total_comp",
    "ecd:NonPeoNeoAvgCompActuallyPaidAmt": "neo_avg_actually_paid_comp",
    "ecd:TotalShareholderRtnAmt": "total_shareholder_return",
    "ecd:PeerGroupTotalShareholderRtnAmt": "peer_group_tsr",
}
_TSR_COLUMNS = ("total_shareholder_return", "peer_group_tsr")
# (total, versé) : deux cases d'une même ligne du même tableau.
_PAY_PAIRS = (
    ("peo_total_comp", "peo_actually_paid_comp"),
    ("neo_avg_total_comp", "neo_avg_actually_paid_comp"),
)
# Rendement base 100. Le plus haut vrai mesuré est 3 839 (Monopar) : au-delà de
# 1 000 il faut une échelle balisée pour le refuser, au-delà de 10 000 non.
_TSR_HIGH = 1_000
_TSR_IMPOSSIBLE = 10_000
# Sous ce total, un tableau publié en milliers et non reconnu resterait possible.
_DOLLARS_FLOOR = 500_000


def tagged_scales(tree: Any) -> dict[str, dict[float, int]]:
    """Par colonne, l'échelle balisée de chaque montant (la plus petite s'il est répété)."""
    found: dict[str, dict[float, int]] = {}
    for node in tree.iter() if tree is not None else ():
        if not isinstance(node.tag, str) or not node.tag.lower().endswith("nonfraction"):
            continue
        column = _SCALED_CONCEPTS.get(node.get("name") or "")
        digits = re.sub(r"[^\d.]", "", node.text_content()) if column else ""
        if not re.fullmatch(r"\d+(?:\.\d+)?", digits):
            continue
        scale = int(node.get("scale") or 0)
        value = round(float(digits) * 10**scale, 2)
        known = found.setdefault(column, {})
        known[value] = min(scale, known.get(value, scale))
    return found


# D220-5 : l'unité qu'un en-tête de colonne annonce. « (m) » seul est un appel de note.
_PRINTED_UNITS = {
    3: re.compile(r"thousands?\b|\$ ?k\b|(?<![\d,.])000(?![\d,])", re.I),
    6: re.compile(r"millions?\b|\$ ?mm?\b|\(mm\)", re.I),
    9: re.compile(r"billions?\b|\$ ?bn?\b", re.I),
}
_NOT_AN_AMOUNT = re.compile(r"per\s*(?:\w+\s+)?(?:share|unit)|\beps\b|%|percent|ratio\b|margin|return", re.I)


def contradicts_printed_unit(printed: str, scale: int, headers: list[str]) -> bool:
    """D220-5 : vrai si l'en-tête annonce des milliers ou des millions et que la balise dit autre chose.

    Visteon imprime 492 sous « ($ Millions) » et balise 492 $. Un nombre rond au millier est
    peut-être déjà en dollars (D220-4) : pas de preuve.
    Mesures : `docs/phase0/unite-en-tete.md`.
    """
    # Les montants des exercices du dessus ne sont pas des intitulés ; « (000) » en est un.
    title = " ".join(
        h for h in headers
        if re.search(r"[^\W\d_]", h) or _PRINTED_UNITS[3].search(h)
    )
    said = [power for power, unit in _PRINTED_UNITS.items() if unit.search(title)]
    digits = re.sub(r"[^\d.]", "", printed)
    if len(said) != 1 or _NOT_AN_AMOUNT.search(title) or not re.fullmatch(r"\d+(?:\.\d+)?", digits):
        return False
    return scale != said[0] and float(digits) % 1000 != 0


def column_headers(node: Any) -> list[str]:
    """Les cases au-dessus de `node`, dans sa colonne, de haut en bas ; vide hors d'un tableau."""
    table = next(node.iterancestors("table"), None)
    own = next(node.iterancestors("td", "th"), None)
    above: list[tuple[int, int, str]] = []
    taken: dict[int, int] = {}  # colonne -> lignes encore couvertes par une case haute
    for row in table.iter("tr") if table is not None and own is not None else ():
        covered, taken = taken, {c: n - 1 for c, n in taken.items() if n > 1}
        at = 0
        for cell in row.iterchildren("td", "th"):
            while at in covered:
                at += 1
            end = at + _span(cell, "colspan")
            if cell is own:
                return [text for left, right, text in above if left < end and at < right and text]
            above.append((at, end, " ".join(cell.text_content().split())))
            if (height := _span(cell, "rowspan")) > 1:
                taken.update(dict.fromkeys(range(at, end), height - 1))
            at = end
    return []


def _span(cell: Any, name: str) -> int:
    value = (cell.get(name) or "").strip()
    return max(1, min(int(value), 1000)) if value.isdecimal() else 1


def measures_off_printed_unit(tree: Any) -> set[float]:
    """D220-5 : les valeurs balisées de la mesure choisie que l'en-tête de leur colonne dément."""
    found = set()
    for node in tree.iter() if tree is not None else ():
        if (
            not isinstance(node.tag, str)
            or not node.tag.lower().endswith("nonfraction")
            or node.get("name") != "ecd:CoSelectedMeasureAmt"
        ):
            continue
        printed, scale = node.text_content(), int(node.get("scale") or 0)
        if contradicts_printed_unit(printed, scale, column_headers(node)):
            found.add(round(float(re.sub(r"[^\d.]", "", printed)) * 10**scale, 2))
    return found


def pay_tagged_by_thousand(
    peo_years: dict[str, dict[str, Any]], compensation_rows: list[dict[str, Any]]
) -> bool:
    """D217 : vrai si la paie balisée vaut mille fois celle du tableau de paie.

    LMAT imprime 3 780 990 $ et balise 3 780 990 000. `compensation_rows` est en
    dollars : un tableau publié en milliers a déjà été converti.
    """
    tagged = tagged_peo_totals(peo_years)
    return any(
        abs(row["total"] * 1000 - tag) <= 1
        for row in compensation_rows if (row.get("total") or 0) >= _DOLLARS_FLOOR
        for tag in tagged
    )


def withhold_misscaled(
    years: list[dict[str, Any]],
    scales: dict[str, dict[float, int]],
    compensation_rows: list[dict[str, Any]],
    by_thousand: bool,
    off_unit: Iterable[float] = (),
) -> list[dict[str, Any]]:
    """D217 : un montant balisé à la mauvaise échelle sort à `null`, et `scale_errors` le nomme.

    L'erreur est chez l'émetteur ; rien n'est recalculé. SMR affichait 33 milliards
    de dollars de paie. Le montant seul ne prouve rien (PLTR 2025 : 11 milliards,
    vrais) : il faut une contradiction dans la circulaire. Mesures :
    `docs/phase0/echelle-des-balises.md`.

    D218 : 100 $ investis ne valent jamais moins que 0. Un rendement négatif prouve
    que le tableau publie un pourcentage (WLDN : 155,65 pour 255,8 $), positifs
    compris : les deux colonnes sortent. `docs/phase0/rendements-negatifs.md`.

    D220-5 : `off_unit`, les valeurs de la mesure choisie que leur en-tête dément.
    """
    negative = any((year[c] or 0) < 0 for year in years for c in _TSR_COLUMNS)
    largest = max((row["total"] for row in compensation_rows if row.get("total")), default=0)

    def scale_of(year: dict[str, Any], column: str) -> int | None:
        value = year[column]
        return None if not value else scales.get(column, {}).get(round(abs(value), 2))

    checked = []
    for year in years:
        errors = [
            c for c in _TSR_COLUMNS
            if year[c] is not None and (
                negative
                or year[c] > _TSR_IMPOSSIBLE
                or (year[c] > _TSR_HIGH and (scale_of(year, c) or 0) > 0)
                # FLNT imprime 36,7 et balise 0,367.
                or (scale_of(year, c) or 0) < 0
            )
        ]
        totals = [row["peo_total_comp"] or 0 for row in _peo_rows(year)]
        totals.append(year["neo_avg_total_comp"] or 0)
        # L'exercice entier : un dépôt peut mal baliser une seule de ses lignes.
        if by_thousand and max(totals) > 100 * largest:
            errors += [c for pair in _PAY_PAIRS for c in pair if year[c] is not None]
            if year["peos"]:
                errors.append("peos")
            if year.get("peos_combined"):
                errors.append("peos_combined")
        else:
            for total, paid in _PAY_PAIRS:
                granted, received = scale_of(year, total), scale_of(year, paid)
                if None not in (granted, received) and received > granted:
                    errors.append(paid)
        if round(abs(year.get("company_selected_measure_value") or 0), 2) in off_unit:
            errors.append("company_selected_measure_value")
        checked.append({**year, **dict.fromkeys(errors), "scale_errors": errors})
    return checked


# D220 : le bénéfice net, sous les noms que les rapports annuels lui donnent (`us-gaap`).
NET_INCOME_CONCEPTS = ("NetIncomeLoss", "ProfitLoss")
_ANNUAL_REPORTS = ("10-K", "10-KT", "20-F", "40-F")


def reported_by_year(facts: Iterable[dict[str, Any]]) -> dict[str, list[float]]:
    """Par fin d'exercice, chaque montant ANNUEL des rapports annuels, pour un concept."""
    found: dict[str, list[float]] = {}
    for fact in facts:
        if str(fact.get("form")).removesuffix("/A") not in _ANNUAL_REPORTS or not fact.get("start"):
            continue
        if (date.fromisoformat(fact["end"]) - date.fromisoformat(fact["start"])).days < 300:
            continue
        values = found.setdefault(fact["end"], [])
        if fact["val"] not in values:
            values.append(fact["val"])
    return found


def misscaled_net_income(
    years: dict[str, float | None], reports: dict[str, list[float]]
) -> set[str]:
    """D220 : les exercices dont le bénéfice vaut 100, 1 000, 1 000 000 fois celui du rapport annuel.

    Dans les deux sens : JAKK sert 38 113 000 000 $ pour 38 113 000, Arista 3 511 $
    pour 3 511 400 000. La puissance de dix se prouve à 1 % près sur un exercice ;
    elle vaut alors pour ceux de la même circulaire du même ordre de grandeur, et
    pour ceux sans rapport annuel si aucun exercice comparé n'est juste.
    Mesures : `docs/phase0/benefice-circulaire.md`.
    """
    powers: dict[str, set[int]] = {}
    proven: set[int] = set()
    for end, value in years.items():
        ratios = [abs(value / r) for r in reports.get(end) or () if r and value]
        if not ratios:
            continue
        if any(0.1 < r < 10 for r in ratios):
            powers[end] = set()
            continue
        powers[end] = {round(math.log10(r)) for r in ratios}
        proven |= {
            k for r in ratios
            if abs(k := round(math.log10(r))) >= 2 and abs(r / 10**k - 1) <= 0.01
        }
    wrong = {end for end, found in powers.items() if found & proven}
    if wrong and wrong == set(powers):
        wrong |= {end for end, value in years.items() if value and end not in powers}
    return wrong


# D220-3 : ce que les sociétés choisissent le plus souvent comme mesure, et que les rapports
# annuels publient. Au-delà, un concept de plus n'apporte que des coïncidences.
MEASURE_CONCEPTS = (
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "Revenues",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "OperatingIncomeLoss",
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
)


def broken_scale(shares: dict[str, float]) -> set[str]:
    """D220-4 : les exercices mille ou un million de fois sous les autres de la même circulaire.

    `shares` : la mesure, rapportée au plus gros montant du rapport annuel. Les exercices
    gardés pèsent de 1 % à deux fois ce montant ; les autres sont cinquante fois dessous au moins, et
    retombent parmi eux (du double à la moitié) une fois ramenés. Une année creuse n'y
    retombe pas : Twilio passe de 2,5 à 533 millions pour de vrai.
    Mesures : `docs/phase0/mesure-qui-change-d-echelle.md`.
    """
    ordered = sorted(shares, key=shares.__getitem__)
    for cut in range(1, len(ordered)):
        low, high = ordered[:cut], ordered[cut:]
        if shares[high[0]] < 50 * shares[low[-1]]:
            continue
        least, most = shares[high[0]], shares[high[-1]]
        if 0.01 <= most <= 2 and any(
            all(least / 2 <= shares[end] * 10**power <= 2 * most for end in low) for power in (3, 6)
        ):
            return set(low)
    return set()


def misscaled_measure(
    years: dict[str, float | None],
    reports: dict[str, dict[str, list[float]]],
    net_powers: set[int],
) -> set[str]:
    """D220-3 : les exercices dont la mesure choisie par la société est à une échelle fausse.

    Son unité est libre (un bénéfice par action de 1,23 est vrai) : il faut une preuve.
    Soit un même concept des rapports annuels (`reports`) lui correspond à une puissance
    de dix près, la même sur tous les exercices comparables, au moins deux, un seul écart
    toléré à partir de quatre. Soit le bénéfice de la même circulaire est faux d'une
    puissance connue (`net_powers`), et la mesure, ramenée d'autant, pèse chaque année de
    1 % à deux fois le plus gros montant des rapports, alors que telle que publiée elle n'en
    fait pas un centième, ou le dépasse dix fois. Sous 1 000, elle peut être un cours ou un
    montant par action (Virgin Galactic, 267,6) : jamais jugée ainsi.

    D220-4 : avant ces deux preuves, les exercices d'une même circulaire se jugent entre eux
    (`broken_scale`). Trois exercices justes d'Haemonetics en protégeaient deux faux.
    Mesures : `docs/phase0/mesure-choisie.md`.
    """
    valued = {end: abs(value) for end, value in years.items() if value}
    size = {
        end: max(amounts) for end in valued
        if (amounts := [abs(v) for c in MEASURE_CONCEPTS for v in reports.get(c, {}).get(end) or () if v])
    }
    broken = broken_scale({end: valued[end] / s for end, s in size.items()})
    # Un montant rond au millier est déjà en dollars : BioCryst a vendu pour 133 000 $ en 2020.
    if any(valued[end] % 1000 for end in broken) and not any(
        0 in matching_powers(valued[end], r.get(end)) for end in broken for r in reports.values()
    ):
        return broken
    proven: dict[int, str] = {}
    for concept, reported in reports.items():
        found = [matching_powers(v, reported[end]) for end, v in valued.items() if reported.get(end)]
        for power in set().union(*found):
            hits = sum(power in f for f in found)
            if hits >= 2 and hits >= len(found) - (hits >= 3):
                proven.setdefault(power, concept)
    if 0 in proven:
        return set()
    for power, concept in proven.items():
        if abs(power) >= 2:
            near = {end for end, v in valued.items()
                    if any(r and 0.1 < v / abs(r) < 10 for r in reports[concept].get(end) or ())}
            return set(valued) - near
    if max(valued.values(), default=0) < 1000:
        return set()
    for power in net_powers:
        shares = [(valued[end] / s, valued[end] / 10**power / s) for end, s in size.items()]
        if shares and all(not 0.01 <= raw <= 10 and 0.01 <= fixed <= 2 for raw, fixed in shares):
            return set(valued)
    return set()


def neighbour_end(end: str, reports: Iterable[str], sign: int) -> str | None:
    """La fin d'exercice qu'un rapport annuel publie un an après (`sign` 1) ou avant (-1)."""
    if not end:
        return None
    start = date.fromisoformat(end)
    return next(
        (e for e in reports if 350 <= (date.fromisoformat(e) - start).days * sign <= 380), None
    )


def matching_powers(value: float | None, reported: Iterable[float] | None) -> set[int]:
    """Les puissances de dix qui font passer d'un bénéfice publié à `value`, à 1 % près."""
    ratios = [abs(value / r) for r in reported or () if r and value]
    return {k for r in ratios if abs(r / 10 ** (k := round(math.log10(r))) - 1) <= 0.01}


def shifted_year_ends(
    years: dict[str, float | None], reports: dict[str, list[float]]
) -> dict[str, str | None]:
    """D220-2 : date balisée -> vraie fin d'exercice, si TOUTE la circulaire est décalée d'un an.

    Elastic date d'avril 2025 son exercice clos en avril 2026. Au moins deux bénéfices
    doivent être ceux de l'exercice voisin, tous dans le même sens et à la même
    échelle, et aucun celui de sa propre date. `None` : aucun rapport annuel ne donne
    la vraie date. Mesures : `docs/phase0/exercice-voisin.md`.
    """
    if any(matching_powers(value, reports.get(end)) for end, value in years.items()):
        return {}
    for sign in (1, -1):
        neighbours = {end: neighbour_end(end, reports, sign) for end in years}
        powers = [matching_powers(years[e], reports[n]) for e, n in neighbours.items() if n and years[e]]
        if len(powers) >= 2 and set.intersection(*powers):
            return neighbours
    return {}


def withhold_against_reports(
    years: list[dict[str, Any]], reports: dict[str, dict[str, list[float]]]
) -> list[dict[str, Any]]:
    """D220, D220-3 : bénéfice et mesure choisie à une échelle fausse sortent à `null`.

    `reports` : par concept, les montants annuels des rapports annuels. `scale_errors`
    nomme ce qui sort, sans recalcul.

    D220-2 : d'abord, une circulaire décalée d'un an reprend les dates des rapports
    annuels, la ligne entière (paie et rendements sont décalés avec le bénéfice) ;
    `fiscal_year_end_tagged` garde celle que l'émetteur a balisée.
    """
    net: dict[str, list[float]] = {}
    for concept in NET_INCOME_CONCEPTS:
        for end, values in reports.get(concept, {}).items():
            net.setdefault(end, []).extend(values)

    def column(name: str) -> dict[str, float | None]:
        return {(y["fiscal_year_end"] or "")[:10]: y.get(name) for y in years}

    moved = shifted_year_ends(column("net_income"), net)
    if moved:
        years = [
            {**y, "fiscal_year_end": moved[(y["fiscal_year_end"] or "")[:10]],
             "fiscal_year_end_tagged": y["fiscal_year_end"]}
            for y in years
        ]
    income = column("net_income")
    wrong = {"net_income": misscaled_net_income(income, net)}
    powers = {k for end in wrong["net_income"] for k in matching_powers(income[end], net.get(end))}
    wrong["company_selected_measure_value"] = misscaled_measure(
        column("company_selected_measure_value"), reports, {k for k in powers if abs(k) >= 2}
    )
    checked = []
    for y in years:
        end = (y["fiscal_year_end"] or "")[:10]
        errors = [c for c, ends in wrong.items() if end in ends and y.get(c) is not None]
        checked.append(
            {**y, **dict.fromkeys(errors), "scale_errors": [*y["scale_errors"], *errors]} if errors else y
        )
    return checked


_COMPENSATION_COLUMNS = (
    "salary",
    "bonus",
    "stock_awards",
    "option_awards",
    "non_equity_incentive",
    "pension_change",
    "other_compensation",
    "total",
)

_DIRECTOR_COLUMNS = (
    "fees_earned",
    "stock_awards",
    "option_awards",
    "non_equity_incentive",
    "pension_change",
    "other_compensation",
    "total",
)


def _build_people_rows(
    records: Any, columns: tuple[str, ...], limit: int, with_title: bool
) -> tuple[list[dict[str, Any]], int]:
    """Lignes de rémunération nominatives. Rend (lignes, nb_sans_montant).

    Une ligne dont tous les montants sont nuls est **conservée** : le nom et
    la fonction sont eux-mêmes de l'information, et JPM produit exactement ce
    cas (6 lignes nominatives, colonnes monétaires vides). Elle est comptée
    à part pour que le front puisse la traiter comme dégradée plutôt que de
    l'afficher au même rang qu'une ligne complète.
    """
    if not records:
        return [], 0
    rows: list[dict[str, Any]] = []
    empty = 0
    for record in records[:limit]:
        if not isinstance(record, dict):
            continue
        name = clean_text(record.get("name"))
        if not name:
            continue
        row: dict[str, Any] = {"name": name}
        if with_title:
            row["title"] = clean_text(record.get("title"))
            row["year"] = coerce_int(record.get("year"))
        amounts = {column: coerce_money(record.get(column)) for column in columns}
        if all(value is None for value in amounts.values()):
            empty += 1
        row.update(amounts)
        rows.append(row)
    return rows, empty


def build_compensation_rows(records: Any) -> tuple[list[dict[str, Any]], int]:
    """Rémunération par dirigeant nommé (summary compensation table).

    Rempli sur 12/19 du panel. C'est la vraie source nominative : la
    profondeur va d'un exercice (AAPL, JPM, PLTR, RDDT) à trois (MSFT, ALKT).
    """
    return _build_people_rows(
        records, _COMPENSATION_COLUMNS, MAX_COMPENSATION_ROWS, with_title=True
    )


_EXTRACTOR_PATTERNS = ("_SCT_COLUMN_PATTERNS", "_DIR_COMP_COLUMN_PATTERNS")


def relax_proxy_headers(extractor: Any) -> None:
    """D172 : l'espace entre deux mots d'un en-tête devient facultative.

    edgartools exige `stock\\s+award`, et le texte d'une cellule à retour à la
    ligne arrive collé : « StockAwards(1) » (PODD), « Stockawards($)(2) » (TTAN).
    La colonne publiée sortait à `null`. Mesuré sur 50 circulaires
    (`docs/phase0/actions-administrateurs.md`) : 169 valeurs retrouvées, aucune
    changée ni perdue. Les listes sont modifiées sur place, une fois pour toutes ;
    rejouer ne change rien.
    """
    for name in _EXTRACTOR_PATTERNS:
        patterns = getattr(extractor, name)
        patterns[:] = [
            (column, re.compile(
                p.pattern.replace(r"\s+", r"\s*")
                .replace("[- ]?", "[- ]").replace("[- ]", "[- ]?"),
                p.flags,
            ))
            for column, p in patterns
        ]


# « Salary1 », « Bonus3, 4, 5 » : un appel de note collé au mot.
_GLUED_NOTE = re.compile(r"(?<=[A-Za-z]{4})\d{1,2}(?:\s*,\s*\d{1,2})*\b")
_TOTAL_WITHOUT = re.compile(r"total\s*(?:compensation\s*)?(?:without|excluding)", re.I)


def read_marked_headers(extractor: Any) -> None:
    """D195-1 : une note collée ou un « total hors retraite » ne fausse plus la colonne.

    « Salary1($) » n'était pas reconnu et le salaire sortait à `null` ; « Total
    Without Change in Pension Value » était classé en retraite parce qu'il la
    cite, et le total y était servi comme un montant
    (`docs/phase0/entetes-marques.md`). Un tableau des dirigeants qui n'existait
    pas sans la règle est servi entier ou pas du tout : chez BB il sortait avec
    la paie d'une personne sous le nom d'une autre.
    """
    if getattr(extractor, "_reads_marked_headers", False):
        return
    extract = extractor.extract_summary_compensation
    reading = threading.local()
    for name in ("_classify_sct_column", "_classify_dir_comp_column"):
        def classify(header: str, original: Any = getattr(extractor, name)) -> Any:
            if getattr(reading, "off", False):
                return original(header)
            if _TOTAL_WITHOUT.search(header):
                return None
            return original(_GLUED_NOTE.sub("", header))

        setattr(extractor, name, classify)

    def extract_summary_compensation(tree: Any) -> Any:
        found = extract(tree)
        if not found or all(map(_served_whole, found)):
            return found
        reading.off = True
        try:
            before = extract(tree)
        finally:
            reading.off = False
        return found if before else before

    extractor.extract_summary_compensation = extract_summary_compensation
    extractor._reads_marked_headers = True


# L'en-tête ENTIER : « Stock Units (#) » ou « Fees taken as RSUs » ne sont pas un
# montant d'actions.
_RESTRICTED_UNITS = (
    "stock_awards",
    re.compile(
        r"^\s*restricted\s*stock\s*units?(?:\s*awards?)?(?:\s*\(\$\)|\s*\$|\s*\(\w{1,2}\))*\s*$",
        re.I,
    ),
)


def read_restricted_units(extractor: Any) -> None:
    """D179 : « Restricted Stock Units » est une colonne d'actions.

    edgartools ne connaît que `stock award` : chez CAT, les actions des douze
    administrateurs sortaient à `null` (`docs/phase0/unites-restreintes.md`).
    """
    for name in _EXTRACTOR_PATTERNS:
        patterns = getattr(extractor, name)
        if _RESTRICTED_UNITS not in patterns:
            patterns.append(_RESTRICTED_UNITS)


# L'en-tête ENTIER, là aussi : « Stock Options (#) » ou « RSUs/Options » non.
_OPTION_HEADERS = (
    "option_awards",
    re.compile(
        r"^\s*(?:(?:non-?qualified\s*)?stock\s*options?(?:\s*awards?)?"
        r"|options?\s*awards?|options?\s*/\s*sars?\s*awards?)"
        r"(?:\s*\(\$\)|\s*\$|\s*\(\w{1,2}\))*\s*$",
        re.I,
    ),
)


def read_option_headers(extractor: Any) -> None:
    """D184 : « Stock Options » et « Option/SAR Awards » sont des options.

    edgartools ne connaît que `option award` : chez UTHR, les options des
    administrateurs sortaient à `null` (`docs/phase0/options-intitulees.md`).
    """
    for name in _EXTRACTOR_PATTERNS:
        patterns = getattr(extractor, name)
        if _OPTION_HEADERS not in patterns:
            patterns.append(_OPTION_HEADERS)


# L'en-tête ENTIER : « SARs Granted (#) » reste un nombre, pas un montant.
_NAMED_HEADERS = tuple(
    (column, re.compile(
        rf"^\s*(?:{words})(?:\s*awards?)(?:\s*\(\$\)|\s*\$|\s*\(?\d{{1,2}}\)?|\s*\(\w{{1,2}}\))*\s*$",
        re.I,
    ))
    for column, words in (
        ("option_awards", r"sars?"),
        ("stock_awards", r"stock-?\s*based|stock\s*and\s*rsus?"),
    )
)
_TOTAL_ADJUSTED = re.compile(r"total\s*as\s*adjusted", re.I)


def read_named_headers(extractor: Any) -> None:
    """D195-2 : « SARs Awards », « Stock-based Awards » et « Total as Adjusted ».

    Les deux premiers n'étaient pas reconnus, ni « Stock and RSU Awards » ; le troisième, un second total,
    prenait la place du vrai. Chez AGM, PCTY et CSCO le tableau sortait alors
    sans aucune ligne (`docs/phase0/entetes-actions.md`).
    """
    if getattr(extractor, "_reads_named_headers", False):
        return
    for name in _EXTRACTOR_PATTERNS:
        getattr(extractor, name).extend(_NAMED_HEADERS)
    for name in ("_classify_sct_column", "_classify_dir_comp_column"):
        def classify(header: str, original: Any = getattr(extractor, name)) -> Any:
            return None if _TOTAL_ADJUSTED.search(header) else original(header)

        setattr(extractor, name, classify)
    extractor._reads_named_headers = True


# L'en-tête ENTIER : « Share Awards (#) » est un nombre d'actions, pas un montant.
_AWARD_SYNONYMS = tuple(
    (column, re.compile(
        rf"^\s*(?:{words})\s*(?:\(\$\)|\$|\(\w{{1,2}}\)|\d{{1,2}}\b|\s)*$", re.I,
    ))
    for column, words in (
        ("stock_awards",
         r"(?:(?:ltip\s*|restricted\s*)?shares?(?:-?\s*based)?|rsus?|dsus?"
         r"|(?:deferred\s*|restricted\s*)?stock\s*units?"
         r"|(?:restricted\s*)?stock\s*(?:/|&|and)\s*(?:rsus?|units?)"
         r"|shares?\s*/\s*units?)\s*awards?(?:\(s\))?"
         r"|restricted\s*stock\s*units?\s*\(rsus?\)"),
        ("option_awards", r"options?\s*-?\s*based\s*awards?"),
    )
)


_AWARD_WORD = re.compile(r"awards?(?![a-z])|\(rsus?\)", re.I)


def read_award_synonyms(extractor: Any) -> None:
    """D198 : « Share Awards » ou « RSU Awards » est la colonne des actions.

    edgartools ne connaît que `stock award` : chez APLE, AGO et WTW les actions
    sortaient à `null` alors que le total les comprend. Ne joue que si le champ
    n'a pas déjà sa colonne, et si aucune autre attribution n'est laissée de côté :
    FTAI (« RSU Awards ») et FOXF (« PSU Award ») en portent une seconde, et un
    morceau serait servi comme le tout. Une colonne sous-titrée « # » compte des
    actions (GDRZF) (`docs/phase0/actions-autres-intitules.md`).
    """
    if getattr(extractor, "_reads_award_synonyms", False):
        return
    build = extractor._build_column_map

    def build_column_map(headers: list[str], data_rows: list[list[str]], classifier: Any,
                         *args: Any, **kwargs: Any) -> dict[str, int]:
        columns = build(headers, data_rows, classifier, *args, **kwargs)
        unread = {_flat_cell(h): i for i, h in enumerate(headers)
                  if _AWARD_WORD.search(h) and classifier(h) is None}
        for column, pattern in _AWARD_SYNONYMS:
            found = [(h, i) for h, i in unread.items() if pattern.match(h)]
            others = [h for h in unread if not any(p.match(h) for _, p in _AWARD_SYNONYMS)]
            if column in columns or len(found) != 1 or others:
                continue
            index = found[0][1]
            if not any(row[index:index + 1] == ["#"] for row in data_rows[:2]):
                columns[column] = index
        return columns

    extractor._build_column_map = build_column_map
    extractor._reads_award_synonyms = True


# Une cellule qui COMMENCE ainsi est un intitulé : aucun prénom du panel.
# D190 : « Sr. » (WSBC), un tiret (PARR), des diplômes seuls (ARQT).
_TITLE_LINE = re.compile(
    # D194 : KALU « Advisor to the CEO; Former », BL « Founder & former Co-CEO ».
    # D197-2 : CALM « Jr., VP/General », SBFG « of the Company and State Bank ».
    r"^(?:co-|[-–—]|[js]r\.|of |advisor to |founder\b|(?:(?:M\.D\.|Ph\.D\.|J\.D\.)[, ]*)+$|"
    r"(?:and|board|business|ceo|cfo|chair(?:man|woman|person)?|chief|clo|coo|"
    r"corporate|cto|development|director|evp|executive|finance|financial|former|"
    r"general|global|group|head of|interim|legal|marketing|officer|operations|president|"
    # D197 : CLBK « SEVP, Chief Operating Officer », TXCP « MD & CFO of the ».
    r"sales|secretary|senior|sevp|svp|technology|treasurer|vice|vp|worldwide|"
    r"md(?= &|,| and\b))(?![a-z]))",
    re.I,
)
# D187 : CVLT « CCO ». En capitales : « Cao » est aussi un nom.
_TITLE_ACRONYM = re.compile(r"^C[A-Z]{1,3}O(?=$|,| and\b| &)")
# Une ligne d'intitulé peut aussi finir ainsi (MCD « Restaurant Experience Officer »).
_TITLE_END = re.compile(r"\bOfficer(?: and)?$")
# Là où un intitulé commence quand il est collé à la suite du nom. « co- » exige
# une espace ou une majuscule : « Franco-Lopez » n'est pas un intitulé. Un nom en
# capitales (NTRS « O’GRADYChairman ») colle après deux majuscules.
_GLUED_TITLE = re.compile(
    r"(?:(?<=\S )|(?<=[a-zà-ÿ).,*\d]))"
    r"(?:Former|Interim|Senior|Executive\b|Vice Chair|Vice President|Chief |President|"
    r"Chair(?:man|woman|person)?\b|Managing Director|Head of |Board\b|General Counsel|"
    r"Technoking|SVP|EVP|CEO|CFO|COO|CTO|VP |Founder\b|Retired |Group (?=President)|"
    # D185 : EQT « BolenExec VP ».
    r"Exec\.? (?=VP\b|Vice )|"
    # D187 : FHN, AAON, FLR, TFX.
    r"SEVP|Special Advisor|Business Group|Corporate (?=Vice President)|"
    # D190 : RNST, APPN, MMS.
    r"Principal (?=Executive|Financial|Accounting)|General Manager\b|GM (?=U\.S\.))"
    # D190 : CWK « ,Global President », HAL et QLYS « Director, President ».
    r"|(?<=,)Global (?=President)"
    r"|(?:(?<=\S )|(?<=,))Director(?=, (?:President|Executive|Chief|Chair))"
    # D194 : barre verticale (EFOR), « , former » et « ,current » (QCRH, RXRX),
    # « Secretary » (DXPE, TRMK), début d'intitulé resté au nom (TRMK, NWN,
    # DNOW, TBBK, VIR).
    r"|(?<=\S )\|"
    r"|(?<=,) ?(?=(?:former|current) )"
    r"|(?<=[a-zà-ÿ])Secretary\b|(?<=Jr\. )Secretary\b"
    r"|(?<=\S )(?:Treasurer and (?=Principal)|Deputy (?=General Counsel)|VP(?=,))"
    r"|(?<=\) )MD(?=,)|(?<=MBA)(?=Executive )"
    # D187 : PACS « MurrayDirector », MKL « Heatonformer Executive ».
    r"|(?<=[a-zà-ÿ)\d])Director\b"
    r"|(?<=[a-zà-ÿ)\d])former (?=Executive|Chief|President|Senior|Vice|Chair|Interim)"
    # D185 : AR, l'intitulé entre parenthèses ; « (Chip) » est un surnom.
    r"|(?<=\S )\((?=(?:Chief|Chair(?:man|woman|person)?|President|[Ff]ormer|Interim|CEO|CFO|COO|"
    r"Sr\. Vice|Senior|Executive|Vice|EVP|SVP|General Counsel)\b)"
    r"|(?<=[A-ZÀ-Þ]{2})(?=(?:Chair|Chief|President)(?:[a-z ,]|$))"
    r"|(?<=\S )[Cc]o-|(?<=[a-zà-ÿ\d),])Co-(?=[A-Z]|$)"
)
# D197-2 : là où finit un nom que `_GLUED_TITLE` laisse passer
# (`docs/phase0/noms-mal-coupes.md`). Un mot qui peut être un nom (« Vice » chez
# CHPT, « General » chez ADV) ne coupe jamais seul.
_NAME_END = re.compile(
    # Un séparateur : FND « Paulsen – », HY « Prasad; », ASRV « Stopko, age 63 ».
    r"(?<=\S )[-–—](?=\s|$|[A-ZÀ-Þ])|[;:]|,(?= age \d)"
    # Un poste collé à une majuscule : DRS « IIIFormer », PFGC « HOLMExecutive ».
    r"|(?<=[A-ZÀ-Þ])(?=(?:Former|Executive|Chief|Founder|Director|Segment|General Counsel)\b)"
    r"|(?<=[A-ZÀ-Þ]{2})(?=EVP\b)"
    # Un début de poste, devant le mot qui en fait un poste.
    r"|(?:(?<=\S )|(?<=[a-zà-ÿ).,\d]))(?:"
    r"Corporate (?=EVP|Executive|Controller|Secretary)|"
    r"Group (?=Vice|Managing|Chief)|Global (?=Brand|Chief|Co-|Head)|"
    r"(?:Division|Segment|Regional|(?:East|West) Region|Bank) ?(?=President)|"
    r"Non-Executive (?=Chair)|Executive(?=Vice )|Sr\. (?=Vice)|V\.P\.(?=,)|"
    r"(?:Treasurer|Director|Secretary|Founder)(?= and\b)|Strategic Advisor\b|"
    r"Managing Partner\b|GMO? (?=&)|(?:HEI|Hawaiian Electric) )"
    r"|(?<=\S )former (?=Chief|Executive|President|Senior|Vice)|(?<=\) )Forner "
    r"|(?:(?<=,)|(?<=[a-zà-ÿ]))C[A-Z]{1,3}O\b|(?<=, )Vice$|(?<= )VP(?=/)"
    r"|(?<= )[Cc]o‑(?=Chief|President|Chair|Founder)"  # trait d'union insécable (PR)
    r"|(?<=\S )\((?=(?:PEO|PFO|Founder|Prior|retired)\b)"
    r"|(?<=[a-zà-ÿ] )GC$"  # D203-21, ZEO « Stirling Adams GC »
)
_TITLE_LEAD = re.compile(r"^(?:[|;:,–—\-\s]|age \d\d)+")
_INVISIBLE = re.compile("[\u200e\u200f\u2060\ufeff]")
# L'appel de note, seul ou suivi d'un autre (MLM « Kohn10, 11 », FF « (a), (d) »,
# CBC « (6, 7) », WDFC « † »).
_NOTE_AFTER_NAME = re.compile(
    r"(?:(?:\s*,)?\s*\((?:\w{1,2}(?:, ?\d{1,2})*|\*)\)\.?|(?:\s*,)?\s*\d{1,2}/?|[*†‡])+$"
)
# D211 (`docs/phase0/noms-restants.md`) : UG « Production Manager » est un poste ;
# AP « PEO—J. Brett McBrayer » et THFF « First Financial CorporationRodger A. McHargue »
# portent un sigle ou la société devant le nom ; UFI écrit « Hongjun » puis « Ning ».
_LONE_MANAGER = re.compile(r"[\w-]+ Manager")
_NAME_LEAD = re.compile(
    r"(?:P[EF]O[\s—–-]+|(?P<company>[A-Z][\w.,& ]*(?:Corporation|Company|Inc\.)))"
    r"(?=(?:[A-Z]\. )?[A-Z][a-z]+ [A-Z])"
)
_HALF_NAME = re.compile(r"[A-ZÀ-Þ][\w’'.-]+,?")
_FUNCTION_WORD = re.compile(  # D203-20 : REKR « Strategic Advisor »
    r"\b(?:advis[eo]r|chair\w*|chief|counsel|director|officer|president|secretary|treasurer)\b", re.I
)
# D193 : FELE « Gregg C. Sengstack, … Chairperson » porte un mot de fonction
# sans être la fin de l'intitulé au-dessus : une initiale dit une personne.
_INITIALLED_NAME = re.compile(r"[A-Z][a-zà-ÿ]+ [A-Z]\. [A-ZÀ-Þ]")
_WHOLE_NAME = re.compile(r"[A-ZÀ-Þ][\w’'-]+(?: [A-Z]\.)?(?: [A-ZÀ-Þ][\w’'-]+){1,2}")
# D187, D197, D203-28 (HTB) : un intitulé ainsi coupé continue sur la ligne suivante.
_TITLE_GOES_ON = re.compile(r"(?:,|\b(?:and|of|the)|&)$")


def _flat_cell(cell: str) -> str:
    return " ".join(cell.replace("​", "").split())


# D203-14 : BB « JenniferArmstrong-Owen », deux lignes de la même case. L'apostrophe dit une
# société (KLRS « AlloVir's ») ; trois lettres au plus, un nom (« McDonald », « MacArthur »).
_GLUED_FIRST_NAME = re.compile(r"([A-ZÀ-Þ][a-zà-ÿ]{3,})([A-ZÀ-Þ][a-zà-ÿ]+(?:-[A-ZÀ-Þ][a-zà-ÿ]+)?)")


def _unglued_name(word: str, cell: str, rows: list) -> str | None:
    """Le prénom et le nom collés, si leur ligne ouvre un bloc ; ou `None`.

    La suite d'un poste (« BlackRock President ») est sur un exercice plus ancien que
    la ligne payée du dessus (`docs/phase0/prenom-colle.md`).
    """
    glued = _GLUED_FIRST_NAME.fullmatch(word)
    if not glued:
        return None
    above = ""
    for row in rows:
        year = next((c.strip()[:4] for c in row if _is_bare_year(c)), "")
        if row and _flat_cell(row[0]) == cell:
            return " ".join(glued.groups()) if year and year >= above else None
        above = year or above
    return None


def _without_note_letter(name: str, rows: list) -> str:
    """D187 : MKL « Wilsonb », dont la note « b » cite « Mr. Wilson »."""
    letter, surname = name[-1:], name.split()[-1][:-1] if name else ""
    if letter.islower() and len(surname) > 2 and any(
        row and row[0].strip() == letter
        and re.search(rf"\b{re.escape(surname)}\b", " ".join(row[1:]))
        for row in rows
    ):
        return name[:-1]
    return name


def _names_after_a_gap(rows: list) -> set[str]:
    """D203-24, ACCS : le nom qui suit une ligne vide, quand le bloc d'au-dessus n'en a pas.

    « Wesley Pollard » n'a que l'exercice 2014 : il passait pour la fin du poste de Steven Knerr,
    qui recevait sa paie. Les lignes vides n'y séparent que les personnes.
    """
    def paid(row: list) -> bool:
        return any(map(_is_bare_year, row))

    return {name for before, above, gap, row in zip(rows, rows[1:], rows[2:], rows[3:])
            if paid(before) and paid(above) and paid(row) and not any(c.strip() for c in gap)
            and _WHOLE_NAME.fullmatch(name := _flat_cell(next(c for c in row if c.strip())))
            and not _FUNCTION_WORD.search(name) and not _TITLE_LINE.match(name)}


def _join_title_rows(entries: list, rows: list, titles: dict) -> list:
    """D177 : la fin d'un intitulé n'est pas une personne nouvelle.

    PGR, FAST et HCA la publient sur la ligne d'un exercice antérieur (« Claims
    President »). Un dirigeant nommé a servi le dernier exercice (§ 229.402) :
    son bloc commence par lui. Un « nom » neuf sur l'exercice qui suit celui de
    la ligne d'avant, écrit avec un mot de fonction sur cette même ligne, reste
    à la personne en cours. Rien ne bouge si le tableau n'est pas rangé du plus
    récent au plus ancien (`docs/phase0/intitules-restants.md`).

    D181 : à partir de la troisième ligne du bloc, le mot de fonction n'est plus
    exigé (EXPD « Geographies », TER « Test ») — une personne nouvelle commence
    par le dernier exercice.

    D187 : il ne l'est pas non plus quand l'intitulé au-dessus finit par une
    virgule (BRKR « President, » puis « Bruker BioSpin Group »), ni par « of »
    (D197, ARVN « Former President of » puis « Research and »).

    D203-20 : un nom déjà servi sur le dernier exercice est une personne. NNVC range son tableau
    par exercice, et la paie 2025 de Diwan sortait sous le nom de Vyas.

    D203-24 : une ligne vide ouvre aussi une personne (`_names_after_a_gap`).
    """
    if not entries or entries[0].year != max(e.year for e in entries):
        return entries
    latest, joined, moved = entries[0].year, [], {}
    people = {e.name for e in entries if e.year == latest} | _names_after_a_gap(rows)
    for entry in entries:
        above = joined[-1] if joined else None
        if (above and entry.name != above.name and entry.year < above.year
                and entry.name not in people and not _INITIALLED_NAME.match(entry.name)):
            cell = next((
                text for row in rows if any(str(entry.year) in c for c in row)
                for text in map(_flat_cell, row) if text.startswith(entry.name)
            ), "")
            if moved.get(entry.name) != above.name and (
                entry.year == above.year - 1 and entry.year < latest
                and (above.year < latest and cell or _FUNCTION_WORD.search(cell)
                     or cell and _TITLE_GOES_ON.search(
                         [above.title, *titles.get(above.name, [])][-1]))
            ):
                moved[entry.name] = above.name
                lines = titles.setdefault(above.name, [])
                for text in (cell, *titles.pop(entry.name, [])):
                    if text not in lines:
                        lines.append(text)
            if moved.get(entry.name) == above.name:
                entry = replace(entry, name=above.name, title=above.title)
        joined.append(entry)
    return joined


def read_people_names(extractor: Any) -> None:
    """D174 : un intitulé de poste n'est plus servi comme le nom d'un dirigeant.

    Le tableau publie le nom sur la première ligne d'un bloc et l'intitulé sur
    les suivantes, dans la même colonne ; edgartools prend toute cellule non vide
    pour une nouvelle personne (MPWR « Executive Vice », AMD sans aucun nom).
    Une ligne d'intitulé laisse la personne en place et complète sa fonction ;
    un intitulé collé au nom est coupé (D197-2 : `_NAME_END`). Rien n'est
    déduit : chaque nom est un morceau d'une cellule publiée
    (`docs/phase0/noms-dirigeants.md`). Posé une fois par processus ; l'état
    d'une lecture est propre à son fil.
    """
    if getattr(extractor, "_reads_people_names", False):
        return
    split = extractor._split_name_title
    extract = extractor.extract_summary_compensation
    reading = threading.local()

    def titles_read() -> dict[str, list[str]]:
        # D305 : `person` et `rows` se lisent avec un défaut, `titles` non — un cas qui
        # appelle le découpeur sans passer par `extract_summary_compensation` (le
        # test d'une cellule, seul dans son processus xdist) levait AttributeError.
        if not hasattr(reading, "titles"):
            reading.titles = {}
        return reading.titles

    def split_name_title(cell: str) -> tuple[str, str]:
        text = " ".join(cell.replace("​", "").split())
        text = _INVISIBLE.sub("", text)
        person = getattr(reading, "person", "")
        lead = _NAME_LEAD.match(text)
        if lead:
            cell = text = text[lead.end():]
            if lead["company"] and person:  # la fin du poste de la personne d'avant
                titles_read().setdefault(person, []).append(lead["company"])
        cut = _GLUED_TITLE.search(text)
        if cut and len(text[: cut.start()].split()) < 2:
            whole = _unglued_name(text[: cut.start()].strip(), text, getattr(reading, "rows", []))
            if whole:
                cell = text = f"{whole} {text[cut.start():]}"
            cut = _GLUED_TITLE.search(text) if whole else None
        end = next((m for m in _NAME_END.finditer(text)
                    if len(text[: m.start()].split()) > 1), None)
        if end and (not cut or end.start() < cut.start()):
            cut = end
        bare = _NOTE_AFTER_NAME.sub("", text)
        if _LONE_MANAGER.fullmatch(bare):
            cut, text = None, bare
        if _LONE_MANAGER.fullmatch(text) or _TITLE_LINE.match(text) or _TITLE_ACRONYM.match(text) or (
            not cut and "," not in text and _TITLE_END.search(text)
        ):
            if not person:
                return split(cell)
            lines = titles_read().setdefault(person, [])
            text = re.sub(r"^jr\.,?\s*", "", text, flags=re.I)
            if text and text not in lines:
                lines.append(text)
            return "", ""  # edgartools garde alors la personne en cours
        if cut:
            name, title = text[: cut.start()], _TITLE_LEAD.sub("", text[cut.start():])
        else:
            name, title = split(cell)
        # La virgule d'abord : NEE « Ketchum(2), » cachait l'appel de note.
        name = _NOTE_AFTER_NAME.sub("", _LEADERS.sub("", name.strip(" ,"))).strip(" ,")
        name = _without_note_letter(name, getattr(reading, "rows", []))
        # La même condition qu'edgartools pour changer de personne en cours.
        if name and not any(word in name.lower() for word in ("total", "footnote", "note")):
            reading.person = name
        return name, title

    split_header = extractor._split_header_data

    def split_header_data(*args: Any, **kwargs: Any) -> Any:
        headers, reading.rows = split_header(*args, **kwargs)
        return headers, reading.rows

    def extract_summary_compensation(tree: Any) -> Any:
        reading.person, reading.titles, reading.rows = "", {}, []
        entries = extract(tree)
        entries = entries and _join_title_rows(entries, reading.rows, reading.titles)
        return entries and [
            replace(e, title=" ".join(filter(None, [e.title, *reading.titles[e.name]])))
            if e.name in reading.titles else e
            for e in entries
        ]

    extractor._split_name_title = split_name_title
    extractor._split_header_data = split_header_data
    extractor.extract_summary_compensation = extract_summary_compensation
    extractor._reads_people_names = True


# D210-3 : la note peut aussi être COLLÉE au montant — `FG` « 89,0003 » et « —3 »,
# `BFST` « 25,024² ». Un chiffre nu n'est une note que s'il ne peut pas être un
# chiffre du montant : au-delà d'un groupe de trois complet, ou derrière un tiret.
# Sans cette condition « 1234 » perdrait son 4 (critère C7 de
# `docs/phase0/administrateurs-restants.md`).
_CELL_NOTES = re.compile(
    r"(?:\s*\(\w{1,2}\)|\*|[¹²³⁰⁴-⁹]"
    r"|(?<=,\d{3})\d{1,2}|(?<=[‒-―−-])\d{1,2})+$"
)
_AMOUNT = re.compile(r"\(?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\)?|[‒-―−-]+")
_BARE_YEAR = re.compile(r"20\d\d")
# Un appel de note écrit sans parenthèses, dans sa propre case (JPM « 6 »).
_BARE_NOTE = re.compile(r"\d{1,2}")
_GROUPED_AMOUNT = re.compile(r"\d{1,3}(?:,\d{3})+")
# D193 : SPHR « TP 2024 », une période de transition, n'est pas un exercice.
_TRANSITION_PERIOD = re.compile(r"\s*TP\s*20\d\d")
# D189 : MKL « $859,896c », un appel de note en lettre collé au montant.
_LETTER_NOTE = re.compile(r"(?<=,\d{3})[a-z]$")
# D204 : une colonne « Total … » qui n'est pas la paie ; elle borne, elle n'est pas servie.
_OTHER_TOTAL = "other_total"


def _block_amounts(row: list[str], col_map: dict[str, int]) -> dict | None:
    """Le seul montant écrit dans le bloc de chaque colonne, ou `None` si ambigu.

    Le bloc d'une colonne va d'une cellule à gauche de son en-tête à une cellule
    à gauche de l'en-tête suivant, reconnu ou non : une colonne non reconnue est
    rendue sous son numéro (D203-7).
    """
    columns = sorted([*col_map.items(), *((i, i) for i in getattr(col_map, "unread", ()))],
                     key=lambda item: item[1])
    ends = [index - 1 for _, index in columns[1:]] + [len(row)]
    read: dict[str, str | None] = {}
    for (column, start), end in zip(columns, ends):
        if column in ("name", "year"):
            continue
        cells = (_LETTER_NOTE.sub("", _CELL_NOTES.sub("", c.replace("$", "").strip()).strip())
                 for c in row[max(start - 1, 0):end])
        found = [c for c in cells if _AMOUNT.fullmatch(c) and not _BARE_YEAR.fullmatch(c)]
        found[1:] = [c for c in found[1:] if not _BARE_NOTE.fullmatch(c)]  # D183
        if len(found) > 1:
            return None
        read[column] = found[0] if found else None
    return read


def _offset_reading(
    row: list[str], col_map: dict[str, int], parse: Any, tolerance: float = 2
) -> dict | None:
    """La ligne lue par blocs, ou `None` si elle ne se contrôle pas."""
    cells = _block_amounts(row, col_map)
    if cells is None:
        return None
    read = {column: parse(cell) if cell else None for column, cell in cells.items()}
    total = read.get("total")
    parts = sum(v or 0 for column, v in read.items() if column not in ("total", _OTHER_TOTAL))
    unread = sum(v or 0 for column, v in read.items() if isinstance(column, int))
    # La somme CONTRÔLE, elle ne remplit rien. Une colonne non reconnue en est, ou pas (un sous-total).
    return read if total is not None and min(
        abs(parts - total), abs(parts - unread - total)) <= tolerance else None


def _unshifted_row(row: list[str], col_map: dict[str, int], parse: Any) -> list[str] | None:
    """La ligne qu'edgartools écarte faute de lire son année, remise en place.

    L'année est la seule écrite seule dans le bloc de sa colonne, et la ligne
    doit être tenue par la somme de D175 : rien n'est pris d'une ligne voisine.
    Les montants reviennent eux aussi sous leur en-tête : sur une ligne décalée,
    la lecture d'edgartools rangeait chez AAPL les actions dans le salaire.
    """
    start = col_map["year"]
    for cell in row[start:start + 2]:  # ce qu'edgartools lit
        digits = re.sub(r"[^\d]", "", cell)[:4]
        if digits and 2000 <= int(digits) <= 2100:
            return None
    money = {c: i for c, i in col_map.items() if c not in ("name", "year")}
    end = min((i - 1 for i in money.values() if i > start), default=len(row))
    years = [c for c in (_CELL_NOTES.sub("", c.strip()).strip()
                         for c in row[max(start - 1, 0):end])
             if _BARE_YEAR.fullmatch(c)]
    left = [i for i, c in enumerate(row[:max(start - 1, 0)]) if c.strip()]
    # D183 : JPM écrit l'année des exercices antérieurs dans la case du nom.
    moved = not years and len(left) == 1 and _BARE_YEAR.fullmatch(row[left[0]].strip())
    if moved:
        years = [row[left[0]].strip()]
    if len(years) != 1 or _offset_reading(row, col_map, parse) is None:
        return None
    first = max(min(money.values()) - 1, 0)
    placed = row[:first] + [""] * (
        max(len(row), max([*money.values(), *getattr(col_map, "unread", ())]) + 1) - first)
    for column, cell in _block_amounts(row, col_map).items():
        # « — » sur une colonne vide : edgartools lirait sinon la case voisine (KR).
        placed[column if isinstance(column, int) else col_map[column]] = cell or "—"
    if moved:
        placed[left[0]] = ""
    placed[start] = years[0]
    return placed


def read_two_totals(extractor: Any) -> None:
    """D204 : de deux colonnes « Total … », celle qui vaut la somme est la paie.

    edgartools garde la dernière : HGV servait 5 256 actions pour une paie de
    415 334 $, ES un total « ajusté ». Ni le rang ni le libellé ne tranchent (PPL
    publie un sous-total d'abord) ; son choix tient tant qu'aucune autre colonne ne
    retombe sur plus de lignes (`docs/phase0/second-total.md`). Posé APRÈS D198,
    qui ajoute des composantes à la somme.
    """
    if getattr(extractor, "_reads_two_totals", False):
        return
    build = extractor._build_column_map

    def build_column_map(headers: list[str], data_rows: list[list[str]], classifier: Any,
                         *args: Any, **kwargs: Any) -> dict[str, int]:
        columns = build(headers, data_rows, classifier, *args, **kwargs)
        totals = [i for i, h in enumerate(headers) if classifier(h) == "total"]
        if len(totals) < 2 or columns.get("total") != totals[-1]:
            return columns

        def tying(candidate: dict[str, int]) -> int:
            parts = [c for c in candidate if c not in ("name", "year", "total", _OTHER_TOTAL)]
            read, count = extractor._get_dollar_from_row, 0  # ce qui sera servi
            for row in data_rows:
                total = read(row, candidate, "total")
                count += bool(total) and abs(
                    sum(read(row, candidate, c) or 0 for c in parts) - total) <= 2
            return count

        # `max` garde le premier à égalité : le choix d'edgartools.
        return max(
            [columns, *({**columns, "total": i, _OTHER_TOTAL: after}
                        for i, after in zip(totals, totals[1:]))],
            key=tying,
        )

    extractor._build_column_map = build_column_map
    extractor._reads_two_totals = True


class _Columns(dict):
    """Les colonnes reconnues, et la place de celles qui ont un intitulé qu'on ne range pas."""

    unread: tuple[int, ...] = ()


# PWP « Equity Bonus Awards », SXTP « Stock Bonus », BEAT « Equity Bonus in lieu of Cash ».
_BONUS_IN_SHARES = re.compile(r"\s*(?:equity|stock|share)s?[\s-]*bonus", re.I)


def read_unread_titles(extractor: Any) -> None:
    """D203-7 : une colonne non reconnue garde ses montants pour elle.

    Chez CERT la prime de 2025 est une case vide, la colonne d'à côté est « Equity
    Awards », que personne ne range : ses 1 799 603 $ d'actions étaient servis en
    prime, et la ligne tombait sur son total. Une prime versée en actions n'est pas
    non plus la prime en espèces (PWP) (`docs/phase0/actions-en-prime.md`). Posé
    après D204, dernier à choisir les colonnes.
    """
    if getattr(extractor, "_reads_unread_titles", False):
        return
    build, classify = extractor._build_column_map, extractor._classify_sct_column

    def build_column_map(headers: list[str], data_rows: list[list[str]], classifier: Any,
                         *args: Any, **kwargs: Any) -> dict[str, int]:
        columns = _Columns(build(headers, data_rows, classifier, *args, **kwargs))
        if "year" in columns and "total" in columns:
            columns.unread = tuple(
                i for i, h in enumerate(headers)
                # WING « Stock/ UnitAwards » : rangée par D198, pas par `classifier`.
                if columns["year"] < i < columns["total"] and i not in columns.values()
                and classifier(h) is None and len(re.findall(r"[A-Za-z]", h)) > 2)
        return columns

    def classify_sct_column(header: str) -> Any:
        column = classify(header)
        return None if column == "bonus" and _BONUS_IN_SHARES.match(header) else column

    extractor._build_column_map = build_column_map
    extractor._classify_sct_column = classify_sct_column
    extractor._reads_unread_titles = True


# D210-5 : « Option Awards Outstanding », « Number of Shares Underlying Stock Awards ».
_COUNTS_SECURITIES = re.compile(
    r"\bnumber\s*of\b|\bunvested\b|(?:awards?|options?|units?|shares?)\s*(?:held|outstanding)\b"
    r"|\boutstanding\s*(?:stock|share|option|equity)", re.I)


# AROW « 2025 Director CompensationTotal », RGR « Total Director Compensation (3)($) ».
_TOTAL_OF_DIRECTOR = re.compile(r"(?!.*fee)(?=.*total).*director.*", re.I | re.S)


_DIRECTOR_WORD = re.compile(r"\bdirectors?(?:['’]s?)?", re.I)


def _with_one_people_column(headers: list[str]) -> list[str]:
    """« Director » après la colonne des noms n'en désigne pas une seconde.

    « Total Director Compensation » (RGR) est le total, « Fees deferred under Directors
    Plan » (ISBA) des honoraires.
    """
    first = next((i for i, h in enumerate(headers) if h.strip()), 0)
    people = next((i for i, h in enumerate(headers) if _PEOPLE_TITLE.search(h)), len(headers))
    return ["Total ($)" if i > first and _TOTAL_OF_DIRECTOR.fullmatch(h)
            else _DIRECTOR_WORD.sub("", h) if i > people else h
            for i, h in enumerate(headers)]


def _counted_columns(headers: list[str], classify: Any) -> set[int]:
    """Les colonnes d'attributions qui comptent des TITRES, jamais des dollars.

    « ($) » tranche contre. « # » seul ne suffit pas (SGI l'écrit au-dessus de ses
    dollars) : il faut qu'une autre colonne porte alors la même attribution.
    """
    columns = {i: column for i, h in enumerate(headers)
               if (column := classify(h)) not in (None, "name", "total")}
    marked = {i for i in columns if "#" in headers[i] and "$" not in headers[i]}
    paired = {i for i in marked
              if any(columns[j] == columns[i] for j in columns.keys() - marked)}
    return paired | {i for i in columns
                     if "$" not in headers[i] and _COUNTS_SECURITIES.search(headers[i])}


def _is_bare_year(cell: str) -> bool:
    return bool(_BARE_YEAR.fullmatch(_CELL_NOTES.sub("", cell.strip()).strip()))


def _indented_row(
    row: list[str], width: int, col_map: dict[str, int], read: Any
) -> list[str] | None:
    """D189 : la ligne d'un bloc où la case du nom n'est pas répétée, reculée.

    Plus courte que l'en-tête, tout y glisse à gauche (MKL six cases, TFX trois,
    AM une). Reculée seulement si elle commence par son année, si celle-ci tombe
    alors sous « Year » et si ce qui sera SERVI retombe sur le total publié :
    168 lignes d'un tableau à colonne non reconnue ne le font pas
    (`docs/phase0/exercices-decales.md`).
    """
    start, gap = col_map["year"], width - len(row)
    if gap <= 0 or not _is_bare_year(next((c for c in row if c.strip()), "")):
        return None
    if any(_is_bare_year(c) for c in row[start:start + 2]):
        return None
    placed = [""] * gap + row
    if start >= len(placed) or not _is_bare_year(placed[start]):
        return None
    amounts = {c: read(placed, col_map, c) for c in col_map
               if c not in ("name", "year", _OTHER_TOTAL)}
    total = amounts.pop("total", None)
    tied = total and abs(sum(v or 0 for v in amounts.values()) - total) <= 2
    return placed if tied else None


def _without_amount_years(row: list[str], col_map: dict[str, int]) -> list[str]:
    """D189 : « 200,075 » sous « Year » n'est pas l'exercice 2000 (AM, PACS)."""
    start = col_map["year"]
    if start < len(row) and _is_bare_year(row[start]):
        return row
    return [
        "" if i in (start, start + 1)
        and _GROUPED_AMOUNT.fullmatch(_CELL_NOTES.sub("", c.replace("$", "").strip()).strip())
        else c
        for i, c in enumerate(row)
    ]


def _name_lines(rows: list, col_map: dict[str, int]) -> list:
    """D183 : sans colonne de noms, le nom occupe une ligne à lui (IQV).

    Elle est reconnue quand aucune ligne n'écrit rien dans la première colonne,
    que sa seule case est dans le bloc de l'année, porte au moins deux mots et
    précède une ligne à année ; elle est alors remise en première colonne.
    """
    if "name" in col_map or any(row and row[0].strip() for row in rows):
        return rows
    start = col_map["year"]
    end = min((i - 1 for c, i in col_map.items() if c != "year" and i > start), default=start + 2)
    block = slice(max(start - 1, 0), end)

    def dated(row: list[str]) -> bool:
        return any(_BARE_YEAR.fullmatch(_CELL_NOTES.sub("", c.strip()).strip())
                   for c in row[block])

    placed = []
    for row, below in zip(rows, [*rows[1:], []]):
        cells = [c for c in row if c.strip()]
        if (len(cells) == 1 and cells[0] in row[block] and len(cells[0].split()) > 1
                and dated(below)):
            row = [cells[0], *[""] * (len(row) - 1)]
        placed.append(row)
    return placed


_WELL_FORMED = re.compile(r"\(?-?\d{1,3}(?:,\d{3})*(?:\.\d+)?\)?")
_STACKED_YEARS = re.compile(r"(?:\s*20\d\d){2,}\s*")
# Une valeur d'une case empilée ; « $ » et les espaces séparent sans compter.
# D205 : WU publie en milliers, une décimale, et tape « 1.386.9 » pour 1 386,9.
_POINT_GROUPED = r"\d{1,3}(?:\.\d{3})+\.\d(?!\d)"
_STACKED_VALUE = re.compile(
    _POINT_GROUPED + r"|(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d(?!\d))?|Nil|N/A|[—–-]")
_STACKED_NOTE = re.compile(r"\(\d{1,2}\)")
_ONE_DECIMAL = re.compile(r"\(?-?(?:\d{1,3}(?:,\d{3})+|\d+)\.\d\)?")
# D203-15, SMR « (6) 38,686 » : l'appel de note est DEVANT le montant.
_NOTE_BEFORE = re.compile(r"\s*\(\d{1,2}\)\s*\$?\s*(\d{1,3}(?:,\d{3})+)\s*")


def _header_reading(
    row: list[str], col_map: dict[str, int], parse: Any, tolerance: float
) -> dict | None:
    """D205 : la ligne lue sous ses en-têtes, ou `None` si elle ne se contrôle pas.

    Sans case vide entre deux colonnes (WU), le bloc de D175 tombe sur la voisine.
    """
    read = {c: parse(row[i]) for c, i in col_map.items()
            if c not in ("name", "year", _OTHER_TOTAL) and i < len(row)}
    total = read.get("total")
    parts = sum(v or 0 for c, v in read.items() if c != "total")
    return read if total is not None and abs(parts - total) <= tolerance else None


def _unstacked_rows(row: list[str], col_map: dict[str, int], parse: Any) -> list[list[str]]:
    """D196 : la ligne qui empile N exercices, rendue en N lignes, ou telle quelle.

    Chaque case est vide ou porte N valeurs exactement, et chaque exercice doit
    retomber sur son total publié : sinon rien n'est découpé. Un exercice dont
    tout est « N/A » n'est pas rendu : la personne n'y était pas (D205, WU).
    """
    year, name = col_map["year"], col_map.get("name", 0)
    index = next((i for i in (year, year + 1)
                  if i < len(row) and _STACKED_YEARS.fullmatch(row[i])), None)
    if index is None:
        return [row]
    years = re.findall(r"20\d\d", row[index])
    if years != sorted(set(years), reverse=True):
        return [row]
    columns = {}
    for i, cell in enumerate(row):
        if i in (index, name):
            continue
        text = _STACKED_NOTE.sub(" ", cell)
        values = _STACKED_VALUE.findall(text)
        if _STACKED_VALUE.sub("", text).replace("$", "").strip():
            return [row]
        if not any(v[0].isdigit() for v in values):
            values = []  # SBCF « ------ » : des tirets ne disent aucune valeur
        if values and len(values) != len(years):
            return [row]
        columns[i] = [
            f"{v[:-2].replace('.', ',')}{v[-2:]}" if re.fullmatch(_POINT_GROUPED, v) else v
            for v in values
        ]
    rows = []
    for position, fiscal_year in enumerate(years):
        split = [columns[i][position] if columns.get(i) else "" for i in range(len(row))]
        published = {cell for cell in split if cell}
        if published == {"N/A"}:
            continue
        split = ["—" if cell == "N/A" else cell for cell in split]
        split[index] = fiscal_year
        if not rows and name < len(row):
            split[name] = row[name]
        # En milliers, un écart de 2 ferait 2 000 $.
        tolerance = 0.5 if any("." in cell for cell in published) else 2
        if (_offset_reading(split, col_map, parse, tolerance)
                or _header_reading(split, col_map, parse, tolerance)) is None:
            return [row]
        rows.append(split)
    return rows or [row]


def read_stacked_cells(extractor: Any) -> None:
    """D196 : plusieurs exercices dans une case ne font plus un seul montant.

    edgartools ôte « $ », virgules et espaces avant de convertir : chez DNOW
    « $999,173$977,952 $947,116 » devenait un salaire de 999 173 977 952 947 116.
    Un texte à virgules mal formé n'est plus un nombre, et les exercices empilés
    sont rendus ligne par ligne (`docs/phase0/cases-multiples.md`). Posé AVANT
    D178, qui lit les lignes découpées. Dans ce tableau, un montant à une décimale
    la garde : l'arrondi attend l'unité (D205, `docs/phase0/decimales-empilees.md`).
    """
    if getattr(extractor, "_reads_stacked_cells", False):
        return
    parse = extractor._parse_comp_dollar
    split_header = extractor._split_header_data
    extract = extractor.extract_summary_compensation
    reading = threading.local()

    def parse_comp_dollar(text: str) -> float | None:
        bare = _STACKED_NOTE.sub("", text).replace("$", "").replace("*", "")
        bare = _LETTER_NOTE.sub("", "".join(bare.replace("​", "").split()))
        if "," in bare and not _WELL_FORMED.fullmatch(bare):
            return None
        if getattr(reading, "summary", False) and _ONE_DECIMAL.fullmatch(bare):
            amount = float(bare.strip("(-)").replace(",", ""))
            return -amount if bare[0] in "(-" else amount
        amount = parse(text)
        if amount is None and (noted := _NOTE_BEFORE.fullmatch(text)):
            return parse(noted[1])
        return amount

    def split_header_data(*args: Any, **kwargs: Any) -> Any:
        headers, rows = split_header(*args, **kwargs)
        if not getattr(reading, "summary", False):  # ce lecteur sert d'autres tableaux
            return headers, rows
        columns = extractor._build_column_map(
            headers, rows, extractor._classify_sct_column, min_columns=4)
        if "year" not in columns:
            return headers, rows
        return headers, [
            split for row in rows
            for split in _unstacked_rows(row, columns, extractor._parse_comp_dollar)
        ]

    def extract_summary_compensation(tree: Any) -> Any:
        reading.summary = True
        try:
            return extract(tree)
        finally:
            reading.summary = False

    extractor._parse_comp_dollar = parse_comp_dollar
    extractor._split_header_data = split_header_data
    extractor.extract_summary_compensation = extract_summary_compensation
    extractor._reads_stacked_cells = True


def read_shifted_years(extractor: Any) -> None:
    """D178 : une année décalée de son en-tête ne fait plus perdre la ligne.

    Chez TMDX, la ligne 2025 de chaque dirigeant porte l'année deux cases après
    l'en-tête ; edgartools n'en regarde qu'une et jetait la ligne, montants
    compris (`docs/phase0/annee-decalee.md`). La ligne est remise sous ses
    en-têtes avant la lecture d'edgartools, qui ne change pas.
    """
    if getattr(extractor, "_reads_shifted_years", False):
        return
    split_header = extractor._split_header_data
    extract = extractor.extract_summary_compensation
    reading = threading.local()

    def split_header_data(*args: Any, **kwargs: Any) -> Any:
        headers, rows = split_header(*args, **kwargs)
        if not getattr(reading, "summary", False):  # ce lecteur sert d'autres tableaux
            return headers, rows
        columns = extractor._build_column_map(
            headers, rows, extractor._classify_sct_column, min_columns=4)
        if "year" not in columns:
            return headers, rows
        parse, width = extractor._parse_comp_dollar, len(headers)
        placed = (
            _without_amount_years(
                reading.indent
                and _indented_row(row, width, columns, extractor._get_dollar_from_row)
                or columns["year"] < len(row) and _unshifted_row(row, columns, parse) or row,
                columns,
            )
            for row in _name_lines(rows, columns)
        )
        return headers, [
            ["" if _TRANSITION_PERIOD.match(c) else c for c in row] for row in placed
        ]

    def extract_summary_compensation(tree: Any) -> Any:
        reading.summary = reading.indent = True
        try:
            entries = extract(tree)
            keys = [(e.name, e.year) for e in entries or []]
            if len(keys) != len(set(keys)):
                # D189 : quelqu'un deux fois sur un exercice (RNST, un nom non
                # reconnu ; SPHR, une période de transition) : lu sans recul.
                reading.indent = False
                entries = extract(tree)
            return entries
        finally:
            reading.summary = False

    extractor._split_header_data = split_header_data
    extractor.extract_summary_compensation = extract_summary_compensation
    extractor._reads_shifted_years = True


def _half_name(cell: str) -> bool:
    return bool(_HALF_NAME.fullmatch(cell)) and not (
        _TITLE_LINE.match(cell) or _TITLE_ACRONYM.match(cell))


def _raised_names(rows: list, col_map: dict[str, int]) -> list:
    """D194-2 : le nom écrit sous le dernier exercice, remonté sur sa ligne.

    D211 : un nom coupé en deux lignes d'un mot (LOAR « Dirkson » puis « Charles »)
    est d'abord réuni. FOSL ne publie que des noms de famille, chacun sur le
    dernier exercice : ils ne se suivent pas d'un exercice à l'autre.
    """
    name, start = col_map["name"], col_map["year"]

    def text(row: list[str]) -> str:
        return _flat_cell(row[name]) if name < len(row) else ""

    def year(row: list[str]) -> int:
        cells = (_CELL_NOTES.sub("", c.strip()).strip() for c in row[start:start + 2])
        return next((int(c) for c in cells if _BARE_YEAR.fullmatch(c)), 0)

    filled = [i for i, row in enumerate(rows) if any(c.strip() for c in row)]
    latest = max((year(rows[i]) for i in filled), default=0)
    rows = list(rows)
    for i, below in zip(filled, filled[1:]):
        first, second = text(rows[i]), text(rows[below])
        if not (_half_name(first) and _half_name(second)):
            continue
        alone = sum(bool(c.strip()) for c in rows[i]) == 1 and year(rows[below]) == latest
        if alone or year(rows[i]) == latest and year(rows[below]) == latest - 1:
            kept, emptied = (below, i) if alone else (i, below)
            for row, cell in ((kept, f"{first} {second}"), (emptied, "")):
                rows[row] = list(rows[row])
                rows[row][name] = cell
    # MRVL, rangé du plus ancien au plus récent, nomme sa première ligne ; HD
    # écrit le nom sur une ligne à part. « (a) » numérote les colonnes.
    first = next((i for i in filled if year(rows[i])
                  or re.search(r"[A-Za-z]", text(rows[i])) and not text(rows[i]).startswith("(")),
                 None)
    if first is None or text(rows[first]):
        return rows
    raised = list(rows)
    for i, below in zip(filled, filled[1:]):
        cell = text(rows[below])
        if (not text(rows[i]) and year(rows[i]) == latest and year(rows[below]) == latest - 1
                and cell and not _TITLE_LINE.match(cell) and not _TITLE_ACRONYM.match(cell)):
            raised[i], raised[below] = list(rows[i]), list(rows[below])
            raised[i][name], raised[below][name] = rows[below][name], ""
    return raised


def read_names_below(extractor: Any) -> None:
    """D194-2 : une paie n'est plus servie sous le nom du dirigeant d'avant.

    TIPT, GS et PARR centrent le nom dans son bloc, sous le dernier exercice ;
    edgartools garde la personne en cours devant une case vide. Chez TIPT chacun
    portait la paie 2025 du suivant (`docs/phase0/nom-sous-annee.md`). Posé APRÈS
    D178, qui remet l'année sous son en-tête.
    """
    if getattr(extractor, "_reads_names_below", False):
        return
    split_header = extractor._split_header_data
    extract = extractor.extract_summary_compensation
    reading = threading.local()

    def split_header_data(*args: Any, **kwargs: Any) -> Any:
        headers, rows = split_header(*args, **kwargs)
        if not getattr(reading, "summary", False):  # ce lecteur sert d'autres tableaux
            return headers, rows
        columns = extractor._build_column_map(
            headers, rows, extractor._classify_sct_column, min_columns=4)
        if "year" not in columns or "name" not in columns:
            return headers, rows
        return headers, _raised_names(rows, columns)

    def extract_summary_compensation(tree: Any) -> Any:
        reading.summary = True
        try:
            return extract(tree)
        finally:
            reading.summary = False

    extractor._split_header_data = split_header_data
    extractor.extract_summary_compensation = extract_summary_compensation
    extractor._reads_names_below = True


_POSITION_HEADER = re.compile(r"\b(?:\w*position|title|occupation)s?\b", re.I)
_NAME_HEADER = re.compile(r"^names?\b", re.I)


def _position_column(headers: list[str], year: int) -> tuple[int, int] | None:
    """La colonne des noms et celle des postes, quand le tableau les sépare."""
    cells = [_flat_cell(c) for c in headers[:year]]
    names = [i for i, c in enumerate(cells) if _NAME_HEADER.search(c)
             and not _POSITION_HEADER.search(c)]
    positions = [i for i, c in enumerate(cells) if _POSITION_HEADER.search(c)
                 and not _NAME_HEADER.search(c)]
    if len(names) == len(positions) == 1 and names[0] < positions[0]:
        return names[0], positions[0]
    return None


def _person_blocks(rows: list, name: int, position: int, year: int) -> tuple[list, dict]:
    """Le nom entier sur la première ligne du bloc, et le poste de chacun."""
    def text(row: list[str], column: int) -> str:
        cell = _flat_cell(row[column]) if column < len(row) else ""
        return _NOTE_AFTER_NAME.sub("", cell) if re.match(r"[^\W\d_]", cell) else ""

    def dated(row: list[str]) -> int:
        cells = (_CELL_NOTES.sub("", c.strip()).strip() for c in row[year:year + 2])
        return next((int(c) for c in cells if _BARE_YEAR.fullmatch(c)), 0)

    placed, lines, head = [], {}, None
    for row in map(list, rows):
        person, role = text(row, name), text(row, position)
        if person:
            # ACAD « Mark C. » puis « Schneyer(5) » : un mot seul finit le nom.
            # D211 : UFI « Hongjun » puis « Ning », un mot chacun.
            if (head is not None and " " not in person
                    and (" " in placed[head][name] or _half_name(placed[head][name]))
                    and 0 < dated(row) < dated(placed[head])):
                placed[head][name] += f" {person}"
                row[name] = ""
            else:
                head, row[name] = len(placed), person
        if role:
            row[position] = ""
            if head is not None:
                lines.setdefault(head, []).append(role)
        placed.append(row)
    return placed, {placed[i][name]: " ".join(roles) for i, roles in lines.items()}


def read_position_column(extractor: Any) -> None:
    """D197 : le poste écrit dans sa colonne n'est plus servi comme une personne.

    edgartools range « Name » et « Principal Position » dans le même champ, et la
    dernière colonne l'emporte : chez APLE, « Investments » portait la paie de
    quatre dirigeants (`docs/phase0/poste-a-part.md`). Posé APRÈS D178, qui remet
    l'année sous son en-tête.
    """
    if getattr(extractor, "_reads_position_column", False):
        return
    split_header = extractor._split_header_data
    split_name = extractor._split_name_title
    extract = extractor.extract_summary_compensation
    reading = threading.local()

    def split_header_data(*args: Any, **kwargs: Any) -> Any:
        headers, rows = split_header(*args, **kwargs)
        if not getattr(reading, "summary", False):  # ce lecteur sert d'autres tableaux
            return headers, rows
        columns = extractor._build_column_map(
            headers, rows, extractor._classify_sct_column, min_columns=4)
        found = "year" in columns and _position_column(headers, columns["year"])
        if not found:
            return headers, rows
        rows, reading.positions = _person_blocks(rows, *found, columns["year"])
        return ["" if i == found[1] else c for i, c in enumerate(headers)], rows

    def split_name_title(cell: str) -> tuple[str, str]:
        name, title = split_name(cell)
        return name, getattr(reading, "positions", {}).get(cell, title)

    def extract_summary_compensation(tree: Any) -> Any:
        reading.summary, reading.positions = True, {}
        try:
            return extract(tree)
        finally:
            reading.summary, reading.positions = False, {}

    extractor._split_header_data = split_header_data
    extractor._split_name_title = split_name_title
    extractor.extract_summary_compensation = extract_summary_compensation
    extractor._reads_position_column = True


def read_own_cells(extractor: Any) -> None:
    """D182 : une case vide ne recopie plus le montant d'à côté.

    Devant une case vide, edgartools lit la suivante. Chez KR les colonnes se
    touchent : la prime vide reprenait les actions, la retraite vide les autres
    avantages. La case suivante n'est plus lue quand elle est sous l'en-tête
    d'une autre colonne (`docs/phase0/cases-voisines.md`). Posé AVANT D175, qui
    garde ainsi la main sur la case laissée vide.
    """
    if getattr(extractor, "_reads_own_cells", False):
        return
    original = extractor._get_dollar_from_row

    def get_dollar_from_row(row: list[str], col_map: dict[str, int], col_name: str) -> int | None:
        index = col_map.get(col_name, -1)
        titled = {*col_map.values(), *getattr(col_map, "unread", ())}
        if 0 <= index < len(row) and not row[index].strip() and index + 1 in titled:
            return None
        return original(row, col_map, col_name)

    extractor._get_dollar_from_row = get_dollar_from_row
    extractor._reads_own_cells = True


def read_offset_amounts(extractor: Any) -> None:
    """D175 : un montant décalé de son en-tête n'est plus servi vide.

    edgartools lit la cellule sous l'en-tête, ou la suivante. GE et JNJ placent
    le montant trois ou quatre cellules plus loin, AVGO parfois une à gauche, PM
    lui colle un appel de note en lettre. La lecture par blocs n'est retenue que
    si la somme des composantes égale le total publié et si tout ce
    qu'edgartools lisait déjà sort identique : elle ne remplit que des `null`
    (`docs/phase0/montants-decales.md`).
    """
    if getattr(extractor, "_reads_offset_amounts", False):
        return
    original = extractor._get_dollar_from_row

    def get_dollar_from_row(row: list[str], col_map: dict[str, int], col_name: str) -> int | None:
        value = original(row, col_map, col_name)
        if value is not None:
            return value
        read = _offset_reading(row, col_map, extractor._parse_comp_dollar)
        if read is None or any(
            (known := original(row, col_map, column)) is not None and known != read[column]
            for column in read
        ):
            return None
        return read.get(col_name)

    extractor._get_dollar_from_row = get_dollar_from_row
    # GE intitule la colonne « CASH FEES », sans « earned » ni « paid ».
    extractor._DIR_COMP_COLUMN_PATTERNS.append(("fees_earned", re.compile(r"cash\s*fees", re.I)))
    extractor._reads_offset_amounts = True


# « TotalCompensation » collé : `\btotal\b` ne le voit pas (BRK-B).
_GLUED_TOTAL = (
    "total",
    re.compile(r"^\s*total\s*compensation(?:\s*\(\$\)|\s*\$|\s*\(\w{1,2}\))*\s*$", re.I),
)


def _realigned_headers(headers: list[str], first: list[str], classify: Any) -> list[str] | None:
    """La seconde ligne d'en-tête replacée dans la première, ou `None`.

    Des intitulés de montants à gauche de « Year » ne se lisent pas autrement que
    comme des sous-titres dont les cellules fusionnées au-dessus manquent.
    """
    named = [(i, c) for i, c in enumerate(first) if c.strip()]
    year = next((i for i, c in enumerate(headers) if classify(c) == "year"), None)
    if year is None or len(named) < 2 or named[0][0] >= year:
        return None
    if any(classify(c) in (None, "name", "year") for _, c in named):
        return None
    group = next((i for i in range(year + 1, len(headers)) if headers[i].strip()), None)
    if group is None:
        return None
    shift = group - named[0][0]
    placed = list(headers)
    for i, cell in named:
        target = i + shift
        if target >= len(placed) or (target != group and placed[target].strip()):
            return None
        placed[target] = cell
    return placed


def read_rowspan_headers(extractor: Any) -> None:
    """D186 : chez Berkshire, le salaire était servi comme une prime.

    « Salary » et « Bonus » sont sur une seconde ligne d'en-tête qui glisse à
    gauche (`docs/phase0/salaire-decale.md`). Elle n'est replacée que si chaque
    exercice tombe alors sur son total publié. Posé AVANT D178, qui lit les
    colonnes replacées.
    """
    if getattr(extractor, "_reads_rowspan_headers", False):
        return
    for name in _EXTRACTOR_PATTERNS:
        getattr(extractor, name).append(_GLUED_TOTAL)
    split_header = extractor._split_header_data

    def split_header_data(*args: Any, **kwargs: Any) -> Any:
        headers, rows = split_header(*args, **kwargs)
        classify = extractor._classify_sct_column
        placed = rows and _realigned_headers(headers, rows[0], classify)
        if not placed:
            return headers, rows
        columns = extractor._build_column_map(placed, rows[1:], classify, min_columns=4)
        if "year" not in columns or "total" not in columns:
            return headers, rows
        year = columns["year"]
        dated = [
            row for row in rows[1:]
            if any(_BARE_YEAR.fullmatch(c.strip()) for c in row[year:year + 2])
        ]
        parse = extractor._parse_comp_dollar
        if not dated or any(_offset_reading(row, columns, parse) is None for row in dated):
            return headers, rows
        return placed, rows[1:]

    extractor._split_header_data = split_header_data
    extractor._reads_rowspan_headers = True


# Le passage EST le titre du tableau, pas une phrase qui le cite.
_YEARS = r"(?:(?:fiscal(?:\s*years?)?|fy)\s*)?(?:20\d\d(?:\s*(?:,|and|&|through|to|[-–—])\s*)?)*"
# D201, NRG : « for Fiscal Year Ended December 31, 2025 ».
_YEAR_ENDED = r"(?:the\s*)?(?:fiscal\s*)?years?\s*ended\s*[a-z]+\s*\d{1,2}\s*,\s*"
_SCT_TITLE = re.compile(
    rf"(?:[\divx]+\s*[.)]\s*)?{_YEARS}\s*summary\s*compensation\s*tables?"
    rf"(?:\s*(?:for|in|[-–—:|])?\s*(?:{_YEAR_ENDED})?{_YEARS})?(?:\s*\(continued\))?(?:\s*\(\w{{1,2}}\))?[\s.*]*"
)
_SCT_HEADERS = ("year", "salary", "total")
# D203-11, VAC : « Fiscal Year » ouvre l'en-tête, et le nom est seul sur sa ligne, dans cette colonne.
_YEAR_FIRST = re.compile(r"(?:fiscal\s*)?year\W*", re.I)


def _first_header_cell(trs: list) -> str:
    return next((text for tr in trs[:3] for cell in tr if cell.tag in ("td", "th")
                 if (text := (cell.text_content() or "").strip())), "")


# D203-22 : une entrée meurt avec son document.
_PASSAGES: weakref.WeakKeyDictionary[Any, list[tuple[Any, str]]] = weakref.WeakKeyDictionary()


def _short_passages(extractor: Any, tree: Any) -> list[tuple[Any, str]]:
    """Les passages d'au plus 150 caractères du document et leur texte, relevés une seule fois.

    Chaque relecture cherche un titre de tableau : chez FOCL (4,6 Mo), le document était
    reparcouru près de cinq cents fois, 14 s en tout (`docs/phase0/passages-relus.md`). La
    racine n'y est pas : aucun tableau ne la suit, et elle garderait sa propre entrée en vie.
    """
    passages = _PASSAGES.get(tree)
    if passages is None:
        passages = []
        for el in tree.iter():
            if el is tree or el.tag not in extractor._HEADING_TAGS:
                continue
            text = " ".join((el.text_content() or "").replace("\u200b", "").split()).lower()
            if text and len(text) <= 150:
                passages.append((el, text))
        _PASSAGES[tree] = passages
    return passages


def _titled_sct_table(extractor: Any, tree: Any) -> Any:
    """Le premier tableau de rémunération qui suit un passage qui en est le titre.

    D203-11 : un en-tête sans « Name » ni « Principal » n'est admis que si sa première case
    est l'exercice (VAC) ; la garde de D201 contre les tableaux de cibles reste sinon entière
    (`docs/phase0/tableau-sans-nom.md`).
    """
    for in_table in (False, True):
        for el, text in _short_passages(extractor, tree):
            if (not _SCT_TITLE.fullmatch(text)
                    or extractor._is_inside_link(el)
                    or extractor._is_inside_table(el) is not in_table):
                continue
            found = []
            for table in extractor._iter_following_tables(el, limit=10):
                trs = list(table.iter("tr"))
                head = " ".join(
                    (cell.text_content() or "").strip()
                    for tr in trs[:3] for cell in tr if cell.tag in ("td", "th")
                ).lower()
                score, valid = extractor._score_sct_table(head)
                if (len(trs) >= 3 and valid and all(w in head for w in _SCT_HEADERS)
                        and ("name" in head or "principal" in head
                             or _YEAR_FIRST.fullmatch(_first_header_cell(trs)))):
                    found.append((score, len(trs), table))
            if found:
                return max(found, key=lambda item: item[:2])[2]
    return None


# D203-12 : un tableau sans ces mots ne peut rendre aucune ligne (edgartools exige l'exercice).
# ALNT : le tableau des cibles de prime suit la phrase qui cite le tableau de paie, et cachait le
# vrai, plus loin (`docs/phase0/cibles-avant-paie.md`).
_SCT_WORDS = re.compile(r"year|total", re.I)


def _ties_to_total(entry: Any) -> bool:
    parts = sum(getattr(entry, c) or 0 for c in _COMPENSATION_COLUMNS if c != "total")
    return entry.total is not None and abs(parts - entry.total) <= 2


def read_far_table(extractor: Any) -> None:
    """D188 : un tableau loin de la première mention n'est plus perdu.

    edgartools s'arrête au premier passage qui cite « summary compensation
    table » et ne note que les dix tableaux suivants : chez UTHR c'est une
    phrase, et le tableau est 160 tableaux plus loin. Ne joue que quand il ne
    trouve RIEN, et le tableau n'est servi que si chaque ligne retombe sur son
    total publié (`docs/phase0/tableau-lointain.md`). Posé en DERNIER. La relecture de
    D203-4 prouve chaque ligne seule : elle lève ce refus en bloc (`rows_proven`), qui
    cachait à HWM et AZZ leurs lignes justes pour une seule mal additionnée (D203-5).
    """
    if getattr(extractor, "_reads_far_table", False):
        return
    find = extractor._find_section_table
    extract = extractor.extract_summary_compensation
    reading = extractor._far_reading = threading.local()

    def find_section_table(tree: Any, anchors: Any, rejects: Any, scorer: Any,
                           *args: Any, **kwargs: Any) -> Any:
        if tree is None or scorer is not extractor._score_sct_table:
            return find(tree, anchors, rejects, scorer, *args, **kwargs)
        # Les relectures cherchent quarante fois le même tableau (HWM) : une seule suffit.
        tables = getattr(reading, "tables", None)
        if tables is None or tree not in tables:
            table = find(tree, anchors, rejects, scorer, *args, **kwargs)
            # D203-12, ALNT : un tableau de cibles, ni exercice ni total. D191 rend `True` quand
            # il relit une grille : ce n'est pas un tableau, il passe tel quel.
            if hasattr(table, "text_content") and not _SCT_WORDS.search(table.text_content() or ""):
                table = None
            far = None if table is not None else _titled_sct_table(extractor, tree)
            # D203-20, NTRB : aucun titre, une phrase seule au-dessus du tableau.
            announced = table is None and far is None and not any(
                True for _ in _titled_grids(extractor, tree, False, True, False))
            if announced:
                far = next(_announced_tables(extractor, tree), None)
            if tables is None:
                tables = {}
            tables[tree] = table, far, announced
        table, far, announced = tables[tree]
        if table is None:
            reading.far, reading.announced = far is not None, announced
            return far
        return table

    def extract_summary_compensation(tree: Any) -> Any:
        reading.far = reading.announced = False
        entries = extract(tree)
        whole = _served_whole if reading.announced else _ties_to_total
        if (reading.far and entries and not getattr(reading, "rows_proven", False)
                and not all(map(whole, entries))):
            return None
        return entries

    extractor._find_section_table = find_section_table
    extractor.extract_summary_compensation = extract_summary_compensation
    extractor._reads_far_table = True


# D203-10 : 8 laissait LHX vide (deux lignes vides, huit d'intitulés, une vide) ; 11 est le plus petit qui
# le lit, et ANDE avec lui (`docs/phase0/entete-onze-lignes.md`).
MAX_HEADER_ROWS = 11
_LEADERS = re.compile(r"[\s.]*\.{3,}$")  # AMG « Marcy Engel ....... »


def _amount_cells(row: list[str]) -> set[str]:
    cells = {c.replace("$", "").strip() for c in row}
    return {c for c in cells if _GROUPED_AMOUNT.fullmatch(c)}


_LONE_POINT = re.compile(r"(\$?\s*[1-9]\d{0,2})\.(\d{3})")


def _with_typed_commas(cells: list[str]) -> list[str]:
    """« 71.400 » devient « 71,400 » si un autre montant de la ligne est écrit avec une virgule.

    Sans ce voisin, un tableau publié en milliers serait multiplié par mille.
    """
    if not _amount_cells(cells):
        return cells
    return [f"{m[1]},{m[2]}" if (m := _LONE_POINT.fullmatch(c)) else c for c in cells]


# « (1 » puis « ) » est un appel de note : il faut trois chiffres pour un montant.
_CUT_NEGATIVE = re.compile(r"\$?\s*\(\s*\$?\s*(\d{1,3}(?:,\d{3})+|\d{3})")
# Collé : « 12,000 » et « - » sur deux lignes de la case sont deux exercices (GTHP).
_DASH_AFTER = re.compile(r"(\$?\s*\d{1,3}(?:,\d{3})+)[‒-―−-]")


def _with_mended_amounts(cells: list[str]) -> list[str]:
    """D203-25 : « (15,949 » puis « ) » (JAKK), et « 20,000- » (DYNR), si la ligne tombe alors sur son total.

    Sans cette preuve rien n'est réparé : le règlement S-K laisse hors du total une baisse de
    retraite, et un tiret final peut dire « moins » (`docs/phase0/montants-coupes.md`).
    """
    mended = list(cells)
    for i, cell in enumerate(cells):
        if cut := _CUT_NEGATIVE.fullmatch(cell.strip()):
            end = next((j for j in range(i + 1, len(cells)) if cells[j].strip()), i)
            if cells[end].strip() == ")":
                mended[i], mended[end] = f"({cut[1]})", ""
        elif ended := _DASH_AFTER.fullmatch(cell.strip()):
            mended[i] = ended[1]
    if mended == cells:
        return cells
    amounts = []
    for cell in mended:
        bare = cell.replace("$", "").strip()
        bare = bare if _WELL_FORMED.fullmatch(bare) and "," in bare else _CELL_NOTES.sub("", bare).strip()
        if _WELL_FORMED.fullmatch(bare) and not _is_bare_year(bare):
            amounts.append(float(bare.strip("()").replace(",", "")) * (-1 if bare.startswith("(") else 1))
    return mended if len(amounts) > 2 and abs(sum(amounts[:-1]) - amounts[-1]) <= 2 else cells


def read_typed_commas(extractor: Any) -> None:
    """D203-23 : un point tapé à la place de la virgule ne divise plus un montant par mille.

    SYBT imprime « 71.400 » pour 71 400 $ de jetons, et 71 $ étaient servis. Posé en PREMIER :
    toutes les lectures partent de cette grille (`docs/phase0/point-pour-virgule.md`).
    D203-25 : les montants coupés en deux cases y sont réunis aussi.
    """
    if getattr(extractor, "_reads_typed_commas", False):
        return
    extract_grid = extractor._extract_table_grid
    extractor._extract_table_grid = lambda table: [
        _with_mended_amounts(_with_typed_commas(row)) for row in extract_grid(table)]
    extractor._reads_typed_commas = True


# D203-28 : « FY 2025 », « FY25 », « Fiscal Year 2025 » seuls dans leur case.
_LETTERED_YEAR = re.compile(r"(?:fiscal\s*year|fy)\s*['’]?\s*(?:20)?(\d\d)(?:\s*\(\w{1,2}\))*", re.I)
_PARTIAL_YEAR = re.compile(r"(?:partial|stub|short|transition)\b.*\d\d", re.I)
_PERIOD_TITLE = re.compile(r"period(?:\s*\(\w{1,2}\))*", re.I)


def _with_lettered_years(grid: list[list[str]]) -> list[list[str]]:
    """L'exercice écrit en toutes lettres redevient une année, et « Period » sa colonne (MIR).

    Seulement dans un tableau de paie dont aucune ligne payée ne porte d'année nue. Une date de
    clôture reste telle quelle : « 1/31/2026 » est l'exercice 2025 d'un distributeur. « Partial
    Fiscal Year 2021 » à côté de « Fiscal Year 2021 » (MIR en 2023) : rien n'est converti.
    """
    paid = [i for i, row in enumerate(grid) if len(_amount_cells(row)) > 1]
    if not paid or any(_is_bare_year(c) for i in paid for c in grid[i]):
        return grid
    if not re.search(r"salary", " ".join(c for row in grid[:paid[0]] for c in row), re.I) or not any(
            _LETTERED_YEAR.fullmatch(_flat_cell(c)) for i in paid for c in grid[i]):
        return grid
    if any(_PARTIAL_YEAR.match(_flat_cell(c)) for row in grid for c in row):
        return grid
    return [["Year" if i < paid[0] and _PERIOD_TITLE.fullmatch(_flat_cell(c))
             else f"20{year[1]}" if i >= paid[0] and (year := _LETTERED_YEAR.fullmatch(_flat_cell(c)))
             else c for c in row] for i, row in enumerate(grid)]


def read_lettered_years(extractor: Any) -> None:
    """D203-28 : les grilles passent par `_with_lettered_years`. Posé en PREMIER, sous les autres.

    Mirion écrit « Fiscal Year 2025 » sous « Period » : ses cinq dirigeants n'étaient ni servis
    ni comptés comme non lus (`docs/phase0/exercice-en-lettres.md`).
    """
    if getattr(extractor, "_reads_lettered_years", False):
        return
    extract_grid = extractor._extract_table_grid

    def extract_table_grid(table: Any) -> list[list[str]]:
        return _with_lettered_years(extract_grid(table))

    extractor._extract_table_grid = extract_table_grid
    extractor._reads_lettered_years = True


_DASHES = re.compile(r"[‒-―−-]+")
_MINUS_NOTE = re.compile(r"-\d{1,2}")  # SURG : l'appel de note « (1) » saisi dans un tableur


def _stacked_grid(grid: list[list[str]], directors: bool) -> list[list[str]] | None:
    """La grille dont les lignes d'en-tête sont empilées en une, ou `None`.

    L'en-tête finit à la dernière ligne de trois intitulés avant les données : un
    nom seul sur sa ligne (RDN, CEG) est une personne, pas un intitulé. D203-24 : un exercice
    tout en tirets est déjà une donnée (TSGB y perdait sa première personne), et « Year » reste
    l'exercice sous un titre de groupe (SURG « Annual Compensation »).
    """
    first = next((i for i, row in enumerate(grid[:MAX_HEADER_ROWS + 1])
                  if directors and _amount_cells(row) or not directors and any(map(_is_bare_year, row))
                  and (_amount_cells(row) or any(_DASHES.fullmatch(c.strip()) for c in row))), 0)
    end = next((i for i in range(first, 0, -1)
                if sum(bool(re.search(r"[A-Za-z$]", c)) for c in grid[i - 1]) >= 3), 0)
    if not end:
        return None
    lines = [[cell for row in grid[:end] if i < len(row)
              if (cell := _flat_cell(row[i])) and (directors or not _MINUS_NOTE.fullmatch(cell))]
             for i in range(max(map(len, grid[:end])))]
    header = [cells[-1] if not directors and cells and _YEAR_TITLE.fullmatch(cells[-1]) else " ".join(cells)
              for cells in lines]
    head = " ".join(header).lower()
    if directors:
        valid = ("total" in head and "salary" not in head
                 and ("fees" in head or "retainer" in head)
                 and ("name" in head or "director" in head))
    else:
        valid = (all(w in head for w in _SCT_HEADERS)
                 and ("name" in head or "principal" in head))
    return [header, *map(_without_lone_note, grid[end:])] if valid else None


def _without_lone_note(row: list[str]) -> list[str]:
    """CRUS : « (6) » seul dans la case du nom, devant l'année, n'est pas un nom."""
    first = next((i for i, c in enumerate(row) if c.strip()), None)
    if first is None or not _CELL_NOTES.fullmatch(row[first].strip()):
        return row
    return [*row[:first], "", *row[first + 1:]]


def _titled_grids(extractor: Any, tree: Any, directors: bool, loose: bool = False,
                  announced: bool = True) -> Any:
    """Les grilles des tableaux qui suivent un passage-titre, puis de ceux qui le portent.

    Chez ISTR, le titre est la première ligne du tableau lui-même (D201). Ces
    tableaux viennent en DERNIER : BCAL coupe le sien en deux sous le même titre, et
    les essayer d'abord remplaçait une moitié servie par l'autre.
    """
    seen: set[Any] = set()
    holders: list[Any] = []
    for el, text in _short_passages(extractor, tree):
        if directors:
            titled = (any(a in text for a in extractor._DIR_COMP_HEADING_ANCHORS)
                      and not any(r in text for r in extractor._DIR_COMP_HEADING_REJECTS))
        else:
            titled = (_SCT_TITLE.fullmatch(text)
                      or loose and _LOOSE_TITLE.fullmatch(text))
        if not titled or extractor._is_inside_link(el):
            continue
        if not directors:
            holders += itertools.islice(el.iterancestors("table"), 1)
        for table in extractor._iter_following_tables(el, limit=10):
            if table not in seen:
                seen.add(table)
                yield extractor._extract_table_grid(table)
    for table in holders:
        if table not in seen:
            seen.add(table)
            yield extractor._extract_table_grid(table)
    if loose and announced and not directors and not seen:
        yield from map(extractor._extract_table_grid, _announced_tables(extractor, tree))


# D203-20 : un tableau de cibles ou de paie « réalisée » a les mêmes intitulés que la paie publiée.
_OTHER_PAY = re.compile(r"\b(?:reali[sz](?:ed|able)|supplemental|pro forma|targets?)\b", re.I)


def _announced_tables(extractor: Any, tree: Any) -> Any:
    """D203-20 : les tableaux de paie d'une circulaire qui n'en titre aucun.

    NTRB, PANL et BNKK n'écrivent qu'une phrase au-dessus du leur : il se reconnaît à ses
    intitulés. ITP donne les mêmes à ses administrateurs, et seule la phrase le dit
    (`docs/phase0/tableau-annonce-par-une-phrase.md`).
    """
    for table in tree.iter("table"):
        text = (table.text_content() or "").lower()
        if not all(w in text for w in _SCT_HEADERS) or next(table.iterdescendants("table"), None) is not None:
            continue
        stacked = _stacked_grid(_with_titled_columns(extractor._extract_table_grid(table)), False)
        if stacked is None:
            continue
        above = " ".join(table.xpath("preceding::text()[position()<40]")).split()[-60:]
        said = " ".join([*above, *stacked[0]])
        if _OTHER_PAY.search(said) or (
                re.search(r"\bdirectors?\b", said, re.I) and not re.search(r"\bofficers?\b|\bexecutives?\b", said, re.I)):
            continue
        yield table


def _stacked_rows_hold(rows: list[dict], grid: list[list[str]], columns: tuple[str, ...]) -> bool:
    """Chaque ligne retombe sur son total, aucune ligne payée ne manque, aucun intitulé.

    Une ligne de tirets (D201, SAIL) n'a pas de total : elle est servie vide, et des
    montants qu'on n'aurait pas lus la feraient refuser plus bas.
    """
    if any(_TITLE_LINE.match(row["name"]) for row in rows):
        return False
    rows = [row for row in rows if any(row.get(c) is not None for c in columns)]
    amounts = [[row.get(c) or 0 for c in columns if c != "total"] for row in rows]
    if not any(sum(map(bool, parts)) > 1 for parts in amounts) or any(
        row["total"] is None or abs(sum(parts) - row["total"]) > 2
        for row, parts in zip(rows, amounts)
    ):
        return False
    totals = {f"{row['total']:,}" for row in rows}
    return all(
        cells & totals or next(c for c in row if c.strip()).lower().startswith("total")
        for row in grid[1:] if len(cells := _amount_cells(row)) > 1
    )


def read_stacked_headers(extractor: Any) -> None:
    """D191 : un en-tête étalé sur cinq ou six lignes ne cache plus le tableau.

    Chez EOG, « Fees / Earned / or Paid in / Cash / ($)(a) » : edgartools ne
    cherche l'en-tête que dans les trois ou quatre premières lignes, et ni les
    dirigeants ni les administrateurs n'étaient servis. Ne joue que quand la
    lecture ne rend RIEN, et le tableau n'est servi que s'il tient tout entier
    (`_stacked_rows_hold`, `docs/phase0/entete-etale.md`). Posé après D188.
    """
    if getattr(extractor, "_reads_stacked_headers", False):
        return
    find, extract_grid = extractor._find_section_table, extractor._extract_table_grid
    reading = threading.local()

    def find_section_table(*args: Any, **kwargs: Any) -> Any:
        return True if getattr(reading, "grid", None) else find(*args, **kwargs)

    def extract_table_grid(table: Any) -> list[list[str]]:
        return getattr(reading, "grid", None) or extract_grid(table)

    def reread(extract: Any, columns: tuple[str, ...], directors: bool) -> Any:
        def extract_people(tree: Any) -> Any:
            entries = extract(tree)
            if entries or tree is None:
                return entries
            for raw in _titled_grids(extractor, tree, directors):
                grid = _stacked_grid(raw, directors)
                if grid is None:
                    continue
                reading.grid = grid
                try:
                    found = extract(tree)
                finally:
                    reading.grid = None
                if _stacked_rows_hold([vars(e) for e in found or []], grid, columns):
                    return [
                        replace(e, name=_NOTE_AFTER_NAME.sub("", _LEADERS.sub("", e.name)).strip())
                        for e in found
                    ]
            return entries

        return extract_people

    extractor._find_section_table = find_section_table
    extractor._extract_table_grid = extract_table_grid
    extractor.extract_summary_compensation = reread(
        extractor.extract_summary_compensation, _COMPENSATION_COLUMNS, False)
    extractor.extract_director_compensation = reread(
        extractor.extract_director_compensation, _DIRECTOR_COLUMNS, True)
    extractor._reads_stacked_headers = True


_GLUED_YEAR = re.compile(r"\bfiscalyear\b", re.I)


def _served_whole(entry: Any) -> bool:
    name = entry.name
    return (_ties_to_total(entry) and len(name.split()) > 1
            and not _TITLE_LINE.match(name) and not _FUNCTION_WORD.search(name))


def read_glued_year(extractor: Any) -> None:
    """D192 : « FiscalYear » en un mot est la colonne de l'année.

    edgartools cherche `\\byear\\b` : chez TTAN la colonne n'était pas reconnue
    et les neuf lignes étaient jetées. Ne joue que quand la lecture ne rend
    RIEN, et le tableau est servi entier ou pas du tout : reconnue partout, la
    colonne rendait aussi 32 lignes qui ne tombent pas sur leur total
    (`docs/phase0/annee-collee.md`). Posé avant D195-3, qui la rejoue.
    """
    if getattr(extractor, "_reads_glued_year", False):
        return
    classify = extractor._classify_sct_column
    extract = extractor.extract_summary_compensation
    reading = threading.local()

    def classify_sct_column(header: str) -> Any:
        column = classify(header)
        if column is None and getattr(reading, "glued", False) and _GLUED_YEAR.search(header):
            return "year"
        return column

    def extract_summary_compensation(tree: Any) -> Any:
        entries = extract(tree)
        if entries or tree is None:
            return entries
        reading.glued = True
        try:
            found = extract(tree)
        finally:
            reading.glued = False
        return found if found and all(map(_served_whole, found)) else entries

    extractor._classify_sct_column = classify_sct_column
    extractor.extract_summary_compensation = extract_summary_compensation
    extractor._reads_glued_year = True


_SCT_KEYWORDS = ("salary", "total", "year", "name")  # ceux d'edgartools


def _award_columns(
    headers: list[str], below: list[str], classify: Any
) -> tuple[list[int], int | None, bool]:
    """Les colonnes d'actions, celle de leur total publié, et si `below` est un sous-titre."""
    stock = [i for i, c in enumerate(headers) if classify(c) == "stock_awards"]
    if len(stock) != 1:
        total = [i for i in stock if re.match(r"\s*total\b", headers[i], re.I)]
        return stock, total[0] if len(total) == 1 else None, False
    if _amount_cells(below) or any(map(_is_bare_year, below)):
        return [], None, False
    start = stock[0]
    end = next((i for i in range(start + 1, len(headers)) if headers[i].strip()), len(headers))
    named = [(i, c) for i, c in enumerate(below)
             if re.search(r"[A-Za-z]", c) and classify(c) != "name"]
    under = [(i, c) for i, c in named if start <= i < end]
    if not under and named and named[-1][0] < start:
        # GEN : les cellules fusionnées au-dessus manquent, la ligne glisse à gauche (D186).
        under = [(i + start - named[0][0], c) for i, c in named]
    if len(under) < 2 or under[0][0] != start or under[-1][0] >= end:
        return [], None, False
    total = [i for i, c in under if re.match(r"\s*total\b", c, re.I)]
    return [i for i, _ in under], total[0] if len(total) == 1 else None, True


def _without_dash_years(rows: list[list[str]]) -> list[list[str]]:
    """MRK : un exercice sans nom dont chaque montant est un tiret n'est pas une paie."""
    def blank(row: list[str]) -> bool:
        cells = [c for c in (_CELL_NOTES.sub("", c.replace("$", "").strip()).strip()
                             for c in row) if c]
        years = [c for c in cells if _BARE_YEAR.fullmatch(c)]
        return len(years) == 1 and len(cells) > 1 and all(
            re.fullmatch(r"[‒-―−-]+", c) for c in cells if c != years[0])

    return [row for row in rows if not blank(row)]


def _single_award_grid(grid: list[list[str]], classify: Any, parse: Any) -> list[list[str]]:
    """La grille dont les actions tiennent dans une colonne, sans exercice de tirets."""
    head = next((i for i, row in enumerate(grid[:4])
                 if sum(w in " ".join(row).lower() for w in _SCT_KEYWORDS) >= 2), None)
    if head is None:
        return grid
    headers, rows = list(grid[head]), _without_dash_years(grid[head + 1:])
    columns, total, subtitled = _award_columns(headers, rows[0] if rows else [], classify)
    if len(columns) < 2:
        return [*grid[:head + 1], *rows]
    return [*grid[:head], *_merged_awards(
        headers, rows[1:] if subtitled else rows, columns, total, parse)]


def _merged_awards(headers: list[str], rows: list[list[str]], columns: list[int],
                   total: int | None, parse: Any,
                   title: str = "Stock Awards ($)", own_year: bool = False) -> list[list[str]]:
    """L'en-tête et les lignes, `columns` réunies en une : leur total publié, sinon leur somme."""
    starts = sorted({*columns, *(i for i, c in enumerate(headers) if c.strip()), len(headers)})
    blocks = {i: range(i, starts[starts.index(i) + 1]) for i in columns}
    year = next((i for i, c in enumerate(headers) if _YEAR_TITLE.fullmatch(_flat_cell(c))), None)

    def merged(row: list[str]) -> list[str]:
        if not any(c.strip() for c in row):
            return row  # MC : une ligne vide entre deux personnes n'est pas un exercice de tirets
        # Sans la case du nom, la ligne glisse à gauche (D189).
        gap = len(headers) - len(row)
        if gap < 0 or not _is_bare_year(next((c for c in row if c.strip()), "")):
            gap = 0
        elif own_year and year is not None and _is_bare_year(row[year]):
            gap = 0  # UEIC : la ligne est plus courte, son exercice est bien sous « Year »
        values = {}
        for i, block in blocks.items():
            cells = (_CELL_NOTES.sub("", row[j - gap].replace("$", "").strip()).strip()
                     for j in block if 0 <= j - gap < len(row))
            values[i] = next((parse(c) for c in cells if _AMOUNT.fullmatch(c)), None)
        read = [values[total]] if total is not None else list(values.values())
        amount = sum(v or 0 for v in read) if any(v is not None for v in read) else None
        placed = list(row)
        for j in (j - gap for block in blocks.values() for j in block):
            if 0 <= j < len(placed):
                placed[j] = ""
        if 0 <= columns[0] - gap < len(placed):
            placed[columns[0] - gap] = "—" if amount is None else f"{amount:,}"
        return placed

    titled = ["" if i in columns else c for i, c in enumerate(headers)]
    titled[columns[0]] = title
    return [titled, *map(merged, rows)]


def read_split_awards(extractor: Any) -> None:
    """D195-3 : des actions publiées sur plusieurs colonnes ne vident plus le tableau.

    GS et GEN les coiffent d'un « Total » publié, qui est lu ; FELE n'en a pas, et
    la somme des deux colonnes est servie. Une ligne de tirets (MRK) ne fait plus
    refuser les autres. Ne joue que quand la lecture ne rend rien ou qu'une ligne
    ne tombe pas sur son total, et le tableau relu est servi entier ou pas du tout
    (`docs/phase0/actions-plusieurs-colonnes.md`). Posé en DERNIER.
    """
    if getattr(extractor, "_reads_split_awards", False):
        return
    extract_grid = extractor._extract_table_grid
    extract = extractor.extract_summary_compensation
    reading = threading.local()

    def extract_table_grid(table: Any) -> list[list[str]]:
        grid = extract_grid(table)
        if not getattr(reading, "single", False):
            return grid
        return _single_award_grid(
            grid, extractor._classify_sct_column, extractor._parse_comp_dollar)

    def paid(entries: Any) -> dict[tuple[str, int], Any]:
        return {(e.name, e.year): e for e in entries or []
                if any(getattr(e, c) is not None for c in _COMPENSATION_COLUMNS)}

    def extract_summary_compensation(tree: Any) -> Any:
        entries = extract(tree)
        # Les exercices de tirets d'un tableau déjà juste restent servis (TSLA).
        if tree is None or entries and all(map(_ties_to_total, paid(entries).values())):
            return entries
        reading.single = True
        try:
            found = extract(tree)
        finally:
            reading.single = False
        whole = found and all(map(_served_whole, found)) and paid(entries).keys() <= paid(found).keys()
        return found if whole else entries

    extractor._extract_table_grid = extract_table_grid
    extractor.extract_summary_compensation = extract_summary_compensation
    extractor._reads_split_awards = True


def _on_total(entry: Any, columns: tuple[str, ...]) -> bool:
    parts = sum(getattr(entry, c) or 0 for c in columns if c != "total")
    return entry.total is not None and abs(parts - entry.total) <= 2


MIN_TYING_GAINS = 8


def _only_gains(before: list, after: list, columns: tuple[str, ...]) -> bool:
    """Aucune ligne perdue, aucun montant changé ; ce qui est ajouté tombe sur son total.

    Une ligne de plus est un autre exercice d'une personne déjà servie (GVA).
    D211 : SSB publie trois administrateurs sur quatorze dont les cases dépassent
    leur total. Les onze autres prouvent les colonnes : une ligne complétée sur
    quatre au plus peut le dépasser, servie telle que publiée. Une somme INFÉRIEURE
    au total dit une colonne laissée de côté (VNOM) : tout est refusé.
    """
    served = {(e.name, getattr(e, "year", None)): e for e in before}
    found = {(e.name, getattr(e, "year", None)): e for e in after}
    if len(served) != len(before) or len(found) != len(after) or not served.keys() <= found.keys():
        return False
    people = {name for name, _ in served}
    tying = off = 0
    for key, new in found.items():
        old = served.get(key)
        fields = [c for c in columns if getattr(old, c, None) != getattr(new, c)]
        if any(getattr(old, c, None) is not None for c in fields):
            return False
        if old is None and not (key[0] in people and _on_total(new, columns)):
            return False
        if fields and _on_total(new, columns):
            tying += 1
        elif fields:
            off += 1
            if new.total is None or sum(
                    getattr(new, c) or 0 for c in columns if c != "total") < new.total:
                return False
    return not off or tying >= MIN_TYING_GAINS and off * 3 <= tying


def read_header_lines(extractor: Any) -> None:
    """D199 : « Stock » et « Awards » sur deux lignes d'en-tête sont une colonne.

    edgartools ne garde qu'une ligne d'en-tête : chez ZBRA, les actions des dix
    administrateurs sortaient à `null` alors que le total les comprend. D191 ne
    joue que quand RIEN n'est servi ; ici le tableau sort, une colonne en moins.
    Relu avec ses lignes empilées quand une ligne ne tombe pas sur son total, et
    gardé seulement s'il ne fait que gagner des montants
    (`docs/phase0/entete-deux-lignes.md`). Posé en DERNIER.
    """
    if getattr(extractor, "_reads_header_lines", False):
        return
    split_header = extractor._split_header_data
    reading = threading.local()

    def split_header_data(grid: list[list[str]], *args: Any, **kwargs: Any) -> Any:
        directors = getattr(reading, "directors", None)
        if directors is not None:
            grid = _stacked_grid(grid, directors) or grid
        return split_header(grid, *args, **kwargs)

    def reread(extract: Any, columns: tuple[str, ...], directors: bool) -> Any:
        def extract_people(tree: Any) -> Any:
            entries = extract(tree)
            if not entries or all(_on_total(e, columns) for e in entries):
                return entries
            reading.directors = directors
            try:
                found = extract(tree)
            finally:
                reading.directors = None
            return found if found and _only_gains(entries, found, columns) else entries

        return extract_people

    extractor._split_header_data = split_header_data
    extractor.extract_summary_compensation = reread(
        extractor.extract_summary_compensation, _COMPENSATION_COLUMNS, False)
    extractor.extract_director_compensation = reread(
        extractor.extract_director_compensation, _DIRECTOR_COLUMNS, True)
    extractor._reads_header_lines = True


# D208 : l'intitulé ENTIER, notes et « ($) » ôtés. « Equity Awards » n'y est pas : il
# peut mêler actions et options.
_UNITS = r"(?:(?:ltip|phantom|restricted|performance|deferred|time)[\s-]*(?:based\s*)?)"
_STOCK_TITLE = re.compile(
    rf"(?:{_UNITS}?(?:common\s*)?(?:stocks?|shares?|units?|(?:stock|share)\s*units?)\s*(?:a\s?wards?|grants?)"
    rf"|{_UNITS}(?:stock|shares?|(?:stock|share)\s*units?)"
    r"|(?:rs|ps|ds)us?(?:\s*(?:and|&|/)\s*(?:rs|ps|ds)us?)?(?:\s*awards?)?"
    r"|fees\s*(?:earned\s*)?(?:or\s*)?(?:-\s*)?paid\s*in\s*(?:stock|shares)"
    r"|equity\s*retainer\s*stock\s*grants?)",
    re.I,
)
_TITLE_NOTES = re.compile(r"(?:\s*(?:\(\$\)|\$|\(\w{1,2}\)|\d{1,2}(?!\d)|\*))+\s*$")


def _with_stock_titles(grid: list[list[str]], classify: Any, parse: Any) -> list[list[str]] | None:
    """La grille dont chaque colonne d'actions, quel que soit son intitulé, tient en une."""
    head = next((i for i, row in enumerate(grid[:4])
                 if sum(w in " ".join(row).lower() for w in _SCT_KEYWORDS) >= 2), None)
    if head is None:
        return None
    headers = grid[head]
    titled = [i for i, c in enumerate(headers)
              if _STOCK_TITLE.fullmatch(_TITLE_NOTES.sub("", _flat_cell(c)).strip())]
    columns = sorted({*titled, *(i for i, c in enumerate(headers) if classify(c) == "stock_awards")})
    if not titled:
        return None
    return [*grid[:head], *_merged_awards(headers, grid[head + 1:], columns, None, parse)]


def _all_tie_at_last(before: list, after: list, columns: tuple[str, ...]) -> bool:
    """Les mêmes lignes et totaux, et CHAQUE ligne retombe enfin sur le sien.

    Seuls les honoraires et les actions peuvent changer, et la somme d'une ligne ne
    baisse jamais : NWBI publie 999 848 $ d'actions hors de son total, les taire
    ferait tomber la ligne juste.
    """
    served = {(e.name, getattr(e, "year", None)): e for e in before}
    found = {(e.name, getattr(e, "year", None)): e for e in after}
    if served.keys() != found.keys() or not len(served) == len(before) == len(after):
        return False
    parts = [c for c in columns if c != "total"]
    return all(_on_total(new, columns) and new.total == served[key].total
               and sum(getattr(new, c) or 0 for c in parts)
               >= sum(getattr(served[key], c) or 0 for c in parts)
               and all(getattr(served[key], c) in (None, getattr(new, c))
                       for c in parts if c not in ("fees_earned", "stock_awards"))
               for key, new in found.items())


def read_stock_titles(extractor: Any) -> None:
    """D208 : « RSUs », « Stock Grants » ou « Fees Paid in Stock » sont des actions.

    Chez VTRS et RXO les actions sortaient à `null` ; chez FTAI et ALLO elles
    tiennent sur deux colonnes, et leur somme est servie. Ne joue que quand une
    ligne ne tombe pas sur son total, et n'est gardé que s'il ne fait que gagner
    des montants. ULH servait ses honoraires payés en actions (14 987 $) à la place
    de ceux payés en numéraire (58 346 $) : un montant servi ne change que si tout
    le tableau retombe alors sur ses totaux
    (`docs/phase0/actions-intitules-restants.md`). Posé après D199.
    """
    if getattr(extractor, "_reads_stock_titles", False):
        return
    split_header = extractor._split_header_data
    reading = threading.local()

    def split_header_data(grid: list[list[str]], *args: Any, **kwargs: Any) -> Any:
        mode = getattr(reading, "mode", None)
        if mode is None:
            return split_header(grid, *args, **kwargs)
        directors, stacked = mode
        laid = _stacked_grid(grid, directors) if stacked else grid
        classify = (extractor._classify_dir_comp_column if directors
                    else extractor._classify_sct_column)
        found = laid and _with_stock_titles(laid, classify, extractor._parse_comp_dollar)
        return split_header(found or grid, *args, **kwargs)

    def reread(extract: Any, columns: tuple[str, ...], directors: bool) -> Any:
        def extract_people(tree: Any) -> Any:
            entries = extract(tree)
            if not entries or all(_on_total(e, columns) for e in entries):
                return entries
            for stacked in (False, True):
                reading.mode = directors, stacked
                try:
                    found = extract(tree)
                finally:
                    reading.mode = None
                if found and found != entries and (
                        _only_gains(entries, found, columns)
                        or _all_tie_at_last(entries, found, columns)):
                    return found
            return entries

        return extract_people

    extractor._split_header_data = split_header_data
    extractor.extract_summary_compensation = reread(
        extractor.extract_summary_compensation, _COMPENSATION_COLUMNS, False)
    extractor.extract_director_compensation = reread(
        extractor.extract_director_compensation, _DIRECTOR_COLUMNS, True)
    extractor._reads_stock_titles = True


# D208-2 : l'intitulé ENTIER qui ne dit pas si ce sont des actions ou des options.
# « Awards » seul n'y est pas : souvent la moitié d'un intitulé coupé (SHO, NVTS).
_UNSETTLED_TITLE = re.compile(
    r"(?:value\s*of\s*)?(?:"  # EPD, administrateurs (D208-3)
    r"(?:(?:performance|service|time)[\s-]*based\s*)?equity[\s-]*(?:based\s*)?(?:compensation\s*)?(?:awards?|grants?)"
    r"|equity[\s-]*(?:based\s*)?compensation"
    r"|(?:performance|service|time)[\s-]*based\s*awards?"
    r"|(?:all\s*)?(?:stock|share)[\s-]*(?:based\s*)?compensation(?:\s*awards?)?"
    r"|options?\s*and\s*equity\s*awards?"
    r"|(?:equity|stock|share)[\s-]*bonus(?:es)?(?:\s*awards?)?(?:\s*in\s*lieu\s*of\s*cash)?"  # D203-7
    r"|share[\s-]*based\s*awards?"  # UNF : des droits à la plus-value (D203-8)
    r")(?:\s*\(related to prior periods\))?",
    re.I,
)


def _with_unsettled_titles(
    grid: list[list[str]], classify: Any, parse: Any
) -> tuple[list[list[str]], list[str]] | None:
    """La grille où la colonne d'actions n'est QUE celle qui ne tranche pas, et ses intitulés."""
    # EPD, administrateurs : « Independent Voting Director », ni « Name » ni « Year ».
    head = next((i for i, row in enumerate(grid[:4])
                 if sum(w in " ".join(row).lower() for w in (*_SCT_KEYWORDS, "fees")) >= 2), None)
    if head is None:
        return None
    headers = grid[head]
    # NMRK et BGC écrivent la lettre du règlement devant : « (e)Equity Awards ».
    bare = {i: re.sub(r"^\(\w\)\s*", "", _TITLE_NOTES.sub("", _flat_cell(c))).strip()
            for i, c in enumerate(headers)}
    columns = [i for i, title in bare.items() if _UNSETTLED_TITLE.fullmatch(title)]
    if not columns:
        return None
    titled, *rows = _merged_awards(headers, grid[head + 1:], columns, None, parse)
    titled = ["" if i != columns[0] and classify(c) == "stock_awards" else c
              for i, c in enumerate(titled)]
    return [*grid[:head], titled, *rows], list(dict.fromkeys(bare[i] for i in columns))


def _keeps_amounts(before: list, after: list) -> bool:
    """Chaque ligne servie l'est encore, aucun de ses montants n'a changé."""
    found = {(e.name, e.year): e for e in after}
    return len(found) == len(after) and all(
        (new := found.get((old.name, old.year))) is not None
        and all(getattr(old, c) in (None, getattr(new, c)) for c in _COMPENSATION_COLUMNS)
        for old in before)


def read_unsettled_awards(extractor: Any) -> None:
    """D208-2 : pose `_unsettled_awards`, qui relit un tableau pour ses « Equity Awards ».

    Une lecture À CÔTÉ : edgartools n'a pas de champ pour cette colonne, et l'écrire
    dans `stock_awards` trancherait à la place de l'émetteur. Les montants déjà servis
    n'en dépendent pas (`docs/phase0/attributions-non-precisees.md`). Posé en DERNIER.
    """
    if getattr(extractor, "_reads_unsettled_awards", False):
        return
    split_header = extractor._split_header_data
    reading = threading.local()

    def split_header_data(grid: list[list[str]], *args: Any, **kwargs: Any) -> Any:
        mode = getattr(reading, "mode", None)
        if mode is not None:
            directors, titles = mode
            classify = (extractor._classify_dir_comp_column if directors
                        else extractor._classify_sct_column)
            for laid in (_stacked_grid(grid, directors), grid):
                found = laid and _with_unsettled_titles(
                    laid, classify, extractor._parse_comp_dollar)
                if found:
                    grid, titles[:] = found
                    break
        return split_header(grid, *args, **kwargs)

    extract = extractor.extract_summary_compensation

    def extract_summary_compensation(tree: Any) -> Any:
        """D203-7 : THRY, dont aucune ligne n'était servie faute de tomber sur le total.

        Le tableau est relu AVEC ses « Equity Awards » ; chaque ligne y tombe, toutes sont
        là, et la colonne est ensuite retirée : `add_unsettled_awards` la sert à part.
        """
        entries = extract(tree)
        if tree is None or getattr(reading, "mode", None) is not None or not unread_pay_rows(
                [vars(e) for e in entries or []], extractor, tree):
            return entries
        found, _ = unsettled_awards(tree, False)
        found = _without_empty_twins(found)
        paid = [e for e in found if any(getattr(e, c) is not None for c in _COMPENSATION_COLUMNS)]
        if (not paid or not all(_on_total(e, _COMPENSATION_COLUMNS) for e in paid)
                or any(len(e.name.split()) < 2 or _TITLE_LINE.match(e.name) for e in found)
                or unread_pay_rows([vars(e) for e in found], extractor, tree)):
            return entries
        found = [replace(e, stock_awards=None) for e in found]
        return found if _keeps_amounts(entries or [], found) else entries

    def unsettled_awards(tree: Any, directors: bool) -> tuple[list, list[str]]:
        titles: list[str] = []
        reading.mode = directors, titles
        try:
            entries = (extractor.extract_director_compensation if directors
                       else extractor.extract_summary_compensation)(tree)
        finally:
            reading.mode = None
        return (entries or [], titles) if titles else ([], [])

    extractor._split_header_data = split_header_data
    extractor.extract_summary_compensation = extract_summary_compensation
    extractor._unsettled_awards = unsettled_awards
    extractor._reads_unsettled_awards = True


def add_unsettled_awards(
    rows: list[dict[str, Any]], extractor: Any, tree: Any, directors: bool
) -> tuple[list[dict[str, Any]], list[str]]:
    """Les lignes avec leur `equity_awards`, et les intitulés publiés.

    Servi seulement si la ligne ne tombait pas sur son total et y tombe avec lui.
    """
    columns = _DIRECTOR_COLUMNS if directors else _COMPENSATION_COLUMNS

    def missing(row: dict[str, Any]) -> float:
        return (row["total"] or 0) - sum(row[c] or 0 for c in columns if c != "total")

    awards: dict[tuple, Any] = {}
    titles: list[str] = []
    if tree is not None and any(missing(row) > 2 for row in rows):
        entries, titles = extractor._unsettled_awards(tree, directors)
        awards = {(clean_text(e.name), getattr(e, "year", None), e.total): e.stock_awards
                  for e in entries}
    served = []
    for row in rows:
        amount = awards.get((row["name"], row.get("year"), row["total"]))
        ties = bool(amount) and missing(row) > 2 and abs(missing(row) - amount) <= 2
        served.append({**row, "equity_awards": amount if ties else None})
    return served, titles if any(row["equity_awards"] for row in served) else []


def _unclassified_in(
    row: dict[str, Any], missing: float | None, grid: list[list[str]], classify: Any, directors: bool = False
) -> list[dict[str, Any]] | None:
    """Les montants de cette ligne qu'on ne range pas, sous leur intitulé, ou `None` sans preuve.

    `missing` à `None` : la somme n'est pas exigée, l'appelant a une autre preuve (ARCT).
    """
    stacked = _stacked_grid(grid, directors)
    # Un administrateur n'a pas d'exercice : sa ligne commence à son nom.
    key = r"name|director|trustee" if directors else r"(?:\b|fiscal)year"
    start = next((i for i, c in enumerate(stacked[0]) if re.search(key, c, re.I)),
                 None) if stacked else None
    if start is None:
        return None
    titles = {i: c for i, c in enumerate(stacked[0]) if i > start and c.strip()}
    for line in stacked[1:]:
        named = next((i for i, c in enumerate(line) if c.strip()), None) if directors else None
        if (named is None or clean_text(row["name"]) not in (clean_text(line[named]) or "") if directors
                else not any(_is_bare_year(c) and str(row["year"]) in c for c in line)):
            continue
        cells = _published_amounts(line, named) or {}
        # Par la case, « $ » à part compris ; sinon par le rang (PRK : l'exercice suivant est décalé).
        by_place = [max((t for t in titles if t <= i), default=None) for i in cells]
        by_rank = list(titles) if len(titles) == len(cells) else []
        for places in (by_place, by_rank):
            if len(set(places)) != len(cells) or None in places:
                continue
            paid = [(titles[i], int(c.replace(",", "")))
                    for i, c in zip(places, cells.values()) if c[0] in "123456789"]
            awaited = {c: row[c] for c in (_DIRECTOR_COLUMNS if directors else _COMPENSATION_COLUMNS) if row[c]}
            # RGR : deux colonnes d'actions, servies ensemble.
            summed = {c for c, value in awaited.items()
                      if sum(amount for title, amount in paid if classify(title) == c) == value}
            left = []
            for title, amount in paid:
                column = classify(title)
                if column in summed:
                    awaited.pop(column, None)
                elif column in awaited and awaited[column] == amount:
                    del awaited[column]
                else:
                    left.append({"title": _published_title(title), "amount": amount})
            if (left and not awaited and all(re.search(r"[A-Za-z]{3}", a["title"]) for a in left)
                    and (missing is None or abs(sum(a["amount"] for a in left) - missing) <= _TOTAL_TOLERANCE)):
                return left
    return None


def _published_title(title: str) -> str:
    """WOR « AnnualIncentiveBonus($) (1) » : l'intitulé sans ses notes, les mots que le HTML a collés séparés."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[RP]SU)(?=award)", " ", _TITLE_NOTES.sub("", _flat_cell(title))).strip()


# D208-6 : les intitulés de l'Item 402(c), ENTIERS, en lettres seules et sans « s » final. Le classement
# d'edgartools est trop large ici : il range « Bonus Awards » (KLC) et la moitié d'un intéressement (WOR).
_RULE_TITLES = {
    "feesearnedorpaidincash": "fees_earned",  # D210-8 : l'Item 402(k), administrateurs
    "salary": "salary", "bonu": "bonus", "stockaward": "stock_awards", "optionaward": "option_awards",
    "nonequityincentiveplancompensation": "non_equity_incentive", "allothercompensation": "other_compensation",
}


def _rule_columns(row: dict[str, Any], amounts: list[dict[str, Any]]) -> dict[str, float] | None:
    """D208-6, NVTS : les cases vides que ces montants remplissent TOUS, chacun la sienne, ou `None`."""
    columns = [_RULE_TITLES.get(re.sub(r"[^a-z]", "", a["title"].lower()).removesuffix("s")) for a in amounts]
    if None in columns or len(set(columns)) != len(columns) or any(
            c not in row or row[c] is not None for c in columns):
        return None
    return {c: float(a["amount"]) for c, a in zip(columns, amounts)}


def add_unclassified(
    rows: list[dict[str, Any]], extractor: Any, tree: Any, directors: bool = False
) -> list[dict[str, Any]]:
    """D208-4 : les lignes de paie avec `unclassified`, les montants publiés qu'on ne range pas.

    PRK publie « Annual Incentive Compensation », prime ou intéressement : le montant est servi
    sous l'intitulé de l'émetteur, jamais rangé à sa place. Une lecture À CÔTÉ, et seulement si
    chaque montant servi se retrouve sous son intitulé et que le reste fait l'écart au total
    (`docs/phase0/montants-sans-case.md`). Sinon `None` : PODD additionne mal, on ne sait pas.

    D208-6 : sous un intitulé du règlement, le montant va dans sa case (`docs/phase0/cases-reconnues.md`).

    D210-8 : les administrateurs aussi. Quand un tableau est ainsi prouvé par la plupart de ses lignes,
    celle que l'émetteur additionne mal est servie telle que publiée, comme PODD : ARCT imprime
    80 500 et 154 000 pour un total de 234 000 (`docs/phase0/administrateurs-sans-case.md`).
    """
    columns = _DIRECTOR_COLUMNS if directors else _COMPENSATION_COLUMNS
    classify = directors and tree is not None and extractor._classify_dir_comp_column
    parts = [c for c in (*columns, "equity_awards") if c != "total"]
    short = {i: row["total"] - sum(row.get(c) or 0 for c in parts) for i, row in enumerate(rows)
             if row["total"] and (directors or row["year"]) and not row.get("equity_awards")}
    short = {i: gap for i, gap in short.items() if gap > _TOTAL_TOLERANCE}
    found: dict[int, list[dict[str, Any]]] = {}
    misadded: dict[int, dict[str, float]] = {}
    for table in tree.iter("table") if short and tree is not None else ():
        text = table.text_content()
        # D208-4b : la route sert des décimaux, et « 2,977,449.0 » n'est écrit nulle part.
        wanted = [i for i in short if i not in found and f"{rows[i]['total']:,}".removesuffix(".0") in text]
        if not wanted or table.find(".//table") is not None:
            continue
        grid = extractor._extract_table_grid(table)
        for i in wanted:
            if amounts := _unclassified_in(
                    rows[i], short[i], grid, classify or extractor._classify_sct_column, directors):
                found[i] = amounts
        proven = [i for i in wanted if i in found and _rule_columns(rows[i], found[i])]
        rest = [i for i in wanted if i not in found]
        if directors and len(proven) > len(rest):
            misadded |= {i: cells for i in rest if (amounts := _unclassified_in(
                rows[i], None, grid, classify, True)) and (cells := _rule_columns(rows[i], amounts))}
    filled = misadded | {i: cells for i, amounts in found.items() if (cells := _rule_columns(rows[i], amounts))}
    return [{**row, **filled.get(i, {}), "unclassified": None if i in filled else found.get(i)}
            for i, row in enumerate(rows)]


# D203 : RPAY intitule son tableau « Summary Executive Compensation Table », PATK d'une phrase.
# D203-3, IBM : « 2025 Summary compensation table and related narrative ».
# D203-19, PCAR « 2025 Summary Compensation », COFS, DOMH, CVGI « … Table ("SCT") » : l'intitulé ENTIER.
_LOOSE_TITLE = re.compile(
    rf"{_YEARS}\s*s?ummary (?:of )?(?:executive )?compensation(?: table)?(?:\s*\(\W?sct\W?\))?\W*"
    r"|(?:20\d\d )?summary compensation table and related narrative"
    r"|the following summary compensation table sets forth\b.*"
)
_UNTITLED_YEAR = re.compile(r"(?:fiscal)?", re.I)
_SUBTOTAL = re.compile(r"\bsub-?total", re.I)
_TOTAL_FOR = re.compile(r"\s*total\s*for", re.I)


def _with_titled_columns(grid: list[list[str]]) -> list[list[str]]:
    """Les colonnes de l'année et du nom, intitulées quand l'émetteur ne l'a pas fait.

    La première ligne payée dit où elles sont : KEX laisse l'année sans intitulé,
    SRI le nom, PBH écrit « Fiscal ».
    """
    first = next((i for i, row in enumerate(grid[:MAX_HEADER_ROWS + 1])
                  if _amount_cells(row) and any(map(_is_bare_year, row))), None)
    head = next((i for i, row in enumerate(grid[:first or 0])
                 if "salary" in " ".join(row).lower()), None)
    if head is None:
        return grid
    paid, header = grid[first], list(grid[head])
    year = next(i for i, c in enumerate(paid) if _is_bare_year(c))
    name = next((i for i, c in enumerate(paid[:year]) if re.search(r"[A-Za-z]{2}", c)), None)
    words = " ".join(c for row in grid[:first] for c in row).lower()
    if name is None or year >= len(header):
        return grid
    if not re.search(r"\byear", words) and _UNTITLED_YEAR.fullmatch(header[year].strip()):
        header[year] = "Year"
    if not re.search(r"\bname|principal", words) and not header[name].strip():
        header[name] = "Name"
    return [*grid[:head], header, *grid[head + 1:]]


def _with_one_incentive(header: list[str]) -> list[str]:
    """PEP : deux « Subtotal … » puis leur « Total for … » sont une colonne, celle du total."""
    subtotals = [i for i, c in enumerate(header) if _SUBTOTAL.search(c)]
    if len(subtotals) < 2:
        return header
    total = next((i for i in range(subtotals[-1] + 1, len(header)) if header[i].strip()), None)
    title = _SUBTOTAL.split(header[subtotals[0]])[0].strip()
    if total is None or not title or not _TOTAL_FOR.match(header[total]):
        return header
    return [title if i == total else "" if i in subtotals else c for i, c in enumerate(header)]


_YEAR_TITLE = re.compile(r"(?:(?:fiscal|calendar)\s*)?years?(?:\s*\(\w{1,2}\))*", re.I)


def _with_year_column(grid: list[list[str]]) -> list[list[str]]:
    """D203-3 : l'exercice écrit dans la colonne du nom retrouve la sienne.

    HD intitule une seule colonne « Name, Principal Position and Year » : une ligne
    ne porte que le nom, les suivantes commencent par l'exercice. LMT imprime
    « Year » sous « Name and Principal Position » : les exercices antérieurs, et
    « Year » lui-même, glissent en première case. La grille est rendue telle quelle
    dès qu'un exercice ne dit pas à qui il est.
    """
    first = next((i for i, row in enumerate(grid[:MAX_HEADER_ROWS + 3])
                  if _amount_cells(row) and any(map(_is_bare_year, row))), None)
    head = next((i for i, row in enumerate(grid[:first or 0])
                 if "salary" in " ".join(row).lower()), None)
    if head is None or not re.search(r"name|principal", grid[head][0], re.I):
        return grid
    start = next(i for i, c in enumerate(grid[first]) if _is_bare_year(c))
    if start:
        under = any(_YEAR_TITLE.fullmatch(_flat_cell(row[0])) for row in grid[head + 1:first] if row)
        if not under or start >= len(grid[head]) or grid[head][start].strip():
            return grid
        return [[*[""] * start, *row] if row and (
            _is_bare_year(row[0]) or _YEAR_TITLE.fullmatch(_flat_cell(row[0]))) else row
            for row in grid]
    placed = [[*row[:1], "Year" if i == head else "", *row[1:]] for i, row in enumerate(grid[:head + 1])]
    lines: list[str] = []
    years: set[str] = set()
    for row in grid[head + 1:]:
        cells = [c for c in row if c.strip()]
        if row and _is_bare_year(row[0]):
            if lines:
                years = set()
            if row[0] in years or not (lines or years):
                return grid  # une personne dont le nom manque
            years.add(row[0])
            placed.append([_one_person(lines), *row])
            lines = []
        elif len(cells) == 1 and row[0].strip():
            lines.append(_flat_cell(row[0]))
            # EVR met le poste sous le nom ; toute autre ligne pourrait être un second nom.
            if len(lines) > 1 and not (_TITLE_LINE.match(lines[-1]) or _FUNCTION_WORD.search(lines[-1])):
                return grid
        else:
            placed.append([*row[:1], "", *row[1:]])
    return placed


def _one_person(lines: list[str]) -> str:
    """Le nom et son poste dans une case, séparés comme l'émetteur les sépare ailleurs."""
    if len(lines) < 2:
        return "".join(lines)
    comma = "" if "," in lines[0] or _GLUED_TITLE.search(lines[0]) else ","
    return f"{lines[0]}{comma} {' '.join(lines[1:])}"


def _with_one_pension(grid: list[list[str]], parse: Any) -> list[list[str]]:
    """IBM : trois colonnes marquées « (h) », la lettre du règlement, sont une seule donnée."""
    columns = [i for i, c in enumerate(grid[0]) if re.search(r"\(h\)\s*$", c)]
    if len(columns) < 2:
        return grid
    return _merged_awards(grid[0], grid[1:], columns, None, parse, "Change in Pension Value ($)")


_CASH_BONUS = re.compile(
    r"(?:(?:annual|cash|paid|accrued|retention|signing|sign-?\s*on|discretionary)\s*)*bonus(?:es)?|retention", re.I)


def _with_one_bonus(grid: list[list[str]], parse: Any) -> list[list[str]]:
    """D203-24, EVFM : « Retention » à côté de « Bonus », deux primes en numéraire, n'en font qu'une.

    Le règlement S-K les range ensemble (article 402(c)(2)(iv)). « Equity Bonus » (PWP) n'en est pas.
    """
    columns = [i for i, c in enumerate(grid[0]) if _CASH_BONUS.fullmatch(_TITLE_NOTES.sub("", _flat_cell(c)).strip())]
    if len(columns) < 2:
        return grid
    return _merged_awards(grid[0], grid[1:], columns, None, parse, "Bonus ($)")


_SEVERANCE = re.compile(
    r"\s*severance(?:\s*(?:pay|payments?|benefits?))?(?:\s*(?:\(\$\)|\$|\(\w{1,2}\)|\d{1,2}(?!\d)|\*))*\s*", re.I)


def _with_severance(grid: list[list[str]], classify: Any, parse: Any) -> list[list[str]]:
    """D203-17, IP : l'indemnité de départ, publiée à part, rejoint « All Other Compensation ».

    Le règlement S-K l'y range (article 402(c)(2)(ix)(D)). Deux colonnes du même genre, et rien
    ne dit laquelle comprend l'autre : la grille est rendue telle quelle.
    """
    severance = [i for i, c in enumerate(grid[0]) if _SEVERANCE.fullmatch(c)]
    other = [i for i, c in enumerate(grid[0]) if classify(c) == "other_compensation"]
    if len(severance) != 1 or len(other) != 1:
        return grid
    return _merged_awards(
        grid[0], grid[1:], sorted(severance + other), None, parse, "All Other Compensation ($)")


_DIRECTOR_FEES = re.compile(r"\s*directors?(?:['’]s?)?\s*fees?\b", re.I)


def _without_director_fees(rows: list[dict], grid: list[list[str]]) -> tuple[list[dict], list[list[str]]]:
    """D203-16, ESCA : sans les lignes dont tout le manque est imprimé sous « Director Fees ».

    Aucune colonne servie ne porte les jetons d'un dirigeant qui fut administrateur, et
    l'émetteur leur donne la leur : la ligne sort telle que publiée, `rows_off_total` la compte.
    """
    header = grid[0]
    start = next((i for i, c in enumerate(header) if _DIRECTOR_FEES.match(c)), None)
    if start is None:
        return rows, grid
    end = next((i for i in range(start + 1, len(header)) if header[i].strip()), len(header))
    explained: dict[int, dict] = {}
    for k, row in enumerate(grid[1:], 1):
        for entry in rows:
            total = entry["total"]
            if total is None or not any(_is_bare_year(c) and str(entry["year"]) in c for c in row):
                continue
            missing = total - sum(entry[c] or 0 for c in _COMPENSATION_COLUMNS if c != "total")
            if missing > 0 and f"{total:,}" in _amount_cells(row) and _amount_cells(row[start:end]) == {f"{missing:,}"}:
                explained[k] = entry
    return ([r for r in rows if not any(r is e for e in explained.values())],
            [row for k, row in enumerate(grid) if k not in explained])


def read_untitled_tables(extractor: Any) -> None:
    """D203 : un tableau de paie mal intitulé n'est plus perdu.

    PEP publie son intéressement en sous-totaux, KEX, PBH et SRI oublient un
    intitulé, RPAY et PATK titrent autrement ; HD, IBM et LMT mettent l'exercice
    dans la colonne du nom (D203-3). Ne joue que quand toutes les autres
    lectures ne rendent RIEN, et le tableau est servi entier ou pas du tout
    (`docs/phase0/tableaux-de-paie-vides.md`). Posé en DERNIER.
    """
    if getattr(extractor, "_reads_untitled_tables", False):
        return
    find, extract_grid = extractor._find_section_table, extractor._extract_table_grid
    extract = extractor.extract_summary_compensation
    reading = threading.local()

    def find_section_table(*args: Any, **kwargs: Any) -> Any:
        return True if getattr(reading, "grid", None) else find(*args, **kwargs)

    def extract_table_grid(table: Any) -> list[list[str]]:
        return getattr(reading, "grid", None) or extract_grid(table)

    def extract_summary_compensation(tree: Any) -> Any:
        entries = extract(tree)
        if entries or tree is None:
            return entries
        for raw in _titled_grids(extractor, tree, False, loose=True):
            grid = _stacked_grid(_with_year_column(_with_titled_columns(raw)), False)
            if grid is None:
                continue
            grid = _with_one_pension(
                [_with_one_incentive(grid[0]), *grid[1:]], extractor._parse_comp_dollar)
            grid = _with_severance(grid, extractor._classify_sct_column, extractor._parse_comp_dollar)
            reading.grid = grid
            try:
                # Un arbre vide : la grille est donnée, rien d'autre n'est à chercher.
                found = extract(tree.makeelement("html")) or []
            finally:
                reading.grid = None
            people = {e.name for e in found}
            if (_stacked_rows_hold(*_without_director_fees([vars(e) for e in found], grid), _COMPENSATION_COLUMNS)
                    and all(len(n.split()) > 1 and not _FUNCTION_WORD.search(n) for n in people)):
                return found
        return entries

    extractor._find_section_table = find_section_table
    extractor._extract_table_grid = extract_table_grid
    extractor.extract_summary_compensation = extract_summary_compensation
    extractor._reads_untitled_tables = True


# D203-2 et D203-6 : les intitulés qu'edgartools ne connaît pas, lus seulement à la relecture.
_TITLE_END_NOTES = r"\d{0,2}\W*(?:\(\$\)\W*)?(?:\(\w{1,2}\)\W*)*$"
_NEAR_TITLES = (
    ("year", re.compile(r"\s*(?:fiscal|calendar)?\s*years?(?![a-df-z])[^$]*", re.I)),  # DLTH « Years »
    # CHDN « BaseSalary » ; VUZI « SalaryPaid ($) » (D203-16).
    ("salary", re.compile(r"\s*(?:(?:annual|base|paid)\s*salary\b|salary\s*paid(?!\s*in)\b)", re.I)),
    ("bonus", re.compile(r"\s*discretionary\s*bonus" + _TITLE_END_NOTES, re.I)),  # D203-19, CVGI
    ("pension_change", re.compile(r"(?:change\s*in\s*)?non-?\s*qualified\s*deferred\s*comp", re.I)),
    ("total", re.compile(r"\s*(?:sec\s*total|totals)" + _TITLE_END_NOTES, re.I)),  # ABT, SIEB
    # PJT « Other3($) » ; D203-21, CAPS « Other Annual Compensation ».
    ("other_compensation", re.compile(r"\s*other(?:\s*annual\s*compensation)?" + _TITLE_END_NOTES, re.I)),
    # FSLY « Options ($) » ; MTN : le règlement met les droits à la plus-value avec les options.
    ("option_awards", re.compile(
        # D203-20, NTRB « Option/ Awards(1)$ ».
        # D203-24, AMTX « Option/ Warrant Awards » ; D203-25, VENU « Option and Warrant Awards ».
        # D203-25, EDVA « Options » seul, mais pas « Options (#) », un nombre de titres.
        r"\s*(?:options\s*\(\$\)|options?\s*/\s*(?:warrants?\s*)?awards?\b|options?\s*(?:and|&)\s*warrants?\s*awards?\b"
        r"|options(?:\s*(?:\$|\(\w{1,2}\)|\d{1,2}(?!\d)|\*))*\s*$"
        r"|options?\s*/\s*(?:share|stock)\s*appreciation\s*rights?\s*awards?)",
        re.I)),
    # D203-13, NUTX « Stock (8) ($) » : la note avant « ($) », que `_TITLE_END_NOTES` n'admet pas.
    # D203-15, SMR « RSUs ($) (2) » : D208 ne les lit que dans un tableau déjà servi.
    # D203-20, MDBH « Shares ».
    ("stock_awards", re.compile(r"\s*(?:stocks?|shares|[rp]sus?)(?:\s*(?:\(\$\)|\$|\(\w{1,2}\)|\d{1,2}(?!\d)|\*))*\s*$", re.I)),
)


def _rows_under_year(grid: list[list[str]]) -> list[list[str]]:
    """Chaque ligne payée glissée d'un bloc pour que son exercice tombe sous « Year ».

    L'exercice est la seule case qui se reconnaisse à coup sûr : chez CWT la
    première ligne de chacun est deux cases trop à droite, les suivantes deux trop
    à gauche. Ce qui précède l'exercice (le nom) ne bouge pas.
    """
    first = next((i for i, row in enumerate(grid[:MAX_HEADER_ROWS + 1])
                  if _amount_cells(row) and any(map(_is_bare_year, row))), None)
    titles = [i for row in grid[:first or 0] for i, c in enumerate(row)
              if re.search(r"(?:\b|fiscal)year", c, re.I) and len(_flat_cell(c)) < 40]
    if not titles:
        return grid
    start, placed = titles[-1], []
    for row in grid[first:]:
        years = [i for i, c in enumerate(row) if _is_bare_year(c)]
        if len(years) == 1 and years[0] != start and _amount_cells(row):
            left, right = row[:years[0]][:start], row[years[0]:]
            if not any(c.strip() for c in row[start:years[0]]):
                row = [*left, *[""] * (start - len(left)), *right]
        placed.append(row)
    return [*grid[:first], *placed]


def _proven_table(entries: list, grids: list[list[list[str]]]) -> bool:
    """Le tableau peut être servi alors que rien ne l'était.

    Chaque nom est une personne, et chaque ligne payée est lue et tombe sur son
    total. Une ligne sur quatre au plus peut le DÉPASSER quand huit autres prouvent
    les colonnes, comme en D211 (BW : 60 $ d'écart chez l'émetteur) ; une somme
    inférieure dit une colonne laissée de côté, et tout est refusé, sauf quand
    `_read_as_published` montre que chaque montant imprimé est servi (D203-15 : HCAT
    publie 823 615 sous des cases qui font 769 615).

    D203-11 : sous huit lignes justes, une ligne hors de son total passe quand
    `_read_as_published` la prouve (OFIX imprime 1 811 906 sous des cases qui font
    1 811 918) ; la proportion d'une sur quatre reste exigée. D203-21, ZEO : une sur trois quand
    elles sont TOUTES prouvées telles qu'imprimées.
    """
    if any(len(e.name.split()) < 2 or _TITLE_LINE.match(e.name) or _FUNCTION_WORD.search(e.name)
           for e in entries):
        return False
    paid = [e for e in entries if any(getattr(e, c) is not None for c in _COMPENSATION_COLUMNS)]
    tying = [e for e in paid if _on_total(e, _COMPENSATION_COLUMNS)]
    off = [e for e in paid if e not in tying]
    printed = len(off) * 2 <= len(tying) and all(
        e.total is not None and _read_as_published(e, tying, grids) for e in off)
    if off and not printed and (len(off) * 3 > len(tying) or len(tying) < MIN_TYING_GAINS):
        return False
    if any(e.total is None or sum(
            getattr(e, c) or 0 for c in _COMPENSATION_COLUMNS if c != "total") < e.total
            and not _read_as_published(e, tying, grids) for e in off):
        return False
    totals = {f"{e.total:,}" for e in off}
    return any(
        _stacked_rows_hold([vars(e) for e in entries if e not in off],
                           [row for row in stacked if not _amount_cells(row) & totals],
                           _COMPENSATION_COLUMNS)
        for grid in grids if (stacked := _stacked_grid(grid, False)))


def _published_amounts(row: list[str], year: int | None = None) -> dict[int, str] | None:
    """Les montants et tirets d'une ligne payée, par case, l'exercice exclu ; ou `None`.

    `year` : la case après laquelle lire, celle du nom pour un administrateur.

    Une case qui n'est ni un montant, ni un tiret, ni un appel de note (« 1,575.000 »
    chez NEE, « Fiscal 2022 Equity Grant » chez JEF) rend la ligne illisible.
    """
    if year is None:
        year = next((i for i, c in enumerate(row) if _is_bare_year(c)), None)
    if year is None:
        return None
    found = {}
    for i, cell in enumerate(row[year + 1:], year + 1):
        bare = _CELL_NOTES.sub("", _flat_cell(cell).replace("$", "").strip()).strip()
        if bare and not re.fullmatch(r"-?0-?|\d{1,3}(?:,\d{3})*|[‒-―−-]+", bare):  # FCNCA « -0- »
            return None
        if bare:
            found[i] = bare
    return found


def _lone_pay_holds(entries: list, grids: list[list[list[str]]], classify: Any) -> bool:
    """D203-21 : un tableau où chacun n'a qu'un montant, son salaire (RMCO, NXTT).

    Aucune somme ne prouve alors les colonnes : c'est le rang qui les dit, quand chaque ligne
    payée imprime autant de montants et de tirets que l'en-tête a d'intitulés après l'exercice
    (`docs/phase0/paie-un-seul-montant.md`).
    """
    paid = {(str(e.year), c, getattr(e, c), e.total) for e in entries
            for c in _COMPENSATION_COLUMNS if c != "total" and getattr(e, c)}
    people = [e for e in entries if e.total]
    if not people or len(paid) > len(people) or any(
            len(e.name.split()) < 2 or _TITLE_LINE.match(e.name) or _FUNCTION_WORD.search(e.name)
            for e in entries):
        return False
    for grid in grids:
        stacked = _stacked_grid(grid, False)
        start = next((i for i, c in enumerate(stacked[0]) if re.search(r"(?:\b|fiscal)year", c, re.I)),
                     None) if stacked else None
        if start is None:
            continue
        titles = [classify(c) for c in stacked[0][start + 1:] if c.strip()]
        read = []
        for row in stacked[1:]:
            amounts = list((_published_amounts(row) or {}).values())
            if not _amount_cells(row) and not any(a[0] in "123456789" for a in amounts):
                continue  # D203-24, TSGB : un salaire de 710 $ n'a pas de virgule
            if len(amounts) != len(titles):
                break
            cells = {c: int(a.replace(",", "")) for c, a in zip(titles, amounts) if a[0] in "123456789"}
            if len(cells) != 2 or "total" not in cells or None in cells:
                break
            year = next(c for c in row if _is_bare_year(c))
            column = next(c for c in cells if c != "total")
            read.append((re.search(r"20\d\d", year)[0], column, cells[column], cells["total"]))
        else:
            if len(read) == len(people) and set(read) == paid and all(a == t for *_, a, t in read):
                return True
    return False


def _omits_paid_row(entries: list, grids: list[list[list[str]]]) -> bool:
    """D203-4 : le tableau lu, celui qui porte un total servi, a une ligne payée non servie."""
    totals = {f"{e.total:,}" for e in entries if e.total is not None}
    for grid in grids:
        paid = [_amount_cells([_CELL_NOTES.sub("", c) for c in row])
                for row in grid if any(map(_is_bare_year, row))]
        served = [bool(cells & totals) for cells in paid if len(cells) > 1]
        if any(served) and not all(served):
            return True
    return False


def _read_as_published(entry: Any, tying: list, grids: list[list[list[str]]]) -> bool:
    """D203-4 : la ligne est servie telle que publiée, bien que l'émetteur l'additionne mal.

    EAF imprime 1 966 150 sous des cases qui font 1 996 150. Les colonnes sont prouvées
    quand la ligne remplit les mêmes cases qu'une ligne tombant sur son total, et que
    chacun de ses montants est servi : une colonne non lue (CERT) fait refuser.
    """
    totals = {f"{e.total:,}" for e in tying}
    values = sorted(v for c in _COMPENSATION_COLUMNS if (v := getattr(entry, c)))
    for grid in grids:
        rows = [(row, cells) for row in grid if (cells := _published_amounts(row))]
        proven = {tuple(cells) for _, cells in rows if totals & set(cells.values())}
        own = [cells for row, cells in rows if f"{entry.total:,}" in cells.values()
               and any(_is_bare_year(c) and str(entry.year) in c for c in row)]
        if len(own) == 1 and tuple(own[0]) in proven:
            published = sorted(int(c.replace(",", "")) for c in own[0].values() if c[0].isdigit())
            return [v for v in published if v] == values
    return False


def _printed_rows(entry: Any, grids: list[list[list[str]]]) -> list[dict[int, int]]:
    """Les lignes publiées de cet exercice qui portent ce total : leurs montants, par case."""
    found = []
    for row in (row for grid in grids for row in grid):
        if any(_is_bare_year(c) and str(entry.year) in c for c in row):
            amounts = {i: int(c.replace(",", "")) if c[0].isdigit() else 0
                       for i, c in (_published_amounts(row) or {}).items()}
            if entry.total and entry.total in amounts.values() and amounts not in found:
                found.append(amounts)  # une relecture lit plusieurs fois la même grille
    return found


def _ties_as_printed(entry: Any, served: list, grids: list[list[list[str]]]) -> bool:
    """D203-6 : ce que l'émetteur IMPRIME tombe sur le total, colonne non lue comprise.

    CERT et USNA publient des « Equity Awards » qu'on ne range pas : la dernière année de
    chacun était servie avec ce trou, les précédentes étaient tues. Une ligne est prouvée
    quand chaque montant servi est dans la case où une ligne déjà servie porte la même
    donnée, et qu'elle ne remplit aucune case que celles-là n'ont pas.
    """
    columns: dict[str, set[int]] = {}
    cells: set[int] = set()
    for known in served:
        rows = _printed_rows(known, grids)
        if len(rows) == 1:
            cells |= rows[0].keys()
            for c in _COMPENSATION_COLUMNS:
                if value := getattr(known, c):
                    places = {i for i, amount in rows[0].items() if amount == value}
                    columns[c] = columns.get(c, places) & places
    own = _printed_rows(entry, grids)
    return (len(own) == 1 and own[0].keys() <= cells
            and abs(sum(own[0].values()) - 2 * entry.total) <= 2
            and all(len(places := columns.get(c, set())) == 1 and own[0].get(*places) == value
                    for c in _COMPENSATION_COLUMNS if (value := getattr(entry, c))))


def _shares_a_column(served: list, grids: list[list[list[str]]], classify: Any) -> bool:
    """PWP : « Cash Bonus » et « Equity Bonus Awards » sont tous deux rangés en prime.

    Un seul des deux est servi, pas forcément le bon : les autres lignes recopieraient l'erreur.
    """
    for grid in grids:
        if not any(_printed_rows(e, [grid]) for e in served):
            continue
        first = next(i for i, row in enumerate(grid)
                     if _published_amounts(row) and any(map(_is_bare_year, row)))
        titles = {_flat_cell(c) for row in grid[:first] for c in row if _flat_cell(c)}
        columns = [c for c in map(classify, titles) if c in _COMPENSATION_COLUMNS and c != "total"]
        if len(set(columns)) < len(columns):
            return True
    return False


def _without_empty_twins(entries: list) -> list:
    """EMN : la même personne deux fois sur un exercice, la seconde sans aucun montant."""
    def paid(entry: Any) -> bool:
        return any(getattr(entry, c) is not None for c in _COMPENSATION_COLUMNS)

    people = {(e.name, e.year) for e in entries if paid(e)}
    return [e for e in entries if paid(e) or (e.name, e.year) not in people]


def _with_omitted_rows(before: list, after: list, grids: list[list[list[str]]],
                       classify: Any) -> list | None:
    """Le tableau déjà servi et les lignes qui lui manquaient, chacune prouvée ; ou `None`."""
    after = _without_empty_twins(after)
    served = {(e.name, e.year) for e in before}
    if len({(e.name, e.year) for e in after}) != len(after):
        return None
    people = {e.name for e in before}
    tying = [e for e in after if _on_total(e, _COMPENSATION_COLUMNS)]
    known = [e for e in after if (e.name, e.year) in served]
    if _shares_a_column(known, grids, classify):
        known = []
    kept = [e for e in after if (e.name, e.year) in served or (
        e.name in people or len(e.name.split()) > 1
        and not _TITLE_LINE.match(e.name) and not _FUNCTION_WORD.search(e.name)
    ) and e.total and (
        e in tying or _read_as_published(e, tying, grids) or _ties_as_printed(e, known, grids))]
    sure = [e for e in kept if (e.name, e.year) in served or e.name in people and e in tying]
    return kept if _only_gains(before, sure, _COMPENSATION_COLUMNS) else None


def read_rows_under_year(extractor: Any) -> None:
    """D203-2 : une ligne glissée de plusieurs cases n'est plus perdue.

    Posé en DERNIER des lectures de dirigeants. Relu quand rien n'est servi, ou
    quand une ligne ne tombe pas sur son total, avec les intitulés de
    `_NEAR_TITLES` ; gardé si le tableau tient tout entier, ou s'il ne fait que
    gagner (`docs/phase0/lignes-glissees.md`). D203-13 : quand rien n'est servi,
    l'en-tête étalé est d'abord empilé (`docs/phase0/entete-au-dessus-du-nom.md`).
    """
    if getattr(extractor, "_reads_rows_under_year", False):
        return
    extract_grid = extractor._extract_table_grid
    classify, get_dollar = extractor._classify_sct_column, extractor._get_dollar_from_row
    extract = extractor.extract_summary_compensation
    reading = threading.local()
    far = getattr(extractor, "_far_reading", reading)

    def extract_table_grid(table: Any) -> list[list[str]]:
        grid = extract_grid(table)
        if getattr(reading, "stacked", False):
            # D203-13, NUTX : « Name / Year » sous la ligne des intitulés, que seule l'empilée voit.
            stacked = _stacked_grid(grid, False)
            grid = _with_one_bonus(stacked, extractor._parse_comp_dollar) if stacked else grid
        if getattr(reading, "aligned", False):
            grid = _rows_under_year(grid)
        if getattr(reading, "grids", None) is not None:
            reading.grids.append(grid)
        return grid

    def get_dollar_from_row(row: list[str], col_map: dict[str, int], col_name: str) -> int | None:
        # NWL : le montant est une case à GAUCHE de son intitulé, celui d'à côté sous le sien.
        if getattr(reading, "aligned", False) and (
                read := _offset_reading(row, col_map, extractor._parse_comp_dollar)):
            return read.get(col_name)
        return get_dollar(row, col_map, col_name)

    def classify_sct_column(header: str) -> Any:
        column = classify(header)
        if column is None and getattr(reading, "aligned", False):
            return next((c for c, title in _NEAR_TITLES if title.match(header)), None)
        return column

    def extract_summary_compensation(tree: Any) -> Any:
        reading.grids, far.tables = [], {}
        try:
            entries = extract(tree)
            if tree is None or entries and all(
                    _on_total(e, _COMPENSATION_COLUMNS) for e in entries
            ) and not _omits_paid_row(entries, reading.grids):
                return entries
            reading.aligned, reading.stacked, reading.grids = True, not entries, []
            # D203-11, OFIX : rien n'étant servi, `_proven_table` juge la relecture ; le refus en
            # bloc du tableau lointain cachait sept lignes justes derrière une que l'émetteur additionne mal.
            far.rows_proven = True
            found = extract(tree) or []
            grids = reading.grids
            # Ici et pas plus bas : les intitulés de `_NEAR_TITLES` ne valent qu'à la relecture.
            lone = not entries and _lone_pay_holds(found, grids, classify_sct_column)
        finally:
            reading.aligned, reading.stacked, reading.grids = False, False, None
            far.rows_proven, far.tables = False, None
        if entries:
            entries = _without_empty_twins(entries)
            return _with_omitted_rows(entries, found, grids, classify) or entries
        return found if lone or found and _proven_table(found, grids) else entries

    extractor._extract_table_grid = extract_table_grid
    extractor._get_dollar_from_row = get_dollar_from_row
    extractor._classify_sct_column = classify_sct_column
    extractor.extract_summary_compensation = extract_summary_compensation
    extractor._reads_rows_under_year = True


def unread_pay_rows(rows: list[dict[str, Any]], extractor: Any, tree: Any) -> int | None:
    """D203-5 : combien de lignes payées le tableau publie sans qu'elles soient servies.

    Une ligne payée porte un exercice et deux montants ; elle est servie quand son
    exercice et son total (à défaut, son salaire, puis un autre montant) le sont. Le tableau est
    celui qui porte une ligne servie, ou le premier qui en a la forme quand rien ne l'est.
    `None` : aucun tableau reconnu, on ne sait pas (`docs/phase0/exercices-non-lus.md`).
    D203-16 : une ligne servie de tirets n'apparie rien (CMTL, un tableau de dilution), et un
    salaire qui est aussi le total est une ligne payée (BB).
    """
    served = {(str(row["year"]), next((v for c in ("total", "salary", *_COMPENSATION_COLUMNS)
                                       if (v := row.get(c)) is not None), None)) for row in rows}
    served = {(year, amount) for year, amount in served if amount is not None}
    # Les mesures rejouent leurs grilles gelées sans page : rien à compter non plus.
    for raw in _titled_grids(extractor, tree, False, loose=True) if hasattr(tree, "iter") else ():
        paid = []
        for row in raw:
            cells = [_POINT_FOR_COMMA.sub(",", _CELL_NOTES.sub("", c.strip()).strip()) for c in row]
            year = next(filter(_is_bare_year, cells), None)
            if year and sum(len(_amount_cells([c])) for c in cells) > 1:
                paid.append({(year, extractor._parse_comp_dollar(c)) for c in cells})
        unread = sum(not cells & served for cells in paid)
        if unread < len(paid) or paid and not rows and _stacked_grid(_with_titled_columns(raw), False):
            return unread
    return None


# D216, HY : « $3,484.122 », la dernière virgule tapée en point.
_POINT_FOR_COMMA = re.compile(r"(?<=\d,\d{3})\.(?=\d{3}(?!\d))")


def _rows_by_rank(grid: list[list[str]]) -> list[list[str]]:
    """Chaque ligne payée dont les montants vont un à un sous les intitulés, par leur rang.

    Seulement s'il y a autant de montants et de tirets que d'intitulés après « Year » :
    une case vide ou une colonne sans titre, et le rang ne dit plus rien.
    """
    first = next((i for i, row in enumerate(grid[:MAX_HEADER_ROWS + 1])
                  if _amount_cells(row) and any(map(_is_bare_year, row))), 0)
    header = next((row for row in grid[:first] if "salary" in " ".join(row).lower()), [])
    start = next((i for i, c in enumerate(header) if re.search(r"(?:\b|fiscal)year", c, re.I)), None)
    if start is None:
        return grid
    titles = [i for i, c in enumerate(header) if i > start and c.strip()]
    placed = []
    for row in grid:
        row = [_POINT_FOR_COMMA.sub(",", c) for c in row]
        amounts = _published_amounts(row) or {}
        if len(amounts) == len(titles) and sum(map(_is_bare_year, row)) == 1:
            year = next(i for i, c in enumerate(row) if _is_bare_year(c))
            left, ranked = row[:year][:start], [""] * len(header)
            ranked[:len(left)] = left
            ranked[start] = row[year]
            for i, cell in zip(titles, amounts.values()):
                ranked[i] = cell
            row = ranked
        placed.append(row)
    return placed


def _corrects_pay(before: list, after: list, grids: list[list[list[str]]]) -> bool:
    """La relecture est-elle meilleure ? Plus de lignes justes, aucune perdue ni défaite.

    Une ligne juste peut changer d'intitulés, jamais de montants, si plus de lignes fausses
    sont corrigées avec elle : NDSN, dont l'intéressement vide de 2023 était rempli par la
    retraite d'à côté sans que la somme bouge (D203-7).
    """
    found = {(e.name, e.year): e for e in after}

    def tying(entries: list) -> int:
        return sum(_on_total(e, _COMPENSATION_COLUMNS) for e in entries)

    def amounts(entry: Any) -> list[int]:
        return sorted(v for c in _COMPENSATION_COLUMNS if (v := getattr(entry, c)))

    changed = [(old, new) for old in before if (new := found.get((old.name, old.year))) != old]
    if any(new is None or not _on_total(new, _COMPENSATION_COLUMNS) for _, new in changed):
        return False
    moved = [pair for pair in changed if _on_total(pair[0], _COMPENSATION_COLUMNS)]
    return (tying(after) > tying(before) and (not moved or len(moved) * 2 < len(changed))
            and all(amounts(old) == amounts(new) for old, new in moved)
            and _proven_table(after, grids))


def read_by_rank(extractor: Any) -> None:
    """D216 : des montants servis sous l'intitulé d'à côté sont rangés par leur rang.

    Les lignes de CINF et de ASAN n'ont pas les cases de leur en-tête : « Autres
    avantages » tombait sous « Total » (40 027 $ pour 5 943 492 $), les actions sous la
    prime. Ne joue que quand une ligne servie ne tombe pas sur son total, ou que RIEN n'est
    servi (D203-6 : chez PHM « Year » n'est pas à la bonne distance du salaire), ou qu'une
    ligne payée manque (EPC : « $0 » est une case plus à gauche que les montants) ; gardé si
    chaque ligne changée y tombe et si le tableau tient tout entier. Sinon le total
    reste tel que publié (WLKP, ONMD) (`docs/phase0/total-sous-salaire.md`). Posé en
    DERNIER des lectures de dirigeants.
    """
    if getattr(extractor, "_reads_by_rank", False):
        return
    extract_grid = extractor._extract_table_grid
    extract = extractor.extract_summary_compensation
    reading = threading.local()

    def extract_table_grid(table: Any) -> list[list[str]]:
        grid = extract_grid(table)
        if getattr(reading, "grids", None) is not None:
            grid = _rows_by_rank(grid)
            reading.grids.append(grid)
        return grid

    def extract_summary_compensation(tree: Any) -> Any:
        entries = extract(tree)
        # Un exercice de tirets ne fait pas relire : KXIN passait de 8 à 16 s.
        if tree is None or entries and all(
                _on_total(e, _COMPENSATION_COLUMNS) for e in entries
                if any(getattr(e, c) is not None for c in _COMPENSATION_COLUMNS)
        ) and not unread_pay_rows([vars(e) for e in entries], extractor, tree):
            return entries
        reading.grids = []
        try:
            found = extract(tree) or []
            grids = reading.grids
        finally:
            reading.grids = None
        return found if _corrects_pay(entries or [], found, grids) else entries

    extractor._extract_table_grid = extract_table_grid
    extractor.extract_summary_compensation = extract_summary_compensation
    extractor._reads_by_rank = True


# UNF nomme « Share-Based Awards » des droits à la plus-value ; les autres sont hors du total.
_NOT_THE_SHARES = re.compile(
    r"share-?\s*based|\btotal|modif|incremental|waived|cancell?ed|\bannual\b|\badjusted", re.I)
_LEFT_AWARD = re.compile(r"awards?(?![a-z])|\b[pr]sus?\b|\b(?:stock|shares?|equity)\b", re.I)
_CANCELLED_AWARDS = re.compile(r"\s*with(?:out)?\s*(?:all|any)\s*cancell?ed\b", re.I)


def _with_whole_awards(grid: list[list[str]], classify: Any, parse: Any) -> list[list[str]] | None:
    """La grille dont TOUTES les colonnes d'actions tiennent en une, ou `None` s'il n'y en a qu'une.

    PTRN publie deux totaux « With All » et « Without Any Cancelled Stock Awards » : ce
    sont des totaux, pas des actions, et D204 garde celui qui vaut la somme de la ligne.
    """
    head = next((i for i, row in enumerate(grid[:4])
                 if sum(w in " ".join(row).lower() for w in _SCT_KEYWORDS) >= 2), None)
    if head is None:
        return None
    above = " ".join(c for row in grid[:head] for c in row)
    totals = {i for i, c in enumerate(grid[head]) if _CANCELLED_AWARDS.match(c)
              and re.search(r"\btotal\b", above, re.I)}
    headers = ["Total ($)" if i in totals else c for i, c in enumerate(grid[head])]
    columns = [i for i, c in enumerate(headers) if not _NOT_THE_SHARES.search(c) and (
        classify(c) == "stock_awards"
        or _STOCK_TITLE.fullmatch(_TITLE_NOTES.sub("", _flat_cell(c)).strip()))]
    if any(i not in columns and classify(c) is None and _LEFT_AWARD.search(_flat_cell(c))
           for i, c in enumerate(headers)):
        return None  # FOXF « Elective Cash-to-PSU Conversion » : le morceau serait servi comme le tout
    if len(columns) > 1:
        return [*grid[:head], *_merged_awards(
            headers, grid[head + 1:], columns, None, parse, own_year=True)]
    return [*grid[:head], headers, *grid[head + 1:]] if totals else None


def _missing(entry: Any) -> int:
    """Ce qui manque à la ligne servie pour faire son total ; négatif si elle le dépasse."""
    return (entry.total or 0) - sum(
        getattr(entry, c) or 0 for c in _COMPENSATION_COLUMNS if c != "total")


def _proven_row(entry: Any, grids: list[list[list[str]]]) -> bool:
    """La ligne tombe sur son total, ou il ne lui manque qu'UN montant imprimé qu'on ne range pas."""
    if _on_total(entry, _COMPENSATION_COLUMNS):
        return True
    # La même ligne sort de chaque relecture, glissée ou réunie : toutes doivent le dire.
    own = _printed_rows(entry, grids)
    return bool(own) and all(abs(sum(row.values()) - 2 * entry.total) <= 2
                             and _missing(entry) in row.values() for row in own)


def _with_completed_awards(before: list, after: list, grids: list[list[list[str]]]) -> list | None:
    """Les lignes relues si seules les actions y changent, prouvées ; ou `None`.

    Une ligne est prouvée quand elle tombe sur son total, ou quand ce qui lui manque est
    UN montant imprimé dans une colonne qu'on ne range pas et que la ligne publiée tombe
    juste (RGR, « Profit Sharing »). Une ligne sur quatre au plus peut rester à côté d'un total
    mal additionné par l'émetteur (UEIC, 740 $ et 1 000 $ ; LFUS, 9 000 $) si elle s'en rapproche.
    """
    after = _without_empty_twins(after)
    served = {(e.name, e.year): e for e in before}
    found = {(e.name, e.year): e for e in after}
    if len(served) != len(before) or len(found) != len(after) or not served.keys() <= found.keys():
        return None

    people = {name for name, _ in served}
    kept, sure, unsure = [], 0, 0
    for key, new in found.items():
        old = served.get(key)
        if old and all(getattr(old, c) == getattr(new, c) for c in _COMPENSATION_COLUMNS):
            kept.append(old)
            continue
        if old is None:
            if key[0] in people and _proven_row(new, grids):
                kept.append(new)
            continue
        if _on_total(old, _COMPENSATION_COLUMNS) or any(
                getattr(old, c) not in (None, getattr(new, c))
                for c in _COMPENSATION_COLUMNS if c != "stock_awards"):
            return None
        if _proven_row(new, grids):
            sure += 1
        elif old.total is not None and abs(_missing(new)) < _missing(old):
            unsure += 1
        else:
            return None
        kept.append(new)
    return kept if sure and unsure * 3 <= sure else None


def read_whole_awards(extractor: Any) -> None:
    """D203-8 : deux colonnes d'actions, une seule servie comme si c'était le tout.

    UEIC servait 66 085 $ d'actions pour 119 420 + 66 085. D208 les réunit déjà, mais ne
    garde que les tableaux où CHAQUE ligne tombe sur son total : une addition fausse de
    l'émetteur, ou une colonne qu'on ne range pas, et le morceau restait. Rejoué avec toute
    la chaîne quand une ligne servie ne tombe pas sur son total
    (`docs/phase0/actions-partielles.md`). Posé en DERNIER des lectures de dirigeants.
    """
    if getattr(extractor, "_reads_whole_awards", False):
        return
    extract_grid = extractor._extract_table_grid
    extract = extractor.extract_summary_compensation
    reading = threading.local()

    def extract_table_grid(table: Any) -> list[list[str]]:
        grid = extract_grid(table)
        if getattr(reading, "grids", None) is None:
            return grid
        whole = _with_whole_awards(grid, extractor._classify_sct_column, extractor._parse_comp_dollar)
        reading.several = reading.several or whole is not None
        if not reading.merging:
            return grid
        reading.grids.append(grid)
        return whole or grid

    def extract_summary_compensation(tree: Any) -> Any:
        if tree is None:
            return extract(tree)
        reading.grids, reading.several, reading.merging = [], False, False
        try:
            entries = extract(tree)
            if not entries or not reading.several or all(
                    _on_total(e, _COMPENSATION_COLUMNS) for e in entries):
                return entries
            reading.merging = True
            found = extract(tree) or []
            grids = reading.grids
        finally:
            reading.grids = None
        return _with_completed_awards(entries, found, grids) or entries

    extractor._extract_table_grid = extract_table_grid
    extractor.extract_summary_compensation = extract_summary_compensation
    extractor._reads_whole_awards = True


# D203-9 : les deux données qu'un émetteur détaille en sous-colonnes, et l'intitulé qui les réunit.
_GROUPED_TITLES = {"stock_awards": "Stock Awards ($)",
                   "non_equity_incentive": "Non-Equity Incentive Plan Compensation ($)"}
_SHARE_WORD = re.compile(
    r"awards?(?![a-z])|\b[rpd]s[ua]s?\b|stock|shares?|units?"
    r"|^(?:performance|time|service)[\s-]*(?:based|vested|vesting)?$", re.I)  # VNOM « Time Vested »


def _only_subtitles(row: list[str], above: list[str], start: int, classify: Any) -> bool:
    """ROL et WS : la ligne ne porte que les sous-titres, les cases fusionnées au-dessus manquent."""
    cells = [i for i, c in enumerate(row) if c.strip()]
    return (bool(cells) and cells[0] <= 1 < start and len(row) < len(above)
            and not any(classify(c) in ("name", "year", "salary") for c in row))


def _grouped_columns(grid: list[list[str]], first: int, top: int, start: int, classify: Any) -> list[int]:
    """Les colonnes que coiffe la case `start` de la ligne `top` ; moins de deux, rien à réunir.

    Le groupe va jusqu'à l'intitulé suivant de sa ligne, ou jusqu'à une colonne d'une autre
    donnée (CW, « Option Awards »). Sans intitulé suivant (MC), chaque sous-titre doit parler
    d'actions : la somme tomberait aussi juste avec une colonne étrangère au groupe.
    """
    end = next((i for i in range(start + 1, len(grid[top])) if grid[top][i].strip()), None)
    group = classify(grid[top][start])
    titles: dict[int, str] = {}
    for row in grid[top + 1:first]:
        cells = {i: _flat_cell(c) for i, c in enumerate(row) if _flat_cell(c)}
        if _only_subtitles(row, grid[top], start, classify):
            cells = {i - min(cells) + start: c for i, c in cells.items()}
            if end is None or max(cells) >= end:
                return []  # deux groupes sur la même ligne : on ne sait pas où passe la limite
        for i, title in cells.items():
            if start <= i < (end or len(row)):
                titles[i] = f"{titles.get(i, '')} {title}".strip()
    columns = []
    for i, title in sorted(titles.items()):
        bare = _TITLE_NOTES.sub("", title)
        other = classify(bare) not in (None, group) and not (
            group == "non_equity_incentive" and classify(bare) == "bonus")  # WS « Annual Incentive Bonus »
        if (other or not re.search(r"[A-Za-z]{2}", bare) or re.search(r"\boptions?\b|\bsars?\b", bare, re.I)
                or (end is None or group is None) and not _SHARE_WORD.search(bare)):
            break
        columns.append(i)
    return columns if columns and columns[0] == start else []


def _with_grouped_columns(grid: list[list[str]], classify: Any, parse: Any) -> list[list[str]] | None:
    """La grille dont chaque groupe de sous-colonnes tient en une, ou `None` s'il n'y en a pas."""
    first = next((i for i, row in enumerate(grid[:MAX_HEADER_ROWS + 1])
                  if _amount_cells(row) and any(map(_is_bare_year, row))), 0)
    titled, groups = [list(row) for row in grid], []
    for top, row in enumerate(grid[:first]):
        for start, cell in enumerate(row):
            group = classify(cell)
            if group not in _GROUPED_TITLES and not _UNSETTLED_TITLE.fullmatch(
                    _TITLE_NOTES.sub("", _flat_cell(cell)).strip()):
                continue
            columns = _grouped_columns(grid, first, top, start, classify)
            if len(columns) < 2:
                continue
            for line in range(top, first):
                if line > top and _only_subtitles(grid[line], row, start, classify):
                    titled[line] = []
                for i in columns:
                    if i < len(titled[line]):
                        titled[line][i] = ""
            # ROL « Equity Awards » : RSA et PSU, les sous-titres disent que ce sont des actions.
            titled[top][start] = _GROUPED_TITLES[group or "stock_awards"]
            groups.append((columns, titled[top][start]))
    laid = _stacked_grid(titled, False) if groups else None
    if laid:  # MC « CashBonus($) », WS « DiscretionaryBonus »
        laid[0] = [re.sub(r"(?<=[a-z])(?=Bonus)", " ", c) for c in laid[0]]
    for columns, title in groups if laid else ():
        laid = _merged_awards(laid[0], laid[1:], columns, None, parse, title, own_year=True)
    return laid


def _page_of(tree: Any, grid: list[list[str]], name: str = "Summary Compensation Table") -> Any:
    """Une page qui ne porte que ce tableau, sous son titre : toute la chaîne le lit, vite."""
    page, title, table = (tree.makeelement(tag) for tag in ("body", "p", "table"))
    title.text = name
    page.extend([title, table])
    for row in grid:
        line = tree.makeelement("tr")
        table.append(line)
        for cell in row:
            line.append(tree.makeelement("td"))
            line[-1].text = cell
    return page


def _completes_groups(before: list, after: list) -> bool:
    """Aucune ligne perdue ; seules les données réunies changent, là où la ligne tombait à côté."""
    found = {(e.name, e.year): e for e in after}
    return all(
        (new := found.get((old.name, old.year))) is not None and all(
            getattr(old, c) in (None, getattr(new, c))
            or c in _GROUPED_TITLES and not _on_total(old, _COMPENSATION_COLUMNS)
            for c in _COMPENSATION_COLUMNS)
        for old in before)


def read_grouped_columns(extractor: Any) -> None:
    """D203-9 : des sous-colonnes sous un intitulé commun ne vident plus le tableau.

    FANG coiffe « Performance-based » et « Time Vested » d'un « Stock Awards » : les
    sous-titres ne sont pas reconnus, aucune ligne ne tombait sur son total et rien n'était
    servi. Leur somme est servie sous l'intitulé publié. Ne joue que quand une ligne
    manque ou tombe à côté de son total, sur la grille seule (rejouer toute la chaîne doublerait
    les 9 s de FANG), et le tableau est servi entier ou pas du tout
    (`docs/phase0/sous-titres-communs.md`). Posé en DERNIER des lectures de dirigeants.
    """
    if getattr(extractor, "_reads_grouped_columns", False):
        return
    extract = extractor.extract_summary_compensation

    def extract_summary_compensation(tree: Any) -> Any:
        entries = extract(tree)
        # Les mesures rejouent des grilles gelées sans page : rien à chercher.
        if not hasattr(tree, "iter") or entries and all(
                _on_total(e, _COMPENSATION_COLUMNS) for e in entries
                if any(getattr(e, c) is not None for c in _COMPENSATION_COLUMNS)
        ) and not unread_pay_rows([vars(e) for e in entries], extractor, tree):
            return entries
        # Le tableau qu'edgartools lit d'abord : chez FOXF, son titre n'est pas dans un passage-titre.
        read = extractor._find_section_table(
            tree, ["summary compensation table"], [], extractor._score_sct_table)
        tried: list = []
        for raw in itertools.chain([] if read is None else [extractor._extract_table_grid(read)],
                                   _titled_grids(extractor, tree, False, loose=True)):
            grid = _with_grouped_columns(raw, extractor._classify_sct_column, extractor._parse_comp_dollar)
            if grid is None or grid in tried:
                continue
            tried.append(grid)
            found = _without_empty_twins(extract(_page_of(tree, grid)) or [])
            if found and _proven_table(found, [grid]) and _completes_groups(entries or [], found):
                return found
        return entries

    extractor.extract_summary_compensation = extract_summary_compensation
    extractor._reads_grouped_columns = True


# D208-3 : l'intitulé ENTIER qui ne laisse pas de doute sur la donnée, et celui du règlement.
_PLAIN_TITLES = tuple((title, re.compile(words, re.I)) for title, words in (
    ("Salary ($)", r"cash\s*salary"),  # EPD
    ("Bonus ($)", r"bonuses|bonus\s*payments?"),  # ORN, ALG
    ("Stock Awards ($)", r"(?:rs|ps)us?\s*(?:and|&|/)\s*(?:rs|ps)us?\s*awards?"  # ORMP
                         r"|ltip\s*share\s*awards?"  # CSR
                         r"|(?:long-?\s*term\s*)?restricted\s*(?:share\s*|stock\s*)?units?"),  # KRP
    ("Option Awards ($)", r"(?:stock\s*)?options?(?:\s*/\s*warrants?)?(?:\s*awards?)?"),  # LMND, TOMZ
    ("Non-Equity Incentive Plan Compensation ($)", r"stip\s*(?:incentive\s*)?cash\s*compensation"),  # CSR
    ("Nonqualified Deferred Compensation Earnings ($)",
     r"non-?\s*qualified\s*deferred\s*compensation(?:\s*earnings)?"),  # LCNB
    ("All Other Compensation ($)", r"(?:employee\s*)?benefits|all\s*other"),  # NRXS
))


def _with_plain_titles(grid: list[list[str]], classify: Any) -> tuple[list[list[str]], list[str]] | None:
    """La grille aux intitulés du règlement, et les données retrouvées ; `None` s'il n'y en a pas.

    Une donnée qui a déjà sa colonne n'est pas touchée : IMUX publie ses droits à la
    plus-value à côté de ses options, les réunir changerait un montant servi.
    """
    laid = _stacked_grid(grid, False) or grid
    header = list(laid[0])
    taken = {classify(c) for c in header if c.strip()}
    found: dict[str, int] = {}
    for title, words in _PLAIN_TITLES:
        columns = [i for i, c in enumerate(header)
                   if words.fullmatch(_TITLE_NOTES.sub("", _flat_cell(c)).strip())]
        if len(columns) == 1 and classify(title) not in taken:
            found[classify(title)] = columns[0]
            header[columns[0]] = title
    return ([header, *laid[1:]], list(found)) if found else None


def _with_filled_columns(before: list, after: list, columns: list[str],
                         grids: list[list[list[str]]]) -> list | None:
    """Les lignes servies dont les cases VIDES de ces colonnes sont remplies, prouvées ; ou `None`."""
    found = {(e.name, e.year): e for e in after}
    served = {(e.name, e.year) for e in before}
    if len(found) != len(after) or len(served) != len(before) or any(
            key not in served and any(getattr(e, c) for c in columns) for key, e in found.items()):
        return None  # un montant de cette colonne resterait tu
    filled, sure, unsure = [], 0, 0
    for old in before:
        read = found.get((old.name, old.year))
        gains = {c: getattr(read, c) for c in columns
                 if read and read.total == old.total and getattr(old, c) is None and getattr(read, c)}
        new = replace(old, **gains)
        if gains and _proven_row(new, grids):
            sure += 1
        elif gains and abs(_missing(new)) < _missing(old):
            unsure += 1
        elif gains:
            return None
        filled.append(new)
    return filled if sure and unsure * 3 <= sure else None


def read_plain_titles(extractor: Any) -> None:
    """D208-3 : une colonne à l'intitulé explicite n'est plus laissée vide.

    EPD publie « Cash Salary », LMND « Options » : le tableau était servi sans cette
    colonne, et rien ne le disait. Relu sur la grille seule quand une ligne servie est SOUS
    son total ; seules des cases vides se remplissent
    (`docs/phase0/intitules-explicites.md`). Posé en DERNIER des lectures de dirigeants.
    """
    if getattr(extractor, "_reads_plain_titles", False):
        return
    extract = extractor.extract_summary_compensation

    def extract_summary_compensation(tree: Any) -> Any:
        entries = extract(tree)
        # Les mesures rejouent des grilles gelées sans page : rien à chercher.
        if not hasattr(tree, "iter") or not any(_missing(e) > 2 for e in entries or []):
            return entries
        totals = {f"{e.total:,}" for e in entries if e.total}
        for raw in _titled_grids(extractor, tree, False, loose=True):
            if not any(_amount_cells(row) & totals for row in raw):
                continue
            titled = _with_plain_titles(raw, extractor._classify_sct_column)
            if titled is None:
                continue
            grid, columns = titled
            filled = _with_filled_columns(entries, extract(_page_of(tree, grid)) or [], columns, [grid])
            if filled:
                return filled
        return entries

    extractor.extract_summary_compensation = extract_summary_compensation
    extractor._reads_plain_titles = True


# D210 : l'intitulé que le règlement impose (« Fees Earned or Paid in Cash »), au mot près.
_FEES_TITLE = re.compile(r"fees?\s*(?:earned|paid)", re.I)
_LONE_FEE = re.compile(r"\bfee\b", re.I)  # KRMN « Fee Earned in Cash »
_LONE_OTHER = re.compile(r"other\W*(?:\(\$\)\W*)?(?:\(\w{1,2}\))?", re.I)  # BIRD, PHIO
_WHOLE_AMOUNT = re.compile(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d)?")


def _cell_in_dollars(cell: str) -> str:
    """« 115.0 », publié en milliers, devient « 115,000 » ; tout autre texte reste tel quel."""
    bare = cell.replace("$", "").strip()
    return f"{round(float(bare.replace(',', '')) * 1000):,}" if _WHOLE_AMOUNT.fullmatch(bare) else cell


def _director_grid(raw: list[list[str]]) -> tuple[list[list[str]] | None, int]:
    """La grille d'un tableau d'administrateurs, en dollars, et l'unité publiée ; ou `None`."""
    raw = [row for row in raw if any(map(_flat_cell, row))]  # KO : deux lignes vides en tête
    head = " ".join(c for row in raw[:MAX_HEADER_ROWS] for c in row)
    if not re.search(r"\bfees?", head, re.I):
        return None, 1
    unit = 1000 if _IN_THOUSANDS.search(head) else 1
    raw = [[_LONE_FEE.sub("Fees", c) for c in row] for row in raw]
    if unit > 1:
        raw = [[_cell_in_dollars(c) for c in row] for row in raw]
    grid = _stacked_grid(raw, True)
    if grid is None or not any(map(_FEES_TITLE.search, grid[0])):
        return None, 1
    header = ["All Other Compensation" if _LONE_OTHER.fullmatch(c.strip()) else c for c in grid[0]]
    return [header, *grid[1:]], unit


# D210-2 (`docs/phase0/administrateurs-restants.md`).
_PEOPLE_TITLE = re.compile(r"name|director|trustee", re.I)
_FEE_WORD = re.compile(r"fees?(?:(?![a-z])|\s*(?:earned|paid))|retainer", re.I)  # FDX « FEESEARNEDOR »
_SHARES_AND_UNITS = re.compile(r"(?:common\s*)?(?:share|stock)s?\s*and\s*units?\s*awards?", re.I)  # KRG
_COMMON_STOCK = re.compile(r"common\s*(?:stock|shares?)", re.I)  # MSEX
_PAID_IN_STOCK = re.compile(r"paid\s*in\s*(?:\w+\s*)?(?:stock|shares)", re.I)
# KRMN « David Stinnett, Chairman », CGBD « Linda Pace, Director », IMAX « (Board Chair) ».
# D210-4 : `NRT` colle la fonction par un TIRET ENTOURÉ D'ESPACES — « Ahron H. Haspel -
# Trustee, Audit Committee Chairperson » — et la fonction peut continuer après une virgule.
# Les espaces sont exigés : sans elles, « Gabai-Pinsky » et « Bousquet-Chavanne » (IPAR)
# perdraient leur seconde moitié.
_ROLE_AFTER_NAME = re.compile(
    r"(?:,\s*|\s*\(|\s+[-–—]\s+)(?:(?:lead|board|independent|managing)\s+)*"
    r"(?:chair(?:man|woman|person)?|director|trustee)(?:[,\s][^()]*)?\)?$",
    re.I,
)
# NESR compte au total des honoraires auxquels l'administrateur a renoncé : pas une paie.
_WAIVED = re.compile(r"\b(?:waived|for(?:e)?gone|declined)\b", re.I)
_GENERAL = re.compile(r"General (?=[A-Z][a-z]+ [A-Z]\. [A-Z])")  # ACM : un grade
# Sans intitulé au-dessus des noms, un barème passerait pour une personne.
_NOT_A_PERSON = re.compile(
    r"\b(?:annual|board|cash|committees?|equity|fees?|fund|inc|llc|meetings?|members?|"
    r"retainers?|stock|trust)\b", re.I)


def _spanned_rows(table: Any) -> list[list[tuple[int, int, str]]]:
    """Les cellules écrites de chaque ligne : colonne de départ, largeur, texte.

    edgartools ignore `rowspan` : chez PG, « Stock Awards » glissait de la onzième
    colonne à la septième.
    """
    rows, busy = [], {}
    for tr in table.iter("tr"):
        row, column = [], 0
        for cell in tr:
            if cell.tag not in ("td", "th"):
                continue
            while busy.get(column):
                column += 1
            width, height = (int(v) if (v := cell.get(k, "1")).isdigit() and 0 < int(v) < 1000 else 1
                             for k in ("colspan", "rowspan"))
            if text := _flat_cell(cell.text_content() or ""):
                row.append((column, width, text))
            for i in range(column, column + width):
                busy[i] = height
            column += width
        busy = {i: left - 1 for i, left in busy.items() if left > 1}
        if row:
            texts = _with_typed_commas([text for _, _, text in row])
            rows.append([(c, w, text) for (c, w, _), text in zip(row, texts)])
    return rows


def _column_titles(header: list[list[tuple[int, int, str]]]) -> dict[int, str]:
    """L'intitulé entier de chaque colonne, celui du groupe qui la coiffe compris."""
    titles: dict[int, list[str]] = {}
    for start in sorted({c for row in header for c, _, _ in row}):
        own = max(i for i, row in enumerate(header) if any(c == start for c, _, _ in row))
        width = next(w for c, w, _ in header[own] if c == start)
        if any(start < c < start + width for row in header[own + 1:] for c, _, _ in row):
            continue  # un groupe, pas une colonne
        titles[start] = [text for i, row in enumerate(header) for c, w, text in row
                         if c == start or i < own and c < start < c + w]
    return {start: " ".join(parts) for start, parts in titles.items()}


def _is_paid_row(row: list[tuple[int, int, str]]) -> bool:
    cells = [_CELL_NOTES.sub("", text.replace("$", "")).strip() for _, _, text in row]
    return (any(map(_GROUPED_AMOUNT.fullmatch, cells))
            or sum(bool(_AMOUNT.fullmatch(c)) and not _BARE_YEAR.fullmatch(c) for c in cells) > 1)


def _grouped_director_grid(
    table: Any, classify: Any, parse: Any
) -> tuple[list[list[str]] | None, int]:
    """La grille d'un tableau dont les noms ou les honoraires ne sont pas intitulés seuls.

    BRT n'écrit rien au-dessus des noms. PG, PPG et RMNI publient les honoraires en
    plusieurs colonnes : leur total publié est lu, sinon leur somme.
    """
    rows = _spanned_rows(table)
    first = next((i for i, row in enumerate(rows) if _is_paid_row(row)), 0)
    header = [row for row in rows[:first]
              if not (len(row) == 1 and re.search("compensation", row[0][2], re.I))]
    words = " ".join(text for row in header for _, _, text in row)
    if (not header or not _FEE_WORD.search(words) or _WAIVED.search(words)
            or re.search("salary", words, re.I)):
        return None, 1
    unit = 1000 if _IN_THOUSANDS.search(words) else 1
    titles = _column_titles(header)
    titles = dict(zip(titles, _with_one_people_column(list(titles.values()))))
    name = next((c for c, _, text in rows[first] if re.search(r"[A-Za-z]{2}", text)), None)
    if name is None or not _PEOPLE_TITLE.search(titles.get(name, "name")):
        return None, 1
    amounts = {c: t for c, t in titles.items() if c > name}
    totals = [c for c, t in amounts.items() if classify(t) == "total"]
    total = next((c for c in totals if not _FEE_WORD.search(amounts[c])), totals[-1] if totals else None)
    if total is None:
        return None, 1
    amounts = {c: t for c, t in amounts.items() if c < total}  # au-delà : d'autres comptes
    # CRH écrit l'unité dans l'intitulé : « Share Awards (i) $’000 ».
    plain = {c: _TITLE_NOTES.sub("", _IN_THOUSANDS.sub("", t)).strip() for c, t in amounts.items()}
    counted = {list(amounts)[i] for i in _counted_columns(list(amounts.values()), classify)}
    stock = [c for c, t in amounts.items() if c not in counted and (
        _PAID_IN_STOCK.search(t) or classify(t) == "stock_awards"
        or _STOCK_TITLE.fullmatch(plain[c]) or _SHARES_AND_UNITS.fullmatch(plain[c])
        or _COMMON_STOCK.fullmatch(plain[c]))]
    fees = [c for c, t in amounts.items() if c not in counted and c not in stock and _FEE_WORD.search(t)]
    subtotal = [c for c in fees if re.search(r"\btotal", amounts[c], re.I)]
    if not fees or len(subtotal) > 1:
        return None, 1
    size = max(c + w for row in rows for c, w, _ in row)
    grid = [[""] * size for _ in range(len(rows) - first + 1)]
    for c, title in amounts.items():
        grid[0][c] = "All Other Compensation" if _LONE_OTHER.fullmatch(title) else title
    grid[0][name], grid[0][total] = "Name", "Total ($)"
    starts = sorted((name, *amounts, total))
    for line, row in zip(grid[1:], rows[first:]):
        for c, _, text in row:
            bare = _CELL_NOTES.sub("", text).strip()
            if _AMOUNT.fullmatch(bare.replace("$", "").strip()):
                # VIRT : le montant est deux cases à droite du début de son intitulé.
                own = max((i for i in starts if i <= c), default=c)
                line[c if line[own] else own] = _cell_in_dollars(bare) if unit > 1 else bare
            elif bare and bare != "$":
                line[c] = text
    for columns, title, whole in (
            (fees, "Fees Earned or Paid in Cash ($)", subtotal[0] if subtotal else None),
            (stock, "Stock Awards ($)", None)):
        if columns:
            grid = _merged_awards(grid[0], grid[1:], columns, whole, parse, title)
    # Après le total, des actions détenues ou un autre fonds : rien à lire.
    after = min((c for c in titles if c > total), default=size)
    return [row[:after] for row in grid], unit


def _person_name(name: str) -> str:
    for pattern in (_NOTE_AFTER_NAME, _ROLE_AFTER_NAME, _GENERAL, _NOTE_AFTER_NAME):
        name = pattern.sub("", name).strip()
    return name


def _without_note_calls(rows: list[list[str]]) -> list[list[str]]:
    """Les lignes, nom débarrassé de ses appels de note.

    D210-3 : deux notes derrière un nom — `RHEP` « C. Christian Winkle (1) (4) » —
    et edgartools laisse tomber la LIGNE ENTIÈRE, six payées pour sept publiées,
    donc tableau refusé. Le nom servi ne change pas : `read` retirait déjà la note
    en sortie (critère C8).
    """
    return [[_CELL_NOTES.sub("", c).strip() if re.search(r"[A-Za-z]{2}", c) else c
             for c in row] for row in rows]


# D210-4 : un nom de famille SEUL est une personne — `SYF` « Aguirre », `SR` « Borer »,
# `IPAR` « Kappauf ». La garde exigeait deux mots parce qu'un INTITULÉ n'en porte qu'un.
# Mesuré sur les cinq panels : sept tableaux portent un nom d'un seul mot, et ils se
# séparent en deux familles — trois vrais noms de famille, et quatre DÉBRIS de lecture
# (« $ », « $— », la chaîne vide chez `PG`, `RMNI`, `GECC`, `THO`). Lever la garde en bloc
# ferait entrer les quatre, et `PG` comme `RMNI` sont déjà servis par un AUTRE candidat,
# retenu APRÈS le refus de celui-là. Le critère sépare les deux familles : un mot
# capitalisé qui porte une minuscule, et qui n'est ni un total, ni une moyenne.
_LONE_SURNAME = re.compile(r"[A-ZÀ-Þ][\w’\'.-]*[a-zà-ÿ][\w’\'.-]*")
_NOT_A_SURNAME = re.compile(
    r"(?:sub|sous[- ]?)?totals?|average|median|aggregate|non-?employees?", re.I)


def _is_person_name(name: str) -> bool:
    """Deux mots, ou un nom de famille seul (D210-4)."""
    if len(name.split()) > 1:
        return True
    return bool(_LONE_SURNAME.fullmatch(name)) and not _NOT_A_SURNAME.fullmatch(name)


def _whole_director_table(entries: list, grid: list[list[str]]) -> bool:
    """Chaque ligne payée est servie, retombe sur son total, et porte un nom de personne."""
    paid = [e for e in entries if any(getattr(e, c) is not None for c in _DIRECTOR_COLUMNS)]
    if not paid or not all(
        _on_total(e, _DIRECTOR_COLUMNS) and _is_person_name(e.name)
        and not _TITLE_LINE.match(e.name) and not _FUNCTION_WORD.search(e.name) for e in paid
    ):
        return False
    published = [
        row for row in grid[1:]
        if sum(bool(_amount_cells([c])) for c in row) > 1
        and re.search(r"[A-Za-z]{2}", first := next(c for c in row if c.strip()))
        and not first.strip().lower().startswith("total")
    ]
    return len(published) <= len(paid)


def read_director_tables(extractor: Any) -> None:
    """D210 : le tableau des administrateurs est reconnu à son en-tête, plus à son titre.

    edgartools cherche « director compensation » devant le tableau. WU l'écrit
    DEDANS, ON et CTAS « Compensation of Directors », SEVN « Trustee Compensation » :
    aucun n'était servi. Ne joue que quand toutes les autres lectures ne rendent
    RIEN, et le tableau est servi entier ou pas du tout
    (`docs/phase0/administrateurs-sans-titre.md`). Posé en DERNIER.

    D210-2 : sinon, chaque tableau est relu en groupes de colonnes. BRT, CXW et TKO
    n'intitulent pas la colonne des noms, PG étale ses honoraires sur trois colonnes.
    """
    if getattr(extractor, "_reads_director_tables", False):
        return
    find, extract_grid = extractor._find_section_table, extractor._extract_table_grid
    extract = extractor.extract_director_compensation
    reading = threading.local()

    def find_section_table(*args: Any, **kwargs: Any) -> Any:
        return True if getattr(reading, "grid", None) else find(*args, **kwargs)

    def extract_table_grid(table: Any) -> list[list[str]]:
        return getattr(reading, "grid", None) or extract_grid(table)

    def read(tree: Any, grid: list[list[str]], grouped: bool) -> list:
        reading.grid = [grid[0], *_without_note_calls(grid[1:])] if grid else grid
        try:
            # Un arbre vide : la grille est donnée, rien d'autre n'est à chercher.
            found = extract(tree.makeelement("html")) or []
        finally:
            reading.grid = None
        names = [_NOTE_AFTER_NAME.sub("", _LEADERS.sub("", _flat_cell(e.name))).strip()
                 for e in found]
        return [replace(e, name=_person_name(n) if grouped else n) for e, n in zip(found, names)]

    def extract_director_compensation(tree: Any) -> Any:
        entries = extract(tree)
        if entries and any(not re.search("[A-Za-z]{2}", e.name) for e in entries):
            # D210-5 : METC et CCFN n'écrivent pas « Name » au-dessus des noms, et servaient
            # « $112,500 » pour nom d'administrateur.
            entries = [e for e in entries if re.search("[A-Za-z]{2}", e.name)]
        if entries or tree is None:
            return entries
        tables = [(table, extract_grid(table)) for table in tree.iter("table")]
        for grouped, (table, raw) in itertools.product((False, True), tables):
            grid, unit = _grouped_director_grid(
                table, extractor._classify_dir_comp_column, extractor._parse_comp_dollar
            ) if grouped else _director_grid(raw)
            if grid is None:
                continue
            found = read(tree, grid, grouped)
            if grouped and (len({e.name for e in found}) < len(found)
                            or any(_NOT_A_PERSON.search(e.name) for e in found)):
                continue
            whole = _whole_director_table(found, grid)
            # KSS « Equity Awards » : le tableau est entier avec elles, et D208-2 les
            # servira à part, sans trancher entre actions et options.
            if grouped and found and not whole and (settled := _with_unsettled_titles(
                    grid, extractor._classify_dir_comp_column, extractor._parse_comp_dollar)):
                tied = read(tree, settled[0], True)
                whole = ([(e.name, e.total) for e in found] == [(e.name, e.total) for e in tied]
                         and _whole_director_table(tied, grid))
            if whole:
                # L'unité publiée est rendue telle quelle : D200 la reconnaît et convertit.
                return found if unit == 1 else [
                    replace(e, **{c: v / unit for c in _DIRECTOR_COLUMNS
                                  if (v := getattr(e, c)) is not None}) for e in found]
        return entries

    extractor._find_section_table = find_section_table
    extractor._extract_table_grid = extract_table_grid
    extractor.extract_director_compensation = extract_director_compensation
    # D210-3 : les motifs du fournisseur s'écrivent `nonqualified\s*deferred` et
    # `\btotal\b`. Ni l'un ni l'autre ne voit sa variante : `BCTF` écrit
    # « Non-qualified » avec un tiret, `LUCD` écrit « Totals » — et sans colonne de
    # total la grille n'est pas bâtie du tout.
    extractor._DIR_COMP_COLUMN_PATTERNS.append(
        ("pension_change", re.compile(r"non[-\s]qualified\s*deferred", re.I)))
    extractor._DIR_COMP_COLUMN_PATTERNS.append(
        ("total", re.compile(r"^\s*totals(?:\s*\(\$\)|\s*\$|\s*\(\w{1,2}\))*\s*$", re.I)))
    # D210-4 : `VENU` intitule « Option or Warrant Awards » ; `option\s*award` exige les
    # deux mots collés, donc la colonne n'est pas lue et aucune ligne ne tombe sur son total.
    extractor._DIR_COMP_COLUMN_PATTERNS.append(
        ("option_awards", re.compile(r"options?\s+or\s+\w+s?\s+awards?", re.I)))
    extractor._reads_director_tables = True


def _corrects_directors(before: list, after: list) -> bool:
    """La relecture est-elle meilleure ? Chaque ligne qu'elle change retombe sur son total."""
    if before:
        # CHRW ne servait aucun total ; un total servi, lui, ne change jamais.
        return (after != before and [e.name for e in after] == [e.name for e in before]
                and all(old.total in (None, new.total) and (
                    new == old or _on_total(new, _DIRECTOR_COLUMNS))
                        for old, new in zip(before, after)))
    paid = [e for e in after if any(getattr(e, c) is not None for c in _DIRECTOR_COLUMNS)]
    # AIM : « Chairman of the Board » est la seconde ligne de W. Mitchell, pas une personne.
    return bool(paid) and len({e.name for e in paid}) == len(paid) and all(
        _on_total(e, _DIRECTOR_COLUMNS) and _is_person_name(e.name)
        and not _TITLE_LINE.match(e.name) and not _FUNCTION_WORD.search(e.name) for e in paid)


def read_security_counts(extractor: Any) -> None:
    """D210-5 : un nombre de titres n'est plus servi comme la paie d'un administrateur.

    edgartools garde la dernière colonne d'un même intitulé : ATOS servait 41 055 options
    détenues pour 107 563 $ d'options reçues. Il prend aussi toute colonne qui dit
    « director » pour celle des noms : DXYN servait « 5,520 » pour nom. Ne joue que quand
    rien n'est servi ou qu'une ligne ne tombe pas sur son total : lue partout, la règle
    ôtait ses honoraires à ARR (`docs/phase0/nombre-de-titres.md`). Posé après D210.
    """
    if getattr(extractor, "_reads_security_counts", False):
        return
    build, extract = extractor._build_column_map, extractor.extract_director_compensation
    reading = threading.local()

    def build_column_map(headers: list[str], data_rows: list[list[str]], classifier: Any,
                         *args: Any, **kwargs: Any) -> dict[str, int]:
        if getattr(reading, "on", False):
            counted = _counted_columns(headers, classifier)
            headers = _with_one_people_column(
                ["" if i in counted else h for i, h in enumerate(headers)])
        return build(headers, data_rows, classifier, *args, **kwargs)

    def extract_director_compensation(tree: Any) -> Any:
        entries = extract(tree)
        if tree is None or entries and all(_on_total(e, _DIRECTOR_COLUMNS) for e in entries):
            return entries
        reading.on = True
        try:
            found = extract(tree)
        finally:
            reading.on = False
        return found if found and _corrects_directors(entries or [], found) else entries

    extractor._build_column_map = build_column_map
    extractor.extract_director_compensation = extract_director_compensation
    extractor._reads_security_counts = True


_IN_SHARES = re.compile(r"stock|shares?\b|\bunits?\b|\b[rd]sus?\b", re.I)
_WAIVED = re.compile(r"\b(?:waived|for(?:e)?gone|declined)\b", re.I)


def _with_whole_fees(headers: list[str], rows: list[list[str]], classify: Any,
                     parse: Any) -> tuple[list[str], list[list[str]]] | None:
    """Les jetons réunis en une colonne, ceux payés en actions avec les actions ; ou `None`.

    « Paid in Cash or Stock » (CUZ) ne tranche pas, et des jetons auxquels l'administrateur
    renonce (NESR) ne sont pas une paie : rien n'est réuni. « Cash Fees Elected to be Paid in
    Stock » (CVS), lui, dit des actions.
    """
    if any(map(_WAIVED.search, headers)):
        return None
    cash, stock = [], []
    below = " ".join(rows[0]) if rows and not _amount_cells(rows[0]) else ""
    for i, title in enumerate(headers):
        if classify(title) != "fees_earned":
            continue
        bare = _flat_cell(title).lower()
        if "equity" in bare:  # GTE : « Equity Retainer », et « Stock Awards » dessous
            bare = f"{bare} {below}"
        shares = _IN_SHARES.search(bare)
        if "equity" in bare and not shares or shares and re.search(r"in\s*cash", bare):
            return None
        (stock if shares else cash).append(i)
    if len(cash) < 2 and not stock:
        return None
    if len(cash) > 1:
        headers, *rows = _merged_awards(
            headers, rows, cash, None, parse, "Fees Earned or Paid in Cash ($)")
    if stock:
        stock += [i for i, c in enumerate(headers) if classify(c) == "stock_awards"]
        headers, *rows = _merged_awards(headers, rows, sorted(stock), None, parse)
    return headers, rows


def read_whole_fees(extractor: Any) -> None:
    """D208-5 : deux colonnes de jetons, une seule servie comme si c'était le tout.

    edgartools garde la dernière. Citigroup ne servait aucun jeton (la dernière colonne,
    « Other Fees », est vide), WTBA ceux de sa filiale seule, et JBHT 201 465 $ d'actions à la
    place de 108 500 $ en numéraire. Relu quand le tableau a cette forme, et gardé si chaque
    ligne changée tombe sur son total (`docs/phase0/jetons-plusieurs-colonnes.md`). Posé
    après D210-5.
    """
    if getattr(extractor, "_reads_whole_fees", False):
        return
    split_header, extract = extractor._split_header_data, extractor.extract_director_compensation
    reading = threading.local()

    def split_header_data(*args: Any, **kwargs: Any) -> Any:
        headers, rows = split_header(*args, **kwargs)
        if getattr(reading, "merging", None) is None or not rows:
            return headers, rows
        whole = _with_whole_fees(
            headers, rows, extractor._classify_dir_comp_column, extractor._parse_comp_dollar)
        reading.several = reading.several or whole is not None
        return whole if whole and reading.merging else (headers, rows)

    def extract_director_compensation(tree: Any) -> Any:
        if tree is None:
            return extract(tree)
        reading.merging, reading.several = False, False
        try:
            entries = extract(tree)
            if not reading.several:
                return entries
            reading.merging = True
            found = extract(tree)
        finally:
            reading.merging = None
        return found if found and _corrects_directors(entries or [], found) else entries

    extractor._split_header_data = split_header_data
    extractor.extract_director_compensation = extract_director_compensation
    extractor._reads_whole_fees = True


def read_boards_under_total(extractor: Any) -> None:
    """D210-6 : un tableau servi sous ses totaux est relu par groupes de colonnes.

    SCHW ne servait aucun jeton : « Fees Earned or Paid in Cash » coiffe deux colonnes. La
    lecture de D210-2 sait le lire, mais ne jouait que quand rien n'était servi. Un total que
    l'émetteur publie faux (PODD) ne change rien : chaque ligne changée doit tomber sur le
    sien (`docs/phase0/administrateurs-sous-total.md`). Posé après D208-5.
    """
    if getattr(extractor, "_reads_boards_under_total", False):
        return
    extract = extractor.extract_director_compensation

    def under(entry: Any) -> bool:
        parts = sum(getattr(entry, c) or 0 for c in _DIRECTOR_COLUMNS if c != "total")
        return entry.total is not None and entry.total - parts > 2

    def extract_director_compensation(tree: Any) -> Any:
        entries = extract(tree)
        # Les mesures rejouent des grilles gelées sans page : rien à chercher.
        if not hasattr(tree, "iter") or not any(map(under, entries or [])):
            return entries
        totals = {f"{e.total:.0f}" for e in entries if e.total}
        for table in tree.iter("table"):
            # Les totaux servis ne changent pas : un tableau qui n'en porte aucun est ailleurs.
            written = "".join(table.itertext()).replace(",", "")
            if not any(t in written for t in totals):
                continue
            grid, unit = _grouped_director_grid(
                table, extractor._classify_dir_comp_column, extractor._parse_comp_dollar)
            if grid is None:
                continue
            found = extract(_page_of(tree, grid, "Director Compensation")) or []
            if unit > 1:  # rendu dans l'unité publiée : D200 la reconnaît et convertit
                found = [replace(e, **{c: v / unit for c in _DIRECTOR_COLUMNS
                                       if (v := getattr(e, c)) is not None}) for e in found]
            if _corrects_directors(entries, found):
                return found
        return entries

    extractor.extract_director_compensation = extract_director_compensation
    extractor._reads_boards_under_total = True


# D210-9 (`docs/phase0/administrateurs-derniers-vides.md`) : des écritures de l'en-tête, ramenées
# à celle du règlement. MRVL, PARR, IVDA, et SLRC, à côté du total de tout le groupe de fonds.
_BOARD_TITLES = (
    (re.compile(r"(?:board|names?\s*of)\s*(?:members?|directors?|trustees?)\W*(?:\(\w{1,2}\))?", re.I), "Name"),
    (re.compile(r"restricted\s*stock\s*or\s*restricted\s*stock\s*units?\s*awards?", re.I), "Stock Awards"),
    (re.compile(r"20\d\d\s*options?\s*awards?", re.I), "Option Awards"),
    (re.compile(r"total\s*compensation\s*from\s*(?:the\s*)?(?:company|corporation|us)\b", re.I), "Total"),
)
_SUPERSCRIPT_NOTE = re.compile(r"(?<=[\d\w])\s*⁽[¹²³⁰⁴-⁹]{1,2}⁾")  # AII « 56,863⁽¹⁾ »
_ROLE_AFTER_BAR = re.compile(r"(?<=[A-Za-z])\s*\|.*$", re.S)  # PTC « Janice Chaffin | Board Chair »
_SURNAME_CASH = re.compile(r"(?!Annual|Board|Total)[A-Z][a-z]+(?: [A-Z]\.)? Cash")  # PETV « Greg Cash »


def _with_rule_titles(row: list[str]) -> list[str]:
    for pattern, title in _BOARD_TITLES:
        row = [pattern.sub(title, _flat_cell(c), count=1) for c in row]
    return row


def _mended_board_grid(raw: list[list[str]], classify: Any, parse: Any) -> tuple[list[list[str]] | None, int]:
    """La grille d'un tableau d'administrateurs, ces écritures rendues lisibles, ou `None`."""
    raw = [[_SUPERSCRIPT_NOTE.sub("", c) for c in row] for row in raw]
    first = next((i for i, row in enumerate(raw) if _amount_cells(row)), 0)
    raw = [*map(_with_rule_titles, raw[:first]), *raw[first:]]
    grid, unit = _director_grid(raw)
    if grid is None or any(map(_WAIVED.search, grid[0])):
        return None, 1
    header, rows = _with_rule_titles(grid[0]), grid[1:]  # PARR : l'intitulé tient sur deux lignes
    name = next((i for i, c in enumerate(header) if c.strip()), 0)
    total = next((i for i, c in enumerate(header) if i > name and classify(c) == "total"), None)
    if total is None or not _PEOPLE_TITLE.search(header[name]):
        return None, 1
    # Après le total, celui d'un groupe de fonds ou des titres détenus : ce n'est pas la paie.
    end = next((i for i, c in enumerate(header) if i > total and c.strip()), None)
    header, rows = header[:end], [row[:end] for row in rows]
    counted = _counted_columns(header, classify)
    if counted:
        nexts = [next((j for j in range(i + 1, len(header)) if header[j].strip()), len(header)) for i in counted]
        dropped = {j for i, stop in zip(counted, nexts) for j in range(i, stop)}
        header, *rows = ([c for i, c in enumerate(row) if i not in dropped] for row in (header, *rows))
    header, rows = _with_whole_fees(header, rows, classify, parse) or (header, rows)
    for i, row in enumerate(rows):
        own = next((j for j, c in enumerate(row) if c.strip()), None)
        if own is not None and re.search(r"[A-Za-z]{2}", row[own]):
            rows[i] = [*row[:own], _person_name(_ROLE_AFTER_BAR.sub("", _flat_cell(row[own]))), *row[own + 1:]]
    return [header, *rows], unit


def _board_by_rank(grid: list[list[str]]) -> list[list[str]]:
    """TTI : les montants sont une case à gauche de leur intitulé. Rangés par leur rang, s'ils sont autant."""
    start = next((i for i, c in enumerate(grid[0]) if c.strip()), 0)
    titles = [i for i, c in enumerate(grid[0]) if i > start and c.strip()]
    placed = [grid[0]]
    for row in grid[1:]:
        own = next((i for i, c in enumerate(row) if c.strip()), None)
        amounts = (_published_amounts(row, own) or {}) if own is not None else {}
        if len(amounts) == len(titles):
            ranked = [""] * len(grid[0])
            ranked[start] = row[own]
            for i, cell in zip(titles, amounts.values()):
                ranked[i] = cell
            row = ranked
        placed.append(row)
    return placed


def _misadded_by_issuer(entry: Any, grid: list[list[str]]) -> bool:
    """Tous les montants imprimés de la ligne sont servis : c'est la somme de l'émetteur qui est fausse."""
    for row in grid[1:]:
        own = next((i for i, c in enumerate(row) if c.strip()), None)
        if own is None or _flat_cell(row[own]) != _flat_cell(entry.name):
            continue
        paid = [int(c.replace(",", "")) for c in (_published_amounts(row, own) or {}).values() if c[0] in "123456789"]
        served = sum(getattr(entry, c) or 0 for c in _DIRECTOR_COLUMNS)
        return bool(paid) and paid[-1] == entry.total and sum(paid) == served
    return False


def _proven_board(before: list, after: list, grid: list[list[str]]) -> bool:
    """Le tableau relu est-il entier et juste ?

    Trois lignes justes au moins pour une que l'émetteur additionne mal (DAR, PETV). Une ligne déjà
    servie sur son total ne change pas ; WTRG, dont rien ne retombe mieux, reste tel que publié.
    """
    paid = [e for e in after if any(getattr(e, c) is not None for c in _DIRECTOR_COLUMNS)]
    tying = [e for e in paid if _on_total(e, _DIRECTOR_COLUMNS)]
    off = [e for e in paid if e not in tying]
    if (not tying or len(off) * 3 > len(tying) or not all(_misadded_by_issuer(e, grid) for e in off)
            or len({e.name for e in paid}) < len(paid)):
        return False
    if not all(_is_person_name(e.name) and not _TITLE_LINE.match(e.name) and not _FUNCTION_WORD.search(e.name)
               and (_SURNAME_CASH.fullmatch(e.name) or not _NOT_A_PERSON.search(e.name)) for e in paid):
        return False
    published = [row for row in grid[1:] if sum(bool(_amount_cells([c])) for c in row) > 1
                 and re.search(r"[A-Za-z]{2}", first := next(c for c in row if c.strip()))
                 and not first.strip().lower().startswith("total")]
    if len(published) > len(paid):
        return False

    def amounts(entry: Any) -> list:
        return [getattr(entry, c) for c in _DIRECTOR_COLUMNS]

    found = {_person_name(e.name): amounts(e) for e in paid}
    served = [e for e in before if any(v is not None for v in amounts(e))]
    just = [e for e in served if _on_total(e, _DIRECTOR_COLUMNS)]
    return (len(tying) > len(just) and all(_person_name(e.name) in found for e in served)
            and all(found[_person_name(e.name)] == amounts(e) for e in just))


def read_last_directors(extractor: Any) -> None:
    """D210-9 : le tableau qu'aucune lecture ne sert, ou qui est servi hors de ses totaux.

    MRVL, DAR et PTC ne servaient aucun administrateur ; TTI servait leurs actions (135 426 $)
    pour leur total (240 426 $). Posé en DERNIER des lectures d'administrateurs.
    """
    if getattr(extractor, "_reads_last_directors", False):
        return
    extract = extractor.extract_director_compensation

    def extract_director_compensation(tree: Any) -> Any:
        entries = extract(tree)
        if not hasattr(tree, "iter") or entries and all(
                _on_total(e, _DIRECTOR_COLUMNS) for e in entries
                if any(getattr(e, c) is not None for c in _DIRECTOR_COLUMNS)):
            return entries
        for table in tree.iter("table"):
            words = table.text_content().lower()
            if ("total" not in words or not ("fees" in words or "retainer" in words)
                    or table.find(".//table") is not None):
                continue
            grid, unit = _mended_board_grid(extractor._extract_table_grid(table),
                                            extractor._classify_dir_comp_column, extractor._parse_comp_dollar)
            ranked = grid and _board_by_rank(grid)
            for placed in [g for g in (grid, ranked if ranked != grid else None) if g]:
                found = extract(_page_of(tree, placed, "Director Compensation")) or []
                if _proven_board(entries or [], found, placed):
                    return found if unit == 1 else [
                        replace(e, **{c: v / unit for c in _DIRECTOR_COLUMNS
                                      if (v := getattr(e, c)) is not None}) for e in found]
        return entries

    extractor.extract_director_compensation = extract_director_compensation
    extractor._reads_last_directors = True


# D210-10 (`docs/phase0/administrateurs-deux-exercices.md`) : plusieurs exercices par administrateur.
_DATED_CELL = re.compile(r"(?:fy|fiscal(?:\s*year)?)?\s*(20\d\d)\s*(?:\(\w{1,2}\))?", re.I)
# Le détail d'« All Other Compensation » des dirigeants (IBOC, Mercury General) compte aussi des jetons.
_PERKS = re.compile(r"perquisite|contribution|premium|allowance|\bdues\b|total\s*all\s*other", re.I)


def _is_function(name: str) -> bool:
    """« Independent Director », pas « Thomas M. Sauve, Director » (RMCO)."""
    name = _person_name(name)
    return bool(_TITLE_LINE.match(name) or not _INITIALLED_NAME.match(name) and _FUNCTION_WORD.search(name))


def _latest_year_rows(raw: list[list[str]]) -> list[list[str]] | None:
    """Le tableau réduit à son dernier exercice, colonne de l'exercice vidée ; ou `None` s'il n'en a qu'un.

    La fonction est souvent sous le nom, sur la ligne de l'exercice d'avant : GRUSF servait
    « Independent Director » à 157 234 $, la paie 2024 de Stephen Gledhill.
    """
    dated: dict[int, tuple[int, int]] = {}
    for i, row in enumerate(raw):
        written = [(j, _flat_cell(c)) for j, c in enumerate(row) if _flat_cell(c)]
        year = next(((j, m) for j, c in written[:2] if (m := _DATED_CELL.fullmatch(c))), None)
        if year and len(written) > 2:
            dated[i] = (year[0], int(year[1].group(1)))
    if len({year for _, year in dated.values()}) < 2:
        return None
    first, latest = min(dated), max(year for _, year in dated.values())
    if _PERKS.search(" ".join(c for row in raw[:first] for c in row)):
        return None
    kept, above = list(raw[:first]), None
    for i, row in enumerate(raw[first:], first):
        if i not in dated:
            kept.append(row)  # un nom seul sur sa ligne, une somme : les lectures savent les juger
            continue
        column, year = dated[i]
        own = next((j for j, c in enumerate(row[:column]) if _flat_cell(c)), None)
        name = None if own is None or _is_function(_flat_cell(row[own])) else _flat_cell(row[own]).rstrip(" ,")
        if year < latest:
            above = name or above
            continue
        line = [*row[:column], "", *row[column + 1:]]
        if name or above:
            line[own if own is not None else 0] = name or above
        kept.append(line)
        above = None
    return kept


# D210-11 (`docs/phase0/fonction-sous-le-nom.md`) : une fonction et RIEN d'autre. « CompX Director
# Services » (NL Industries) est la paie d'une filiale, une partie du total.
_LONE_FUNCTION = re.compile(
    r"(?:(?:former|current|lead|independent|interim|executive|vice|co|non-?\s*(?:employee|executive))[\s-]+)*"
    r"(?:chair(?:man|woman|person)?|director|trustee)(?:\s+of\s+the\s+board(?:\s+of\s+directors)?)?"
    r"\s*(?:\([^()]*\)\s*)*", re.I)


def _names_above_functions(raw: list[list[str]]) -> list[list[str]] | None:
    """Le nom écrit seul sur sa ligne, rendu à la ligne payée du dessous ; `None` si une seule n'en a pas.

    QTI : « Ross Taylor(4) », puis « Director (Class II) », 62 250, 66 938, 129 188.
    """
    kept, above, found = [], None, False
    for row in raw:
        written = [j for j, c in enumerate(row) if _flat_cell(c)]
        first = _flat_cell(row[written[0]]) if written else ""
        if len(written) > 2 and _LONE_FUNCTION.fullmatch(first):
            name = _person_name(_flat_cell(above[0])) if above else ""
            if not _is_person_name(name) or _is_function(name) or _NOT_A_PERSON.search(name) or name.endswith(":"):
                return None
            kept[above[1]] = row = [*row[:written[0]], above[0], *row[written[0] + 1:]]
            found = True
        elif written:
            kept.append(row)
        above = (row[written[0]], len(kept) - 1) if len(written) == 1 else above if not written else None
    return kept if found else None


def _only_names_change(before: list, after: list) -> bool:
    """INNID ne publie aucun total : les mêmes lignes, montant pour montant, une personne à la place d'une fonction."""
    return bool(before) and len(before) == len(after) and all(
        _is_function(_flat_cell(old.name)) and not _is_function(_flat_cell(new.name))
        and all(getattr(old, c) == getattr(new, c) for c in _DIRECTOR_COLUMNS) for old, new in zip(before, after))


def _corrects_functions(before: list, after: list) -> bool:
    """Rien n'était servi, ou une fonction l'était pour une personne. Aucune personne ne change."""
    def amounts(entry: Any) -> list:
        return [getattr(entry, c) for c in _DIRECTOR_COLUMNS]

    def bare(entry: Any) -> str:
        return _person_name(_flat_cell(entry.name)).rstrip(" ,")

    people = [e for e in before if not _is_function(_flat_cell(e.name))]
    found = {bare(e): amounts(e) for e in after}
    return (len(found) == len(after) and (not before or len(people) < len(before))
            and all(found.get(bare(e)) == amounts(e) for e in people if any(v is not None for v in amounts(e))))


def read_latest_year_directors(extractor: Any) -> None:
    """D210-10 : plusieurs exercices par administrateur, seul le dernier est servi.

    GRUSF, OPTX et AERG servaient une fonction pour une personne, avec la paie de l'année
    d'avant ; AIM ne servait rien. Posé après D210-9.
    """
    if getattr(extractor, "_reads_latest_year_directors", False):
        return
    extract = extractor.extract_director_compensation

    def extract_director_compensation(tree: Any) -> Any:
        entries = extract(tree)
        if not hasattr(tree, "iter") or entries and not any(_is_function(_flat_cell(e.name)) for e in entries):
            return entries
        for table in tree.iter("table"):
            words = table.text_content().lower()
            if ("total" not in words or not ("fees" in words or "retainer" in words)
                    or table.find(".//table") is not None):
                continue
            printed = extractor._extract_table_grid(table)
            raw, named = _latest_year_rows(printed), _names_above_functions(printed)
            if named and raw is None:  # D210-11 : QTI
                found = extract(_page_of(tree, named, "Director Compensation")) or []
                if _only_names_change(entries or [], found):
                    return found
                raw = named
            if raw is None:
                continue
            grid, unit = _mended_board_grid(raw, extractor._classify_dir_comp_column, extractor._parse_comp_dollar)
            if grid is None:
                continue
            found = [e for e in extract(_page_of(tree, grid, "Director Compensation")) or []
                     if any(getattr(e, c) is not None for c in _DIRECTOR_COLUMNS)]
            if _whole_director_table(found, grid) and _corrects_functions(entries or [], found):
                return found if unit == 1 else [
                    replace(e, **{c: v / unit for c in _DIRECTOR_COLUMNS
                                  if (v := getattr(e, c)) is not None}) for e in found]
        return entries

    extractor.extract_director_compensation = extract_director_compensation
    extractor._reads_latest_year_directors = True


# D207 : la recommandation du conseil n'est qu'une PHRASE du conseil.
_HOLDERS = r"(?:share|stock)(?:holder|owner)s?"
# D212-9 : « that THE stockholders vote », « voting », « cast your vote », « “ FOR ” ».
_SAYS = re.compile(
    r"\b(?:recommends?\s+"
    rf"(?:(?:that\s+)?(?:you|(?:[\w’'.-]+\s+){{0,4}}?{_HOLDERS}"
    r"(?:\s+of\s+(?:[\w&’'.-]+\s+){0,5}?[\w&’'.-]+)?)\s+(?:vote|cast\s+(?:your|their)\s+votes?)"
    r"(?:\s+(?:or|give|instructions?|to|vote|all|of|your|their|the|shares)){0,8}\s+"
    r"|a\s+vote\s+|voting\s+)?"
    r"|recommendation\s*:\s*)[\"“]?\s?(FOR|AGAINST|ABSTAIN)\b",
    re.I,
)
# D212-12 : « recommends a vote TO APPROVE », « IN FAVOR of », « that stockholders ratify ».
_SAYS_APPROVE = re.compile(
    r"\brecommends?\s+(?:a\s+vote|voting"
    rf"|(?:that\s+)?(?:you|(?:[\w’'.-]+\s+){{0,4}}?{_HOLDERS}"
    r"(?:\s+of\s+(?:[\w&’'.-]+\s+){0,5}?[\w&’'.-]+)?)(?:\s+(?:vote|cast\s+(?:your|their)\s+votes?))?)\s+"
    r"(?:in\s+favor\b|(?:to\s+)?(?:approve|ratify|adopt|(?:re-?)?elect)\b)"
    r"(?!\s+(?:and|or)\s+(?:against|reject|disapprove))", re.I)
# Une obligation du contrat ou une circulaire à venir, pas un avis (ONCO : « the Board must recommend »).
_NOT_YET_SAID = re.compile(r"\b(?:will|shall|must)\s+$|\beffect\s+that\b", re.I)
# « in favor of annual voting for proposal four » (APLS) choisit une fréquence.
_YEARLY = re.compile(r"\bannually\b|\bannual\s+(?:basis|(?:advisory\s+)?vot\w+)|\bfrequency\b", re.I)
# « Proposal 11(a) – … » (CRH) n'est pas lu comme un titre : ce qui suit n'est plus à la n° 10.
_LETTERED = re.compile(r"^[^\w\n]*(?:proposal|item)\s+(?:no\.?\s*)?\d+\s*\(?[a-z]\b", re.I | re.M)
_BOARD = re.compile(r"\b(?:board(?:\s+of\s+(?:directors|trustees))?|directors|trustees)\b", re.I)
_BOARD_COMMITTEE = re.compile(r"\bcommittee\s+of\s+(?:the|our|your)\s+$", re.I)
_WE = re.compile(r"\bwe\s+(?:(?:unanimously|strongly|also|therefore)\s+)?$", re.I)
_BOARD_ADJOINING = re.compile(
    rf"{_BOARD.pattern}\s+(?:(?:unanimously|strongly|also)\s+)?$", re.I)
# « Does the Board recommend voting FOR …? » ; « considered whether to recommend that […] » (SEI).
_NOT_SAID = re.compile(r"\b(?:not|may|might|could|would|if|whether\s+to)\s+$"
                       r"|\b(?:do|does|did)\s+(?:the|our|your|each)\b", re.I)
_SUBJECT_REACH = 300  # « The Board has approved […], declared it advisable and recommends »


class _Advice(NamedTuple):
    start: int
    end: int
    verdict: str
    said: str
    by_we: bool


def _board_sentences(text: str, start: int = 0, end: int | None = None,
                     says: re.Pattern[str] = _SAYS) -> Iterator[_Advice]:
    """Les phrases où le CONSEIL recommande un vote (`docs/phase0/avis-tournures.md`).

    Le sujet est cherché dans la phrase, devant le verbe : un comité seul n'est pas le
    conseil. « WE RECOMMEND » (HD) est rendu à part : un actionnaire peut l'écrire aussi.
    """
    for hit in says.finditer(text, start, len(text) if end is None else end):
        at, by_we = hit.start(), False
        if re.fullmatch(r"(?i:recommends?)\s+for", hit.group(0)):
            continue  # « a person it recommends for nomination » (PTSI)
        if not hit.group(0).lower().startswith("recommendation"):
            reach = text[max(start, at - _SUBJECT_REACH):at]
            before = re.split(r"[.?!:]\s|\n\s*\n", reach)[-1]
            # Une ligne vide peut couper « The Board unanimously | recommends » (CI).
            if not _BOARD.search(before) and (cut := _BOARD_ADJOINING.search(reach)):
                before = re.split(r"[.?!:]\s", reach[:cut.end()])[-1]
            subjects = [m for m in _BOARD.finditer(before)
                        if not _BOARD_COMMITTEE.search(before[:m.start()])]
            by_we = bool(_WE.search(before))
            if _NOT_SAID.search(before) or not (by_we or subjects):
                continue
            if says is _SAYS_APPROVE and _NOT_YET_SAID.search(before):
                continue
            if not by_we:
                at -= len(before) - subjects[-1].start()
        verdict = hit.group(1).upper() if says is _SAYS else "FOR"
        yield _Advice(at, hit.end(), verdict, text[at:hit.end()], by_we)


def _chooses_a_frequency(title: str | None) -> bool:
    """D212-8 : un an, deux ans ou trois ans ; « pour » n'y répond pas.

    L'intitulé tranche, pas la phrase : 36 « pour » faux sur 118 votes, en 36 tournures
    (`docs/phase0/vote-de-frequence.md`). L'avis sur une proposition d'actionnaire reste.
    """
    return bool(title and re.search(r"\bfrequency\b|\bhow often\b", title, re.I)
                and not re.search(rf"{_HOLDERS}\s+proposal\b", title, re.I))


def read_board_sentence(extractor: Any) -> None:
    """D207 puis D212-2 : une phrase du conseil, attribuée au numéro qu'elle vise.

    edgartools lit l'avis dans les 5 000 caractères qui suivent un titre, et
    prend en dernier « vote AGAINST this proposal », qui décrit l'effet d'une
    abstention (GME : cinq « contre » pour un conseil qui dit « pour »). Même
    réduite aux phrases du conseil, la fenêtre prête à une résolution l'avis
    d'une autre : KO servait « contre » ses propres auditeurs, lu dans « AGAINST
    Proposals 4 through 8 ». L'avis se lit donc sur tout le document, par numéro
    (`docs/phase0/recommandation-conseil.md`, `docs/phase0/avis-conseil-numero.md`).
    """
    if getattr(extractor, "_reads_board_sentence", False):
        return
    extract = extractor.extract_voting_proposals

    def extract_voting_proposals(text: str) -> list[Any]:
        found = extract(text)
        # D250 : le texte remis à l'extracteur AMONT n'est pas touché — je ne
        # peux pas essayer tous les proxies qu'il lit. Seules NOS analyses sont
        # bornées, et elles clés par NUMÉRO de résolution, jamais par position :
        # réduire les espaces ne peut donc pas décaler ce qu'elles rendent.
        borne = sans_suites_d_espaces(text)
        advice = board_advice(borne) if found else {}
        listed = listed_advice(borne, {p.number: p.description or "" for p in found}) if any(
            p.number not in advice for p in found) else {}
        approved = board_advice(borne, _SAYS_APPROVE) if _SAYS_APPROVE.search(borne) and any(
            p.number not in advice and p.number not in listed for p in found) else {}
        read = []
        for proposal in found:
            verdicts = {verdict for verdict, _ in advice.get(proposal.number, ())}
            if not verdicts:
                verdicts = {verdict for verdict, _ in listed.get(proposal.number, ())}
            if not verdicts and proposal.number not in listed:
                verdicts = {verdict for verdict, _ in approved.get(proposal.number, ())}
            if _chooses_a_frequency(proposal.description):
                verdicts = set()
            # Deux avis contraires pour un numéro : on ne tranche pas.
            read.append(replace(
                proposal, board_recommendation=verdicts.pop() if len(verdicts) == 1 else None))
        return read

    extractor.extract_voting_proposals = extract_voting_proposals
    extractor._reads_board_sentence = True


_HEADING_REACH = 5000  # au-delà, la phrase doit dire le sujet du titre
_THIS_REACH = 10_000  # ou « this proposal » (ADBE : 8 700) ; plus loin, c'est un résumé (D)
_LISTED = 250  # deux titres plus proches, sans avis entre eux : un sommaire
_NUMBER_WORDS = {w: n for n, w in enumerate(
    "one two three four five six seven eight nine ten".split(), start=1)}
# « proposals 2, 3 and 5 and 1 year on proposal 4 » (NTLA) : le 1 est une durée.
_NUMBER = (rf"(?:no\.?\s*)?(?:\d+(?!\d)|(?:{'|'.join(_NUMBER_WORDS)})\b)"
           r"(?![\"”]?\s+years?\b)")
_PROPOSAL_REFS = re.compile(
    rf"\b(?:pro\s?posals?|items?)\s+(?:nos\.?\s*)?{_NUMBER}(?:(?:\s*,\s*(?:(?:and|or|&)\s+)?"
    rf"|\s+(?:and|or|&|through|to)\s+|\s*[-–]\s*){_NUMBER})*", re.I)
# « Item 5 of our Form 10-K » et « Item 402(v) » ne sont pas des titres de résolution.
_PROPOSAL_HEADING = re.compile(
    rf"^[^\w\n]*(?:voting\s+)?({_PROPOSAL_REFS.pattern})(?![\d(]|\.\d)"
    r"(?=\s*[:.|\n–—-]|\s*(?-i:[A-Z“\"]))", re.I | re.M)
# Le point de « Proposal No. 1 » ne finit pas la phrase ; une condition, si : « FOR the
# adjournment in the event that […] to approve Proposal 1 » ne vise pas la 1.
_SENTENCE_END = re.compile(
    r"\b(?:in\s+the\s+event|if\s+(?:there|necessary))\b"
    rf"|(?<!\bno)(?<!\bnos)\.\s|:\s*\n|\n\s*\n|\n(?=[ \t]*{_PROPOSAL_REFS.pattern})", re.I)
# Le « for » minuscule sans guillemets est une préposition. « ONE YEAR FOR Proposal 5 »
# répond au vote de fréquence : ni pour ni contre.
_VERDICT_OR_REFS = re.compile(
    r"(?P<years>\b(?:one|two|three|1|2|3)\s+years?\b[\"”]?(?:\s+for\b)?)"
    r"|(?P<said>(?-i:\bFOR\b)|[\"“]for\b|\bagainst\b|(?-i:\bABSTAIN\b))"
    rf"|{_PROPOSAL_REFS.pattern}", re.I)
_HOLDER_PROPOSAL = re.compile(rf"{_HOLDERS}\s+proposal\b", re.I)
_HOLDER_PROPOSALS = re.compile(rf"{_HOLDERS}\s+proposals\b", re.I)
# « …, FOR the auditor » : un second avis. « FOR THE FISCAL YEAR », en capitales : non.
# « FOR the option of once every year » choisit une fréquence, ni pour ni contre (TDC).
_SECOND_VERDICT = re.compile(r"(?:[,;]|\band)\s+[\"“]?(?:FOR|AGAINST)\b|\b(?:ONE|1|THREE|3) YEARS?\b"
                             r"|(?i:\boption\s+of\s+[\"“]?(?:once\s+)?every\b)"
                             # « for future advisory votes […] to occur every three years » (SILO)
                             r"|(?i:\bevery\s+(?:other\s+)?(?:one|two|three|[123]|year)\b)")
_CARD_HEADER = re.compile(r"\bFor\s*(?:Against|Withhold)\s*(?:Abstain)?\b", re.I)  # WHR
_THIS_PROPOSAL = re.compile(r"\bthis\s+(?:proposal|item)\b", re.I)
# « FOR the following: 1. To elect … » : la carte de vote, loin de tout titre (TTAN).
_CARD_LIST = re.compile(r"\bfollowing\b[^.:]{0,40}:\W*\d", re.I)
# Présents dans tout titre ou toute phrase du conseil, ils ne disent aucun sujet.
_NO_SUBJECT = {"propos", "board", "compan", "stockh", "shareh", "shareo", "approv", "vote",
               "voting", "annual", "meetin", "resolu", "recomm"}


def _subject(text: str) -> set[str]:
    # « Request for the Board of Directors to … » ne parle pas d'élire les administrateurs (D).
    text = re.sub(r"board\s+of\s+directors", "", text.lower()).replace("nominee", "director")
    return {w[:6] for w in re.findall(r"[a-z]{5,}", text)} - _NO_SUBJECT


def _proposal_sections(text: str) -> list[tuple[int, set[int], str, bool]]:
    """Les titres numérotés : position, numéros, intitulé, et s'ils suivent un sommaire."""
    sections: list[tuple[int, set[int], str, bool]] = []
    previous, previous_numbers = -_LISTED, set()
    for m in _PROPOSAL_HEADING.finditer(text):
        numbers = _named_proposals(m.group(1))
        listed = (numbers != previous_numbers and m.end() - previous < _LISTED
                  and not any(_board_sentences(text, previous, m.start())))
        # Une ligne de sommaire finit avec sa ligne, un titre à la première ligne vide (ALGN).
        title = text[m.end():m.end() + 120].lstrip(" \t\n:.|–—-")
        title = re.split(r"\n" if listed else r"\n\s*\n", title, maxsplit=1)[0]
        sections.append((m.end(), numbers, title, listed))
        previous, previous_numbers = m.end(), numbers
    return sections


def board_advice(text: str, says: re.Pattern[str] = _SAYS) -> dict[int, list[tuple[str, str]]]:
    """Par numéro de résolution, les avis du conseil et la phrase de chacun.

    Une phrase qui nomme des résolutions ne vaut que pour elles, chacune sous le
    mot qui la précède. Une phrase qui n'en nomme aucune va au dernier titre
    numéroté qui la précède ; loin de lui, ou s'il peut n'être que la dernière ligne
    d'un sommaire, seulement si elle en dit le sujet. « recommends that stockholders ratify »
    (`_SAYS_APPROVE`) le dit toujours : sous le titre voisin, c'est souvent un rappel
    (`docs/phase0/avis-approuver.md`).
    """
    text = re.sub(r"[ \xa0]{2,}", " ", _in_digits(text).replace("\xa0", " ")).translate(_CP1252)
    sections = sorted(_proposal_sections(text)
                      + [s for s in _titles_before_number(text) if s[2]], key=lambda s: s[0])
    advice: dict[int, list[tuple[str, str]]] = {}
    ours: dict[int, list[tuple[str, str]]] = {}
    for hit in _board_sentences(text, says=says):
        # « AGAINST”↵proposals 5 and 6 » (LUV), « AGAINST↵proposal 5 » (CBOE) : pas un titre.
        rest = re.sub(r"\A([\"”]?)\s+(?=proposals\s|(?-i:proposal)\s)", r"\1 ",
                      text[hit.end:hit.end + 400], flags=re.I)
        rest = _CARD_HEADER.sub("", _SENTENCE_END.split(rest, maxsplit=1)[0])
        if says is _SAYS_APPROVE and (yearly := _YEARLY.search(rest)):
            rest = rest[:yearly.start()]
            if not _named_proposals(rest):
                continue
        verdict, named, names = hit.verdict, {}, False
        for token in _VERDICT_OR_REFS.finditer(rest):
            if token["years"] or token["said"]:
                verdict = token["said"] and token["said"].strip("\"“").upper()
            else:
                # « pursuant to Item 402 of Regulation S-K » ne nomme aucune résolution (BSX).
                numbers = _named_proposals(token.group(0))
                names = names or bool(numbers)
                if verdict:
                    named.update(dict.fromkeys(numbers, verdict))
        if not names and (_SECOND_VERDICT.search(rest) or _CARD_LIST.search(rest)):
            continue  # « FOR each nominee, FOR the auditor » : un résumé, sans numéro
        if not names:
            at, numbers, title, listed = next(
                (s for s in reversed(sections) if s[0] <= hit.start), (0, set(), "", False))
            reach = _THIS_REACH if _THIS_PROPOSAL.search(rest) else _HEADING_REACH
            title = title[:hit.start - at]  # jamais la phrase elle-même
            if says is _SAYS_APPROVE and _LETTERED.search(text, at, hit.start):
                continue
            far = listed or hit.start - at > reach or (
                says is _SAYS_APPROVE and not _THIS_PROPOSAL.search(rest))
            if far and not _subject(rest) & _subject(title):
                continue
            if len(numbers) == 1 and _HOLDER_PROPOSALS.search(rest):
                continue  # « contre les propositions d'actionnaires » sous le titre d'une autre
            if hit.verdict == "FOR" and _HOLDER_PROPOSAL.search(title) and (
                    hit.by_we or not (_THIS_PROPOSAL.search(rest) or _HOLDER_PROPOSAL.search(rest))):
                continue  # l'actionnaire défend la sienne ; ou l'avis sur les auditeurs (ABBV)
            named = dict.fromkeys(numbers, hit.verdict)
        for number, said in named.items():
            (ours if hit.by_we else advice).setdefault(number, []).append((said, hit.said + rest))
    return ours | advice  # la phrase du conseil l'emporte sur « we recommend »


# D212-10 : « Our Board recommends that you vote: », puis une ligne par résolution (TMDX).
_LIST_OPENS = re.compile(r"\brecommend(?:s|ed)?\b[^.?!:;]{0,160}:", re.I)
_LISTED_ITEM = re.compile(
    r"[^\w\"“]*(?P<said>[\"“]?(?:FOR|AGAINST)\b(?:\s+(?:ALL|EACH)\b)?[\"”]?|[\"“]?(?:ONE|1|EVERY)\s+(?:ONE\s+)?YEAR\b)"
    r"(?!\W*(?:AGAINST|ABSTAIN|WITHH))"  # les cases du bulletin, pas un avis
    r"(?P<body>(?:(?!\n\s*\n|\n[^\w\n]*[\"“]?(?:FOR|AGAINST|ONE YEAR)\b)[\s\S]){3,600})")
# « Proposal 3: Say on Pay … FOR » (ABBV) : la colonne de l'avis, au bout de la ligne du résumé.
_SAID_AFTER_TITLE = re.compile(
    r"(?P<title>(?:(?!\n\s*\n)[\s\S]){8,300}?)\s+[üþ✓✔☑]?\s*[\"“]?(?P<said>FOR|AGAINST)[\"”]?[^\S\n]*(?=\n|\Z)"
    r"(?!\s*[^\w\s]*\s*(?:FOR|AGAINST|ABSTAIN|WITHHOLD)\b)")
_SAID_AT_END = re.compile(
    r"(?:\s+\(?page:?\s*\d+\)?|\s+\d{1,3})?\s+(?:ü|þ|[^\w\s.)\"”’'])?\s*(?:FOR|AGAINST)$", re.I)


def _without_verdict(title: str) -> str:
    """L'intitulé sans l'avis de la colonne voisine ; « SHARES AUTHORIZED FOR », lui, est coupé."""
    # D250 : 248 ms sur 400 espaces, 14 s sur 1 600 — ce motif est ancré
    # en fin de chaîne mais cherché à chaque position.
    title = borner_intitule(title)
    end = _SAID_AT_END.search(title)
    if not end or title.isupper() or not re.search(r"(?:FOR|AGAINST)$", title):
        return title
    return title[:end.start()]


def listed_advice(text: str, titles: dict[int, str]) -> dict[int, list[tuple[str, str]]]:
    """Les avis que le conseil donne en liste ou au bout d'un résumé, sous la forme de `board_advice`.

    Une liste sans numéro ne vaut que si elle compte autant de lignes que la circulaire de
    résolutions, chacune disant un sujet du titre de même rang (`docs/phase0/avis-en-liste.md`).
    """
    text = re.sub(r"[ \xa0]{2,}", " ", _in_digits(text).replace("\xa0", " ")).translate(_CP1252)
    said: dict[int, list[tuple[str, str]]] = {}
    for opened in _LIST_OPENS.finditer(text):
        before = re.split(r"[.?!:]\s|\n\s*\n", text[max(0, opened.start() - _SUBJECT_REACH):opened.start()])[-1]
        if _NOT_SAID.search(before) or not any(
                not _BOARD_COMMITTEE.search(before[:m.start()]) for m in _BOARD.finditer(before)):
            continue
        items, at = [], opened.end()
        while item := _LISTED_ITEM.match(text, at):
            # « FOR […] votes every ONE YEAR » choisit une fréquence, ni pour ni contre.
            verdict = not _SECOND_VERDICT.search(item["body"]) and re.search("FOR|AGAINST", item["said"])
            items.append((verdict and verdict.group(0), item["body"]))
            at = item.end()
        # « if there are not sufficient votes in favor of Proposal 1 » : une condition (HBIO).
        numbered = [(v, _named_proposals(re.split(r"\b(?:if|event|favor)\b", body)[0])) for v, body in items]
        if any(numbers for _, numbers in numbered):
            rows = [(v, *numbers, body) for (v, numbers), (_, body) in zip(numbered, items, strict=True)
                    if len(numbers) == 1]
        elif len(items) == len(titles) and all(
                _subject(body) & _subject(title)
                # « an adjournment […] to approve the Reverse Split » n'est pas la division.
                and ("adjourn" in body.lower()) == ("adjourn" in title.lower())
                for (_, body), (_, title) in zip(items, sorted(titles.items()), strict=True)):
            rows = [(v, n, body) for (v, body), n in zip(items, sorted(titles), strict=True)]
        else:
            continue
        for verdict, number, body in rows:
            if verdict:
                said.setdefault(number, []).append((verdict, f"{opened.group(0)} {verdict} {body}"))
    for m in _PROPOSAL_HEADING.finditer(text):
        numbers = _named_proposals(m.group(1))
        line = _SAID_AFTER_TITLE.match(text, m.end())
        if line and len(numbers) == 1:
            title = " ".join(line["title"].split()).lstrip(" :.|–—-")
            if title and not title.isupper() and _is_title(title) and not _SENTENCE.search(title):
                said.setdefault(*numbers, []).append((line["said"], f"{title} {line['said']}"))
    return said


# D212-3 : un titre qui finit ainsi continue à la ligne suivante (« RATIFICATION OF »).
_UNFINISHED = re.compile(
    r"(?:[&,]|[’']s|\b(?:submitted for your vote|of|on|the|for|and|to|in|a|an|by|our|as|with|independent|registered|public|named"
    rf"|executive|(?<!as amended and )restated|omnibus|eleven|twelve|{'|'.join(_NUMBER_WORDS)}))$", re.I)
_TWO_PAGES = re.compile(r"\s\d{1,3}\s.*\s\d{1,3}\b")  # « DIRECTORS 7 CORPORATE GOVERNANCE 13 »
# Une phrase sous le titre, ou la ligne d'un résumé qui porte déjà l'avis.
_NOT_A_TITLE = re.compile(
    r"^(?:table of contents|other matters|(?:the|our) board)\b|\brequires?\b|\bvote\s+[\"“]?for\b",
    re.I)
_PAGE_FIRST = re.compile(r"[^\w\n]*\d{1,3}\b(?!%)")  # « Proposal Three ...... 44 » (FIBK)
_TITLE_REACH = 600
# « IF PROPOSAL 1 IS APPROVED » est la fin d'un intitulé, pas une autre résolution (PR).
_OTHER_PROPOSAL = re.compile(r"(?<!\bif )\bproposals?\s", re.I)
# « ADVISORY VOTE ON APPROVAL | OF EXECUTIVE COMPENSATION » (CRI) : la suite du titre, en capitales.
_GOES_ON = re.compile(r"(?:OF|FOR|TO|AND|ON|BY|IN|WITH)\b(?=[^a-z]*$)")
_TICKED = re.compile(r"(?:FOR|AGAINST)\s+[üþ✓✔☑]\s+(?=\w)")  # la coche du résumé (LSTR)
_TITLE_CUT = 100  # au-delà, edgartools a pu couper lui-même au milieu d'une phrase


def _too_short(title: str) -> bool:
    return sum(map(len, re.findall(r"[A-Za-z]{4,}", title))) < 10


def _whole_title(title: str) -> bool:
    return " " in title and not _too_short(title) and not _UNFINISHED.search(title)


def _is_title(title: str) -> bool:
    """Un intitulé, pas une phrase sur la majorité requise ni une ligne de sommaire."""
    words = re.findall(r"[A-Za-z]{4,}", title)
    return (not _too_short(title) and not title[0].islower()
            # KO n° 8 : « SHAREOWNER PROPOSAL requesting a report on … ».
            and (sum(w[0].isupper() for w in words) >= 0.6 * len(words)
                 or all(w.isupper() for w in words[:2]))
            and not _PROPOSAL_REFS.search(title) and not _TWO_PAGES.search(title)
            and not _NOT_A_TITLE.search(title))


# D212-4 : une phrase du mode d'emploi, que son premier mot ou son verbe conjugué trahit. Un
# verbe après « if », « which »… est dans une incise (« which shareholders are asked to »).
_SENTENCE = re.compile(
    r"^\W*(?:if(?! necessary)|since|accordingly|therefore|otherwise|while|when|because|you|we|our"
    r"|this|these|it|there|and|any proxy"
    r"|[a-c] of (?:our|the)"  # « Item 1C of our Annual Report » (INSE)
    r"|abstentions?|(?:a )?broker non-votes?|to vote\b.*\bpress|on the proxy card"
    r"|(?:an? )?(?:plurality|majority) of|a properly executed|as noted|that is|in the event)\b"
    r"|^\W*the board of directors\b|^\W*to (?:be elected|avoid)\b"
    r"|^\W*(?:\([^)]*\)\W*)?(?:the|an) affirmative vote\b|\bas a vote\b"
    r"|^(?:(?!\b(?:if|that|which|who|whom|whose|where|whereby|when|whether|as|until|event|why|how)\b).)*?"
    r"\b(?:is|are|was|were|has|have|will|may(?!\s+\d)|requires?|occurs?|served|recommends?|believes?|defines?"
    r"|apply|applies|entered into)\b", re.I | re.S)
_ACTION = re.compile(
    r"(?:the\s+)?(?:re-?)?(?:election|ratification|approval|adoption|appointment|amendment|advisory)\b"
    r"|(?:to\s+)?(?:approve|elect|ratify|adopt|amend|authorize|consider)\b", re.I)
# Ce qu'un vrai intitulé dit toujours, même en phrase. Sans l'un d'eux, ce n'en est pas un
# (POSH : « How do I change or revoke my proxy? »).
_SUBJECT_WORD = re.compile(
    r"elect|ratif|approv|adopt|appoint|amend|advisory|compensation|proposal|adjourn|\bsay\b|frequency"
    r"|business|authori[sz]|designat|issu|merger|convert|liquidat|continu|remov|reclassif|\breport\b"
    r"|\baudit|accounting|directors?\b|trustee", re.I)


def _names_no_subject(title: str) -> bool:
    """Phrase du mode d'emploi, ligne sans sujet, ou intitulé d'un autre numéro (INFN)."""
    return bool(_SENTENCE.search(title) or re.match(r"\W*proposals?\s+\d", title, re.I)
                or not _is_title(title) and not _SUBJECT_WORD.search(title))


# Tirets et guillemets cp1252 laissés tels quels dans le texte (SLDB).
_CP1252 = {code: bytes([code]).decode("cp1252") for code in range(0x91, 0x98)}


def _title_elsewhere(text: str, number: int, clean: Any) -> str | None:
    """L'intitulé écrit avant son numéro (PRK), ou en phrase dans la liste d'ouverture (IESC)."""
    text = re.sub(r"[ \xa0]{2,}", " ", text.replace("\xa0", " ")).translate(_CP1252)
    word = next((w for w, n in _NUMBER_WORDS.items() if n == number), number)
    name = rf"proposal\s+(?:no\.?\s*)?(?:{number}|{word})\b"
    if not re.search(name, text, re.I):  # FITB : « Proposal 1 » y est l'« Item 2 » du bulletin
        name = name.replace("proposal", "item", 1)
    found = [m.group(1) for m in re.finditer(
        rf"(?:^|\n\s*\n)[^\w\n]*([^\n]+?)\s*\(\s*{name}\s*\)", text, re.I)
        if _is_title(m.group(1))]
    for m in re.finditer(rf"^[^\w\n]*{name}\s*[-:.–—]\s*((?:[^\n]+\n?){{1,3}})", text, re.I | re.M):
        title = ""
        for line in m.group(1).split("\n"):
            title = f"{title} {line.strip()}".strip()
            if not _UNFINISHED.search(title):
                break
        if _ACTION.match(title) and not _too_short(title):
            found.append(re.sub(r"\s+\d{1,3}$|;$", "", title))  # la page d'un sommaire
    return next((clean(t).rstrip(" ,;") for t in found if not _names_no_subject(t)), None)


# D212-6 : le numéro écrit APRÈS l'intitulé, seul en fin de ligne (« (Proposal 2) 39 »).
_NUMBER_AFTER = re.compile(
    rf"^([^\n]*?)[(\[]\s*(proposal\s+{_NUMBER})\s*[)\]][ \t]*(:|\d{{1,3}})?[ \t]*$", re.I | re.M)
# D212-7 : ou la ligne du bulletin (« (ITEM 1 ON THE PROXY CARD) », HD).
_ON_THE_CARD = r"\s+(?:on|of)\s+(?:(?:the|your|our)\s+)?(?:enclosed\s+)?(?:proxy|ballot|voting)(?:\s+card)?"
_ITEM_AFTER = re.compile(
    rf"^([^\n]*?)[(\[]\s*(item\s+{_NUMBER}){_ON_THE_CARD}\s*[)\]][^\S\n]*(:|\d{{1,3}})?[^\S\n]*$",
    re.I | re.M)
_OWN_NUMBER = re.compile(
    rf"\bproposal\s+(?:no\.?\s*)?(\d+|{'|'.join(_NUMBER_WORDS)})[\s:.–—-]*", re.I)
_OPENS_TITLE = re.compile(rf"{_ACTION.pattern}|(?:{_HOLDERS}|company|board)\s+proposal\b", re.I)


def _opened_title(lines: list[str]) -> str:
    """L'intitulé coupé sur quatre lignes au plus, depuis celle qui l'ouvre (DG, CVX), ou rien."""
    title = ""
    for line in lines[:-5:-1]:
        if not re.search(r"[A-Za-z]{2}", line) or re.search(r"[.;:?!”\"|]$", line):
            break
        title = f"{line} {title}".strip()
        if _OPENS_TITLE.match(line):
            return title
    return ""


def _items_on_the_card(text: str) -> list[re.Match[str]]:
    """Les titres numérotés par leur ligne du bulletin, s'il numérote comme la circulaire.

    Chez FITB, « Company Proposal 1 » est l'« Item 2 on Proxy Card » : un seul
    désaccord écarte la forme entière (`docs/phase0/numero-du-bulletin.md`).
    """
    found = list(_ITEM_AFTER.finditer(text))
    for m in found:
        for own in _OWN_NUMBER.finditer(m.group(1)):
            word = own.group(1).lower()
            if (_NUMBER_WORDS.get(word) or int(word)) not in _named_proposals(m.group(2)):
                return []
    return found


def _titles_before_number(text: str) -> list[tuple[int, set[int], str, bool]]:
    """Les titres suivis de leur numéro, sous la forme de `_proposal_sections`.

    L'intitulé tient sur la ligne du numéro (CHDN) ou sur celles du dessus (AMSC), et l'on
    ne remonte que tant qu'il continue : ni phrase, ni filet, ni page. Illisible, il est vide.
    """
    found = []
    on_the_card = _items_on_the_card(text)
    for m in [*_NUMBER_AFTER.finditer(text), *on_the_card]:
        title, blank, paged = m.group(1).strip(" \t•·*-–—|"), False, bool(m.group(3))
        above = ("\n" + text[:m.start()])[-_TITLE_REACH:].split("\n")[1:]
        if m in on_the_card:
            title = _OWN_NUMBER.sub("", title).strip()
            opened = _opened_title([s.strip() for s in (*above, title) if s.strip()])
            if opened:
                # Seul sur ses lignes, un titre peut être en minuscules (CVX).
                shown = opened if title else opened.title()
                fits = _is_title(shown) and not _names_no_subject(opened)
                found.append((m.end(), _named_proposals(m.group(2)), opened if fits else "", paged))
                continue
        for line in [] if title else map(str.strip, reversed(above)):
            if not line:
                blank = True
                continue
            if not re.search(r"[A-Za-z]{3}", line) or re.search(
                    r"[.;:?!”\"|]$|\bvoted (?:up)?on$", line, re.I):  # « PROPOSALS TO BE VOTED ON » (IDCC)
                break
            if title and not (_UNFINISHED.search(line) or re.match(r"(?:of|and|for|to)\b", title, re.I)
                              ) and (_ACTION.match(title) or blank and not (line + title).isupper()):
                break
            whole = re.sub(r"\s+\d{1,3}$", "", line)  # la page, au milieu de l'intitulé (BW)
            title, blank, paged = f"{whole} {title}".strip(), False, paged or whole != line
        title = re.sub(r"^\d{1,3}\s+", "", title)  # la page, en tête chez NTST
        if title and (not _is_title(title) or _names_no_subject(title)):
            title = ""
        found.append((m.end(), _named_proposals(m.group(2)), title, paged))
    return found


# D212-14 : le conseil parle dans la colonne de droite du titre (MA, « Election of directors »).
_ADVICE_BESIDE = re.compile(
    rf"^[^\w\n]*({_PROPOSAL_REFS.pattern})[ \xa0]*[:.|–—-][ \xa0]*(?P<title>[^\W\d][^\n]*?)[ \xa0]{{4,}}"
    r"(?:the|our)\s+board\b[^\n]*?\brecommends?\b", re.I | re.M)


def _titles_beside_advice(text: str, clean: Any) -> dict[int, str]:
    """Les titres du corps dont la ligne porte aussi l'avis (`docs/phase0/titre-colle-a-l-avis.md`)."""
    found: dict[int, str] = {}
    for m in _ADVICE_BESIDE.finditer(text):
        numbers, title = _named_proposals(m.group(1)), " ".join(m["title"].split())
        if len(numbers) == 1 and not (_names_no_subject(title) or _UNFINISHED.search(title)
                                      or _PROPOSAL_REFS.search(title)):
            found.setdefault(*numbers, clean(title))
    return found


def _proposal_titles(text: str, clean: Any) -> tuple[dict[int, str], set[int], set[int]]:
    """Par numéro, son intitulé recevable ; les numéros vus ; ceux d'un titre « Proposal ».

    « Item 7 » n'en est pas : c'est aussi le nom d'une rubrique du rapport annuel.
    « Item No. 2 » en est (IMAX).
    """
    beside = _titles_beside_advice(text, clean)
    text = re.sub(r"[ \xa0]{2,}", " ", text.replace("\xa0", " "))
    found: list[tuple[bool, int, str]] = []
    seen: set[int] = set()
    headed: set[int] = set()
    for at, numbers, _, listed in _proposal_sections(text):
        if len(numbers) != 1:
            continue
        number = next(iter(numbers))
        seen.add(number)
        if not re.search(r"\bitem\s+(?!no)", text[text.rfind("\n", 0, at) + 1:at], re.I):
            headed.add(number)
        if _PAGE_FIRST.match(text, at) or re.compile(_ON_THE_CARD, re.I).match(text, at):
            continue
        title, paged = "", listed
        # Un sommaire finit avec sa ligne ; un titre peut laisser son premier mot seul (ACFN).
        lines = text[at:at + _TITLE_REACH].split("\n")
        # Sauf coupé : « PROPOSAL II: TO | ELECT FIVE (5) CLASS I UNION TRUSTEES » (AFL-CIO).
        cut = _UNFINISHED.search(lines[0].strip(" \t:.|–—-"))
        for line in lines[:(2 if cut else 1) if listed else None]:
            line = line.strip(" \t:.|–—-─_")
            if title and _whole_title(title) and not (title.isupper() and _GOES_ON.match(line)):
                if line:
                    break
                continue
            if re.search(r"[A-Za-z]{2}", line):
                whole = re.sub(r"\s*\.{3,}.*|\s+\d{1,3}$", "", line)  # la page d'un sommaire
                paged = paged or whole != line
                title = f"{title} {whole}".strip()
        # Lu avant `clean`, qui coupe à 120 caractères n'importe où.
        if title and _is_title(title) and not _UNFINISHED.search(title):
            found.append((paged, number, clean(title)))
    titles: dict[int, str] = {}
    before = sorted(_titles_before_number(text), key=lambda f: f[3])
    # Le titre du bulletin d'abord : sous lui, « Proposal 5 Incorrectly Posits That… » est
    # l'argument du conseil (DG).
    on_the_card = {m.end() for m in _items_on_the_card(text)}
    for at, numbers, title, _ in before:
        if at in on_the_card and _OPENS_TITLE.match(title):
            for number in numbers:
                titles.setdefault(number, clean(title))
    # Le corps avant le sommaire : celui d'Abacus nomme encore le plan de 2024.
    for _, number, title in sorted(found, key=lambda f: f[0]):
        titles.setdefault(number, title)
    for _, numbers, title, _ in before:
        seen |= numbers
        if title:
            headed |= numbers
            for number in numbers:
                titles.setdefault(number, clean(title))
    return beside | titles, seen, headed


# D212-10 : « Amendment to the TransMedics Group, Inc. » : edgartools coupe au point de « Inc. ».
_CUT_AT_COMPANY = re.compile(
    r"^(?!.*\b(?:ratif|appoint|issuance|accountants)).*\b(?:approv|amend|adopt)\w*\b.*"
    r"\b(?:Inc|Corp|Co|Ltd|plc|N\.V|S\.A|L\.P)\.?$", re.I)
_OF_THE_COMPANY = re.compile(
    r"\.?,?\s+(?:[^\s.;:]+\s+){0,12}?(?:(?:certificate|articles|memorandum)\s+of\s+\w+|plans?(?:\s+of\s+\d{4})?"
    r"|charter|by-?laws|agreement)\b", re.I)


def _after_the_company(text: str, number: int, title: str) -> str | None:
    """Le même intitulé jusqu'au document qu'il nomme, « … 2019 Stock Incentive Plan », ou rien.

    Deux plans peuvent commencer pareil (QRVO n° 3 et 4) : celui écrit sous le numéro, sinon
    le seul que le texte porte.
    """
    written = r"\s+".join(map(re.escape, title.rstrip(".").split()))
    found: dict[str, str] = {}
    for m in re.finditer(written, text):
        goes_on = _OF_THE_COMPANY.match(text, m.end())
        if not goes_on:
            continue
        added = re.sub(r"\s\d{1,3}(?=\s)", "", goes_on.group(0))  # la page, au milieu (SPLK)
        whole = " ".join(f"{m.group(0)}{added}".split())
        if not _is_title(whole) or _SENTENCE.search(whole):
            continue
        # Sans `_clean_description`, qui recoupe à ce même point ; sa borne est gardée.
        whole = whole if len(whole) <= 120 else whole[:120].rsplit(" ", 1)[0]
        heads = list(_PROPOSAL_REFS.finditer(text, max(0, m.start() - 40), m.start()))
        if heads and _named_proposals(heads[-1].group(0)) == {number}:
            return whole
        found.setdefault(whole.casefold(), whole)
    return next(iter(found.values())) if len(found) == 1 else None


def _prefers(title: str, served: str) -> bool:
    """D212-5 : sous un numéro qu'edgartools ne sait pas lire, le titre du corps l'emporte.

    Le sien vient d'un renvoi dans une phrase (« Item 1C of our Annual Report », INSE). Il
    reste s'il prolonge le titre, sans guillemet d'une citation (BCML).
    """
    if served.casefold().startswith(title.casefold()) and not re.search(r"[\"“”]", served):
        return served.casefold() == f"{title} page".casefold()  # la colonne d'un résumé (KRNY)
    return bool(_ACTION.match(title)
                or title.casefold().startswith(served.casefold().rstrip(" -–—")))


# D212-11 : la suite d'un intitulé coupé (« Stockholder Proposal Requiring », RS), ou sa fin.
_GOES_ON_WITH = re.compile(
    r"(?:of|to|on|and|that|requesting|requiring|regarding|firm|compensation|votes?|frequency|stock"
    r"|as (?:the|our|independent)|for the (?:\w+\s+)?(?:fiscal\s+)?year)\b", re.I)
_LEFT_OPEN = re.compile(
    r"\b(?:requiring|requesting|regarding|concerning|relating|accounting|officer|authorized|special"
    r"|advisory|common|future|amended|approve|extend|provide|effect|the 20\d\d)$", re.I)
_BARE_HOLDER = re.compile(rf"\W*{_HOLDERS}\s+proposal\W*$", re.I)
# Ce qui n'est pas l'intitulé : la colonne voisine du résumé, la page, la fin d'une citation.
_RUNS_OVER = re.compile(
    r"(?:(?<!\ba)\W+(?:Page\s+)?(?:\d{1,3}\s+)?(?:The\s+affirmative\s+votes?|The\s+plurality"
    r"|Majority|Plurality|Affirmative\s+votes?)\s+of\s+(?:(?:the|a|all|at\s+least)\s+)*(?:holders|votes?|shares|majority|plurality)\b.*"
    r"|\s*\((?i:item|proposal|page)\s[^)]*\)"
    r"|\s+(?:see\s+)?pages?:?(?:\s+\d{1,3}(?:\s*[-–]\s*\d{1,3})?)?)$", re.S)
_EACH_NOMINEE = re.compile(
    r"\W+(?:Vote\s+)?(?:(?:(?:See\s+)?[Pp]ages?\s+)?\d{1,3}(?:\s*(?:[-–]|to)\s*\d{1,3})?\W+)?"
    r"(?:FOR|For)\s+(?i:(?:each|all)\b[^.;]*\bnominees?(?:\s+page)?)$")
_END_OF_QUOTE = re.compile(
    r"^([^“\"(]{12,}?|[^“\"(]*\([^)“\"]*\)[^“\"(]*?)[,.]?(?:”|\"(?=\s+[a-z])).*$", re.S)


def _without_overflow(title: str, body: str | None) -> str:
    """L'intitulé sans ce qui le suit dans la page ; tel quel si le reste n'en est plus un.

    « Election of Directors 7 Stock Ownership Guidelines » joint deux colonnes d'un sommaire :
    un nombre peut être du titre (« Phillips 66 »), il faut donc que le corps finisse avant lui.
    """
    # D250 : `_RUNS_OVER` et `_EACH_NOMINEE` passent ici, et ils coûtaient
    # 121 ms et 199 ms sur 1 600 caractères. Les deux lisent un INTITULÉ,
    # donc une borne de longueur y est sans perte.
    title = borner_intitule(title)
    body = borner_intitule(body) if body else body
    # « PROPOSAL NO. 2 - ADVISORY VOTE » (RS) : le tiret sépare, il n'ouvre pas l'intitulé.
    title, body = title.lstrip(" \u2009–—-") or title, (body or "").lstrip(" \u2009–—-")
    kept = _END_OF_QUOTE.sub(r"\1", title)
    kept = _RUNS_OVER.sub("", kept)
    if re.search(r"\belect", kept, re.I) and not _HOLDER_PROPOSAL.search(kept):
        kept = _EACH_NOMINEE.sub("", kept)
    if body and re.match(r"\s+\d{1,3}\s+[A-Z]", kept[len(body):]) and (
            kept.casefold().startswith(body.casefold())):
        kept = kept[:len(body)]
    if kept == title:
        return title
    kept = kept.rstrip(" ,;–—-")
    return kept if _is_title(kept) and not _names_no_subject(kept) else title


def _continued(title: str, body: str | None) -> str | None:
    """Le titre du corps quand il prolonge l'intitulé servi, lu à la ligne coupée d'un sommaire."""
    if not body or title.endswith("."):
        return None
    title = title.lstrip(" \u2009–—-")
    words, whole = title.casefold().split(), _without_overflow(body, None).split()
    if len(whole) <= len(words) or [w.casefold() for w in whole[:len(words)]] != words:
        return None
    added = " ".join(whole[len(words):])
    if _UNFINISHED.search(added) and len(body) < _TITLE_CUT:
        return None
    goes_on = (_BARE_HOLDER.match(title) or _GOES_ON_WITH.match(added)
               or _LEFT_OPEN.search(title) and added[0].isalpha())
    return " ".join(whole) if goes_on else None


# D212-13 : le blanc entre deux colonnes, qu'edgartools réduit à une espace (TTI : 72).
_COLUMN_GAP = 4


def _first_column(text: str, title: str, body: str | None) -> str | None:
    """L'intitulé sans la colonne d'à côté (`docs/phase0/intitules-deux-colonnes.md`), ou rien.

    Écrit une fois d'un trait, il est juste. Coupé par sa colonne, ou prolongé par le titre
    numéroté du corps, c'est ce dernier qui est servi, s'il ne traverse pas lui-même le blanc.
    """
    words = title.rstrip(" .").split()
    ends = []
    for m in re.finditer(r"([ \xa0]+)".join(map(re.escape, words)), text):
        end = next((i for i, gap in enumerate(m.groups(), start=1) if len(gap) >= _COLUMN_GAP), None)
        if end is None:
            return None
        ends.append(end)
    if not ends:
        return None
    kept = " ".join(words[:ends[0]])
    cut = kept.endswith("-") or _UNFINISHED.search(kept) or _LEFT_OPEN.search(kept)
    kept = kept.rstrip(" :,;–—-")
    crossing = " ".join(words[:ends[0] + 1]).casefold()
    body = _without_overflow(body, None) if body else ""
    if body and not body.casefold().startswith(crossing) and not _names_no_subject(body) and (
            cut or body.casefold().startswith(f"{kept} ".casefold())):
        return body
    # Quinze caractères, la borne d'edgartools : « Election | Page » ne donne aucun intitulé.
    whole = len(kept) >= 15 and _SUBJECT_WORD.search(kept) and not _names_no_subject(kept)
    return kept if whole and not cut else None


def read_every_proposal(extractor: Any) -> None:
    """D212-3 : la liste des résolutions suit la numérotation de la circulaire.

    edgartools ne lit pas « PROPOSAL ONE » (NEM : aucune résolution), prend pour un
    doublon deux intitulés qui commencent pareil (KO n° 7), un filet pour un titre
    (KO n° 8), et la rubrique « Item 7 » du rapport annuel pour une résolution
    (ALGN). Posé AVANT `read_board_sentence`, qui pose les avis
    (`docs/phase0/resolutions-sautees.md`).
    """
    if getattr(extractor, "_reads_every_proposal", False):
        return
    extract = extractor.extract_voting_proposals

    def extract_voting_proposals(text: str) -> list[Any]:
        if not text:
            return []
        # D250 : une normalisation existait déjà ici (`_in_digits`) ; la
        # borne des espaces s'y ajoute, au même endroit et pour la même
        # raison — ce qui suit lit le texte avec des motifs lourds.
        written, text = text, sans_suites_d_espaces(_in_digits(text))
        served = {p.number: replace(p, description=_without_verdict(p.description or ""))
                  for p in extract(text)}
        titles, seen, headed = _proposal_titles(text, extractor._clean_description)
        advised = board_advice(text)

        def titled(number: int) -> Any:
            return extractor.VotingProposal(
                number=number, description=titles[number],
                proposal_type=extractor._classify_proposal(titles[number]))

        read = {
            n: titled(n) if n in titles and (
                not re.search(r"[A-Za-z]{2}", p.description)
                or len(p.description) < _TITLE_CUT and _UNFINISHED.search(p.description)
                and _subject(titles[n])  # jamais par un « Shareholder Proposal » nu (TrustCo)
                or _OTHER_PROPOSAL.search(p.description)
                and _named_proposals(p.description) - {n}
                # D212-5 : « How We Count the Votes » (NHI), « FOLD HERE » : aucun sujet.
                or not _SUBJECT_WORD.search(p.description)
                and _SUBJECT_WORD.search(titles[n]) and _subject(titles[n])) else p
            for n, p in served.items()}
        for n, p in read.items():
            # D212-4 : jamais une phrase du mode d'emploi, l'intitulé ou rien (MPWR n° 1).
            if _names_no_subject(p.description):
                title = titles.get(n)
                if not title or _names_no_subject(title):
                    title = _title_elsewhere(text, n, extractor._clean_description)
                said = re.match(r"\W*\(([^)]+)\)", p.description)
                if not title and said and _ACTION.match(said[1]) and not _too_short(said[1]):
                    # « (the approval of the Plan), the affirmative vote… » (TDC)
                    title = said[1].translate(_CP1252).strip(" “”")
                read[n] = extractor.VotingProposal(
                    number=n, description=title,
                    proposal_type=title and extractor._classify_proposal(title))
        for number in sorted(titles.keys() - read.keys()):
            if (number == 1 or number - 1 in read) and (number in headed or number in advised):
                read[number] = titled(number)
        for n in (read.keys() & titles.keys()) if text != written else ():
            if _prefers(titles[n], read[n].description or ""):
                read[n] = titled(n)
        for n, p in read.items():
            if p.description and (column := _first_column(text, p.description, titles.get(n))):
                read[n] = replace(p, description=column,
                                  proposal_type=extractor._classify_proposal(column))
        for n, p in read.items():
            if p.description and (whole := _continued(p.description, titles.get(n))):
                read[n] = replace(titled(n), description=whole)
        for n, p in read.items():
            if p.description and _CUT_AT_COMPANY.search(p.description) and (
                    whole := _after_the_company(text, n, p.description)):
                read[n] = replace(p, description=whole)
        for n, p in read.items():
            if p.description and (box := _TICKED.match(p.description)):
                read[n] = replace(p, description=p.description[box.end():])
        for n, p in read.items():
            if p.description:
                read[n] = replace(p, description=_without_overflow(p.description, titles.get(n)))
        run = next(n for n in itertools.count(1) if n not in read)
        if not served and (run in seen or any(n >= run for n in advised)):
            return []  # entière ou pas du tout
        # Après un trou, sans avis du conseil : une rubrique du rapport annuel, une page.
        # Sauf juste après, sous un titre « Proposal » (SITE Centers n° 4).
        return [read[n] for n in sorted(read)
                if n < run or n in advised or n == run + 1 and n in headed]

    extractor.extract_voting_proposals = extract_voting_proposals
    extractor._reads_every_proposal = True


# D212-5 : « PROPOSAL IV » (KMT), « ITEM II » (THG), « PROPOSAL NUMBER TWO » (LSTR).
_ROMANS = {r: n for n, r in enumerate(
    "I II III IV V VI VII VIII IX X XI XII XIII XIV XV".split(), start=1)}
_ROMAN = rf"(?-i:{'|'.join(sorted(_ROMANS, key=len, reverse=True))})(?![\w’'])"
_ROMAN_REFS = re.compile(
    rf"\b((?:proposal|item)s?\s+(?:nos?\.?\s*)?)({_ROMAN}(?:(?:\s*,\s*(?:(?:and|or|&)\s+)?"
    rf"|\s+(?:and|or|&|through|to)\s+|\s*[-–]\s*){_ROMAN})*)", re.I)
_ROMAN_HEADING = re.compile(
    rf"^[^\w\n]*(proposal|item)\s+(?:no\.?\s*)?({_ROMAN})(?=\s*[:.|\n–—-]|\s*(?-i:[A-Z“\"]))",
    re.I | re.M)
_NUMBER_SPELLED = re.compile(rf"\b((?:proposal|item)s?\s+)numbers?[^\S\n]+(?={_NUMBER})", re.I)


def _in_digits(text: str) -> str:
    """Le numéro des résolutions, en chiffres (`docs/phase0/chiffres-romains.md`).

    Les chiffres romains ne sont lus que si la circulaire titre « I » et « II » ainsi, et
    n'a aucun titre du même mot en chiffres ou en lettres : sinon ils nomment autre chose.
    « X » ne vaut dix que s'il est titré : un bulletin garde « FOR Proposals X – X » (GLBZ).
    """
    text = _NUMBER_SPELLED.sub(r"\1No. ", text)
    titled: dict[str, set[str]] = {}
    for m in _ROMAN_HEADING.finditer(text):
        titled.setdefault(m.group(1).lower(), set()).add(m.group(2))
    words = {word for word, numbers in titled.items() if {"I", "II"} <= numbers}
    if words:
        words -= {m.group(1).split()[0].lower() for m in _PROPOSAL_HEADING.finditer(text)}
    if not words:
        return text

    def digits(m: re.Match[str]) -> str:
        word = m.group(1).split()[0].lower().rstrip("s")
        if word not in words or (
                "X" not in titled[word] and "X" in re.findall(r"[IVX]+", m.group(2))):
            return m.group(0)
        return m.group(1) + re.sub(r"[IVX]+", lambda r: str(_ROMANS[r.group(0)]), m.group(2))

    return _ROMAN_REFS.sub(digits, text)


_NUMBER_OR_RANGE = re.compile(
    rf"(\d+|\b(?:{'|'.join(_NUMBER_WORDS)})\b)|\b(?:through|to)\b|[-–]", re.I)


def _named_proposals(sentence: str) -> set[int]:
    """Les numéros que la phrase nomme (« Proposals 1, 2 through 4 and 6 »)."""
    named: set[int] = set()
    for ref in _PROPOSAL_REFS.finditer(sentence):
        previous, ranged = None, False
        for token in _NUMBER_OR_RANGE.finditer(ref.group(0)):
            if not token.group(1):
                ranged = previous is not None
                continue
            word = token.group(1).lower()
            number = _NUMBER_WORDS.get(word) or int(word)
            if number > 30:  # une page, une année : la borne d'edgartools
                continue
            named.update(range(previous, number + 1) if ranged else (number,))
            previous, ranged = number, False
    return named


def build_director_rows(records: Any) -> tuple[list[dict[str, Any]], int]:
    """Rémunération des administrateurs.

    Rempli sur 6/10 du panel avec une donnée propre — d'où son entrée dans le
    périmètre, contre la première étude de faisabilité qui l'avait déclaré
    vide partout sur une mesure fausse.
    """
    return _build_people_rows(
        records, _DIRECTOR_COLUMNS, MAX_DIRECTOR_ROWS, with_title=False
    )


# SCHW « Brian M. Levitt6 », MSEX « Dennis W. Doll* », CRH « P. Decker (iii) ».
_NOTE_ON_NAME = re.compile(r"(?:(?<=[a-z])\d{1,2}|\s*[*†‡]+|\s*\((?:\d{1,2}|[a-z]|[ivx]{2,4})\))+$")


def without_name_notes(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """D210-8 : les lignes, l'appel de note retiré du nom. En DERNIER : les relectures cherchent le nom imprimé."""
    return [{**row, "name": _NOTE_ON_NAME.sub("", row["name"]) or row["name"]} for row in rows]


# D200 : l'unité telle que la circulaire l'écrit. « $2,187 thousand » n'en est pas une.
# D203-20, ROLR : « compensation (in thousand) », au singulier.
_IN_THOUSANDS = re.compile(
    r"\bin\s+(?:u\.?s\.?\s+)?(?:\$\s*)?(?:thousands?\b|0{3}['’]?s)|\(\s*\$?\s*0{3}['’]?s?\s*\)|\$\s*['’]0{3}\b", re.I
)
_UNIT_REACH = 1000  # caractères entre l'unité et la ligne : 480 chez INRE
_THOUSANDS_CEILING = 100_000  # en milliers, 100 M$ : au-delà, le tableau est en dollars


def published_in_thousands(
    rows: list[dict[str, Any]], text: str | None, tagged_totals: Iterable[float] = ()
) -> bool:
    """Vrai si la circulaire publie CE tableau en milliers de dollars (D200).

    ENTX servait 1 482 $ pour une paie de 1 482 000 $. Un petit montant ne prouve
    rien : les administrateurs de PTBS touchent vraiment 13 220 $. Il faut que
    l'émetteur le dise, par son montant balisé (qui tranche dans les deux sens)
    ou par l'unité écrite juste avant une ligne du tableau.
    Mesures : `docs/phase0/paies-en-milliers.md`.
    """
    paid = [row for row in rows if row.get("total")]
    totals = [row["total"] for row in paid]
    if not totals or max(totals) >= _THOUSANDS_CEILING:
        return False
    tagged = list(tagged_totals)
    if any(abs(total - tag) <= 1 for total in totals for tag in tagged):
        return False
    if any(abs(total * 1000 - tag) < 1000 for total in totals for tag in tagged):
        return True
    flat = re.sub(r"\s+", " ", text or "")
    for unit in _IN_THOUSANDS.finditer(flat):
        reach = flat[unit.end():unit.end() + _UNIT_REACH]
        for row in paid:
            _, found, after = reach.partition(row["name"])
            amount = re.escape(f"{row['total']:,}".removesuffix(".0"))
            if found and re.search(rf"(?<![\d,.]){amount}(?:\.0)?(?![\d,]|\.\d)", after):
                return True
    return False


def in_dollars(
    rows: list[dict[str, Any]], columns: tuple[str, ...], unit: int = 1000
) -> list[dict[str, Any]]:
    """Les mêmes lignes en dollars entiers, publiées en `unit` dollars. `null` reste `null`."""
    return [
        {**row, **{c: round(row[c] * unit) for c in columns if row[c] is not None},
         **({"unclassified": [{**a, "amount": round(a["amount"] * unit)} for a in row["unclassified"]]}
            if row.get("unclassified") else {})}
        for row in rows
    ]


def build_proposals(proposals: Any) -> tuple[list[dict[str, Any]], int]:
    """Résolutions soumises au vote. Rend (lignes, nb_avec_recommandation).

    `board_recommendation` est relayé **par résolution**, jamais globalement :
    sa présence est erratique et ce n'est pas un défaut de parsing, c'est le
    document. Sept émetteurs du panel le portent sur 100 % de leurs
    résolutions ; AAPL sur 1 des 5, KO sur 3 des 7, ALKT sur aucune des 4.
    """
    if not proposals:
        return [], 0
    rows: list[dict[str, Any]] = []
    with_recommendation = 0
    for proposal in proposals[:MAX_PROPOSALS]:
        number = getattr(proposal, "number", None)
        description = clean_text(getattr(proposal, "description", None))
        if description is None and number is None:
            continue
        recommendation = clean_text(getattr(proposal, "board_recommendation", None))
        if recommendation:
            with_recommendation += 1
        rows.append(
            {
                # Le numéro sort en chaîne : les proxies numérotent aussi en
                # « 1A » / « 4b », et une colonne au type instable casse le
                # tri côté client.
                "number": None if number is None else str(number).strip(),
                "description": description,
                "proposal_type": clean_text(getattr(proposal, "proposal_type", None)),
                "board_recommendation": recommendation,
            }
        )
    return rows, with_recommendation


# ---------------------------------------------------------------------------
# R42-1a : ce que la circulaire balise encore, lu dans la MÊME instance XBRL
# ---------------------------------------------------------------------------
# Mesuré en R42-0 (`docs/phase0/circulaire-gouvernance.md`, 11 émetteurs US) :
# la politique de trading et au moins un drapeau du calendrier des attributions
# sont balisés dans la circulaire chez les onze, donc le 10-K n'est pas lu.

_POLICY = "ecd:InsiderTrdPoliciesProcAdoptedFlag"
_TIMING_FLAGS = {
    "mnpi_considered": "ecd:AwardTmgMnpiCnsdrdFlag",
    "dates_predetermined": "ecd:AwardTmgPredtrmndFlag",
    "mnpi_disclosure_timed_for_comp_value": "ecd:MnpiDiscTimedForCompValFlag",
}
_CLOSE_NAME = "ecd:AwardsCloseToMnpiDiscIndName"
_CLOSE_AMOUNTS = {
    "exercise_price": "ecd:AwardExrcPrice",
    "grant_date_fair_value": "ecd:AwardGrantDateFairValue",
    "underlying_securities": "ecd:AwardUndrlygSecuritiesAmt",
    # TMDX balise 3.47, JNJ 0.0057 : pourcentage chez l'un, fraction chez
    # l'autre, et rien dans le fait ne tranche. Servi tel que balisé, et nommé
    # ainsi — jamais converti.
    "market_price_change_as_tagged": "ecd:UndrlygSecurityMktPriceChngPct",
}
# R42-0 C5 : le concept balisé est le bloc de texte (11/11), pas `…FnNt` (0/11).
_PEERS = "ecd:PeerGroupIssuersFnTextBlock"
_CIRCULAR_CONCEPTS = frozenset(
    {_POLICY, *_TIMING_FLAGS.values(), _CLOSE_NAME, *_CLOSE_AMOUNTS.values(), _PEERS}
)
_INDIVIDUAL_AXIS = "ecd_IndividualAxis"
_AWARD_TYPE_AXIS = "us-gaap_AwardTypeAxis"

# Le tableau 402(x) est rare par construction (2 émetteurs sur 11, 5 lignes
# chacun) ; la borne ne mord pas, elle tient le payload sur un émetteur inconnu.
MAX_CLOSE_TO_MNPI_ROWS = 20
# Composition des pairs nettoyée : 1 269 caractères au plus sur le panel (RS),
# DIS 1 155 sur un texte gelé à 2 000 caractères bruts. 2 000 laisse passer
# les onze en entier.
PEER_TEXT_MAX_CHARS = 2000
# Le texte d'une ligne 402(x) est un nom (TMDX, 25 caractères) ou une date
# (JNJ, 9) ; la borne tient la taille sur un émetteur qui y écrirait un
# paragraphe.
PUBLISHED_TEXT_MAX_CHARS = 120

_TAG = re.compile(r"<[^>]+>")


def _present(value: Any) -> Any:
    """None pour l'absent du DataFrame d'edgartools (NaN, NaT, chaîne vide)."""
    if value is None:
        return None
    if isinstance(value, float) and value != value:
        return None
    text = str(value)
    return None if text in ("", "nan", "NaT", "None") else value


def circular_facts(records: Any) -> list[dict[str, Any]] | None:
    """Lignes du DataFrame des faits → faits de la circulaire, forme du gel R42-0.

    Seuls les concepts servis sont gardés. `end` est la fin de période, sinon
    l'instant : les lignes 402(x) sont des faits instantanés. Les dimensions
    gardent le nom de colonne sans le préfixe `dim_`.
    """
    if records is None:
        return None
    facts: list[dict[str, Any]] = []
    for record in records:
        if not isinstance(record, dict) or record.get("concept") not in _CIRCULAR_CONCEPTS:
            continue
        value = _present(record.get("value"))
        facts.append({
            "concept": record["concept"],
            "end": _present(record.get("period_end")) or _present(record.get("period_instant")),
            "value": None if value is None else str(value),
            "numeric": _present(record.get("numeric_value")),
            "dims": {
                key[4:]: str(v)
                for key, v in record.items()
                if key.startswith("dim_") and _present(v) is not None
            },
        })
    for fact in facts:
        if fact["end"] is not None:
            fact["end"] = str(fact["end"])[:10]
    return facts


def _dedupe(facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Un fait rendu une fois par tableau où il paraît (R35-0) ne compte qu'une fois."""
    seen: set[tuple[Any, ...]] = set()
    out: list[dict[str, Any]] = []
    for fact in facts:
        key = (fact.get("concept"), fact.get("end"),
               tuple(sorted((fact.get("dims") or {}).items())), fact.get("value"))
        if key not in seen:
            seen.add(key)
            out.append(fact)
    return out


def _flag(facts: list[dict[str, Any]], concept: str) -> bool | None:
    """Valeur publiée du drapeau à la période la plus récente, sinon None.

    Jamais « faux » par défaut : un drapeau non balisé, illisible ou contredit
    à la même période sort à None. edgartools, lui, rend `False` pour toute
    valeur qui n'est pas « vrai ».
    """
    hits = [f for f in facts if f["concept"] == concept and not f.get("dims")]
    if not hits:
        return None
    latest = max(f.get("end") or "" for f in hits)
    values = {str(f.get("value") or "").strip().lower() for f in hits if (f.get("end") or "") == latest}
    if values == {"true"}:
        return True
    if values == {"false"}:
        return False
    return None


def _amount(facts: list[dict[str, Any]], concept: str, dims: dict[str, str]) -> float | None:
    """Montant de la ligne : même membre (et même type d'attribution) ; contredit → None."""
    values = {
        coerce_money(f.get("numeric") if f.get("numeric") is not None else f.get("value"))
        for f in facts
        if f["concept"] == concept and (f.get("dims") or {}) == dims
    }
    values.discard(None)
    return values.pop() if len(values) == 1 else None


def _peer_text(facts: list[dict[str, Any]]) -> dict[str, Any] | None:
    hits = [f for f in facts if f["concept"] == _PEERS and f.get("value")]
    if not hits:
        return None
    latest = max(hits, key=lambda f: f.get("end") or "")
    text = clean_text(html.unescape(_TAG.sub(" ", latest["value"])))
    if text is None:
        return None
    return {
        "text": text[:PEER_TEXT_MAX_CHARS],
        "truncated": len(text) > PEER_TEXT_MAX_CHARS,
        "chars": len(text),
    }


def build_circular_fields(facts: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    """Politique de trading, calendrier 402(x), composition des pairs.

    `facts` à None = l'instance n'a pas pu être lue : None, et l'appelant nomme
    le champ dégradé. Une liste vide = rien de balisé (proxy sans XBRL).

    Le tableau 402(x) est servi TEL QUE BALISÉ (R42-0 §5.1-3) : le membre de
    l'axe du dirigeant, le texte publié et la date du fait, chacun nommé tel
    qu'il est. **Jamais de « date d'attribution »** : TMDX écrit le NOM du
    dirigeant dans le champ qu'edgartools appelle `grant_date` et date le fait
    au jour de l'attribution ; JNJ y écrit la date en texte et date le fait à la
    fin d'exercice.

    Tableau absent : « aucune attribution déclarée » (`none_declared`, liste
    vide) seulement si un drapeau du calendrier est balisé ; sinon rien n'est
    citable — `not_tagged`, liste à None (règle de C3, fixée avant la mesure).
    """
    if facts is None:
        return None
    facts = _dedupe([f for f in facts if isinstance(f, dict) and f.get("concept")])

    timing: dict[str, Any] = {key: _flag(facts, c) for key, c in _TIMING_FLAGS.items()}
    names = [f for f in facts if f["concept"] == _CLOSE_NAME]
    rows: list[dict[str, Any]] = []
    for name in names:
        dims = name.get("dims") or {}
        row: dict[str, Any] = {
            "executive_member": dims.get(_INDIVIDUAL_AXIS),
            "award_type_member": dims.get(_AWARD_TYPE_AXIS),
            "published_text": (clean_text(name.get("value")) or "")[:PUBLISHED_TEXT_MAX_CHARS] or None,
            "fact_date": name.get("end"),
        }
        for key, concept in _CLOSE_AMOUNTS.items():
            row[key] = _amount(facts, concept, dims)
        rows.append(row)
    rows.sort(key=lambda r: (r["fact_date"] or "", r["executive_member"] or "",
                             r["award_type_member"] or ""))

    if rows:
        status, served, total = "published", rows[:MAX_CLOSE_TO_MNPI_ROWS], len(rows)
    elif any(timing[key] is not None for key in _TIMING_FLAGS):
        status, served, total = "none_declared", [], 0
    else:
        status, served, total = "not_tagged", None, None
    timing.update({
        "awards_close_to_mnpi_status": status,
        "awards_close_to_mnpi_total": total,
        "awards_close_to_mnpi": served,
    })
    return {
        "insider_trading_policy": {"adopted": _flag(facts, _POLICY)},
        "award_timing": timing,
        "peer_group_composition": _peer_text(facts),
    }


_TOTAL_TOLERANCE = 2  # en unité publiée : celle de D210-5, D210-6 et `add_unsettled_awards`


def rows_off_total(rows: list[dict[str, Any]], columns: tuple[str, ...], unit: int = 1) -> int:
    """D210-7 : lignes servies dont les cases ne font pas le total publié, à 2 unités près.

    PODD publie 14 443 et 149 306 pour un total de 149 306 (Huffines) ; PRK laisse une colonne
    non lue. Les deux se ressemblent sans relire le document : le compte ne dit pas qui se
    trompe. Une ligne sans total n'est pas comptée. Mesures : `docs/phase0/lignes-hors-total.md`.
    """
    parts = [c for c in (*columns, "equity_awards") if c != "total"]
    return sum(
        1 for row in rows
        if row.get("total") is not None
        and abs(sum(row.get(c) or 0 for c in parts) - row["total"]) > _TOTAL_TOLERANCE * unit
    )


def build_payload(
    symbol: str,
    proxy: dict[str, Any] | None,
    pay_ratio: dict[str, Any] | None = None,
    pay_vs_performance: dict[str, Any] | None = None,
    compensation_rows: list[dict[str, Any]] | None = None,
    compensation_empty: int = 0,
    director_rows: list[dict[str, Any]] | None = None,
    director_empty: int = 0,
    proposals: list[dict[str, Any]] | None = None,
    proposals_with_recommendation: int = 0,
    parse_failed: int = 0,
    degraded_fields: list[str] | None = None,
    unavailable_reason: str | None = None,
    circular: dict[str, Any] | None = None,
    compensation_in_thousands: bool = False,
    directors_in_thousands: bool = False,
    compensation_equity_titles: list[str] | None = None,
    directors_equity_titles: list[str] | None = None,
    compensation_not_read: int | None = None,
) -> dict[str, Any]:
    """Assemble la réponse. Chaque bloc porte SA profondeur et SON null.

    Aucun bloc n'impose sa couverture aux autres : un émetteur peut avoir cinq
    exercices de pay-vs-performance, aucune table de rémunération nominative
    et aucun pay ratio (WMT, RIVN, DJT). Les trois régimes temporels du proxy
    — résolutions depuis ~2017, pay ratio depuis 2019, taxonomie `ecd` depuis
    2024 — interdisent toute profondeur commune.

    `proxy` à None n'est pas une erreur : une holding neuve n'a pas encore
    déposé de proxy (cas XOM). La réponse sort en 200 avec des blocs vides et
    des compteurs honnêtes, et `unavailable_reason` dit laquelle des deux
    causes s'applique.
    """
    compensation_rows = compensation_rows or []
    director_rows = director_rows or []
    proposals = proposals or []
    years = (pay_vs_performance or {}).get("years") or []
    circular = circular or {}
    award_timing = circular.get("award_timing")

    return {
        "symbol": symbol.upper(),
        "source": "sec_edgar_def14a",
        "proxy": proxy,
        "pay_ratio": pay_ratio,
        "pay_vs_performance": pay_vs_performance,
        "executive_compensation": {
            "years": sorted({row["year"] for row in compensation_rows if row.get("year")}),
            "rows": compensation_rows,
            "rows_not_read": compensation_not_read,
            "rows_off_total": rows_off_total(
                compensation_rows, _COMPENSATION_COLUMNS, 1000 if compensation_in_thousands else 1),
            "published_in_thousands": compensation_in_thousands,
            "equity_awards_titles": compensation_equity_titles or [],
        },
        "director_compensation": {
            "rows": director_rows,
            "rows_off_total": rows_off_total(
                director_rows, _DIRECTOR_COLUMNS, 1000 if directors_in_thousands else 1),
            "published_in_thousands": directors_in_thousands,
            "equity_awards_titles": directors_equity_titles or [],
        },
        "voting_proposals": proposals,
        "insider_trading_policy": circular.get("insider_trading_policy"),
        "award_timing": award_timing,
        "peer_group_composition": circular.get("peer_group_composition"),
        "coverage": {
            "pay_ratio": bool(pay_ratio and pay_ratio.get("ratio") is not None),
            "pay_vs_performance_years": len(years),
            "executive_compensation_rows": len(compensation_rows),
            "director_compensation_rows": len(director_rows),
            "voting_proposals": len(proposals),
            "proposals_with_recommendation": proposals_with_recommendation,
            "awards_close_to_mnpi_rows": (award_timing or {}).get("awards_close_to_mnpi_total"),
        },
        "counters": {
            "parse_failed": parse_failed,
            "rows_without_amounts": compensation_empty + director_empty,
            "degraded_fields": sorted(degraded_fields or []),
        },
        "unavailable_reason": unavailable_reason,
        "disclaimer": DISCLAIMER,
    }
