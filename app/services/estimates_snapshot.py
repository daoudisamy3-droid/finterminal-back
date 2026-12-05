"""Logique pure du snapshot d'estimations d'analystes.

Aucun réseau, aucune base, aucun pandas : ce module transforme un payload déjà
extrait en lignes prêtes à écrire, et se teste hors ligne avec des fixtures
réelles (`tests/fixtures/estimates/`). Le fetch et l'écriture vivent dans
`scripts/snapshot_estimates.py`.

Les décisions codées ici sont toutes issues de mesures de Phase 0
(`docs/phase0/estimates_snapshot_phase0.md`, §7 et §8) :

- `null ≠ 0` — le test porte sur le COMPTE D'ANALYSTES, jamais sur la valeur ;
- l'ancrage des périodes relatives de yfinance, avec garde de 400 jours ;
- `symbol_returned` conservé et comparé, la ligne étant écrite quand même ;
- trois comptes d'analystes distincts, jamais fondus en un.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.services.ticker_mapping import resolve_quote_ticker

SOURCE_YFINANCE = "yfinance"
SOURCE_FMP = "fmp"

PERIOD_ANNUAL = "annual"
PERIOD_QUARTER = "quarter"

# Statuts de la table des refus. `refused` et `empty` sont distincts à dessein :
# la source qui OPPOSE un message n'est pas la source qui ne connaît pas le
# titre — c'est exactement la distinction 503/404 mesurée au §2.3.
STATUS_OK = "ok"
STATUS_REFUSED = "refused"
STATUS_EMPTY = "empty"
STATUS_ANCHOR_UNRESOLVED = "anchor_unresolved"
STATUS_ERROR = "error"

# Garde d'ancrage. `nextFiscalYearEnd` désigne la fin de l'exercice EN COURS :
# il est donc au plus à un exercice de distance. 400 jours laissent passer un
# exercice de 53 semaines et un décalage de publication, et arrêtent une valeur
# aberrante. Au-delà, on n'écrit PAS : une période mal datée se mélangerait en
# silence à une autre, ce qui est pire qu'une période absente.
ANCHOR_MAX_DAYS = 400

# Les seules étiquettes yfinance ingérées au jour 1. `0q` et `+1q` sont
# volontairement absents : `mostRecentQuarter` est servi, mais AUCUNE mesure ne
# prouve que `0q` soit le trimestre suivant, et ancrer sur une supposition
# contredirait tout le reste du rapport. `period_type` existe dans la clé pour
# le jour où la règle sera mesurée.
YF_ANNUAL_LABELS = ("0y", "+1y")


def _is_number(value: Any) -> bool:
    """True si `value` est un nombre exploitable. Écarte les NaN de pandas."""
    if value is None or isinstance(value, bool):
        return False
    if not isinstance(value, (int, float)):
        return False
    return value == value  # NaN != NaN


def coerce_estimate(value: Any, num_analysts: Any) -> float | None:
    """Applique la règle `null ≠ 0` mesurée sur les trimestres de RIO.

    **Le test porte sur le COMPTE D'ANALYSTES, jamais sur la valeur.**

    yfinance rend les trimestres non couverts de RIO en **zéros** dans
    `revenue_estimate` et en `NaN` dans `earnings_estimate` : deux
    représentations du même vide, dans le même payload. Filtrer « si la valeur
    vaut 0 alors null » détruirait un vrai zéro — un EPS prévisionnel nul
    existe, une société à l'équilibre en publie. Le compte d'analystes, lui,
    dit combien de gens ont formulé la prévision : zéro analyste, donc pas de
    prévision, donc `null`.
    """
    if not _is_number(num_analysts) or int(num_analysts) == 0:
        return None
    if not _is_number(value):
        return None
    return float(value)


def coerce_count(value: Any) -> int | None:
    """Un compte d'analystes absent reste `null`. Zéro analyste aussi.

    `0` et `null` disent la même chose ici — personne n'a formulé de prévision —
    et garder le `0` inviterait à le lire comme un fait mesuré. Contrairement à
    un montant, un compte de zéro n'apporte rien qu'une absence n'apporte pas.
    """
    if not _is_number(value):
        return None
    count = int(value)
    return count if count > 0 else None


def _epoch_to_date(value: Any) -> date | None:
    if not _is_number(value):
        return None
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc).date()
    except (OverflowError, OSError, ValueError):
        return None


def _plus_one_year(day: date) -> date:
    """Même mois, même jour, un an plus tard. Le 29 février recule au 28."""
    try:
        return day.replace(year=day.year + 1)
    except ValueError:
        return day.replace(year=day.year + 1, day=28)


def resolve_anchor(
    next_fiscal_year_end: Any, snapshot_date: date
) -> tuple[date | None, str | None]:
    """Résout la fin d'exercice EN COURS depuis `info.nextFiscalYearEnd`.

    Rend `(date, None)` ou `(None, raison)`. La raison est destinée à
    `error_message` de la table des refus : un échec d'ancrage doit se lire,
    pas se deviner.

    **La règle ne suppose JAMAIS décembre** : elle lit la date chez l'émetteur.
    Un émetteur à exercice décalé (Apple en septembre) est ancré au 27/09 sans
    code particulier. Mesuré sur 4 titres seulement, qui clôturent tous au
    31 décembre — d'où la garde ci-dessous, et d'où `period_label`, qui garde
    l'étiquette brute pour que la donnée reste recalable si la règle se
    révélait fausse.
    """
    anchor = _epoch_to_date(next_fiscal_year_end)
    if anchor is None:
        return None, "nextFiscalYearEnd absent ou illisible"
    delta = abs((anchor - snapshot_date).days)
    if delta > ANCHOR_MAX_DAYS:
        return None, (
            f"nextFiscalYearEnd {anchor.isoformat()} à {delta} jours de "
            f"{snapshot_date.isoformat()} (> {ANCHOR_MAX_DAYS})"
        )
    return anchor, None


def period_end_for_label(label: str, anchor: date) -> date | None:
    """`0y` -> l'ancre. `+1y` -> l'ancre plus un an."""
    if label == "0y":
        return anchor
    if label == "+1y":
        return _plus_one_year(anchor)
    return None


def _blank_row(
    *,
    source: str,
    symbol: str,
    period_type: str,
    period_end: date,
    snapshot_date: date,
    fetched_at: datetime,
    symbol_returned: str | None,
    period_label: str | None,
    requested_symbol: str | None = None,
) -> dict[str, Any]:
    """Ligne complète, toutes valeurs à `null`. Les colonnes absentes d'une
    source restent nulles : un `null` par absence de CONCEPT, que la colonne
    `source` suffit à distinguer d'un `null` par absence de donnée."""
    returned = symbol_returned if symbol_returned else None
    # La comparaison porte sur ce qu'on a DEMANDÉ à la source, pas sur notre
    # ticker de portefeuille. Les deux diffèrent légitimement dès qu'un mapping
    # de cotation s'applique — `AIXA` est demandé à yfinance sous `AIXA.DE`, et
    # comparer au ticker de portefeuille marquait la ligne en divergence à
    # chaque run. Un détecteur qui crie sur un cas normal cesse d'être lu.
    asked = requested_symbol or symbol
    return {
        "source": source,
        "symbol": symbol,
        "period_type": period_type,
        "period_end": period_end,
        "snapshot_date": snapshot_date,
        "symbol_returned": returned,
        # Un symbole non rendu par la source n'est pas une divergence : on ne
        # peut pas comparer ce qui n'existe pas. `None` et non `False`.
        "symbol_matches": (returned == asked) if returned is not None else None,
        "period_label": period_label,
        "fiscal_year": period_end.year,
        "fetched_at": fetched_at,
        "eps_low": None,
        "eps_avg": None,
        "eps_high": None,
        "revenue_low": None,
        "revenue_avg": None,
        "revenue_high": None,
        "ebitda_low": None,
        "ebitda_avg": None,
        "ebitda_high": None,
        "ebit_low": None,
        "ebit_avg": None,
        "ebit_high": None,
        "net_income_low": None,
        "net_income_avg": None,
        "net_income_high": None,
        "sga_low": None,
        "sga_avg": None,
        "sga_high": None,
        "num_analysts_eps": None,
        "num_analysts_revenue": None,
        "num_analysts_opinions": None,
        "year_ago_eps": None,
        "year_ago_revenue": None,
        "eps_current": None,
        "eps_7d": None,
        "eps_30d": None,
        "eps_60d": None,
        "eps_90d": None,
        "eps_up_7d": None,
        "eps_up_30d": None,
        "eps_down_7d": None,
        "eps_down_30d": None,
    }


