"""Les six colonnes de la watchlist, tirées d'UN SEUL appel réseau par titre.

Mesures et arbitrages : `docs/phase0/watchlist.md`. Décisions : `docs/watchlist.md`.

## Pourquoi un module à part, et pas `markets_enrichment`

Les deux calculent des variations depuis une série de clôtures, et la
ressemblance s'arrête là. `markets_enrichment` sert des INDICES — `^GSPC`,
`^DAX`, `EURUSD=X` — dont l'historique se compte en décennies et dont la liste
est câblée dans le code. Ses raccourcis y sont sans conséquence :

- `compute_perf_n_back` dit dans son propre docstring « si l'historique
  disponible est < n+1, prend le plus ancien comme base ». Sur un indice, ce
  cas n'arrive jamais. Sur une watchlist, il arrive tout de suite ;
- `build_enriched_quote` fait `prev = closes[-2] if len(closes) >= 2 else last`,
  donc une variation de **0,0** quand il n'y a qu'une séance.

Une watchlist est alimentée par une recherche LIBRE sur 112 671 lignes. Mesuré
le 2026-09-13 sur 60 symboles tirés au hasard de l'univers : **12 ne rendent
aucune séance**, et parmi ceux qui en rendent, `BCTXL` en a **1**, `FTRK` **40**,
`BHAV` **103**. Les deux raccourcis ci-dessus produiraient, sur ces lignes,
« variation du jour : 0,0 % » et « variation sur 1 mois » calculée sur quatre
séances — deux chiffres faux sous deux en-têtes justes.

D'où un module distinct, dont le contrat est l'inverse : **une fenêtre non
couverte rend `null`, jamais une valeur calculée sur ce qui restait.**

## `null` ≠ 0, dans les deux sens, sur chaque colonne

- `null` = la fenêtre n'est pas couverte, ou la source est muette ;
- `0.0` = une mesure qui vaut zéro.

Les deux existent réellement dans les données, et le test le verrouille sur des
cas mesurés : `TTAN` clôture le 2026-09-11 **sur son plus bas de 52 semaines**,
donc `position_in_52w_pct` vaut **0.0** — un fait, pas une absence. `BCTXL`
n'a qu'une séance, donc `change_1d_pct` vaut **`null`** — une absence, pas un
titre stable.

## La série : ajustée des SPLITS, pas des DIVIDENDES

`auto_adjust=False`, exactement comme `portfolio_history` et pour la même
raison mesurée : la série ajustée des dividendes passe SOUS les prix réellement
cotés (RIO à 88,88 contre 93,37 le 2026-03-05). La colonne servie est une
**clôture**, un niveau que le porteur compare à ce que son courtier affiche ;
un niveau faux se voit tout de suite.

Le prix de ce choix est nommé plutôt que masqué : les variations calculées sur
cette série sont des **rendements de PRIX**, hors dividendes. Ce n'est pas le
rendement total. Le payload le dit (`price_series`, `returns`), il ne laisse
pas le déduire.

## Aucun prix « temps réel », et c'est une décision

Le TTL de cette série est `ohlcv_daily`, soit 24 h. `app/config.py` est
explicite : 60 s est « le TTL que doit prendre TOUT prix servi, d'où qu'il
vienne », après l'incident mesuré où AIXA a été servi à 41,27 contre 37,30 en
clôture pendant six jours.

La watchlist ne sert donc **pas un prix** : elle sert une **clôture datée**.
`last_close` ne va jamais sans `last_close_date`. Servir un vrai prix coûterait
un appel `quote` par titre — c'est le panier de la PR 2, pas celui-ci.

**La date ne suffisait PAS, et c'est mesuré.** Cette section affirmait que
`last_close_date` « rend la colonne honnête sous un cache de 24 h ». Faux :
`parse_closes` n'avait aucune borne, donc la barre EN COURS de la séance
entrait et `build_metrics` la servait sous le nom `last_close`, **datée du
jour**. La date était juste et la chose datée n'était pas une clôture. Mesuré
par injection le 2026-10-11 sur les six lignes suivies, 42 instants
intraséance : **12 des 16 champs servis** bougeaient, `change_1d_pct` servait
le signe INVERSE de la vraie séance sur **11 instants sur 42**, et le cache ne
figeait pas la valeur *à une clôture* — il la figeait *à l'instant du miss*.

D'où `session_cutoff` : une borne **CALENDAIRE**, nommée dans le payload
(`session_boundary`), qui écarte toute séance datée du jour UTC courant. Elle
n'exige **aucune table d'heures de clôture**, donc elle traite XJPX comme
XNAS. Son prix est un retard **borné et lisible** — 18 h sur XJPX, 4 h sur
XNYS/XNAS à l'heure d'été, 3 h à l'heure d'hiver. Décision :
`docs/watchlist-cloture.md`, mesures : `docs/phase0/watchlist-cloture.md`.
"""

