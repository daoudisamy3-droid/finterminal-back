"""Helpers purs pour l'enrichissement des quotes marchés (yfinance).

Fonctions stdlib uniquement, donc testables sans dépendance externe.
Format de sortie de `build_enriched_quote` :
    {symbol, name, price, price_date, price_time, change, percent_change,
     change_unavailable_reason, change_basis, currency,
     perf_5d_pct, perf_1mo_pct, perf_ytd_pct,
     high_52w, low_52w, position_in_52w_pct, high_low_52w_basis,
     high_low_52w_basis_unavailable_reason,
     sparkline_30d, closes_basis, last_row, futures_contract, previous_close,
     discarded_quote, filled_session, performance_unavailable_reason}
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from typing import Sequence
from zoneinfo import ZoneInfo


def _year_of(date_str: str) -> int | None:
    try:
        return int(str(date_str)[:4])
    except (ValueError, TypeError):
        return None


def compute_perf_n_back(closes: Sequence[float], n: int) -> float | None:
    """Variation % entre closes[-(n+1)] et closes[-1].

    Si l'historique disponible est < n+1, prend le plus ancien comme base.
    Retourne None si insuffisant (<2) ou base nulle.
    """
    if not closes or len(closes) < 2:
        return None
    last = closes[-1]
    idx = max(0, len(closes) - 1 - n)
    base = closes[idx]
    if not base:
        return None
    return (last - base) / base * 100.0


def compute_perf_ytd(closes: list[tuple[str, float]]) -> float | None:
    """closes : list (date_iso, value) triés ASC. Variation depuis la DERNIÈRE
    clôture de l'année d'avant (D230).

    Partir de la première séance de l'année perdait le gain de cette séance :
    CAC 40 −0,50 % servi contre +0,06 % (22 séries sur 22, écart médian
    0,36 point ; docs/phase0/ytd-base.json). Sans clôture de l'année d'avant
    dans les lignes, la base n'existe pas : `None`, jamais la première séance.
    """
    if not closes:
        return None
    last_date_str, last_val = closes[-1]
    last_year = _year_of(last_date_str)
    if last_year is None:
        return None
    base: float | None = None
    for d, v in closes:
        year = _year_of(d)
        if year is not None and year < last_year:
            base = v
    if not base:
        return None
    return (last_val - base) / base * 100.0


def compute_52w_position(price: float, high: float, low: float) -> float | None:
    if price is None or high is None or low is None or high <= low:
        return None
    return (price - low) / (high - low) * 100.0


def _quote_moment(quote: dict) -> tuple[str, str] | None:
    """(date locale de la place, horodatage UTC) de `regularMarketTime`."""
    ts, tz = quote.get("time"), quote.get("timezone")
    # Sans le fuseau de la place, la date de séance n'est pas connue : un
    # défaut UTC rangerait la clôture de Séoul la veille.
    if ts is None or not tz:
        return None
    moment = datetime.fromtimestamp(ts, timezone.utc)
    local = moment.astimezone(ZoneInfo(tz))
    return local.date().isoformat(), moment.strftime("%Y-%m-%dT%H:%M:%SZ")


_NEW_YORK = ZoneInfo("America/New_York")

# D118 : contrat à terme dont le contrat coté ne se lit pas.
CONTRACT_UNAVAILABLE = "futures_contract_unavailable"
# D149, relevé le 2026-12-11 : quatre contrats bien nommés refusés à 12:47,
# relus justes à 12:51. Ces branches-là tiennent à une lecture manquée ; les
# deux autres (`other_contract_quoted`, `contract_history_too_short`) à ce que
# la source sert.
PASSING_CONTRACT_REFUSALS = frozenset({
    "contract_read_error", "contract_not_named",
    "contract_history_empty", "contract_quote_unavailable",
})


def passing_refusal(refusal: str | None) -> bool:
    """Le refus vient-il d'une lecture manquée, à refaire (D149) ?"""
    return bool(refusal) and refusal.split(":")[0] in PASSING_CONTRACT_REFUSALS
# D105 : lignes de change prises à 17:00 à New York (`fx_daily_closes`).
FX_17H_BASIS = "last_hourly_bar_before_17h_new_york"