def capture_row(
    *,
    source: str,
    symbol: str,
    snapshot_date: date,
    fetched_at: datetime,
    status: str,
    rows_written: int = 0,
    http_status: int | None = None,
    error_message: str | None = None,
    symbol_returned: str | None = None,
) -> dict[str, Any]:
    """Une ligne de la table des refus. Écrite à CHAQUE tentative, succès
    compris : sans elle, « on a regardé et la source a refusé » serait
    indiscernable de « on n'a pas regardé »."""
    return {
        "source": source,
        "symbol": symbol,
        "snapshot_date": snapshot_date,
        "status": status,
        "rows_written": rows_written,
        "http_status": http_status,
        "error_message": error_message,
        "symbol_returned": symbol_returned or None,
        "fetched_at": fetched_at,
    }


def rows_from_yfinance(
    symbol: str,
    payload: dict[str, Any],
    *,
    snapshot_date: date,
    fetched_at: datetime,
    requested_symbol: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Transforme un payload yfinance déjà aplati en lignes + ligne de capture.

    `payload` est le dict construit par le job depuis les accesseurs yfinance
    (voir `scripts/snapshot_estimates.py`) : ce module ne connaît pas pandas.
    """
    info = payload.get("info") or {}
    earnings = payload.get("earnings_estimate") or {}
    revenue = payload.get("revenue_estimate") or {}
    trend = payload.get("eps_trend") or {}
    revisions = payload.get("eps_revisions") or {}
    symbol_returned = info.get("symbol")

    if not earnings and not revenue:
        return [], capture_row(
            source=SOURCE_YFINANCE,
            symbol=symbol,
            snapshot_date=snapshot_date,
            fetched_at=fetched_at,
            status=STATUS_EMPTY,
            error_message="aucune estimation servie",
            symbol_returned=symbol_returned,
        )

    anchor, reason = resolve_anchor(info.get("nextFiscalYearEnd"), snapshot_date)
    if anchor is None:
        return [], capture_row(
            source=SOURCE_YFINANCE,
            symbol=symbol,
            snapshot_date=snapshot_date,
            fetched_at=fetched_at,
            status=STATUS_ANCHOR_UNRESOLVED,
            error_message=reason,
            symbol_returned=symbol_returned,
        )

    opinions = coerce_count(info.get("numberOfAnalystOpinions"))
    rows: list[dict[str, Any]] = []

    for label in YF_ANNUAL_LABELS:
        eps_block = earnings.get(label) or {}
        rev_block = revenue.get(label) or {}
        trend_block = trend.get(label) or {}
        rev_block_counts = revisions.get(label) or {}

        n_eps = coerce_count(eps_block.get("numberOfAnalysts"))
        n_rev = coerce_count(rev_block.get("numberOfAnalysts"))

        # Une période sans aucun analyste des deux côtés n'est pas une
        # prévision : elle n'est pas écrite. C'est le cas des trimestres de
        # RIO, et ce serait celui d'un titre suivi par personne.
        if n_eps is None and n_rev is None:
            continue

        period_end = period_end_for_label(label, anchor)
        if period_end is None:
            continue

        row = _blank_row(
            source=SOURCE_YFINANCE,
            symbol=symbol,
            period_type=PERIOD_ANNUAL,
            period_end=period_end,
            snapshot_date=snapshot_date,
            fetched_at=fetched_at,
            symbol_returned=symbol_returned,
            period_label=label,
            requested_symbol=requested_symbol,
        )
        raw_n_eps = eps_block.get("numberOfAnalysts")
        raw_n_rev = rev_block.get("numberOfAnalysts")

        row["eps_low"] = coerce_estimate(eps_block.get("low"), raw_n_eps)
        row["eps_avg"] = coerce_estimate(eps_block.get("avg"), raw_n_eps)
        row["eps_high"] = coerce_estimate(eps_block.get("high"), raw_n_eps)
        row["year_ago_eps"] = coerce_estimate(eps_block.get("yearAgoEps"), raw_n_eps)

        row["revenue_low"] = coerce_estimate(rev_block.get("low"), raw_n_rev)
        row["revenue_avg"] = coerce_estimate(rev_block.get("avg"), raw_n_rev)
        row["revenue_high"] = coerce_estimate(rev_block.get("high"), raw_n_rev)
        row["year_ago_revenue"] = coerce_estimate(
            rev_block.get("yearAgoRevenue"), raw_n_rev
        )

        row["num_analysts_eps"] = n_eps
        row["num_analysts_revenue"] = n_rev
        row["num_analysts_opinions"] = opinions

        # `eps_trend` est conditionné par le compte EPS, dont il est la série.
        for key, column in (
            ("current", "eps_current"),
            ("7daysAgo", "eps_7d"),
            ("30daysAgo", "eps_30d"),
            ("60daysAgo", "eps_60d"),
            ("90daysAgo", "eps_90d"),
        ):
            row[column] = coerce_estimate(trend_block.get(key), raw_n_eps)

        # Les compteurs de révision sont des COMPTES, pas des prévisions : un
        # `0` y est un fait — personne n'a révisé — et il est conservé tel quel.
        for key, column in (
            ("upLast7days", "eps_up_7d"),
            ("upLast30days", "eps_up_30d"),
            ("downLast7Days", "eps_down_7d"),
            ("downLast30days", "eps_down_30d"),
        ):
            value = rev_block_counts.get(key)
            row[column] = int(value) if _is_number(value) else None

        rows.append(row)

    if not rows:
        return [], capture_row(
            source=SOURCE_YFINANCE,
            symbol=symbol,
            snapshot_date=snapshot_date,
            fetched_at=fetched_at,
            status=STATUS_EMPTY,
            error_message="aucune période avec un analyste",
            symbol_returned=symbol_returned,
        )

    return rows, capture_row(
        source=SOURCE_YFINANCE,
        symbol=symbol,
        snapshot_date=snapshot_date,
        fetched_at=fetched_at,
        status=STATUS_OK,
        rows_written=len(rows),
        http_status=200,
        symbol_returned=symbol_returned,
    )


_FMP_FIELDS = (
    ("epsLow", "eps_low", "numAnalystsEps"),
    ("epsAvg", "eps_avg", "numAnalystsEps"),
    ("epsHigh", "eps_high", "numAnalystsEps"),
    ("revenueLow", "revenue_low", "numAnalystsRevenue"),
    ("revenueAvg", "revenue_avg", "numAnalystsRevenue"),
    ("revenueHigh", "revenue_high", "numAnalystsRevenue"),
    ("ebitdaLow", "ebitda_low", "numAnalystsRevenue"),
    ("ebitdaAvg", "ebitda_avg", "numAnalystsRevenue"),
    ("ebitdaHigh", "ebitda_high", "numAnalystsRevenue"),
    ("ebitLow", "ebit_low", "numAnalystsRevenue"),
    ("ebitAvg", "ebit_avg", "numAnalystsRevenue"),
    ("ebitHigh", "ebit_high", "numAnalystsRevenue"),
    ("netIncomeLow", "net_income_low", "numAnalystsRevenue"),
    ("netIncomeAvg", "net_income_avg", "numAnalystsRevenue"),
    ("netIncomeHigh", "net_income_high", "numAnalystsRevenue"),
    ("sgaExpenseLow", "sga_low", "numAnalystsRevenue"),
    ("sgaExpenseAvg", "sga_avg", "numAnalystsRevenue"),
    ("sgaExpenseHigh", "sga_high", "numAnalystsRevenue"),
)


def rows_from_fmp(
    symbol: str,
    data: Any,
    *,
    snapshot_date: date,
    fetched_at: datetime,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Transforme la liste FMP `/stable/analyst-estimates` en lignes.

    FMP **date** ses périodes : `period_end` est la valeur brute, il n'y a rien
    à ancrer et `period_label` reste `null`.
    """
    if not isinstance(data, list) or not data:
        return [], capture_row(
            source=SOURCE_FMP,
            symbol=symbol,
            snapshot_date=snapshot_date,
            fetched_at=fetched_at,
            status=STATUS_EMPTY,
            error_message="liste vide",
        )

    rows: list[dict[str, Any]] = []
    unparsable = 0
    symbol_returned: str | None = None

    for entry in data:
        if not isinstance(entry, dict):
            unparsable += 1
            continue
        if symbol_returned is None and entry.get("symbol"):
            symbol_returned = str(entry["symbol"])
        raw_date = entry.get("date")
        try:
            period_end = date.fromisoformat(str(raw_date))
        except (TypeError, ValueError):
            unparsable += 1
            continue

        row = _blank_row(
            source=SOURCE_FMP,
            symbol=symbol,
            period_type=PERIOD_ANNUAL,
            period_end=period_end,
            snapshot_date=snapshot_date,
            fetched_at=fetched_at,
            symbol_returned=entry.get("symbol"),
            period_label=None,
            requested_symbol=symbol,
        )
        n_eps = entry.get("numAnalystsEps")
        n_rev = entry.get("numAnalystsRevenue")
        for source_key, column, count_key in _FMP_FIELDS:
            count = n_eps if count_key == "numAnalystsEps" else n_rev
            row[column] = coerce_estimate(entry.get(source_key), count)
        row["num_analysts_eps"] = coerce_count(n_eps)
        row["num_analysts_revenue"] = coerce_count(n_rev)
        # FMP ne sert pas la notion d'`numberOfAnalystOpinions` : `null` par
        # absence de CONCEPT, et `source` suffit à le lire.
        row["num_analysts_opinions"] = None
        rows.append(row)

    if not rows:
        return [], capture_row(
            source=SOURCE_FMP,
            symbol=symbol,
            snapshot_date=snapshot_date,
            fetched_at=fetched_at,
            status=STATUS_EMPTY,
            error_message=f"{unparsable} entrée(s) illisible(s), aucune période datée",
            symbol_returned=symbol_returned,
        )

    message = f"{unparsable} entrée(s) illisible(s) ignorée(s)" if unparsable else None
    return rows, capture_row(
        source=SOURCE_FMP,
        symbol=symbol,
        snapshot_date=snapshot_date,
        fetched_at=fetched_at,
        status=STATUS_OK,
        rows_written=len(rows),
        http_status=200,
        error_message=message,
        symbol_returned=symbol_returned,
    )


def refusal(
    *,
    source: str,
    symbol: str,
    snapshot_date: date,
    fetched_at: datetime,
    http_status: int | None,
    error_message: str,
) -> dict[str, Any]:
    """Une source qui OPPOSE un message. Distinct de `empty` : le §2.3 a mesuré
    que FMP rend 503 (refus de plan) là où une absence de couverture rendrait
    une liste vide. Confondre les deux ferait re-sonder tous les jours un
    symbole définitivement hors plan."""
    return capture_row(
        source=source,
        symbol=symbol,
        snapshot_date=snapshot_date,
        fetched_at=fetched_at,
        status=STATUS_REFUSED,
        http_status=http_status,
        error_message=error_message,
    )


def open_symbols(computed: dict[str, Any], *, cash_ticker: str = "CASH") -> list[str]:
    """Tickers des positions OUVERTES, depuis la sortie de `compute_positions`.

    Fonction pure, pour que la règle « ouvertes seulement » se teste hors base.
    Elle existe parce qu'un `SELECT DISTINCT ticker` a rendu **7 titres au lieu
    de 4** au premier run : `CRWD`, `NVO` et `VOXR` sont clôturés mais restent
    dans l'historique des transactions (§11.3).

    Le ticker conventionnel des versements est écarté ici aussi, en ceinture et
    bretelles : `compute_positions` l'exclut déjà en amont, mais cette fonction
    doit pouvoir être lue seule sans qu'on ait à vérifier l'autre.
    """
    out = {
        str(position["ticker"]).upper()
        for position in (computed.get("open_positions") or [])
        if position.get("ticker")
    }
    return sorted(s for s in out if s != cash_ticker.upper())


def capture_symbols(
    held: list[str], watched: list[str], *, cash_ticker: str = "CASH"
) -> list[str]:
    """La série yfinance : les positions telles quelles, puis les titres suivis
    que leur symbole de COTATION ne couvre pas déjà (D99).

    La comparaison porte sur la cotation parce qu'un même instrument a deux
    formes stockables (`AIXA` / `AIXA.DE`) : un `AIXA` suivi pendant
    qu'`AIXA.DE` est détenu ne doit pas ajouter une capture du même cours. La
    double capture que les POSITIONS portent déjà n'est pas touchée : leur
    série est écrite sous les deux formes depuis septembre.
    """
    out = list(held)
    covered = {resolve_quote_ticker(symbol).upper() for symbol in held}
    for symbol in sorted({w.strip().upper() for w in watched}):
        quote = resolve_quote_ticker(symbol).upper()
        if not symbol or symbol == cash_ticker.upper() or quote in covered:
            continue
        covered.add(quote)
        out.append(symbol)
    return out


def next_probe_batch(
    candidates: list[str],
    already_seen: set[str],
    limit: int,
) -> list[str]:
    """Les prochains candidats à sonder, dans l'ordre reçu.

    `already_seen` vient de la table des refus : c'est elle qui porte la
    mémoire du périmètre découvert (§8.1 — l'ensemble servi par FMP est une
    liste, pas un critère, donc il ne se déduit pas, il se retient)."""
    if limit <= 0:
        return []
    out: list[str] = []
    for symbol in candidates:
        if symbol in already_seen:
            continue
        out.append(symbol)
        if len(out) >= limit:
            break
    return out


def stale_before(snapshot_date: date, days: int) -> date:
    """Date avant laquelle un refus doit être re-sondé.

    Un refus de plan ne change pas d'un jour à l'autre, et il recoûte un appel
    à chaque fois puisqu'il n'est jamais mis en cache (§1.3). On le rejoue
    mensuellement, pas quotidiennement.
    """
    return snapshot_date - timedelta(days=days)
