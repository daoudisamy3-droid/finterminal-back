"""Positionnement CFTC (Commitments of Traders) — logique pure, sans réseau.

Client : `app/services/cftc.py`. Décision : `docs/macro-extended.md` §8.
Mesures : `docs/phase0/macro-extended.md` §6.

**Un rapport par contrat, et il est nommé.** La CFTC publie trois découpages
qui ne classent pas les opérateurs de la même façon. Les mélanger dans une
même colonne superposerait deux populations (doctrine `debrief_roadmap.md`,
cat. 6) :

- **Matières premières → Disaggregated, `managed money`.** Le Legacy range
  les swap dealers avec les producteurs dans « commercial » ; le
  Disaggregated isole les gérants (CTA, fonds), la population spéculative
  que la question vise.
- **Financiers (indices, Treasuries, change) → TFF, `leveraged funds`.** Le
  Legacy y est trompeur. Mesuré sur le E-mini S&P 500 au 2026-09-08 : les
  gérants d'actifs (fonds indiciels, TFF) détiennent 1 153 305 contrats
  longs, alors que TOUT le « non-commercial » Legacy n'en compte que
  251 864 — ils sont donc classés « commercial » en Legacy, et le net
  non-commercial (−76 036) ne dit ni ce que font les fonds indiciels
  (+912 361) ni ce que font les fonds à levier (−341 104).

Rapport **futures seuls** (`FutOnly`), le découpage de référence.

**Aucun verdict.** Le percentile est une mesure (où se situe le net actuel
dans ses trois dernières années), pas un signal. Le COT est un quatrième
vocabulaire, distinct d'`ACCUMULATION`, de `BREADTH_UP` et du short interest.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Iterable

REPORT_DISAGGREGATED = "disaggregated_futures_only"
REPORT_TFF = "traders_in_financial_futures_futures_only"

# Identifiants des jeux Socrata (`publicreporting.cftc.gov/resource/{id}`),
# mesurés le 2026-09-17 : dernier rapport 2026-09-08 sur les deux.
DATASETS: dict[str, str] = {
    REPORT_DISAGGREGATED: "72hh-3qpy",
    REPORT_TFF: "gpe5-46if",
}

# Champs lus, par rapport. `category` nomme la population servie.
REPORT_FIELDS: dict[str, dict[str, str]] = {
    REPORT_DISAGGREGATED: {
        "category": "managed_money",
        "long": "m_money_positions_long_all",
        "short": "m_money_positions_short_all",
    },
    REPORT_TFF: {
        "category": "leveraged_funds",
        "long": "lev_money_positions_long",
        "short": "lev_money_positions_short",
        "secondary_category": "asset_managers",
        "secondary_long": "asset_mgr_positions_long",
        "secondary_short": "asset_mgr_positions_short",
    },
}

BASE_FIELDS = (
    "report_date_as_yyyy_mm_dd",
    "cftc_contract_market_code",
    "market_and_exchange_names",
    "contract_units",
    "open_interest_all",
)


@dataclass(frozen=True)
class Contract:
    key: str
    code: str  # cftc_contract_market_code, MESURÉ
    report: str
    label: str
    yahoo_symbol: str


# Liste EXPLICITE. Codes mesurés le 2026-09-17 sur le rapport du 2026-09-08 ;
# 171 rapports chacun depuis 2023-06-06, sans trou. Les noms CFTC changent
# (le WTI s'appelle aujourd'hui « WTI-PHYSICAL ») : la clé est le code.
CONTRACTS: tuple[Contract, ...] = (
    Contract("ES", "13874A", REPORT_TFF, "E-mini S&P 500 (CME)", "ES=F"),
    Contract("NQ", "209742", REPORT_TFF, "E-mini Nasdaq-100 (CME)", "NQ=F"),
    Contract("ZN", "043602", REPORT_TFF, "Note du Trésor US à 10 ans (CBOT)", "ZN=F"),
    Contract("6E", "099741", REPORT_TFF, "Euro FX, EUR/USD (CME)", "6E=F"),
    Contract("CL", "067651", REPORT_DISAGGREGATED, "Pétrole WTI (NYMEX)", "CL=F"),
    Contract("NG", "023651", REPORT_DISAGGREGATED, "Gaz naturel Henry Hub (NYMEX)", "NG=F"),
    Contract("GC", "088691", REPORT_DISAGGREGATED, "Or (COMEX)", "GC=F"),
    Contract("SI", "084691", REPORT_DISAGGREGATED, "Argent (COMEX)", "SI=F"),
    Contract("HG", "085692", REPORT_DISAGGREGATED, "Cuivre (COMEX)", "HG=F"),
    # R161 : douze contrats du même jeu `72hh-3qpy`, codes et noms relus dans le
    # dernier rapport (2026-12-28), 158 rapports chacun sur trois ans
    # (`docs/phase0/p22-cftc.md`). Cacao et coton : `yahoo_symbol` n'est qu'un
    # repère, Yahoo ne sert aucun historique continu pour eux (R159).
    Contract("ZW", "001602", REPORT_DISAGGREGATED, "Blé tendre SRW (CBOT)", "ZW=F"),
    Contract("KE", "001612", REPORT_DISAGGREGATED, "Blé dur d'hiver HRW (CBOT)", "KE=F"),
    Contract("ZC", "002602", REPORT_DISAGGREGATED, "Maïs (CBOT)", "ZC=F"),
    Contract("ZS", "005602", REPORT_DISAGGREGATED, "Soja (CBOT)", "ZS=F"),
    Contract("SB", "080732", REPORT_DISAGGREGATED, "Sucre n° 11 (ICE US)", "SB=F"),
    Contract("KC", "083731", REPORT_DISAGGREGATED, "Café C (ICE US)", "KC=F"),
    Contract("CC", "073732", REPORT_DISAGGREGATED, "Cacao (ICE US)", "CC=F"),
    Contract("CT", "033661", REPORT_DISAGGREGATED, "Coton n° 2 (ICE US)", "CT=F"),
    Contract("LE", "057642", REPORT_DISAGGREGATED, "Bovins à viande (CME)", "LE=F"),
    Contract("GF", "061641", REPORT_DISAGGREGATED, "Bovins d'engraissement (CME)", "GF=F"),
    Contract("PL", "076651", REPORT_DISAGGREGATED, "Platine (NYMEX)", "PL=F"),
    Contract("PA", "075651", REPORT_DISAGGREGATED, "Palladium (NYMEX)", "PA=F"),
)
CONTRACT_KEYS: tuple[str, ...] = tuple(c.key for c in CONTRACTS)

PERCENTILE_WINDOW_DAYS = 3 * 365
# 3 ans = 156 ou 157 rapports. Sous 150, le percentile est `null` : un rang
# calculé sur un historique tronqué ne se compare pas à un rang complet.
PERCENTILE_MIN_REPORTS = 150
# Deux rapports sont consécutifs à 6, 7 ou 8 jours d'écart : mesuré, la CFTC
# date certains rapports du lundi quand le mardi est férié ou décalé
# (2023-07-03, 2025-11-10). Au-delà, un rapport manque et la variation
# hebdomadaire n'a pas de sens.
CONSECUTIVE_MIN_DAYS = 5
CONSECUTIVE_MAX_DAYS = 9
# Publication : le vendredi 15:30 ET pour les données du mardi.
TYPICAL_RELEASE_LAG_DAYS = 3


def _int(value: Any) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def percentile_rank(values: list[int], current: int) -> float:
    """Part (en %) des rapports de la fenêtre dont le net est ≤ au net actuel.

    Le rapport courant est dans la fenêtre : un net au plus haut de la
    fenêtre vaut 100, jamais plus. Mesuré : le cuivre au 2026-09-08 (82 154)
    est le maximum de ses 157 rapports, donc 100.
    """
    if not values:
        raise ValueError("fenêtre vide")
    return round(100.0 * sum(1 for v in values if v <= current) / len(values), 1)


def build_contract_positioning(
    contract: Contract,
    rows: Iterable[dict[str, Any]],
    today: date,
) -> dict[str, Any]:
    """Positionnement d'un contrat à partir de ses lignes Socrata (tout ordre)."""
    fields = REPORT_FIELDS[contract.report]
    parsed: list[dict[str, Any]] = []
    for row in rows:
        d = _date(row.get("report_date_as_yyyy_mm_dd"))
        long_ = _int(row.get(fields["long"]))
        short = _int(row.get(fields["short"]))
        if d is None or long_ is None or short is None:
            continue
        parsed.append({"date": d, "long": long_, "short": short, "row": row})
    parsed.sort(key=lambda x: x["date"])

    base: dict[str, Any] = {
        "key": contract.key,
        "label": contract.label,
        "cftc_contract_market_code": contract.code,
        "yahoo_symbol": contract.yahoo_symbol,
        "report": contract.report,
        "category": fields["category"],
    }
    if not parsed:
        return {**base, "status": "unavailable", "unavailable_reason": "no_report_rows"}

    last = parsed[-1]
    row = last["row"]
    net = last["long"] - last["short"]
    oi = _int(row.get("open_interest_all"))

    change: int | None = None
    change_reason: str | None = None
    if len(parsed) >= 2:
        prev = parsed[-2]
        gap = (last["date"] - prev["date"]).days
        if CONSECUTIVE_MIN_DAYS <= gap <= CONSECUTIVE_MAX_DAYS:
            change = net - (prev["long"] - prev["short"])
        else:
            change_reason = "previous_report_missing"
    else:
        change_reason = "previous_report_missing"

    window_start = last["date"] - timedelta(days=PERCENTILE_WINDOW_DAYS)
    window = [p["long"] - p["short"] for p in parsed if p["date"] > window_start]
    percentile: float | None = None
    percentile_reason: str | None = None
    if len(window) >= PERCENTILE_MIN_REPORTS:
        percentile = percentile_rank(window, net)
    else:
        percentile_reason = "insufficient_history"

    out: dict[str, Any] = {
        **base,
        "status": "ok",
        "cftc_market_name": row.get("market_and_exchange_names"),
        "contract_units": row.get("contract_units"),
        "report_date": last["date"].isoformat(),
        "typical_release_date": (
            last["date"] + timedelta(days=TYPICAL_RELEASE_LAG_DAYS)
        ).isoformat(),
        "data_age_days": (today - last["date"]).days,
        "long": last["long"],
        "short": last["short"],
        "net": net,
        "net_change_1w": change,
        "net_change_unavailable_reason": change_reason,
        "open_interest": oi,
        "net_pct_open_interest": round(100.0 * net / oi, 2) if oi else None,
        "percentile_3y": percentile,
        "percentile_unavailable_reason": percentile_reason,
        "window_3y": {
            "reports": len(window),
            "start": window_start.isoformat(),
            "net_min": min(window),
            "net_max": max(window),
        },
    }
    if "secondary_category" in fields:
        s_long = _int(row.get(fields["secondary_long"]))
        s_short = _int(row.get(fields["secondary_short"]))
        out["secondary"] = {
            "category": fields["secondary_category"],
            "long": s_long,
            "short": s_short,
            "net": (s_long - s_short) if s_long is not None and s_short is not None else None,
        }
    return out