from __future__ import annotations

import asyncio
import logging
import math
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, Mapping, Sequence

from app.config_routing import ROUTING_POLICY
from app.models.universe import SECTOR_TAXONOMY as UNIVERSE_SECTOR_TAXONOMY
from app.models.universe import clean_sector
from app.routing import try_sources_chain

logger = logging.getLogger(__name__)

# v4 : `high_low_52w_basis` (D133), une clé de plus, aucune valeur ne change.
#
# v3 : la séance EN COURS est écartée (`session_boundary`), donc des VALEURS
# changent sur les douze champs que la bougie partielle touchait, et une clé
# s'ajoute au payload.
#
# v2 : `sector` par ligne, et le bloc `sector_classification` qui le date.
#
# Bump DOCUMENTAIRE, comme celui de `SUMMARY_SHAPE_VERSION`, et il faut le dire
# pour que personne ne croie qu'il protège quelque chose : ce numéro n'entre
# dans AUCUNE clé de cache — le cache de la watchlist porte sur les SÉRIES
# (`ohlcv_daily`, 24 h, par symbole), jamais sur le payload, qui est reconstruit
# à chaque appel. La version existe pour que deux payloads de formes
# différentes ne portent pas le même numéro.
WATCHLIST_SHAPE_VERSION = "v4"

# Taxonomie et normalisation du secteur : définies UNE fois, dans la couche
# universe à qui la colonne appartient, et partagées avec `/portfolio/summary`.
# Deux copies divergeraient le jour où l'une des deux traiterait la chaîne vide
# autrement que l'autre.
SECTOR_TAXONOMY = UNIVERSE_SECTOR_TAXONOMY

# Fenêtre demandée à la source. C'est celle que la Phase 0 a chiffrée
# (0,44 s pour 25 titres) et celle dont dépendent les quatre colonnes de
# variation. La changer change le coût annoncé ET le sens de `change_1y_pct`.
SERIES_PERIOD = "1y"
SERIES_INTERVAL = "1d"

# Ajustée des splits, PAS des dividendes. Même constante et même valeur que
# `portfolio_history.PRICE_SERIES` — les deux répondent à la même question
# (« que valait la ligne ce jour-là »), contrairement à
# `portfolio_benchmark.PRICE_SERIES`, qui répond à « qu'a rapporté l'argent ».
PRICE_SERIES = "close_split_adjusted_only"

# Ce que les variations mesurent, nommé dans le payload. Conséquence directe de
# `PRICE_SERIES` : sans les dividendes réinvestis, ce sont des rendements de
# prix, et les appeler « performance » serait les surestimer d'autant.
RETURNS = "price_return_excluding_dividends"

# `high_52w` / `low_52w` sont les extrêmes des CLÔTURES, quand `/quote` et la
# fiche synthèse servent ceux de SÉANCE. Mesuré le 2026-12-07 (D133) : 2,3 %
# d'écart médian sur 11 titres, 5,13 % sur ARDX (7,99 contre 8,40).
# La base des clôtures reste : `position_in_52w_pct` y place une clôture.
HIGH_LOW_52W_BASIS = "close"

# --- Les deux règles de couverture, et pourquoi elles diffèrent --------------
#
# Elles ne sont pas deux façons d'écrire la même chose, parce que les deux
# bases ne sont pas au même endroit :
#
# - la base du MOIS est À L'INTÉRIEUR de la fenêtre. On peut donc la chercher
#   par date, vers l'arrière, comme `portfolio_benchmark._close_at` — et si
#   aucune séance n'existe à cette date ou avant, la colonne n'existe pas ;
# - la base de l'ANNÉE est AU BORD de la fenêtre, puisque la fenêtre EST
#   l'année. Aucune recherche vers l'arrière ne peut aboutir : la seule
#   question possible est « cette fenêtre est-elle réellement longue d'un
#   an ? », et seul son AMPLITUDE y répond.

