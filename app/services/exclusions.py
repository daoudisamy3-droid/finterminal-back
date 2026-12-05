"""Rapprocher les listes d'exclusion de notre univers, et servir le résultat.

**Module PUR.** Il ne lit ni la base, ni le réseau, ni l'horloge : il prend un
index d'univers et des lignes de liste, et rend des rapprochements. C'est ce qui
permet de le tester sans Postgres, et c'est la même séparation que
`portfolio_engine` / `portfolio_service`.

QUATRE MÉTHODES DÉTERMINISTES, et une cinquième qui n'est pas ici.
`isin_exact`, `ticker_exact`, `name_exact` et `name_clean` se recalculent à
l'identique à chaque exécution ; `approx_human` demande un humain et vit donc
dans un script local, jamais dans un job. La raison est mesurée : `WRatio` rend
184 candidats de bruit contre 26 pour `token_sort_ratio` sur 200 noms, et
« Agrifood Marketing Ltd. » y est rapproché de « d m ».

**`isin_exact` est arrivée APRÈS les trois autres, et c'est une colonne qui
l'a rendue possible.** La Phase 0 commune avait conclu « rapprochement par ISIN
nul par construction » : vrai de la TABLE `universe`, qui ne portait aucun
identifiant d'instrument, faux de la SOURCE — les 88 CSV que
`scripts/refresh_universe.py` télécharge déjà portent un `isin` que l'ingestion
jetait (`docs/phase0/universe-isin.md`, 2026-11-01). Mesuré sur le pivot du
lot : AFSC se rapproche à **56,47 % par ticker contre 97,25 % par ISIN**, et
**108 sociétés** ne sont atteintes que par lui — des cotations hors US dont
AFSC publie le symbole local sans suffixe de place.

**Elle est en tête du classement, et c'est le seul rang qui ne se discute
pas.** Un ISIN désigne un instrument, pas un nom : il ne peut pas confondre
deux sociétés qui se ressemblent, ce qui est exactement le défaut mesuré de
`name_clean` sur les listes de sanctions (« ENEL LLC » → Enel SpA). C'est
pourquoi `isin_exact` est autorisée sur **les sept** sources, y compris les
quatre où `name_clean` est refusée.

**LA GARDE QUE CE MODULE N'A PAS, ET POURQUOI.** On a mesuré l'éventail de
chaque nom nettoyé sur les 127 143 lignes d'univers : 48 793 noms ne touchent
qu'un symbole, 3 661 en touchent 6 à 25, et **20 dépassent 25**. Refuser
au-dessus d'un seuil paraissait prudent — c'est faux : les quatre noms de liste
réellement concernés sont **Alphabet (35), Berkshire Hathaway (26), Volkswagen
(38) et POSCO (42)**, c'est-à-dire exactement les sociétés que le lot doit
reconnaître, cotées sur des dizaines de places. Le seuil aurait écarté les bons
rapprochements et gardé les mauvais. On sert donc `fan_out` à côté de chaque
rapprochement : un nom qui résout 47 lignes se voit, et se conteste.

Mesures : `docs/phase0/liste-exclusion-ethique.md`, `docs/phase0/equipe-fonds.md`
§4. Décision : `docs/liste-exclusion-ethique.md`.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Iterable, Mapping, Sequence

from app import config
from app.services.exclusion_sources import BY_KEY, REFUSED_SOURCES, SOURCE_KEYS, clean_name
from app.utils.isin import is_valid_isin

FAMILY = "exclusions"

METHOD_ISIN = "isin_exact"
METHOD_TICKER = "ticker_exact"
METHOD_NAME = "name_exact"
METHOD_CLEAN = "name_clean"
METHOD_HUMAN = "approx_human"

# Du plus fort au plus faible. Un symbole atteint par deux chemins garde le
# plus fort : servir `name_clean` là où le ticker publié coïncide déjà ferait
# passer une certitude pour une déduction.
#
# `isin_exact` passe DEVANT `ticker_exact`, et ce n'est pas un classement de
# confort : un ticker est unique par place et réemployé d'une place à l'autre
# (« ADF » désigne un groupe armé sur une liste de sanctions et ADF Group Inc.
# à Toronto), un ISIN est unique par instrument. Mesuré sur l'instantané du
# lot 2 : 1 231 couples sont surclassés — 1 122 qui reposaient sur un nom,
# 109 sur un ticker — et le reclassement se VOIT dans `match_method` plutôt
# que de se deviner.
METHOD_RANK = {
    METHOD_ISIN: 0,
    METHOD_TICKER: 1,
    METHOD_NAME: 2,
    METHOD_CLEAN: 3,
    METHOD_HUMAN: 4,
}


def normalise_isin(value: Any) -> str | None:
    """Un ISIN prêt à servir de clé de jointure, ou `None`.

    **La clé de contrôle est vérifiée des DEUX côtés, et le prix est mesuré à
    zéro.** Sur les 95 192 ISIN servis par l'amont et les 307 portés par les
    listes, **95 192 et 307** passent la forme ISO 6166 *et* le Luhn
    (2026-11-01) : la garde ne retire rien aujourd'hui. Elle est là pour le
    jour où une source servira « N/A », « - » ou un code tronqué — une valeur
    bidon partagée par les deux côtés deviendrait sinon une clé de jointure,
    et rapprocherait tout d'un coup.

    `app/utils/isin.py` est réutilisé plutôt que recopié : deux vérifications
    du même code divergeraient sur le sens de parcours du Luhn, piège que ce
    module-là documente déjà.
    """
    code = str(value or "").strip().upper()
    if not code or not is_valid_isin(code):
        return None
    return code


@dataclass(frozen=True)
class UniverseIndex:
    """L'univers vu par le rapprochement : quatre tables, aucune devinette."""

    by_symbol: Mapping[str, str]
    by_name: Mapping[str, tuple[str, ...]]
    by_clean: Mapping[str, tuple[str, ...]]
    # UN ISIN ATTEINT PLUSIEURS SYMBOLES, et c'est correct : une société cotée
    # sur six places a six lignes d'univers, toutes exclues si elle l'est.
    # Mesuré : 52 534 ISIN distincts pour 94 772 lignes couvertes, et les
    # 248 ISIN d'AFSC atteignent 1 418 lignes.
    by_isin: Mapping[str, tuple[str, ...]]

    @property
    def rows(self) -> int:
        return len(self.by_symbol)