def select_fields(report: str) -> str:
    """`$select` Socrata : uniquement les champs lus (la ligne complète en a 87 à 194)."""
    f = REPORT_FIELDS[report]
    extra = [v for k, v in f.items() if k not in ("category", "secondary_category")]
    return ",".join((*BASE_FIELDS, *extra))


def build_contract_history(
    contract: Contract,
    rows: Iterable[dict[str, Any]],
    today: date,
) -> dict[str, Any]:
    """Les rapports hebdomadaires d'un contrat, du plus récent au plus ancien.

    Mêmes champs que le positionnement, rapport par rapport : `long`, `short`,
    `net`, `net_change_1w` (`null` nommé quand le rapport précédent manque,
    même règle d'écart de 5 à 9 jours), `open_interest` et
    `net_pct_open_interest`. Aucun percentile par ligne : un rang n'a de sens
    que sur une fenêtre pleine, et celle des lignes anciennes ne l'est pas.
    """
    fields = REPORT_FIELDS[contract.report]
    parsed: list[dict[str, Any]] = []
    for row in rows:
        d = _date(row.get("report_date_as_yyyy_mm_dd"))
        long_ = _int(row.get(fields["long"]))
        short = _int(row.get(fields["short"]))
        if d is None or long_ is None or short is None:
            continue
        parsed.append({"date": d, "long": long_, "short": short,
                       "oi": _int(row.get("open_interest_all")), "row": row})
    parsed.sort(key=lambda x: x["date"])
    base: dict[str, Any] = {
        "key": contract.key,
        "label": contract.label,
        "cftc_contract_market_code": contract.code,
        "yahoo_symbol": contract.yahoo_symbol,
        "report": contract.report,
        "category": fields["category"],
    }
    if not parsed:
        return {**base, "status": "unavailable", "unavailable_reason": "no_report_rows"}

    reports: list[dict[str, Any]] = []
    for i, p in enumerate(parsed):
        net = p["long"] - p["short"]
        change: int | None = None
        reason: str | None = "previous_report_missing"
        if i > 0:
            prev = parsed[i - 1]
            gap = (p["date"] - prev["date"]).days
            if CONSECUTIVE_MIN_DAYS <= gap <= CONSECUTIVE_MAX_DAYS:
                change, reason = net - (prev["long"] - prev["short"]), None
        reports.append({
            "report_date": p["date"].isoformat(),
            "long": p["long"],
            "short": p["short"],
            "net": net,
            "net_change_1w": change,
            "net_change_unavailable_reason": reason,
            "open_interest": p["oi"],
            "net_pct_open_interest": round(100.0 * net / p["oi"], 2) if p["oi"] else None,
        })
    reports.reverse()
    last = parsed[-1]
    return {
        **base,
        "status": "ok",
        "cftc_market_name": last["row"].get("market_and_exchange_names"),
        "contract_units": last["row"].get("contract_units"),
        "last_report_date": last["date"].isoformat(),
        "data_age_days": (today - last["date"]).days,
        "first_report_date": parsed[0]["date"].isoformat(),
        "count": len(reports),
        "reports": reports,
    }