# Recul du mois, en jours CALENDAIRES et non en séances. Une borne en séances
# serait dépendante de la place : mesuré le 2026-09-13 sur la même fenêtre d'un
# an, 251 séances sur XNYS/XNAS, 253 sur XETR, 255 sur XAMS. Un « mois » de
# 22 séances ne recouvre donc pas la même durée selon le titre.
MONTH_LOOKBACK_DAYS = 30

# Amplitude minimale pour qu'une fenêtre mérite l'étiquette « 1 an ».
#
# 350 jours, et le chiffre sort d'une mesure, pas d'une convention. Relevé le
# 2026-09-13, `period="1y"` rend des amplitudes de :
#
#     EOG, RIO, NVO, CRWD, TTAN, AAPL…  364 j   (251 séances)
#     AIXA.DE                           365 j   (253 séances)
#     STUB, coté 5 jours après le bord  359 j   (248 séances)
#     ------------------------------------------ frontière
#     AIIA                              291 j   (200 séances)
#     KBON                              227 j   (158 séances)
#     BHAV                              148 j   (103 séances)
#     FTRK                               56 j    (40 séances)
#     BCTXL                               0 j     (1 séance)
#
# Toute valeur entre 292 et 358 sépare les deux groupes. 350 laisse deux
# semaines sous le nominal de 365 — de quoi absorber une ligne cotée quelques
# séances après le bord de fenêtre et l'arrêt de fin d'année — tout en restant
# très au-dessus des 291 jours de la plus longue fenêtre incomplète mesurée.
MIN_SPAN_DAYS_FOR_ONE_YEAR = 350

# Plafond DUR de titres servis en une réponse, et il ne faut pas le confondre
# avec le plafond de lisibilité.
#
# La Phase 0 a nommé **25** « le plafond honnête d'une page » : c'est une
# recommandation d'affichage, mesurée sur ce qu'un tableau reste capable de
# montrer. Elle n'a pas sa place ici — tronquer à 25 déciderait à la place de
# l'utilisateur de ce qu'il a le droit de suivre.
#
# 100 est autre chose : la borne au-delà de laquelle un seul appel déclencherait
# une fan-out qu'on n'a pas mesurée. À 8 en vol et ~0,15 s par vague, 100 titres
# tiennent en ~2 s ; sans borne, une watchlist de mille lignes ferait mille
# appels sortants sur un seul `GET`.
#
# La troncature n'est jamais muette : `total` et `count` diffèrent, et le
# payload porte `max_symbols`.
WATCHLIST_MAX_SYMBOLS = 100

# Bornage de la fan-out. **C'est une borne de CONCURRENCE, pas un limiteur de
# débit**, et la distinction est celle qu'`app/services/rate_limiter.py` pose
# dans son propre docstring : un sémaphore borne le nombre de requêtes EN VOL,
# pas le nombre par seconde.
#
# Le dépôt n'a de vrai limiteur que pour SEC EDGAR, dont la politique est
# publiée et dont le dépassement se paie d'un bannissement par IP. yfinance n'en
# a pas, ici ni ailleurs — `portfolio_service.load_split_map` et
# `risk.compute` lancent leurs appels sans borne du tout. Cette borne est donc
# un resserrement par rapport à l'existant, pas un relâchement.
#
# 8, parce que c'est la valeur sous laquelle la Phase 0 a mesuré 0,44 s pour
# 25 titres. Une borne différente rendrait ce chiffre inexact.
SERIES_CONCURRENCY = 8

# --- Raisons servies --------------------------------------------------------
#
# Un ensemble FERMÉ et nommé. Une ligne sans série n'est pas une ligne en
# erreur : elle est servie, avec ses colonnes à `null` et la raison à côté.
REASON_NO_PRICE_SERIES = "no_price_series"

FAMILY = "watchlist"

# --- La BORDURE, et c'est une règle de CALENDRIER ---------------------------
#
# Nommée dans le payload à côté de `price_series`, `returns` et `period` : une
# borne qui retarde la dernière clôture de 18 h sur XJPX doit être lisible sans
# lire le code.
SESSION_BOUNDARY = "exclude_sessions_dated_on_or_after_today_utc"


