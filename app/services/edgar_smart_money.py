"""Logique pure du signal Smart Money (Form 4 SEC).

Fonctions stdlib uniquement : `compute_smart_money_signal` est testée offline
avec des fixtures à la main. L'extraction depuis Form4 (`extract_market_transactions`)
isole l'accès au DataFrame edgartools mais ne devine pas le schéma sans réseau.

Règles invariantes (consigne) :
- Le signal n'agrège QUE les trades open-market (purchase/sale = codes P/S).
- Grants, exercices d'options, gifts, retenues fiscales sont EXCLUS du signal.
- Signal primaire sur les `shares` (toujours présentes), value en corroboration.
- `price` manquant sur une transaction → `value` = None (zéro-défaut interdit).
- Côté sans aucune transaction → `value` = 0 (vrai zéro, distinct du cas "prix inconnu").
- Seuil de matérialité : MIN_DISTINCT_INSIDERS insiders distincts, appliqué
  côté ACHATS (anti-bruit "1 director").

Asymétrie achats / ventes
-------------------------
La littérature sur l'insider trading est constante : les ventes d'initiés sont
majoritairement du bruit (rémunération en titres, diversification patrimoniale,
fiscalité, plans 10b5-1 programmés), alors que les achats open-market coûtent
de l'argent personnel et portent l'information.

Les mesures live le confirment : sur 61 tickers US variés, seuls 14 comptent au
moins un acheteur open-market et 6 en comptent deux ou plus. L'ancienne règle
« ventes nettes → DISTRIBUTION » produisait donc DISTRIBUTION pour tout le
monde — un verdict constant n'informe pas.

D'où :
- ACCUMULATION dès qu'il y a des achats open-market matériels ;
- DISTRIBUTION réservé aux ventes ANORMALES (montant exceptionnel rapporté à la
  capitalisation, ou grappe de vendeurs) ;
- ventes nettes ordinaires → NEUTRE, `verdict_reason = "routine_selling"`.

Le vocabulaire ACCUMULATION / DISTRIBUTION / NEUTRE est conservé : le front le
mappe déjà. Le signal breadth 13F utilise un vocabulaire distinct
(BREADTH_UP/DOWN/STABLE, cf. `app/services/thirteenf.py`) — les deux ne se
croisent jamais.

Plans de cession 10b5-1 : la répartition est servie, le verdict ne bouge pas
----------------------------------------------------------------------------
Le drapeau de vente programmée **vit sur le Form 4 lui-même** — la case
`<aff10b5One>` du schéma XML, qu'edgartools expose en `Ownership.aff10b5_one`.
Il n'y a donc **aucune jointure à faire** avec les Form 144 de
`/ownership-filings`, et **aucun appel réseau de plus** : l'objet est déjà
construit. Mesuré le 2026-10-24 (`docs/phase0/smart-money-10b5-1.md`) : case
renseignée sur **276 dépôts sur 276**, et **138 sur 138** sur le périmètre du
signal ; lecture **0,0003 s cumulées**.

**Et pourtant le verdict ne l'utilise pas. C'est un refus mesuré, pas un
oubli.** Le TODO d'`app/services/ownership.py` proposait d'écarter les ventes
programmées du signal, « précisément le bruit que l'asymétrie cherche à
écarter ». Chiffré sur 16 émetteurs, ça déplace **8 verdicts sur 16**, dont
6 `DISTRIBUTION` → `NEUTRE`. Deux raisons de ne pas le faire ici :

1. **Les seuils ne suivraient pas.** `ABNORMAL_SELLING_BPS` et
   `ABNORMAL_SELLING_MIN_SELLERS` sont calibrés sur 61 tickers dont les ventes
   programmées étaient COMPTÉES. Changer le numérateur sans recalibrer le
   seuil, c'est déplacer le verdict en silence — recalibrer est un chantier.
2. **Pire, ça fabriquerait une absence.** Sur MSFT, NET et AMZN, **100 % des
   ventes sont programmées** : les retirer de la liste rend `no_market_trades`,
   soit « aucun initié n'a échangé », alors qu'ils ont vendu 68,1 M$, 245,1 M$
   et 403,7 M$. Un vide fabriqué est pire qu'un verdict discutable.

Ce que le lot sert est donc la RÉPARTITION (`rule_10b5_1`), auditable à côté
du verdict, et le verdict reste exactement ce qu'il était. Les deux comptes
sont servis parce qu'ils ne se déduisent pas l'un de l'autre : **90,4 % des
transactions de vente sont programmées, pour 50,4 % de la valeur**.
"""