def index_universe(rows: Iterable[Mapping[str, Any]]) -> UniverseIndex:
    """Construit l'index depuis des lignes `{symbol, name}`.

    Les noms vides sont ignorés plutôt que rangés sous la clé vide : une clé
    vide rapprocherait tout nom qui se nettoie en rien. Mesuré : **zéro** nom
    de l'univers et **zéro** nom de liste se nettoient en chaîne vide, donc
    cette garde ne retire rien aujourd'hui — elle empêche une régression le
    jour où une source servira « Holdings Ltd ».
    """
    by_symbol: dict[str, str] = {}
    by_name: dict[str, list[str]] = defaultdict(list)
    by_clean: dict[str, list[str]] = defaultdict(list)
    by_isin: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        symbol = (row.get("symbol") or "").strip()
        if not symbol:
            continue
        name = (row.get("name") or "").strip()
        by_symbol[symbol] = name
        # L'ISIN est indexé AVANT la garde sur le nom : une ligne d'univers
        # sans nom garde un ISIN parfaitement joignable, et la perdre serait
        # exactement le trou que la garde ci-dessous cherche à éviter sur les
        # noms. Mesuré : 25 % des lignes n'ont aucun ISIN en amont, elles ne
        # sont simplement pas dans cette table.
        code = normalise_isin(row.get("isin"))
        if code:
            by_isin[code].append(symbol)
        if not name:
            continue
        by_name[name.casefold()].append(symbol)
        cleaned = clean_name(name)
        if cleaned:
            by_clean[cleaned].append(symbol)
    return UniverseIndex(
        by_symbol=by_symbol,
        by_name={k: tuple(v) for k, v in by_name.items()},
        by_clean={k: tuple(v) for k, v in by_clean.items()},
        by_isin={k: tuple(v) for k, v in by_isin.items()},
    )


@dataclass
class DerivedMatch:
    """Un rapprochement déterministe, avec de quoi le contester."""

    source: str
    name_clean: str
    company_name: str
    symbol: str
    method: str
    fan_out: int

    def as_row(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "name_clean": self.name_clean,
            "company_name": self.company_name,
            "symbol": self.symbol,
            "method": self.method,
            "score": None,
            "validated_at": None,
            "notes": f"éventail {self.fan_out}" if self.fan_out > 1 else None,
        }