def session_cutoff(now: datetime | None = None) -> date:
    """La dernière date pouvant porter une séance close. La veille, en UTC.

    **Aucune table d'heures de clôture, et c'est la décision.**
    `risk.last_closed_session_date` consulte `_MARKET_CLOSE_LOCAL` (deux
    entrées) et traite une place absente de la table autrement qu'une place
    présente. Le réutiliser ici demanderait le fuseau de chaque ligne — or
    `universe` porte `mic` et `exchange`, jamais `exchangeTimezoneName`, et
    aller le chercher coûterait un **second appel réseau par titre**, ce que ce
    module refuse par construction (un appel par titre, 0,44 s pour 25).

    La règle retenue tient donc en une soustraction de dates : une séance datée
    du jour UTC courant n'est jamais servie. Elle est identique pour toutes les
    places, et elle est **sûre** pour toute place située à l'est de UTC−8 —
    minuit UTC du lendemain est postérieur à la clôture de la séance du jour
    partout où le dépôt sert des lignes (mesuré sur XJPX, XNYS et XNAS, aux
    deux régimes d'heure d'été).

    Son prix est un retard, **borné et visible** dans `last_close_date` et
    `coverage.window_end` : **18 h** sur XJPX (la clôture de Tokyo apparaît à
    l'ouverture de la séance suivante), **4 h** sur XNYS/XNAS en heure d'été,
    **3 h** en heure d'hiver. Un jour de retard nommé vaut mieux qu'un prix
    d'aujourd'hui sous un nom de clôture.

    `now` entre par la porte pour que la règle se teste sans horloge.
    """
    clock = now or datetime.now(tz=timezone.utc)
    return clock.astimezone(timezone.utc).date() - timedelta(days=1)


def parse_closes(
    rows: Sequence[Mapping[str, Any]] | None, until: date | None = None
) -> list[tuple[date, float]]:
    """Enregistrements `get_history` -> `[(date, clôture)]` triés et BORNÉS.

    Même lecture tolérante que `portfolio_history.parse_closes` — `Date`,
    `date` ou `index` selon ce que la source a rendu.

    **Rejet de valeur aligné sur `risk.parse_closes` : `math.isfinite` et
    `> 0`.** Le docstring annonçait un « même rejet » qu'il ne faisait pas :
    c'était vrai à la lettre et trompeur, parce que le test était `value != value`, donc le
    `NaN` et **rien d'autre**. Mesuré sur 26 cas de lignes identiques, `+inf`,
    `−inf`, `0.0` et `−12,5` entraient ici et étaient rejetés là-bas, puis
    traversaient `max()`, `min()` et toutes les variations. Le `NaN` reste le
    cas réel — yfinance en rend un sur la séance du jour des places
    européennes, mesuré sur AIXA.DE et ISDW.L — et la même séance a déjà été
    servie avec un close puis avec `NaN` à quelques minutes d'écart.

    **`until` est la BORDURE**, et son défaut est `session_cutoff()`, jamais
    « pas de borne » : un appelant qui ne passe rien obtient la règle. Sans
    elle, la barre EN COURS de la séance entrait et `build_metrics` la servait
    sous le nom `last_close` — 12 des 16 champs servis bougeaient en séance.

    Rend une LISTE de paires et non un dict, contrairement aux deux homonymes :
    ici l'ordre est l'information — « la séance précédente » n'a de sens que
    dans une suite. Les trois ne fusionnent pas, et
    `docs/watchlist-cloture.md` dit pourquoi.
    """
    bound = session_cutoff() if until is None else until
    out: dict[date, float] = {}
    for row in rows or []:
        raw_date = row.get("Date") or row.get("date") or row.get("index")
        raw_close = row.get("Close", row.get("close"))
        if raw_date is None or raw_close is None:
            continue
        try:
            value = float(raw_close)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(value) or value <= 0:
            continue
        try:
            when = datetime.fromisoformat(str(raw_date)).date()
        except ValueError:
            continue
        if when > bound:
            continue
        out[when] = value
    return sorted(out.items())


def pct_change(base: float | None, last: float | None) -> float | None:
    """Variation en %, ou `null`. Ne rend JAMAIS `0.0` par défaut.

    `base` nul rend `null` et non une division protégée à zéro : une variation
    depuis un prix de zéro n'est pas de 0 %, elle n'existe pas.
    """
    if base is None or last is None or not base:
        return None
    return (last - base) / base * 100.0