from __future__ import annotations

import logging
import re
from itertools import combinations
from typing import Any
from xml.etree import ElementTree

logger = logging.getLogger(__name__)

OPEN_MARKET_TYPES = {"purchase", "sale"}

# Seuil de matérialité côté ACHATS : moins de N acheteurs distincts → pas
# d'ACCUMULATION (anti-bruit « un seul director »).
MIN_DISTINCT_INSIDERS = 2

# --- Seuils de la vente ANORMALE -------------------------------------------
# Calibrés sur 61 tickers US mesurés en live (cf. PR pour la table complète).
#
# Les montants bruts ne mesurent que la taille de l'émetteur : PLTR vend 595 M$
# et MSFT 23 M$, mais rapporté à la capitalisation c'est 15,0 bps contre 0,06.
# La normalisation par la capitalisation est le seul comparateur honnête.
#
# Distribution mesurée des ventes en bps de capitalisation (n=61) :
#   p25=0,20  p50=0,72  p75=3,43  p90=11,59  max=136,22
# et du nombre de vendeurs :
#   p50=5  p75=7  p90=9  max=13
#
# Le couple 5 bps / 8 vendeurs, retenu à titre provisoire sur un échantillon de
# 10, classait 26 % de l'univers en DISTRIBUTION — trop lâche pour un verdict
# censé signaler l'anormal. 10 bps / 9 vendeurs donne 9 % ACCUMULATION,
# 19 % DISTRIBUTION, 70 % NEUTRE, et isole bien le profil attendu : TWLO
# (136 bps), DDOG (47), SNOW (44), ROKU (40), NET (29), PLTR (15).
#
# 18 des 61 tickers ont une fenêtre tronquée par le cap de filings : leurs deux
# métriques sont des planchers. Le biais joue donc vers le sous-signalement,
# jamais vers le faux positif.
ABNORMAL_SELLING_BPS = 10.0

# Grappe de vendeurs. Substitut TRANSVERSAL au « n_sellers élevé vs historique »
# : construire une base historique par ticker demanderait un scan Form 4
# pluriannuel par titre. TODO : v2 avec baseline historique par émetteur.
ABNORMAL_SELLING_MIN_SELLERS = 9

# --- Achat fait par un plan (D117) -----------------------------------------
# `docs/phase0/achats-plan.md` §5, sur un texte en minuscules sans ponctuation.
# Mesuré sur `2026q2`, non lu avant : 167 achats `P` écartés par 25 notes, toutes
# un plan. Un plan 10b5-1 n'en est pas un : l'initié y décide d'acheter.
_GAP = r"(?: \w+){0,5} "
_EMPLOYEE_PLAN = re.compile(
    rf"\bespp\b|(?<!\bnon )\bemployees?{_GAP}(?:plan|program|programme|scheme)s?\b"
)
_REINVESTED = re.compile(
    r"(?:^(?:\w+ ){0,3}|\b(?:through|to|under|via|from|by|of|with|as) (?:\w+ ){0,6})"
    rf"(?:drip\b|(?:dividend|distribution)s?{_GAP}reinvest"
    rf"|reinvest\w*{_GAP}(?:dividend|distribution)s?\b)"
)
# Un versement volontaire dans le même plan est décidé (`OVBC`, `RGCO`).
_DECIDED = re.compile(r"\b(?:optional|voluntary|ocp|(?:stock|share) purchase)\b")
# « Includes 1,137 shares acquired through… » ne décrit qu'une partie de la ligne.
_PARTIAL = re.compile(r"^(?:\w+ ){0,5}includ")
# Les noeuds du Form 4 qui décrivent la détention après coup, pas la transaction.
_HOLDING_NODES = ("postTransactionAmounts", "ownershipNature")