def weekend_quote_day(quote: dict) -> date | None:
    """Le jour de week-end, marché fermé, dont la cotation officielle est datée.

    D103 : aucune des places servies (change, contrats à terme, indices) ne
    tient séance un samedi. D112 : le dimanche non plus avant 17:00 à New York,
    réouverture du change ; mesuré le 2026-12-06 sur dix paires et quatre
    week-ends, Yahoo ne pose aucune barre d'une heure datée d'un samedi ou d'un
    dimanche (`docs/phase0/devises-dimanche.md`). Un instrument coté en continu
    n'est pas visé.

    D115 : le change, pas avant non plus, dès le vendredi 17:00 à New York ;
    mesuré le 2026-12-06 (`docs/phase0/devises-apres-cloture.md`), 19 des 40
    points que Yahoo publie après cette clôture s'écartent de T' d'au moins
    0,02 % (jusqu'à 0,0875 %). Seules les paires ont été mesurées.
    """
    if quote.get("price") is None or quote.get("instrument_type") == "CRYPTOCURRENCY":
        return None
    moment = _quote_moment(quote)
    if moment is None:
        return None
    day = date.fromisoformat(moment[0])
    if day.weekday() == 5:
        return day
    close_at = datetime(day.year, day.month, day.day, 17, tzinfo=_NEW_YORK)
    if (
        day.weekday() == 4
        and quote.get("instrument_type") == "CURRENCY"
        and quote["time"] >= close_at.timestamp()
    ):
        return day
    reopen_at = datetime(day.year, day.month, day.day, 17, tzinfo=_NEW_YORK)
    if day.weekday() == 6 and quote["time"] < reopen_at.timestamp():
        return day
    return None


def after_fx_daily_close(quote: dict) -> bool:
    """Cotation de change d'un lundi à jeudi, à partir de 17:00 à New York.

    D116, mesuré le lundi 2026-12-07 à 22:06 UTC
    (`docs/phase0/devises-ligne-du-jour.md`) : la clôture d'usage du jour est
    passée, la date à Londres n'a pas changé, et `previousClose` est encore
    celle de la veille (0 paire roulée sur 10).
    """
    moment = _quote_moment(quote)
    if moment is None or quote.get("instrument_type") != "CURRENCY":
        return False
    day = date.fromisoformat(moment[0])
    close_at = datetime(day.year, day.month, day.day, 17, tzinfo=_NEW_YORK)
    return day.weekday() <= 3 and quote["time"] >= close_at.timestamp()


def awaiting_first_price(quote: dict) -> bool:
    """Le cours d'un indice date d'avant la séance que Yahoo annonce (`session_start`).

    D126, mesuré le 2026-12-07 (`docs/phase0/ouverture-indices.md`) : autour de
    l'ouverture, Yahoo remet la veille au dernier cours et le pourcentage à 0
    avant de servir le premier cours. Cette heure sépare ce zéro-là d'une
    variation réellement nulle. Seuls les indices ont été mesurés.
    """
    start, at = quote.get("session_start"), quote.get("time")
    return (
        quote.get("instrument_type") == "INDEX"
        and start is not None and at is not None and at < start
    )


def _friday_before(day: date) -> date:
    return day - timedelta(days=day.weekday() - 4)


def last_bar_before_weekly_close(
    bars: Sequence[tuple[datetime, float]], weekend_day: date
) -> tuple[datetime, float] | None:
    """Dernière barre d'une heure commencée le vendredi avant 17:00 à New York.

    17:00 est la clôture hebdomadaire du change. Mesuré le 2026-12-05 : Yahoo
    pose encore des points à 22:00 et 23:00 UTC ; la barre de 21:00 s'accorde à
    la cotation officielle à 0,007 % sur les cinq paires datées du vendredi.
    """
    friday = _friday_before(weekend_day)
    close_at = datetime(friday.year, friday.month, friday.day, 17, tzinfo=_NEW_YORK)
    kept = [
        bar for bar in bars
        if bar[0] < close_at and bar[0].astimezone(_NEW_YORK).date() == friday
    ]
    return max(kept) if kept else None