def close_at_or_before(
    closes: Sequence[tuple[date, float]], when: date
) -> tuple[date, float] | None:
    """La séance à `when`, sinon la dernière connue AVANT elle. `None` si aucune.

    **Recherche vers l'ARRIÈRE uniquement**, jamais « la plus proche dans les
    deux sens » : c'est l'invariant posé par la PR #40 et repris par
    `portfolio_history` comme par `portfolio_benchmark`. Une base postérieure à
    la date visée n'a pas pu servir de base — la prendre ne serait pas
    imprécis, ce serait faux.
    """
    found: tuple[date, float] | None = None
    for day, value in closes:
        if day > when:
            break
        found = (day, value)
    return found


def build_coverage(closes: Sequence[tuple[date, float]]) -> dict[str, Any]:
    """Ce que la fenêtre couvre RÉELLEMENT, et la règle qui en décide.

    Servi dans le payload plutôt que déduit, comme `calendar_rule` et
    `fx_rule` ailleurs dans le dépôt : sans lui, un `change_1y_pct` à `null`
    est indiscernable d'une panne. Avec lui, il se relit — 103 séances sur
    148 jours, donc pas un an, donc `null`.
    """
    if not closes:
        return {
            "sessions": 0,
            "window_start": None,
            "window_end": None,
            "span_days": None,
            "covers_one_year": False,
            "min_span_days_for_one_year": MIN_SPAN_DAYS_FOR_ONE_YEAR,
            "month_lookback_days": MONTH_LOOKBACK_DAYS,
        }
    first, last = closes[0][0], closes[-1][0]
    span = (last - first).days
    return {
        "sessions": len(closes),
        "window_start": first.isoformat(),
        "window_end": last.isoformat(),
        "span_days": span,
        "covers_one_year": span >= MIN_SPAN_DAYS_FOR_ONE_YEAR,
        "min_span_days_for_one_year": MIN_SPAN_DAYS_FOR_ONE_YEAR,
        "month_lookback_days": MONTH_LOOKBACK_DAYS,
    }


def empty_metrics() -> dict[str, Any]:
    """Les six colonnes, toutes à `null`. La forme ne change JAMAIS.

    Une ligne sans série porte les mêmes clés qu'une ligne complète. Le front
    n'a donc pas deux formes à distinguer, et une clé absente ne peut pas se
    lire comme une valeur absente — ce sont deux choses différentes et une
    seule doit exister.
    """
    return {
        "last_close": None,
        "last_close_date": None,
        "previous_close": None,
        "previous_close_date": None,
        "change_1d_pct": None,
        "change_1mo_pct": None,
        "change_1mo_base_date": None,
        "change_1y_pct": None,
        "change_1y_base_date": None,
        "high_52w": None,
        "low_52w": None,
        "position_in_52w_pct": None,
    }


def build_metrics(closes: Sequence[tuple[date, float]]) -> dict[str, Any]:
    """Les SIX colonnes, depuis la seule série d'un an. Fonction pure.

    Chacune est servie **si et seulement si** sa fenêtre est couverte :

    1. `last_close` **+ sa date** — dès qu'il existe une séance ;
    2. `change_1d_pct` — dès qu'il en existe DEUX. Une seule séance rend
       `null`, jamais `0.0` (cas mesuré : `BCTXL`) ;
    3. `change_1mo_pct` — s'il existe une séance à `dernière − 30 jours` ou
       avant, avec la date de cette base ;
    4. `change_1y_pct` — si la fenêtre couvre réellement une année
       (`MIN_SPAN_DAYS_FOR_ONE_YEAR`). La base est alors la PREMIÈRE séance,
       et sa date est servie ;
    5. `high_52w` / `low_52w` — **seulement si la fenêtre couvre une année**.
       C'est la garde la moins évidente et la plus nécessaire : un plus-haut
       calculé sur 103 séances n'est pas un plus-haut de 52 semaines, et le
       servir sous ce nom serait un mensonge silencieux (cas mesuré : `BHAV`) ;
    6. `position_in_52w_pct` — même garde, plus `haut > bas`. Sur une séance
       unique le haut égale le bas, et la position n'est pas définie : `null`,
       pas `50.0` ni `0.0`.
    """
    metrics = empty_metrics()
    if not closes:
        return metrics

    last_date, last = closes[-1]
    metrics["last_close"] = last
    metrics["last_close_date"] = last_date.isoformat()

    if len(closes) >= 2:
        prev_date, prev = closes[-2]
        metrics["previous_close"] = prev
        metrics["previous_close_date"] = prev_date.isoformat()
        # `pct_change` rend `0.0` si les deux clôtures sont égales — une séance
        # réellement plate — et `null` si la base est nulle. Les deux sont
        # justes, et c'est bien pour ça que le défaut n'est pas `0.0`.
        metrics["change_1d_pct"] = pct_change(prev, last)

    month_base = close_at_or_before(
        closes[:-1], last_date - timedelta(days=MONTH_LOOKBACK_DAYS)
    )
    if month_base is not None:
        metrics["change_1mo_base_date"] = month_base[0].isoformat()
        metrics["change_1mo_pct"] = pct_change(month_base[1], last)

    coverage = build_coverage(closes)
    if coverage["covers_one_year"]:
        first_date, first = closes[0]
        metrics["change_1y_base_date"] = first_date.isoformat()
        metrics["change_1y_pct"] = pct_change(first, last)

        values = [value for _, value in closes]
        high, low = max(values), min(values)
        metrics["high_52w"] = high
        metrics["low_52w"] = low
        if high > low:
            # `0.0` quand la dernière clôture EST le plus bas, `100.0` quand
            # elle EST le plus haut. Deux mesures, pas deux absences — mesuré
            # sur TTAN, au plus bas le 2026-09-11.
            metrics["position_in_52w_pct"] = (last - low) / (high - low) * 100.0

    return metrics