def _coerce_shares(raw: Any) -> int | float | None:
    """Champ Shares (nombre ou chaîne) en quantité. None si absent ou illisible.

    `0` n'est rendu que pour un zéro DÉCLARÉ (`docs/phase0/ventes-vides.md`) :
    la ligne qui le porte est ensuite écartée, ce qu'une quantité absente ne doit
    pas subir. Une fraction sous 1 titre reste une fraction, pas un zéro.
    """
    if isinstance(raw, str):
        # Même tête qu'edgartools : le nombre de début, renvois de note ignorés.
        match = re.match(r"\d*\.?\d+", raw.strip())
        if match is None:
            return None
        raw = match.group()
    try:
        number = float(raw)
        if 0 < number < 1:
            return number
        return int(number)
    except (ValueError, TypeError, OverflowError):  # None, pd.NA, NaN, inf
        return None


def _coerce_price(raw: Any) -> float | None:
    """Convertit Price en float, None si NaN/illisible. JAMAIS 0 par défaut."""
    if raw is None:
        return None
    if isinstance(raw, float) and raw != raw:  # NaN
        return None
    try:
        return float(raw)
    except (ValueError, TypeError):
        return None


def extract_market_transactions(form4: Any, insider: str | None) -> list[dict]:
    """Liste de transactions open-market normalisées depuis un Form4 edgartools.

    Lit le DataFrame `market_trades` (filtré P/S côté edgartools) et applique
    la règle price/value : `value = shares * price` si price connu, sinon None.
    """
    out: list[dict] = []
    mt = getattr(form4, "market_trades", None)
    if mt is None:
        return out
    try:
        empty = mt.empty
    except AttributeError:
        return out
    if empty:
        return out

    # La case `<aff10b5One>` est au niveau du DOCUMENT, pas de la transaction :
    # UNE lecture par dépôt, recopiée sur chacune de ses lignes. C'est pour ça
    # que le champ servi s'appelle `filing_10b5_1_plan` et pas autrement — il
    # dit le niveau auquel il est connu. Absente, elle reste `None` : `False`
    # affirmerait « vente discrétionnaire » sur une absence de donnée.
    raw_plan = getattr(form4, "aff10b5_one", None)
    plan_flag = bool(raw_plan) if raw_plan is not None else None

    for _, row in mt.iterrows():
        ad = row.get("AcquiredDisposed") if hasattr(row, "get") else getattr(row, "AcquiredDisposed", None)
        if ad not in ("A", "D"):
            continue
        ttype = "purchase" if ad == "A" else "sale"
        shares = _coerce_shares(row.get("Shares") if hasattr(row, "get") else getattr(row, "Shares", None))
        price = _coerce_price(row.get("Price") if hasattr(row, "get") else getattr(row, "Price", None))
        value = shares * price if shares is not None and price is not None else None

        raw_date = row.get("Date") if hasattr(row, "get") else getattr(row, "Date", None)
        date_str: str | None
        if raw_date is None:
            date_str = None
        elif hasattr(raw_date, "isoformat"):
            try:
                date_str = raw_date.isoformat()[:10]
            except Exception:
                date_str = str(raw_date)[:10]
        else:
            date_str = str(raw_date)[:10] or None

        raw_sec = row.get("Security") if hasattr(row, "get") else getattr(row, "Security", None)
        security_title = str(raw_sec) if raw_sec is not None else None

        out.append(
            {
                "date": date_str,
                "insider": insider,
                "type": ttype,
                "shares": shares,
                "price": price,
                "value": value,
                "security_title": security_title,
                "filing_10b5_1_plan": plan_flag,
            }
        )
    return out


def split_zero_share_transactions(transactions: list[dict]) -> tuple[list[dict], int]:
    """Écarte les lignes de zéro titre déclaré, et les compte.

    Zéro titre n'est pas un échange : sur `TTAN`, 16 « ventes » à 0 action et 0 $
    gonflaient le nombre de cessions (61 au lieu de 45). `shares: None` reste.
    """
    kept = [t for t in transactions if t.get("shares") != 0]
    return kept, len(transactions) - len(kept)