def derive_matches(
    source: str,
    entries: Sequence[Any],
    index: UniverseIndex,
) -> tuple[list[DerivedMatch], dict[str, int]]:
    """Rapproche une liste de l'univers par les quatre méthodes déterministes.

    Rend les rapprochements et un relevé par méthode. Un nom sans
    rapprochement n'est **pas** une erreur : la Phase 0 a mesuré que l'essentiel
    des listes porte des sociétés non cotées (les 212 de l'OHCHR sont pour la
    plupart israéliennes et non cotées), et un nom non rapproché reste servi
    comme entrée de liste — c'est l'exclusion qui est la donnée, pas la
    jointure.
    """
    found: dict[tuple[str, str], DerivedMatch] = {}
    counts: dict[str, int] = {
        METHOD_ISIN: 0,
        METHOD_TICKER: 0,
        METHOD_NAME: 0,
        METHOD_CLEAN: 0,
    }
    noms_sans_rapprochement = 0
    # LA POLITIQUE EST PORTÉE PAR LA SOURCE, et elle est mesurée. `name_clean`
    # est juste sur une liste de SOCIÉTÉS et faux sur une liste de SANCTIONS,
    # où la forme juridique est ce qui distingue deux entités — « ENEL LLC »
    # rapprochait Enel SpA sur 11 lignes. Une source inconnue du registre
    # n'autorise rien : un parseur neuf ne doit pas écrire des rapprochements
    # avant que sa politique ait été décidée.
    autorisees = BY_KEY[source].allowed_methods if source in BY_KEY else ()
    refusees: dict[str, int] = {}

    for entry in entries:
        company = (getattr(entry, "company_name", "") or "").strip()
        if not company:
            continue
        # DEUX CLÉS, ET IL FAUT LES DEUX. `lookup` cherche dans l'univers avec
        # la règle COURANTE ; `cleaned` est la clé de jointure, et c'est celle
        # que l'entrée PORTE quand elle vient de la base.
        #
        # Les confondre casse la jointure à chaque changement de règle, et le
        # cas a été rencontré : KLP publie « Boeing Co/The », stocké sous
        # `boeing co the` ; après correction de `clean_name`, le rapprochement
        # recalculé portait `boeing` et la route ne joignait plus rien — Boeing
        # perdait sa ligne « Controversial weapons » en silence. Même famille
        # que les versions de clé de cache du dépôt : une valeur DÉRIVÉE puis
        # STOCKÉE doit rester la clé, sinon elle divergera de son code.
        lookup = clean_name(company)
        cleaned = (getattr(entry, "name_clean", None) or lookup).strip()
        hits: list[tuple[str, str, int]] = []

        # L'ISIN D'ABORD, parce que c'est le seul identifiant d'INSTRUMENT des
        # quatre. Deux sources sur sept en publient un : AFSC sur 100 % de ses
        # lignes, OFAC NS-CMIC dans ses remarques sur 52 de ses 67. Les cinq
        # autres n'en portent aucun — leur absence ici n'est pas un refus de
        # politique, c'est l'absence de la donnée, et `derive_matches` ne
        # compte donc rien pour elles.
        code = normalise_isin(getattr(entry, "isin", None))
        if code:
            symbols_isin = index.by_isin.get(code, ())
            for symbol in symbols_isin:
                hits.append((symbol, METHOD_ISIN, len(symbols_isin)))

        ticker = (getattr(entry, "ticker", None) or "").strip()
        if ticker and ticker in index.by_symbol:
            hits.append((ticker, METHOD_TICKER, 1))

        for symbol in index.by_name.get(company.casefold(), ()):
            hits.append((symbol, METHOD_NAME, len(index.by_name[company.casefold()])))

        if lookup:
            symbols = index.by_clean.get(lookup, ())
            for symbol in symbols:
                hits.append((symbol, METHOD_CLEAN, len(symbols)))

        retenus = [h for h in hits if h[1] in autorisees]
        for _symbol, method, _fan in hits:
            if method not in autorisees:
                refusees[method] = refusees.get(method, 0) + 1

        if not retenus:
            noms_sans_rapprochement += 1
            continue

        for symbol, method, fan_out in retenus:
            key = (cleaned or company.casefold(), symbol)
            previous = found.get(key)
            if previous is None or METHOD_RANK[method] < METHOD_RANK[previous.method]:
                found[key] = DerivedMatch(
                    source=source,
                    name_clean=cleaned or company.casefold(),
                    company_name=company,
                    symbol=symbol,
                    method=method,
                    fan_out=fan_out,
                )

    for match in found.values():
        counts[match.method] = counts.get(match.method, 0) + 1
    counts["noms_sans_rapprochement"] = noms_sans_rapprochement
    # Ce que la politique de la source a ÉCARTÉ, par méthode. Servi plutôt que
    # tu : une source dont `name_clean` est refusé doit montrer ce que le refus
    # coûte, sinon le refus se relit comme une absence de données.
    for method, n in refusees.items():
        counts[f"ecartes_par_la_politique_{method}"] = n
    return sorted(found.values(), key=lambda m: (m.name_clean, m.symbol)), counts