def sector_snapshot_date(
    universe_rows: Iterable[Mapping[str, Any]],
) -> str | None:
    """La date d'instantané des lignes d'univers SERVIES, en ISO.

    Prise dans la donnée et non dans une constante du dépôt : l'univers est un
    instantané rafraîchi À LA MAIN, et une date écrite ailleurs que dans la
    ligne mentirait dès le rafraîchissement suivant.

    La plus RÉCENTE quand plusieurs coexistent — un chargement partiel laisse
    des lignes d'un instantané précédent, et annoncer la plus ancienne ferait
    passer pour vieux un secteur qui ne l'est pas. `None` quand aucune ligne
    n'est servie : pas de ligne, pas de date, et surtout pas celle du jour.
    """
    dates = [
        row["snapshot_date"]
        for row in universe_rows
        if row.get("snapshot_date") is not None
    ]
    if not dates:
        return None
    newest = max(dates)
    return newest.isoformat() if hasattr(newest, "isoformat") else str(newest)


def build_row(
    item: Mapping[str, Any],
    universe_row: Mapping[str, Any] | None,
    source: str,
    rows: Sequence[Mapping[str, Any]] | None,
    *,
    until: date | None = None,
) -> dict[str, Any]:
    """Une ligne servie : le favori, son identité d'univers, ses six colonnes.

    `universe_row` à `None` n'est pas une erreur. Un symbole suivi peut sortir
    de l'univers entre deux `refresh_universe`, et l'univers lui-même est un
    instantané rafraîchi à la main. La ligne vit, `in_universe` vaut `False`, et
    l'identité est à `null` — ce qui est un fait, pas un trou.

    `source` vient de `try_sources_chain` et vaut `"none"` quand aucune source
    n'a répondu. Il n'est jamais posé d'avance : c'est le contrat de
    `tests/test_source_never_lies.py`, et la raison pour laquelle
    `unavailable_reason` et `source` sont décidés au même endroit.

    **`has_series` est calculé APRÈS la bordure, et c'est voulu.** Une ligne
    dont la seule barre serait celle du jour sortait avec un prix intraséance
    sous `last_close` et `source: "yfinance"` : une ligne d'apparence complète
    dont aucun champ n'était une clôture. Elle sort maintenant comme la ligne
    muette qu'elle est, avec `unavailable_reason: "no_price_series"` — on n'a
    aucune séance close pour elle, et c'est un fait, pas un trou.
    """
    closes = parse_closes(rows or [], until)
    has_series = bool(closes)
    return {
        "symbol": item["symbol"],
        "added_at": item.get("added_at"),
        "notes": item.get("notes"),
        "company": (universe_row or {}).get("name"),
        "mic": (universe_row or {}).get("mic"),
        "exchange": (universe_row or {}).get("exchange"),
        "in_universe": universe_row is not None,
        # Un CHAMP, tiré de la ligne d'univers DÉJÀ chargée — aucune requête,
        # aucun appel réseau de plus. Et trois états distincts qu'il ne faut
        # pas confondre : hors univers (`in_universe: false`), dans l'univers
        # sans secteur (`6525.T`, coté à Tokyo), dans l'univers avec secteur.
        # Les deux premiers rendent `null`, mais pour des raisons différentes,
        # et `in_universe` les sépare.
        "sector": clean_sector((universe_row or {}).get("sector")),
        "source": source if has_series else "none",
        "unavailable_reason": None if has_series else REASON_NO_PRICE_SERIES,
        "coverage": build_coverage(closes),
        **build_metrics(closes),
    }