def names_purchase_plan(note: str) -> bool:
    """La note dit que l'achat vient d'un plan de salariés ou de dividendes réinvestis."""
    words = " ".join(re.sub(r"[^a-z0-9]+", " ", note.casefold()).split())
    if _PARTIAL.search(words):
        return False
    return bool(
        _EMPLOYEE_PLAN.search(words)
        or (_REINVESTED.search(words) and not _DECIDED.search(words))
    )


def split_plan_purchases(transactions: list[dict]) -> tuple[list[dict], int]:
    """Écarte les achats que LEUR dépôt attribue à un plan, et les compte (D117).

    Sur `TSM` (`2026q3`), 94 des 114 lignes d'achat sont celles de
    l'administrateur du plan des salariés : 29 acheteurs servis, 5 sans elles.
    Même jour et même prix ne prouvent rien ; sans déclaration, l'achat reste.
    À appeler avant `split_duplicate_transactions`, qui prenait deux dirigeants
    de même quantité « By ESPP Trust » pour une seule transaction.
    """
    kept = [
        t
        for t in transactions
        if t.get("type") != "purchase" or not (t.get("_form4") or {}).get("plan")
    ]
    return kept, len(transactions) - len(kept)


def mark_purchases_beside_plan(transactions: list[dict]) -> list[dict]:
    """Nomme l'achat SANS note dont le dépôt attribue un autre achat du même jour à un plan.

    `beside_plan_purchase` renseigne, il n'écarte rien (D164). Sur `SPG`, les 17
    achats du 30/06/2026 comptés sont tous dans ce cas ; mais sur dix ans de jeux
    SEC, 26 lignes chez 11 émetteurs, dont 6 en lots ronds (`FCT`, `FPI`) : la note
    ne peut pas leur être étendue (`docs/phase0/achats-plan-voisins.md`). `None` :
    dépôt non relu. À appeler avant `split_plan_purchases`, qui retire la ligne notée.
    """

    def lot(t: dict) -> tuple:
        title = " ".join(str(t.get("security_title") or "").split()).casefold()
        return (t["_form4"]["accession"], t.get("date"), title)

    planned = {
        lot(t)
        for t in transactions
        if t.get("type") == "purchase" and (t.get("_form4") or {}).get("plan")
    }
    return [
        {
            **t,
            "beside_plan_purchase": (
                t["type"] == "purchase" and not t["_form4"]["noted"] and lot(t) in planned
                if t.get("_form4")
                else None
            ),
        }
        for t in transactions
    ]


def _text(node: Any) -> str:
    return " ".join("".join(node.itertext()).split()) if node is not None else ""


def form4_declarations(rows: list[dict], xml: str | None, accession: str) -> list[dict]:
    """Rattache à chaque ligne ce que SON dépôt déclare : qui, à quel titre.

    Les lignes de `market_trades` sont les `nonDerivativeTransaction` P/S du XML,
    dans l'ordre (toutes appariées au panel de D43-0). Un compte ou un code qui ne
    concorde pas : rien n'est rattaché, donc rien ne sera écarté.
    """
    if not rows or not xml:
        return rows
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError as e:
        logger.warning("form4 %s : XML illisible (%s), doublons non cherches", accession, e)
        return rows
    notes = {n.get("id"): _text(n) for n in root.iter("footnote")}
    lines = []
    for tx in root.iter("nonDerivativeTransaction"):
        code = (tx.findtext("transactionCoding/transactionCode") or "").strip()
        if code in ("P", "S"):
            lines.append((code, tx))
    codes = ["P" if r["type"] == "purchase" else "S" for r in rows]
    if codes != [code for code, _ in lines]:
        logger.warning("form4 %s : lignes non appariees, doublons non cherches", accession)
        return rows

    owners = [
        (
            (o.findtext("reportingOwnerId/rptOwnerCik") or "").strip(),
            (o.findtext("reportingOwnerId/rptOwnerName") or "").strip(),
        )
        for o in root.iter("reportingOwner")
    ]
    out = []
    for row, (_, tx) in zip(rows, lines):
        nature = (tx.findtext("ownershipNature/natureOfOwnership/value") or "").strip()
        ids = sorted({m.get("id") for m in tx.iter("footnoteId") if m.get("id")})
        on_trade = {
            m.get("id")
            for node in tx
            if node.tag not in _HOLDING_NODES
            for m in node.iter("footnoteId")
        }
        out.append(
            {
                **row,
                "_form4": {
                    "accession": accession,
                    "ciks": {cik for cik, _ in owners if cik},
                    "names": [_holder_words(name) for _, name in owners],
                    "held": (
                        tx.findtext("ownershipNature/directOrIndirectOwnership/value") or ""
                    ).strip(),
                    "nature": _holder_words(nature),
                    "said": _holder_words(" ".join([nature] + [notes.get(i, "") for i in ids])),
                    "plan": any(names_purchase_plan(notes.get(i, "")) for i in on_trade),
                    "noted": bool(on_trade),
                },
            }
        )
    return out