# ---------------------------------------------------------------------------
# Payloads servis
# ---------------------------------------------------------------------------


def _source_label(key: str) -> str:
    source = BY_KEY.get(key)
    return source.label if source else key


def not_reverified(
    checked: Mapping[str, date | None],
    keys: Iterable[str],
    today: date,
    max_age_days: int,
) -> list[dict[str, Any]]:
    """Les sources de `keys` non revérifiées depuis plus de `max_age_days`.

    Sans date, la source sort aussi, âge `null`. D101 : `/health` annonçait 0 j
    alors qu'`ohchr` n'était plus revérifiée depuis 27 (403 depuis le 14/11).
    """
    late: list[dict[str, Any]] = []
    for key in keys:
        day = checked.get(key)
        age = (today - day).days if day else None
        if age is None or age > max_age_days:
            late.append(
                {"source": key, "checked_on": day.isoformat() if day else None, "age_days": age}
            )
    return late


def build_check_payload(
    symbols: Sequence[str],
    memberships: Mapping[str, Sequence[Mapping[str, Any]]],
    *,
    as_of: date | None = None,
    sources_ready: Sequence[str] = (),
    checked_on: Mapping[str, date | None] | None = None,
) -> dict[str, Any]:
    """« Ces titres sont-ils sur une liste d'exclusion ? », et ce que vaut la réponse.

    **`excluded: false` n'est jamais servi seul.** Il est accompagné de
    `sources_checked` et de `sources_missing` : un « non » adossé à deux sources
    sur sept n'est pas le même « non » qu'un « non » adossé aux sept, et un
    agent qui ne verrait que le booléen traiterait un trou d'ingestion comme un
    feu vert. C'est la même règle que le `available`/`required` du scorecard du
    lot 1.
    """
    manquantes = [k for k in SOURCE_KEYS if k not in set(sources_ready)]
    resultats = []
    for symbol in symbols:
        lignes = list(memberships.get(symbol, ()))
        resultats.append(
            {
                "symbol": symbol,
                "excluded": bool(lignes),
                "memberships": lignes,
                "sources_hit": sorted({str(line.get("source")) for line in lignes}),
            }
        )
    return {
        "as_of": as_of.isoformat() if as_of else None,
        "symbols": resultats,
        "coverage": {
            "sources_total": len(SOURCE_KEYS),
            "sources_checked": sorted(sources_ready),
            "sources_missing": manquantes,
            "verdict_is_complete": not manquantes,
            # Lue ne veut pas dire relue : la dernière liste d'une source muette
            # reste servie. `null` = dates de vérification non fournies.
            "sources_not_reverified": (
                None
                if checked_on is None or as_of is None
                else not_reverified(
                    checked_on,
                    sorted(sources_ready),
                    as_of,
                    config.FRESHNESS_MAX_AGE_DAYS[FAMILY],
                )
            ),
            "reverification_max_age_days": config.FRESHNESS_MAX_AGE_DAYS[FAMILY],
        },
        "convention": {
            "what_an_exclusion_is": (
                "l'appartenance littérale d'un nom à une liste publiée, citée avec sa "
                "date et son URL de preuve — jamais un jugement porté ici"
            ),
            "match_methods": list(METHOD_RANK),
            "no_llm_judgement": True,
            "halal_verdict": "hors de ce périmètre : vérifié à la main sur Musaffa",
        },
        "caveats": [
            "un nom non rapproché reste une exclusion : l'essentiel des listes porte "
            "des sociétés non cotées, donc l'absence de symbole n'est pas l'absence "
            "d'exclusion",
            "`name_clean` rapproche des noms, pas des entités juridiques : un éventail "
            "élevé est servi dans `notes` pour qu'un rapprochement douteux se voie",
            "`isin_exact` est la seule méthode qui désigne un instrument et non un nom, "
            "mais deux sources sur sept publient un ISIN : ailleurs, la méthode la plus "
            "forte disponible reste un nom",
            "les listes de sanctions (ONU, UE, Royaume-Uni) rapprochent moins de 0,4 % "
            "de leurs entités : leur silence ne dit rien d'un titre",
        ],
        "family": FAMILY,
    }