async def load_series(yfinance: Any, symbols: Sequence[str]) -> dict[str, tuple[str, Any]]:
    """`{symbole: (source, enregistrements)}`. Ne lève jamais.

    Un appel par titre, bornés à `SERIES_CONCURRENCY` en vol. Chaque appel
    passe par `try_sources_chain`, qui rend `("none", None)` quand la chaîne
    échoue au lieu de remonter l'exception : **un titre muet ne doit pas
    emporter la page**. C'est le même arbitrage que `load_split_map`, et le
    même piège évité — `try_sources_chain` attrape ce que lève la coroutine,
    donc la construction de la coroutine reste dans le `try`.

    Chaque titre demandé a une entrée, toujours. Une clé absente et une série
    vide ne diraient pas la même chose, et une seule des deux doit exister.

    ## LE GROUPÉ A ÉTÉ ÉCRIT, MESURÉ, ET ABANDONNÉ — 2026-09-18

    `yf.download(tickers, group_by="ticker")` est présenté partout comme « un
    appel pour N titres ». **Il ne l'est pas**, et c'est vérifiable dans la
    source de la lib : `yfinance.multi.download` appelle `_download_one` PAR
    TICKER dans un pool de `min(len(tickers), cpu_count() * 2)` threads. Il n'y
    a pas d'endpoint Yahoo groupé derrière — il y a N allers-retours, comme
    ici, avec une autre plomberie.

    Mesuré sur 25 titres, un an de séances, **processus neufs et cache vide**,
    trois répétitions alternées :

        per-ticker (ce code, 8 en vol)   1,012   0,988   1,084  s
        yf.download groupé               1,023   1,112   1,133  s

    **Aucun gain**, et le groupé est même marginalement plus lent. Le 0,71 s
    contre 0,17 s relevé au premier essai était un artefact : les deux mesures
    partageaient un processus, et le groupé passait en SECOND, avec le cache de
    fuseaux de yfinance et la session TLS déjà chauds.

    Ce que le groupé aurait coûté, en regard de ce zéro : un second namespace
    de cache — obligatoire, parce que `yf.download` rend un index SANS fuseau
    (`'2025-09-18T00:00:00'` contre `'2025-09-18T00:00:00-04:00'`) et convertit
    la trame large en float32 (`Adj Close` 237.0045166015625 contre
    237.00450134277344) — donc deux contenus différents qu'il aurait fallu
    empêcher de partager une clé, plus un repli per-ticker pour les symboles
    qu'un lot laisse vides. Deux chemins et deux caches pour 0 %.

    Le chiffre de « ~4,5 s à froid pour 10 lignes » qui motivait ce chantier
    appartient à `watchlist_metrics` (25 titres, `.info` + GARCH), pas à cette
    route-ci : la Phase 0 de `watchlist` mesurait déjà **0,44 s pour 25
    titres**. Il n'y avait pas de temps à récupérer ici.
    """
    ordered = list(dict.fromkeys(symbols))
    if not ordered:
        return {}

    semaphore = asyncio.Semaphore(SERIES_CONCURRENCY)
    policy = ROUTING_POLICY["watchlist_series"]

    async def one(symbol: str) -> tuple[str, tuple[str, Any]]:
        async with semaphore:
            def build(name: str):
                async def fetch() -> Any:
                    if name != "yfinance" or yfinance is None:
                        return None
                    return await yfinance.get_history(
                        symbol,
                        period=SERIES_PERIOD,
                        interval=SERIES_INTERVAL,
                        auto_adjust=False,
                    )

                return fetch

            try:
                source, data = await try_sources_chain(
                    [(name, build(name)) for name in policy], symbol
                )
            except Exception as e:  # noqa: BLE001
                # `try_sources_chain` promet de ne pas lever, mais la promesse
                # porte sur les APPELS, pas sur la construction de la liste ni
                # sur une doublure incomplète. Même piège que `load_split_map`,
                # constaté là-bas sur un service de test sans la méthode.
                logger.warning("watchlist : série %s inaccessible (%s)", symbol, e)
                return symbol, ("none", None)
            return symbol, (source, data)

    pairs = await asyncio.gather(*(one(s) for s in ordered))
    return dict(pairs)