def fx_daily_closes(bars: Sequence[tuple[datetime, float]]) -> list[tuple[str, float]]:
    """Clôture de change du jour J : dernière barre d'une heure commencée avant
    17:00 à New York ce jour-là, du lundi au vendredi.

    D105, mesuré le 2026-12-05 sur les 10 paires et un an
    (`docs/phase0/devises-cloture.md`) : la « clôture » de la barre quotidienne
    est à 0,11 à 0,33 % (médianes) de cette lecture, et 70 à 95 % des barres
    ont une clôture à moins de 0,02 % de leur ouverture ; l'ouverture de la
    barre suivante (règle du portefeuille) dépasse 0,05 % sur 4 paires. Cette
    lecture-ci est à 0,015-0,040 % du fixing BCE à l'heure du fixing.
    """
    out: dict[str, tuple[datetime, float]] = {}
    for start, close in bars:
        local = start.astimezone(_NEW_YORK)
        if local.hour >= 17 or local.weekday() >= 5:
            continue
        day = local.date().isoformat()
        if day not in out or out[day][0] < start:
            out[day] = (start, close)
    return [(day, out[day][1]) for day in sorted(out)]


def _same_close(a: float, b: float) -> bool:
    """Le même niveau à 0,02 % près (seuil de D126 et de la mesure D145)."""
    return bool(a and b) and abs(a / b - 1) <= 0.0002