def build_sources_payload(
    states: Sequence[Mapping[str, Any]],
    *,
    counts: Mapping[str, int] | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """L'état de chaque source : ce qu'elle a servi, quand, et ce qu'elle vaut.

    Les deux régimes de date mesurés en Phase 0 sont servis côte à côte :
    `list_date` (la date de la source, quand elle en publie une) et les nôtres,
    `snapshot_date` (la liste servie a été écrite) et `checked_on` (le fichier a
    été regardé). `list_age_days` n'est calculé que sur la première — calculer un
    âge sur les nôtres donnerait la fraîcheur de notre job sous le nom de celle
    de la liste. D66 : sans `checked_on`, trois listes `unchanged` le 28/11
    n'affichaient que leur 08/11.
    """
    par_source = {str(s.get("source")): s for s in states}
    lignes = []
    for key in SOURCE_KEYS:
        source = BY_KEY[key]
        state = par_source.get(key, {})
        list_date = state.get("last_list_date")
        age = None
        if list_date and today:
            try:
                age = (today - date.fromisoformat(str(list_date))).days
            except ValueError:
                age = None
        lignes.append(
            {
                "source": key,
                "label": source.label,
                "kind": source.kind,
                "url": state.get("url_used") or source.url or source.page,
                "dates_its_file": source.dates_its_file,
                "list_date": str(list_date) if list_date else None,
                "list_age_days": age,
                "snapshot_date": (
                    str(state.get("last_written_snapshot_date"))
                    if state.get("last_written_snapshot_date")
                    else None
                ),
                "checked_on": (
                    str(state.get("last_checked_on")) if state.get("last_checked_on") else None
                ),
                "rows": (counts or {}).get(key, state.get("last_rows")),
                "last_outcome": state.get("last_outcome"),
                "last_error": state.get("last_error"),
                "licence": source.licence,
                "note": source.note,
                "rows_measured_in_phase0": source.rows_measured,
            }
        )
    return {
        "sources": lignes,
        "refused": [{"source": k, "reason": v} for k, v in sorted(REFUSED_SOURCES.items())],
        "convention": {
            "two_date_regimes": (
                "`list_date` est la date que la SOURCE publie (dans son document, dans "
                "le nom du fichier ou dans l'en-tête de son serveur) ; `snapshot_date` "
                "est le jour où nous avons écrit la liste servie, et `checked_on` le "
                "dernier jour où nous avons téléchargé le fichier (inchangé quand la "
                "source est muette ; sur `refused`, le fichier lu n'est pas la liste "
                "servie). Sans date de la source, `list_date` est "
                "`null` : notre fraîcheur n'est jamais servie à sa place. "
                "`dates_its_file: false` écarte seulement l'en-tête du serveur"
            ),
            "no_page_is_read_as_data": (
                "le socle ne lit que des fichiers ; la seule page lue l'est pour "
                "découvrir un lien (KLP), jamais pour en extraire des sociétés"
            ),
        },
        "family": FAMILY,
    }


def build_entries_payload(
    rows: Sequence[Mapping[str, Any]],
    *,
    limit: int,
    rows_available: int | None = None,
) -> dict[str, Any]:
    """Les entrées de liste, fenêtrées, avec ce que la fenêtre cache.

    Même contrat de fenêtre que `/analyst-actions` et le journal du lot 1 :
    `truncated` et `rows_available` sont servis, parce qu'une liste tronquée en
    silence se lit comme une liste complète.
    """
    served = list(rows[:limit])
    return {
        "entries": served,
        "window": {
            "limit": limit,
            "rows_served": len(served),
            "rows_available": rows_available if rows_available is not None else len(rows),
            "truncated": (rows_available if rows_available is not None else len(rows)) > len(served),
        },
        "family": FAMILY,
    }