def form345_declaration(
    accession: str,
    owner_ciks: Any,
    owner_names: Any,
    held: str | None,
    nature: str | None,
    notes: list[str],
    trade_notes: list[str],
) -> dict:
    """Ce que `form4_declarations` rattache, lu dans une ligne du jeu trimestriel.

    Les colonnes `DIRECT_INDIRECT_OWNERSHIP`, `NATURE_OF_OWNERSHIP` et les notes
    de `FOOTNOTES.tsv` sont celles du XML (D43-0 les a lues ainsi sur `2026q1`).
    `trade_notes` : celles que la ligne appelle hors de la détention.
    """
    nature = (nature or "").strip()
    return {
        "accession": accession,
        "ciks": {str(c).strip() for c in owner_ciks if str(c or "").strip()},
        "names": [_holder_words(str(n or "")) for n in owner_names],
        "held": (held or "").strip(),
        "nature": _holder_words(nature),
        "said": _holder_words(" ".join([nature] + notes)),
        "plan": any(names_purchase_plan(n) for n in trade_notes),
    }


def _holder_words(text: str) -> str:
    """Nom ou nature comparables : « L.L.C. » = « LLC », « Limited » = « Ltd »."""
    words = re.sub(r"[^a-z0-9]+", " ", text.lower().replace(".", "")).split()
    return " ".join("ltd" if w == "limited" else w for w in words)


def _same_transaction(a: dict, b: dict) -> bool:
    """Règle C3 de `docs/phase0/ventes-doublees.md`, pour deux lignes de mêmes chiffres."""
    if a["ciks"] & b["ciks"]:
        return True
    if a["held"] == "D" and b["held"] == "D":
        return False
    for indirect, other in ((a, b), (b, a)):
        if indirect["held"] == "I" and any(
            name and f" {name} " in f" {indirect['said']} " for name in other["names"]
        ):
            return True
    # « See footnote » n'est pas un porteur : deux personnes l'écrivent pareil.
    return (
        a["held"] == b["held"] == "I"
        and a["nature"] == b["nature"]
        and bool(a["nature"])
        and not a["nature"].startswith("see ")
    )