def build_payload(
    rows: Sequence[Mapping[str, Any]],
    *,
    total: int | None = None,
    sector_snapshot_date: str | None = None,
) -> dict[str, Any]:
    """L'enveloppe servie par `GET /watchlist`.

    `total` est le nombre de favoris EN BASE, `count` celui des lignes servies.
    Les deux diffèrent quand `WATCHLIST_MAX_SYMBOLS` a tronqué, et c'est la
    seule façon de voir la troncature depuis la réponse. `total` vaut `count`
    quand l'appelant ne le précise pas — jamais `null`, qui laisserait croire
    que le compte est inconnu.

    **200 avec `items: []` quand la watchlist est vide, jamais 404** : une
    watchlist sans titre n'est pas une ressource absente, c'est l'état du
    premier jour. Même règle que `/portfolio/history`, qui rend `points: []`
    plutôt qu'une erreur.

    Les trois constantes de série sont NOMMÉES dans le payload plutôt que
    déduites — `price_series` dit que les clôtures ne sont pas ajustées des
    dividendes, `returns` dit ce que les variations mesurent, et `period` dit
    sur quelle fenêtre. Un lecteur qui les ignore lirait des rendements totaux
    là où il n'y en a pas.
    """
    return {
        "shape_version": WATCHLIST_SHAPE_VERSION,
        "period": SERIES_PERIOD,
        "price_series": PRICE_SERIES,
        "returns": RETURNS,
        "high_low_52w_basis": HIGH_LOW_52W_BASIS,
        # La BORDURE, nommée comme les trois constantes au-dessus. Le dépôt
        # nomme ses règles dans le payload plutôt que de les laisser déduire
        # (`calendar_rule`, `fx_rule`, `stale_price_policy`) : un retard de
        # 18 h sur XJPX doit être lisible sans ouvrir le code.
        "session_boundary": SESSION_BOUNDARY,
        "max_symbols": WATCHLIST_MAX_SYMBOLS,
        "count": len(rows),
        "total": len(rows) if total is None else total,
        # Le secteur est SERVI PAR LIGNE et n'est JAMAIS agrégé ici. Ce bloc
        # ne porte donc aucun compte : il nomme la taxonomie et l'âge de
        # l'instantané, les deux choses qu'une ligne ne peut pas dire
        # toute seule. Une liste de veille n'a pas d'EXPOSITION — elle n'a pas
        # d'argent derrière — et le mot est réservé à `/portfolio/summary`.
        "sector_classification": {
            "taxonomy": SECTOR_TAXONOMY,
            "source": "universe",
            "snapshot_date": sector_snapshot_date,
            "note": (
                "Classification approximée par la COMMUNAUTÉ (FinanceDatabase), "
                "servie telle quelle et datée par `snapshot_date`. Elle "
                "n'alimente aucun signal, aucun calcul de risque et aucun "
                "verdict. `sector: null` sur une ligne `in_universe: true` est "
                "un titre NON CLASSÉ, pas un titre inconnu : il se compte dans "
                "une part « inconnu » et ne se répartit jamais sur les autres."
            ),
        },
        "items": list(rows),
        "note": (
            "Clôtures ajustées des SPLITS et pas des dividendes : les variations "
            "sont des rendements de PRIX, pas des rendements totaux. "
            "`last_close` est une CLÔTURE datée, pas un prix temps réel : la "
            "séance EN COURS est écartée par une règle calendaire "
            "(`session_boundary`), et c'est `last_close_date` qui dit de quelle "
            "séance la valeur vient. La contrepartie est un retard sur la "
            "clôture la plus récente, de 3 h à 18 h selon la place, lisible "
            "dans `last_close_date` et `coverage.window_end`. "
            "Une colonne à `null` n'est pas une valeur nulle : le bloc "
            "`coverage` de la ligne dit quelle fenêtre manquait."
        ),
    }
