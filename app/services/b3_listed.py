"""API B3 « sociétés cotées » — un seul transport, et une garde qui refuse.

B3 n'est pas une source comme les autres du dépôt, et c'est mesuré :
`docs/phase0/b3-api.md` chiffre 138 requêtes, **0 erreur réseau, 0 HTTP 429,
0 HTTP 5xx**, une latence médiane de 248 ms — et **trois faux verts**, dont un
qui rend la fiche d'une AUTRE société en HTTP 200. La fragilité de cette
interface n'est pas qu'elle tombe ; c'est qu'elle répond.

Ce module existe pour deux raisons, et la seconde est la plus importante.

1. **Un seul transport.** Le double décodage JSON, la lecture du charset dans
   l'en-tête et la pause de politesse étaient écrits dans
   `scripts/refresh_cvm_bresil.py`. Les recopier ailleurs aurait fait diverger
   deux clients sur le cas limite — la même interdiction que
   `app/services/total_return.py` pose pour la reconstruction du rendement
   total.
2. **Une seule garde.** `GetListedSupplementCompany` **ne dit jamais
   « inconnu »** : il apparie par PRÉFIXE et sert la fiche de ce qu'il trouve.
   Mesuré le 2026-09-20 : `issuingCompany="QQQQQQ"` (six lettres, racine
   inexistante) rend **HTTP 200 et une fiche complète**, celle de l'ETF `QQQQ`,
   avec 30 000 actions et `codeCVM: "0"` ; `issuingCompany="ZZZZ"` rend la
   fiche « ISIN GENERIC », 2 actions, `codeCVM: "0"`. Une ingestion qui lirait
   `totalNumberShares` sans garde écrirait ces nombres sur un émetteur qui
   n'existe pas, en 200, sans aucun signal.

## Les témoins, et pourquoi il en faut trois

**Deux témoins dans la fiche elle-même** (`accepts_supplement`) :

- `codeCVM` différent de `"0"` — les deux fiches bidon le portent, la fiche
  PETR porte `"9512"` ;
- `code` servi **égal à la racine demandée** — `QQQQQQ` rend `code: "QQQQ"`.

**Un troisième témoin, hors de la fiche** (`detail_confirms_trading_code`), et
il n'est pas redondant : les deux premiers ne voient pas une racine qui existe
et appartient à une AUTRE société. Le dépôt a mesuré ce cas exact —
`issuingCompany="EMBR"` rend « EMBRAST INDÚSTRIA E COMÉRCIO » (codeCVM 917848,
non cotée), et **1 604 des 3 525 entrées de l'annuaire B3 portent une racine
sans être cotées** (`docs/phase0/cvm-bresil.md`). Une fiche d'EMBRAST passerait
les deux premiers témoins sans difficulté : son `codeCVM` n'est pas `"0"` et
son `code` vaut bien `EMBR`.

Le troisième témoin demande donc à B3 la fiche `GetDetail` du `codeCVM` servi
et vérifie que **le code de négociation qu'on prétend capitaliser y figure**.
C'est le même principe que l'appariement à deux identifiants de
`docs/cvm-bresil.md` §6 : un champ écrit par la place **à côté** de
l'identifiant, jamais une comparaison de libellés.

## Le second faux vert, à connaître AVANT d'ajouter un point d'entrée paginé

Ce module n'appelle aucun point d'entrée paginé, donc il n'y est pas exposé —
mais la trappe est armée pour la session qui en ajoutera un.
**`pageSize >= 150` rend HTTP 200, 91 octets, `results: []`, `totalRecords:
null` et `totalPages: null`.** Mesuré à 150, 200, 250, 300, 500, 1 000, 2 000 et
5 000 : toutes vides, toutes en 200. `pageSize=120` fonctionne. Un client qui
« optimiserait » en montant la page obtiendrait un annuaire VIDE sans aucune
erreur. La borne exacte entre 120 et 150 n'a pas été mesurée.

## Débit

B3 n'est **pas** un régulateur du dépôt : elle n'a ni `SEC_LIMITER`, ni
`FINRA_LIMITER`, ni `CFTC_LIMITER`, et la règle « un limiteur par régulateur »
interdit d'emprunter celui d'un autre par commodité. Faute de limiteur propre,
le transport s'auto-borne par une pause explicite de 0,20 s et l'appelant
journalise le nombre d'appels émis. Mesuré : **aucun en-tête de quota** n'est
servi (pas de `X-RateLimit-*`, pas de `Retry-After`), et Cloudflare est en
frontal — un plafond ne se découvrira qu'en le franchissant, et la sanction
probable est un blocage d'IP, pas un 429 poli.
"""