def split_duplicate_transactions(transactions: list[dict]) -> tuple[list[dict], int]:
    """Compte une fois la transaction déclarée par deux dépôts, et compte l'écart.

    Mesuré : sur `NAVN`, la vente de Lightspeed sortait trois fois (167,4 M$
    servis pour 67,0 M$). Même date, sens, quantité et prix ne suffisent pas (une
    fois sur trois au jeu trimestriel) : il faut ce que les dépôts déclarent.
    Deux lignes d'un même dépôt restent deux. La ligne gardée est celle du
    porteur des titres : détention directe, sinon le dépôt qui déclare l'entité
    que sa nature nomme (`TTAN` : cinq paires sur six sont indirectes des deux
    côtés, et l'ordre seul gardait l'administrateur à la place du fonds).
    """
    # Un groupe par transaction réelle ; il ne reçoit jamais deux lignes d'un dépôt.
    groups = [[i] for i in range(len(transactions))]
    figures: dict[tuple, list[int]] = {}
    for i, t in enumerate(transactions):
        # Un prix vide n'égale qu'un prix vide (D45) : les chiffres ne font que
        # désigner les candidates, la preuve reste ce que les dépôts déclarent.
        # Mesuré sur `2026q1` : `docs/phase0/achats-sans-prix.md`.
        key = (t.get("date"), t.get("type"), t.get("shares"), t.get("price"))
        if t.get("_form4") and None not in key[:3]:
            figures.setdefault(key, []).append(i)

    def filing(i: int) -> str:
        return transactions[i]["_form4"]["accession"]

    for members in figures.values():
        for a, b in combinations(members, 2):
            first, second = groups[a], groups[b]
            if first is second or {filing(i) for i in first} & {filing(i) for i in second}:
                continue
            if _same_transaction(transactions[a]["_form4"], transactions[b]["_form4"]):
                merged = first + second
                for i in merged:
                    groups[i] = merged

    def holder_first(i: int) -> tuple:
        declared = transactions[i].get("_form4") or {}
        said = f" {declared.get('nature', '')} "
        own = any(name and f" {name} " in said for name in declared.get("names", ()))
        return (declared.get("held") != "D", not own, i)

    keep = {min(g, key=holder_first) for g in {id(g): g for g in groups}.values()}
    kept = [
        {k: v for k, v in t.items() if k != "_form4"}
        for i, t in enumerate(transactions)
        if i in keep
    ]
    return kept, len(transactions) - len(kept)


def _sum_shares(side_transactions: list[dict]) -> int | None:
    """Même règle que `_aggregate_value` : une quantité absente annule la somme."""
    shares = [t.get("shares") for t in side_transactions]
    if any(n is None for n in shares):
        return None
    return sum(int(n) for n in shares)


def _aggregate_value(side_transactions: list[dict]) -> float | None:
    """Somme des `value` d'un côté (purchases ou sales).

    Sémantique :
    - Liste vide (aucune transaction de ce côté) → 0.0 (vrai zéro, pas None).
    - Au moins une transaction dont `value` est None (prix manquant) → None.
    - Sinon → somme.
    """
    if not side_transactions:
        return 0.0
    values = [t.get("value") for t in side_transactions]
    if any(v is None for v in values):
        return None
    return float(sum(values))


def _disposal_plan_split(sales: list[dict]) -> dict:
    """Répartit les CESSIONS entre plan 10b5-1, discrétionnaire et inconnu.

    Le drapeau vient de la case `<aff10b5One>` du Form 4, lue au niveau du
    dépôt (cf. `extract_market_transactions`). Trois seaux et pas deux, parce
    qu'une case absente n'est pas une case décochée : la ranger d'office en
    discrétionnaire inventerait la donnée. **Les deux premiers seaux ne somment
    donc pas au total des ventes** — c'est `*_plan_unknown` qui rend l'écart
    lisible, plutôt qu'un total qui mentirait d'un peu.

    Chaque valeur suit la règle de `_aggregate_value` : seau vide → 0.0 (vrai
    zéro), un prix manquant dans le seau → None pour CE seau seulement.

    Pourquoi seulement les cessions : la feuille porte sur les plans de
    CESSION, et la mesure le confirme — sur 138 dépôts à transactions
    open-market, la case n'est jamais cochée sur un achat (93 dépôts cochés,
    tous en code `S`). Le drapeau reste porté par CHAQUE transaction, achats
    compris ; seul l'agrégat est réservé aux ventes.
    """
    planned = [t for t in sales if t.get("filing_10b5_1_plan") is True]
    discretionary = [t for t in sales if t.get("filing_10b5_1_plan") is False]
    unknown = [t for t in sales if t.get("filing_10b5_1_plan") is None]

    return {
        "shares_disposed_planned": _sum_shares(planned),
        "shares_disposed_discretionary": _sum_shares(discretionary),
        "shares_disposed_plan_unknown": _sum_shares(unknown),
        "value_disposed_planned": _aggregate_value(planned),
        "value_disposed_discretionary": _aggregate_value(discretionary),
        "value_disposed_plan_unknown": _aggregate_value(unknown),
        "n_disposals_planned": len(planned),
        "n_disposals_discretionary": len(discretionary),
        "n_disposals_plan_unknown": len(unknown),
    }