def build_enriched_quote(
    symbol: str,
    closes: list[tuple[str, float]],
    currency: str | None,
    quote: dict | None = None,
    closes_basis: str = "daily_bar",
) -> dict | None:
    """Construit la quote enrichie à partir d'une liste (date_iso, close) triée ASC.

    `quote` est la cotation officielle de Yahoo (`price`, `previous_close`,
    `change_percent`, `time`, `session_start`, `timezone`), lue dans les métadonnées de l'historique. D59, mesuré
    le 2026-11-28 sur les 32 symboles (`docs/phase0/marches-variation.md`) :
    l'historique quotidien n'avait pas la séance du 27 sur 7 indices hors
    États-Unis (^GDAXI servi au 26), et sa ligne précédente n'était pas la
    veille officielle sur 8 matières premières sur 9 (pas de ligne le jour de
    Thanksgiving : BZ=F à -3,98 % contre +0,22 %). La cotation officielle
    s'accordait à `.info` sur 32 symboles sur 32.

    Le cours officiel remplace la ligne de sa séance, ou s'y ajoute quand
    l'historique ne l'a pas encore. La variation se calcule contre la veille
    officielle seulement ; sans elle, `null` avec sa raison — jamais contre
    l'avant-dernière ligne, qui peut être deux séances plus tôt.

    D103 : une cotation datée d'un samedi (D112 : ou d'un dimanche avant 17:00
    à New York ; D115 : ou, pour le change, d'un vendredi à partir de 17:00 à
    New York) est écartée et nommée dans `discarded_quote`. Le cours vient alors de `quote["last_traded"]` (dernière
    barre d'une heure du vendredi), à défaut de la dernière ligne de semaine,
    sans variation (`docs/phase0/devises-weekend.md`).

    `closes_basis` nomme ce que sont les lignes de `closes` (D105) : `daily_bar`,
    `last_hourly_bar_before_17h_new_york` (change), ou
    `fx_daily_bar_near_open` (change dont les barres d'une heure manquent).

    D118 : `listed_contract` quand les lignes sont celles du contrat à terme
    coté, nommé dans `futures_contract` ; `futures_contract_unavailable` quand
    il ne se lit pas. `closes` est alors la série continue, qui mêle deux
    échéances (blé à +3,18 % sur cinq séances, son contrat à -1,10 %) : cours
    et variation servis, ni performance, ni plage d'un an, ni courbe.

    D120, mesuré le dimanche 2026-12-06 (`docs/phase0/variation-dimanche.md`) :
    avant la réouverture, `previousClose` devient le cours lui-même sur les neuf
    contrats à terme, et la variation sortait à 0 % partout. Le pourcentage des
    mêmes métadonnées (`change_percent`) reste juste, 9 / 9 contre la ligne de
    la veille du contrat : il sert alors la variation, et `previous_close` s'en
    déduit. `change_basis` dit quelle base a servi.

    D126 : un indice qui attend le premier cours de sa séance
    (`awaiting_first_price`) a la veille confondue ET un pourcentage nul ; sa
    variation se lit contre la ligne quotidienne précédente
    (`change_basis: "previous_daily_row"`), `null` sans elle.

    D145, mesuré du 08 au 15/12 (`docs/phase0/veille-indices.md`) : quand la
    veille d'un INDICE ne s'accorde ni à la veille publiée ni à la ligne
    précédente, la ligne sert si le publié la confirme
    (`previous_daily_row`), sinon `null` (`previous_close_contradicted`).

    D209, mesuré du 08 au 16/12 (`docs/phase0/seance-manquante.md`) : à
    l'ouverture d'une place d'Asie-Pacifique, la ligne de la veille manque
    pendant des heures, et les performances reculaient d'une séance de trop
    (^KS11 à -6,11 % sur un mois pour -2,61 %). `quote["sessions"]` (dates de
    séance de la place) dit laquelle manque ; la veille officielle confirmée
    y est posée (`filled_session`), sinon les performances sur 5 et 22 séances
    sortent `null` (`performance_unavailable_reason`).

    D133 : `high_52w` / `low_52w` sont les extrêmes des CLÔTURES (cours du
    moment compris), pas ceux de séance que sert `/quote` : 2,97 % d'écart sur
    ^KS11, 11,54 % sur ^VIX (`docs/phase0/base-52-semaines.md`).
    `high_low_52w_basis` le dit, `null` quand les lignes n'en sont pas.

    D116 : une cotation de change de semaine à partir de 17:00 à New York
    (`after_fx_daily_close`) ne remplace plus la clôture du jour. Cours, heure
    et variation restent ceux du moment ; performances, plage d'un an, position
    et courbe s'arrêtent à `last_row`, dont `is_price` vaut alors `False`.
    """
    if not closes:
        return None
    official = quote or {}
    discarded: dict | None = None
    weekend_day = weekend_quote_day(official)
    if weekend_day is not None:
        saturday = _friday_before(weekend_day) + timedelta(days=1)
        closes = [row for row in closes if row[0][:10] < saturday.isoformat()]
        if not closes:
            return None
        traded = official.get("last_traded")
        discarded = {
            "price_date": weekend_day.isoformat(),
            "price": float(official["price"]),
            "replaced_by": (
                "last_hourly_bar_before_weekly_close" if traded else "last_weekday_daily_bar"
            ),
        }
        official = {**official, **traded} if traded else {}
    moment = _quote_moment(official) if official.get("price") is not None else None
    reason: str | None = None
    spot: float | None = None  # D116 : cours qui n'est pas la dernière ligne
    if moment is None:
        price_date, price_time = closes[-1][0][:10], None
        reason = "official_quote_unavailable"
    else:
        price_date, price_time = moment
        kept = [row for row in closes if row[0][:10] <= price_date]
        if closes_basis == FX_17H_BASIS and kept and after_fx_daily_close(official):
            closes, spot = kept, float(official["price"])
        else:
            while closes and closes[-1][0][:10] >= price_date:
                closes = closes[:-1]
            closes = [*closes, (price_date, float(official["price"]))]
    row_date, row_value = closes[-1]
    last = row_value if spot is None else spot
    # La veille portée par une cotation de week-end n'est pas établie (K2 : 8
    # paires sur 10 à 0,05 %), et la barre quotidienne du change n'en est pas
    # une (0 témoin sur 5) : pas de variation.
    if discarded is not None:
        reason = "weekend_quote_discarded"
    prev = official.get("previous_close") if reason is None else None
    if reason is None and not prev:
        reason = "previous_close_unavailable"
        prev = None
    change_basis = "previous_close" if prev else None
    # D145 : après la séance, 13 indices d'Asie-Pacifique sur 16 portent en
    # `previousClose` la clôture d'avant-hier ; à l'ouverture, la ligne de la
    # veille disparaît. Deux témoins sur trois : veille, veille publiée, ligne.
    published_pct = official.get("change_percent")
    if (
        official.get("instrument_type") == "INDEX"
        and prev
        and published_pct is not None
        and len(closes) > 1
        and not math.isclose(last, prev, rel_tol=1e-6)
    ):
        published = last / (1 + published_pct / 100.0)
        row = closes[-2][1]
        if not (_same_close(prev, published) or _same_close(prev, row)):
            if _same_close(published, row):
                prev, change_basis = row, "previous_daily_row"
            else:
                prev, change_basis, reason = None, None, "previous_close_contradicted"
    filled_session: dict | None = None
    perf_reason: str | None = None
    if official.get("sessions") and moment is not None and len(closes) > 1:
        before, row = closes[-2][0][:10], closes[-2][1]
        missing = [d for d in official["sessions"] if before < d < price_date]
        confirmed = bool(
            change_basis == "previous_close"
            and published_pct is not None
            and not math.isclose(last, prev, rel_tol=1e-6)
            and _same_close(prev, last / (1 + published_pct / 100.0))
        )
        # Veille confirmée et égale à la dernière ligne : c'est le calendrier
        # qui ouvre un jour que la place a fermé (^KS11, 2026-07-17).
        if missing and not (confirmed and _same_close(prev, row)):
            if confirmed and len(missing) == 1:
                filled_session = {"date": missing[0], "value": prev}
                closes = [*closes[:-1], (missing[0], prev), closes[-1]]
            else:
                perf_reason = "previous_session_missing"
    percent_change = (last - prev) / prev * 100.0 if prev else None
    if prev and math.isclose(last, prev, rel_tol=1e-6):
        # Un pourcentage nul est une mesure : 0 reste servi.
        percent_change = official.get("change_percent")
        if not percent_change and awaiting_first_price(official):
            row = closes[-2][1] if len(closes) > 1 else None
            if not row:
                percent_change = None
                prev, change_basis, reason = None, None, "previous_close_unavailable"
            else:
                # Les lignes sont en simple précision : une séance plate reste à 0.
                prev = last if math.isclose(last, row, rel_tol=1e-6) else row
                percent_change = (last - prev) / prev * 100.0
                change_basis = "previous_daily_row"
        elif percent_change is None:
            prev, change_basis, reason = None, None, "previous_close_unavailable"
        else:
            prev = last / (1 + percent_change / 100.0)
            change_basis = "yahoo_change_percent"
    change = last - prev if prev else None
    values = [v for _, v in closes]
    high_52w = max(values)
    low_52w = min(values)
    pos = compute_52w_position(row_value, high_52w, low_52w)
    sparkline = values[-30:]
    not_closes = closes_basis in ("fx_daily_bar_near_open", CONTRACT_UNAVAILABLE)
    out = {
        "symbol": symbol,
        "name": symbol,
        "price": last,
        "price_date": price_date,
        "price_time": price_time,
        "change": change,
        "percent_change": percent_change,
        "change_unavailable_reason": reason,
        "change_basis": change_basis,
        "currency": currency,
        "perf_5d_pct": None if perf_reason else compute_perf_n_back(values, 5),
        "perf_1mo_pct": None if perf_reason else compute_perf_n_back(values, 22),
        "perf_ytd_pct": compute_perf_ytd(closes),
        "high_52w": high_52w,
        "low_52w": low_52w,
        "position_in_52w_pct": pos,
        "high_low_52w_basis": None if not_closes else "close",
        "high_low_52w_basis_unavailable_reason": closes_basis if not_closes else None,
        "sparkline_30d": sparkline,
        "closes_basis": closes_basis,
        "last_row": {"date": row_date[:10], "value": row_value, "is_price": spot is None},
        "futures_contract": (quote or {}).get("futures_contract"),
        "futures_contract_refusal": (quote or {}).get("futures_contract_refusal"),
        "previous_close": prev,
        "discarded_quote": discarded,
        "filled_session": filled_session,
        "performance_unavailable_reason": perf_reason,
    }
    if closes_basis == CONTRACT_UNAVAILABLE:
        out.update(
            perf_5d_pct=None, perf_1mo_pct=None, perf_ytd_pct=None,
            high_52w=None, low_52w=None, position_in_52w_pct=None,
            sparkline_30d=[], last_row=None,
        )
    return out