from __future__ import annotations

import base64
import json
import logging
import time
import urllib.error
import urllib.request
from typing import Any

logger = logging.getLogger(__name__)

__all__ = [
    "B3_DELAY_SECONDS",
    "B3_PROXY_URL",
    "B3_TIMEOUT",
    "accepts_supplement",
    "call",
    "detail_confirms_trading_code",
    "get_detail",
    "get_supplement",
    "trading_codes_of_detail",
]

B3_PROXY_URL = (
    "https://sistemaswebb3-listados.b3.com.br/listedCompaniesProxy/"
    "CompanyCall/{endpoint}/{payload}"
)

B3_DELAY_SECONDS = 0.20
B3_TIMEOUT = 30.0

# Valeur de `codeCVM` que B3 sert sur une fiche de repli. Ce n'est pas un code
# CVM : c'est la marque des deux fiches bidon mesurées (`ZZZZ` et `QQQQQQ`).
UNKNOWN_CVM_CODE = "0"


def call(
    endpoint: str,
    body: dict[str, Any],
    *,
    timeout: float = B3_TIMEOUT,
    delay: float = B3_DELAY_SECONDS,
) -> Any | None:
    """Un appel au proxy B3. Rend l'objet décodé, ou `None`. Ne lève jamais.

    Trois pièges de transport, tous **mesurés** et non supposés :

    1. **Le corps JSON part en base64 dans le CHEMIN de l'URL**, pas en corps de
       requête : c'est la convention de ce proxy.
    2. **La réponse est du JSON doublement encodé sur 2 des 9 points d'entrée**
       — `GetDetail` (29/29 réponses non vides) et
       `GetListedSupplementCompany` (26/26). Sans le second `json.loads`,
       chaque réponse passait sans lever et ressortait sans `cnpj` : 709
       requêtes pour 0 appariement, et zéro erreur signalée. Le test
       `isinstance(decoded, str)` rend le double décodage sans risque sur les
       sept autres points d'entrée, qui rendent un objet du premier coup.
    3. **Le jeu de caractères est lu dans l'en-tête, jamais présumé.** Mesuré le
       2026-09-20, les 114 réponses 200 déclarent `utf-8` et le décodage ne
       produit aucun U+FFFD — la dissymétrie `ISO-8859-1` décrite dans le dépôt
       ne se reproduit plus. La lecture de l'en-tête reste : elle ne coûte rien
       et elle est la seule chose qui rendrait un basculement de la source
       indolore.

    La pause de politesse est **dans le transport**, après chaque appel réussi
    ou non : un appelant ne peut pas l'oublier.
    """
    raw = json.dumps(body, separators=(",", ":"))
    payload = base64.b64encode(raw.encode("utf-8")).decode("ascii")
    request = urllib.request.Request(
        B3_PROXY_URL.format(endpoint=endpoint, payload=payload),
        headers={"Accept": "application/json", "User-Agent": "finterminal-cvm"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            text = response.read().decode(charset, errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.warning("B3 %s %s : %s", endpoint, body, type(exc).__name__)
        return None
    finally:
        if delay:
            time.sleep(delay)
    try:
        decoded = json.loads(text)
        if isinstance(decoded, str):
            decoded = json.loads(decoded)
    except json.JSONDecodeError:
        return None
    return decoded


def get_detail(cvm_code: int | str) -> dict[str, Any] | None:
    """La fiche `GetDetail` d'un déposant, par son code CVM. `None` si illisible.

    **Une entrée inconnue rend `200` et un objet VIDE** (`{}`), mesuré sur
    `codeCVM=999999` et `codeCVM="ZZZZ"`. C'est le comportement honnête des
    trois faux verts de B3 : l'appelant teste la présence des champs, pas le
    code HTTP.
    """
    decoded = call("GetDetail", {"codeCVM": str(cvm_code), "language": "pt-br"})
    return decoded if isinstance(decoded, dict) and decoded else None


def get_supplement(issuing_company: str) -> dict[str, Any] | None:
    """La fiche `GetListedSupplementCompany` d'une racine, **gardée**.

    Rend `None` — jamais une fiche douteuse — quand la garde à deux témoins ne
    passe pas. La clé d'entrée est `issuingCompany` et **pas `codeCVM`** :
    mesuré, `{"codeCVM": "9512"}` rend 200 et 2 octets vides.

    C'est le seul point d'entrée B3 mesuré qui porte le nombre d'actions par
    catégorie (`numberCommonShares`, `numberPreferredShares`,
    `totalNumberShares`). `GetDetail` n'en porte AUCUN — c'est la raison pour
    laquelle le chantier CVM ne l'avait pas trouvé.
    """
    root = issuing_company.strip().upper()
    decoded = call(
        "GetListedSupplementCompany", {"issuingCompany": root, "language": "pt-br"}
    )
    if not isinstance(decoded, list) or not decoded:
        return None
    fiche = decoded[0]
    if not isinstance(fiche, dict):
        return None
    return fiche if accepts_supplement(fiche, root) else None


def accepts_supplement(fiche: dict[str, Any] | None, root: str) -> bool:
    """La garde à DEUX TÉMOINS, pure et testable sans réseau.

    `False` dès qu'un des deux tombe :

    - `codeCVM` absent, vide ou égal à `"0"` — la marque des fiches de repli ;
    - `code` servi différent de la racine demandée — `QQQQQQ` rend `QQQQ`.

    Elle ne suffit pas à elle seule : une racine qui existe et appartient à une
    autre société passe les deux. C'est `detail_confirms_trading_code` qui
    ferme ce cas, et les deux sont appelées ensemble par l'ingestion.
    """
    if not isinstance(fiche, dict):
        return False
    code_cvm = str(fiche.get("codeCVM") or "").strip()
    if not code_cvm or code_cvm == UNKNOWN_CVM_CODE:
        return False
    served = str(fiche.get("code") or "").strip().upper()
    return bool(served) and served == root.strip().upper()


def trading_codes_of_detail(detail: dict[str, Any] | None) -> set[str]:
    """Tous les codes de négociation qu'une fiche `GetDetail` déclare.

    `code` **et** `otherCodes`, en majuscules. Les codes non alphanumériques
    (`PETR-DEB62`, une débenture) sont écartés : ce ne sont pas des lignes de
    cotation d'action.
    """
    if not isinstance(detail, dict):
        return set()
    codes: set[str] = set()
    raw = [detail.get("code")]
    raw += [other.get("code") for other in (detail.get("otherCodes") or [])]
    for value in raw:
        code = str(value or "").strip().upper()
        if code and code.isalnum():
            codes.add(code)
    return codes


def detail_confirms_trading_code(
    detail: dict[str, Any] | None, trading_code: str
) -> bool:
    """Le TROISIÈME témoin : B3 déclare-t-elle ce code de négociation ?

    Pure. `False` quand la fiche est illisible ou ne porte pas le code — donc
    `EMBR3` sur la fiche d'EMBRAST, dont les codes ne le contiennent pas.
    """
    return trading_code.strip().upper() in trading_codes_of_detail(detail)