def _selling_intensity_bps(
    value_disposed: float | None, market_cap: float | None
) -> float | None:
    """Ventes rapportées à la capitalisation, en points de base.

    None si l'un des deux manque — surtout pas 0, qui se lirait comme « aucune
    vente » alors qu'on ne sait simplement pas normaliser.
    """
    if not value_disposed or not market_cap or market_cap <= 0:
        return None
    return value_disposed / market_cap * 10_000.0


def compute_smart_money_signal(
    transactions: list[dict],
    filings_count: int,
    filings_failed: int,
    window_truncated: bool = False,
    window_days_requested: int | None = None,
    window_days_effective: int | None = None,
    market_cap: float | None = None,
    zero_share_excluded: int = 0,
    duplicates_excluded: int = 0,
    plan_purchases_excluded: int = 0,
) -> dict:
    """Agrège les transactions open-market en signal {verdict, verdict_reason, agrégats}.

    `transactions` doit déjà être filtré open-market (type ∈ {purchase, sale}).
    - `value_*` = 0 si aucune transaction de ce côté ; None si une transaction a
      `value` manquant ; somme sinon.
    - `net_value` calculable dès que les deux côtés sont non-None.

    Arbitrage du verdict, dans cet ordre (cf. asymétrie en tête de module) :

    1. aucun trade open-market → NEUTRE / `no_market_trades`
    2. achats matériels (>= MIN_DISTINCT_INSIDERS acheteurs distincts)
       → ACCUMULATION / `material_buying`. Testé AVANT les ventes : un achat
       open-market reste informatif même accompagné d'une grosse vente.
    3. ventes nettes anormales → DISTRIBUTION / `abnormal_selling`
    4. ventes nettes ordinaires → NEUTRE / `routine_selling`
    5. achats nets non matériels → NEUTRE / `insufficient_breadth`
    6. net nul → NEUTRE / `balanced`

    `market_cap` sert uniquement à normaliser les ventes. Absent, le critère de
    montant est inopérant et seule la grappe de vendeurs peut déclencher
    `abnormal_selling` — jamais un faux positif par défaut.

    `window_days_requested` / `window_days_effective` : la fenêtre demandée par
    l'appelant et celle réellement couverte. Elles divergent quand le cap de
    filings tronque la sélection (`window_truncated`). Le consommateur doit
    lire l'effective — l'annoncer, c'est ne pas faire croire que la fenêtre
    demandée a été honorée.
    """
    open_market = [t for t in transactions if t.get("type") in OPEN_MARKET_TYPES]

    purchases = [t for t in open_market if t.get("type") == "purchase"]
    sales = [t for t in open_market if t.get("type") == "sale"]

    shares_acquired = _sum_shares(purchases)
    shares_disposed = _sum_shares(sales)
    # Le verdict, lui, lit les quantités connues : une ligne illisible ne le
    # déplace pas, elle annule seulement les sommes SERVIES.
    known_acquired = sum(int(t.get("shares") or 0) for t in purchases)
    known_disposed = sum(int(t.get("shares") or 0) for t in sales)

    value_acquired = _aggregate_value(purchases)
    value_disposed = _aggregate_value(sales)

    buyers = {t.get("insider") for t in purchases if t.get("insider")}
    sellers = {t.get("insider") for t in sales if t.get("insider")}
    distinct_insiders_set = {
        t.get("insider") for t in open_market if t.get("insider")
    }
    distinct_insiders = len(distinct_insiders_set)

    known_net = known_acquired - known_disposed
    complete = shares_acquired is not None and shares_disposed is not None
    net_shares = known_net if complete else None
    if value_acquired is not None and value_disposed is not None:
        net_value: float | None = value_acquired - value_disposed
    else:
        net_value = None

    intensity_bps = _selling_intensity_bps(value_disposed, market_cap)
    abnormal_reasons: list[str] = []
    if intensity_bps is not None and intensity_bps >= ABNORMAL_SELLING_BPS:
        abnormal_reasons.append("value_vs_market_cap")
    if len(sellers) >= ABNORMAL_SELLING_MIN_SELLERS:
        abnormal_reasons.append("seller_cluster")

    material_buying = known_acquired > 0 and len(buyers) >= MIN_DISTINCT_INSIDERS

    if not open_market:
        verdict = "NEUTRE"
        verdict_reason = "no_market_trades"
    elif material_buying:
        verdict = "ACCUMULATION"
        verdict_reason = "material_buying"
    elif known_net < 0 and abnormal_reasons:
        verdict = "DISTRIBUTION"
        verdict_reason = "abnormal_selling"
    elif known_net < 0:
        # Le cas de très loin le plus fréquent. Les ventes d'initiés ordinaires
        # sont du bruit de rémunération : les afficher en DISTRIBUTION rendait
        # le verdict constant sur tout l'univers.
        verdict = "NEUTRE"
        verdict_reason = "routine_selling"
    elif known_net > 0:
        # Achats nets, mais portés par un seul initié : sous le seuil de
        # matérialité, on ne conclut pas.
        verdict = "NEUTRE"
        verdict_reason = "insufficient_breadth"
    else:
        verdict = "NEUTRE"
        verdict_reason = "balanced"

    beside_plan = [t.get("beside_plan_purchase") for t in purchases]

    dates = [t.get("date") for t in open_market if t.get("date")]
    window_start = min(dates) if dates else None
    window_end = max(dates) if dates else None

    return {
        "verdict": verdict,
        "verdict_reason": verdict_reason,
        "net_shares": net_shares,
        "net_value": net_value,
        "shares_acquired": shares_acquired,
        "shares_disposed": shares_disposed,
        "value_acquired": value_acquired,
        "value_disposed": value_disposed,
        "n_buyers": len(buyers),
        "n_sellers": len(sellers),
        "distinct_insiders": distinct_insiders,
        "zero_sells_flag": shares_disposed == 0,
        # Lignes de zéro titre déclaré, écartées de `transactions` et des comptes.
        "n_zero_share_excluded": zero_share_excluded,
        # Mêmes titres déclarés par un second dépôt : comptés une fois (D43-1).
        "n_duplicate_excluded": duplicates_excluded,
        # Achats que leur dépôt attribue à un plan : ni achat ni acheteur (D117).
        "n_plan_purchase_excluded": plan_purchases_excluded,
        # Achats COMPTÉS, sans note, à côté d'un achat de plan du même dépôt (D164) ;
        # `None` si le dépôt d'un achat n'a pas été relu.
        "n_purchase_beside_plan": None if None in beside_plan else sum(beside_plan),
        # Champs additifs : rendent le seuil auditable côté front plutôt que
        # magique. `selling_intensity_bps` est None si la capitalisation manque.
        "selling_intensity_bps": intensity_bps,
        "abnormal_selling_reasons": abnormal_reasons,
        # Répartition des cessions par plan 10b5-1. RENSEIGNE, ne JUGE pas :
        # aucun de ces champs n'entre dans l'arbitrage du verdict ci-dessus.
        # Cf. le refus mesuré en tête de module.
        "rule_10b5_1": _disposal_plan_split(sales),
        "market_cap_usd": market_cap,
        "thresholds": {
            "min_distinct_buyers": MIN_DISTINCT_INSIDERS,
            "abnormal_selling_bps": ABNORMAL_SELLING_BPS,
            "abnormal_selling_min_sellers": ABNORMAL_SELLING_MIN_SELLERS,
        },
        "window_start": window_start,
        "window_end": window_end,
        "window_truncated": window_truncated,
        "window_days_requested": window_days_requested,
        "window_days_effective": window_days_effective,
        "filings_count": filings_count,
        "filings_failed": filings_failed,
    }
