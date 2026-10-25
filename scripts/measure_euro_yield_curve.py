"""Phase 0 — courbe des taux zone euro (BCE `YC`) et Bund 10 ans.

Mesure ce que la feuille P2 « Courbe des taux zone euro, Bund 10 ans »
(section Macro › Courbe & taux réels) exige de savoir avant d'écrire une
ligne de code :

1. `inventory`  — les variantes de notation et les maturités réellement
                  publiées, lues dans la STRUCTURE du flux, pas supposées.
2. `freshness`  — profondeur d'historique, fraîcheur et âge par maturité.
3. `alignment`  — toutes les maturités sont-elles publiées la MÊME séance ?
                  C'est la condition de la doctrine « une courbe est UNE
                  séance » déjà appliquée à `/macro/us/curve`.
4. `ratings`    — écart AAA (`G_N_A`) contre toutes notations (`G_N_C`) et
                  contre AAA-AA (`G_N_W`) à la même séance.
5. `bund`       — sondage des candidats pour le 10 ans ALLEMAND, qui n'est
                  pas dans `YC` (composite zone euro, pas un émetteur).
6. `payload`    — taille servie contre le plafond MCP de 204 800 octets.

Sous-mesures POSITIONNELLES : `python -m scripts.measure_euro_yield_curve
inventory freshness`. Sans argument, tout tourne.

Sorties écrites en UTF-8 explicite (`io.open`) : la console Windows est en
cp1252 et rediriger un `print` ne suffit pas.
"""

from __future__ import annotations

import io
import json
import re
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import Any

import httpx

ECB_BASE = "https://data-api.ecb.europa.eu/service/data"
OUT_DIR = Path(__file__).resolve().parent.parent / "docs" / "phase0"
JSON_OUT = OUT_DIR / "euro-yield-curve-mesures.json"

HEADERS = {"Accept": "application/json"}
TIMEOUT = httpx.Timeout(60.0, connect=15.0)

# Maturités candidates pour la courbe servie, calées sur celles de
# `CURVE_TENORS` (`/macro/us/curve`) quand la BCE les publie.
CANDIDATE_TENORS: tuple[tuple[str, str, float], ...] = (
    ("3M", "SR_3M", 0.25),
    ("6M", "SR_6M", 0.5),
    ("1Y", "SR_1Y", 1.0),
    ("2Y", "SR_2Y", 2.0),
    ("3Y", "SR_3Y", 3.0),
    ("5Y", "SR_5Y", 5.0),
    ("7Y", "SR_7Y", 7.0),
    ("10Y", "SR_10Y", 10.0),
    ("15Y", "SR_15Y", 15.0),
    ("20Y", "SR_20Y", 20.0),
    ("30Y", "SR_30Y", 30.0),
)

RATING_VARIANTS = ("G_N_A", "G_N_C", "G_N_W")

results: dict[str, Any] = {}


def _get(url: str, params: dict[str, Any] | None = None) -> httpx.Response:
    with httpx.Client(timeout=TIMEOUT, headers=HEADERS) as c:
        return c.get(url, params=params or {})


def _series_url(instrument: str, data_type: str) -> str:
    return f"{ECB_BASE}/YC/B.U2.EUR.4F.{instrument}.SV_C_YM.{data_type}"


def _parse_obs(payload: dict) -> list[tuple[str, float]]:
    """Observations `(date ISO, valeur)` triées ASC d'une réponse SDMX-JSON."""
    try:
        series_map = payload["dataSets"][0].get("series", {})
        if not series_map:
            return []
        obs = next(iter(series_map.values())).get("observations", {})
        time_values = payload["structure"]["dimensions"]["observation"][0]["values"]
    except (KeyError, IndexError, StopIteration, TypeError):
        return []
    out: list[tuple[str, float]] = []
    for k, entry in obs.items():
        if not entry or entry[0] is None:
            continue
        try:
            idx = int(k)
        except (TypeError, ValueError):
            continue
        if not 0 <= idx < len(time_values):
            continue
        try:
            out.append((time_values[idx]["id"], float(entry[0])))
        except (KeyError, TypeError, ValueError):
            continue
    out.sort()
    return out


# --- 1. inventory -------------------------------------------------------------


def measure_inventory() -> dict[str, Any]:
    """Variantes de notation et maturités, lues dans la structure du flux."""
    r = _get(
        f"{ECB_BASE}/YC/B.U2.EUR.4F...",
        {"detail": "serieskeysonly", "format": "jsondata"},
    )
    payload = r.json()
    dims = payload["structure"]["dimensions"]["series"]
    by_id = {d["id"]: d["values"] for d in dims}
    instruments = [
        {"code": v["id"], "label": v["name"]} for v in by_id["INSTRUMENT_FM"]
    ]
    data_types = [v["id"] for v in by_id["DATA_TYPE_FM"]]

    inst_codes = [v["id"] for v in by_id["INSTRUMENT_FM"]]
    dt_codes = [v["id"] for v in by_id["DATA_TYPE_FM"]]
    per_instrument: Counter[str] = Counter()
    existing: dict[str, set[str]] = {c: set() for c in inst_codes}
    for key in payload["dataSets"][0].get("series", {}):
        parts = key.split(":")
        inst = inst_codes[int(parts[4])]
        per_instrument[inst] += 1
        existing[inst].add(dt_codes[int(parts[6])])

    spot = sorted(x for x in data_types if x.startswith("SR_"))
    whole_years = [x for x in spot if re.fullmatch(r"SR_\d+Y", x)]
    months_only = [x for x in spot if re.fullmatch(r"SR_\d+M", x)]

    return {
        "http_status": r.status_code,
        "payload_bytes": len(r.content),
        "series_total": len(payload["dataSets"][0].get("series", {})),
        "instruments": instruments,
        "series_per_instrument": dict(per_instrument),
        "data_type_families": dict(
            Counter(x.split("_")[0] for x in data_types)
        ),
        "spot_rate_count": len(spot),
        "spot_whole_years": sorted(
            whole_years, key=lambda x: int(x[3:-1])
        ),
        "spot_months_only": sorted(months_only, key=lambda x: int(x[3:-1])),
        "candidate_tenors_available": {
            label: {
                inst: (dt in existing[inst]) for inst in inst_codes
            }
            for label, dt, _ in CANDIDATE_TENORS
        },
        "only_in_aaa": sorted(existing["G_N_A"] - existing["G_N_C"]),
        "only_in_all_ratings": sorted(existing["G_N_C"] - existing["G_N_A"]),
        "aaa_aa_data_types": sorted(existing["G_N_W"]),
    }


# --- 2. freshness -------------------------------------------------------------


def measure_freshness() -> dict[str, Any]:
    """Profondeur, fraîcheur et âge par maturité, pour chaque variante."""
    today = date.today()
    out: dict[str, Any] = {"measured_on": today.isoformat(), "series": {}}
    for instrument in ("G_N_A", "G_N_C"):
        for label, data_type, _ in CANDIDATE_TENORS:
            url = _series_url(instrument, data_type)
            first = _get(url, {"firstNObservations": 1, "format": "jsondata"})
            last = _get(url, {"lastNObservations": 1, "format": "jsondata"})
            entry: dict[str, Any] = {
                "http_first": first.status_code,
                "http_last": last.status_code,
            }
            if first.status_code == 200:
                obs = _parse_obs(first.json())
                entry["first_observation"] = obs[0] if obs else None
            if last.status_code == 200:
                obs = _parse_obs(last.json())
                entry["last_observation"] = obs[-1] if obs else None
                if obs:
                    d = datetime.fromisoformat(obs[-1][0]).date()
                    entry["age_days"] = (today - d).days
            out["series"][f"{instrument}/{label}"] = entry
    return out


# --- 3. alignment -------------------------------------------------------------


def measure_alignment() -> dict[str, Any]:
    """Les maturités sont-elles publiées à la MÊME séance ?

    Condition de la doctrine « une courbe est UNE séance » : on prend les 40
    dernières observations de chaque maturité et on compte les dates où une
    maturité manque alors que le 10 ans, maturité de référence, est publié.
    """
    out: dict[str, Any] = {}
    for instrument in ("G_N_A", "G_N_C"):
        histories: dict[str, dict[str, float]] = {}
        for label, data_type, _ in CANDIDATE_TENORS:
            r = _get(
                _series_url(instrument, data_type),
                {"lastNObservations": 40, "format": "jsondata"},
            )
            histories[label] = (
                dict(_parse_obs(r.json())) if r.status_code == 200 else {}
            )
        reference_dates = sorted(histories.get("10Y", {}))
        holes: dict[str, list[str]] = {}
        for label in histories:
            if label == "10Y":
                continue
            missing = [d for d in reference_dates if d not in histories[label]]
            if missing:
                holes[label] = missing
        all_dates = sorted({d for h in histories.values() for d in h})
        out[instrument] = {
            "reference_sessions": len(reference_dates),
            "reference_window": (
                [reference_dates[0], reference_dates[-1]]
                if reference_dates
                else None
            ),
            "distinct_dates_any_tenor": len(all_dates),
            "dates_beyond_reference": [
                d for d in all_dates if d not in set(reference_dates)
            ],
            "tenors_with_holes_on_reference_dates": holes,
            "observations_per_tenor": {
                k: len(v) for k, v in histories.items()
            },
        }
    return out


# --- 4. ratings ---------------------------------------------------------------


def measure_ratings() -> dict[str, Any]:
    """Écart entre les trois variantes de notation, à la MÊME séance."""
    curves: dict[str, dict[str, Any]] = {}
    for instrument in RATING_VARIANTS:
        points: dict[str, Any] = {}
        for label, data_type, _ in CANDIDATE_TENORS:
            r = _get(
                _series_url(instrument, data_type),
                {"lastNObservations": 1, "format": "jsondata"},
            )
            if r.status_code != 200:
                points[label] = {"http_status": r.status_code}
                continue
            obs = _parse_obs(r.json())
            points[label] = (
                {"date": obs[-1][0], "value": obs[-1][1]} if obs else None
            )
        curves[instrument] = points

    spreads: dict[str, Any] = {}
    for label, _, _ in CANDIDATE_TENORS:
        a = curves["G_N_A"].get(label)
        c = curves["G_N_C"].get(label)
        if (
            isinstance(a, dict)
            and isinstance(c, dict)
            and a.get("value") is not None
            and c.get("value") is not None
        ):
            spreads[label] = {
                "aaa": a["value"],
                "all_ratings": c["value"],
                "same_date": a["date"] == c["date"],
                "spread_bp": round((c["value"] - a["value"]) * 100, 2),
            }
    return {"curves": curves, "all_ratings_minus_aaa": spreads}


# --- 5. bund ------------------------------------------------------------------

# Candidats pour le 10 ans ALLEMAND. `YC` est un composite zone euro : aucune
# de ses séries n'est un émetteur, donc le Bund vient forcément d'ailleurs.
BUND_CANDIDATES: tuple[tuple[str, str, dict[str, Any]], ...] = (
    # BCE, flux `IRS` : taux de référence de convergence long terme (10 ans),
    # par pays. Même hôte, même forme SDMX que l'existant.
    (
        "ecb_irs_de_10y",
        f"{ECB_BASE}/IRS/M.DE.L.L40.CI.0000.EUR.N.Z",
        {"lastNObservations": 3, "format": "jsondata"},
    ),
    # Variante quotidienne du même flux, à vérifier : la fréquence D existe-t-elle ?
    (
        "ecb_irs_de_10y_daily",
        f"{ECB_BASE}/IRS/D.DE.L.L40.CI.0000.EUR.N.Z",
        {"lastNObservations": 3, "format": "jsondata"},
    ),
    # Inventaire du flux IRS pour l'Allemagne : quelles fréquences et quels
    # types existent réellement.
    (
        "ecb_irs_de_keys",
        f"{ECB_BASE}/IRS/.DE....",
        {"detail": "serieskeysonly", "format": "jsondata"},
    ),
    # Bundesbank, série quotidienne du rendement du Bund 10 ans (hôte DISTINCT,
    # donc nouvelle source : à ne retenir que si la BCE ne suffit pas).
    (
        "bundesbank_bbsis_d_10y",
        "https://api.statistiken.bundesbank.de/rest/data/BBSIS/"
        "D.I.ZST.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A",
        {"lastNObservations": 3, "format": "jsondata"},
    ),
)


def measure_bund() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, url, params in BUND_CANDIDATES:
        try:
            r = _get(url, params)
        except httpx.RequestError as e:
            out[name] = {"error": f"{type(e).__name__}: {e}", "url": url}
            continue
        entry: dict[str, Any] = {
            "url": url,
            "http_status": r.status_code,
            "bytes": len(r.content),
        }
        if r.status_code == 200:
            try:
                payload = r.json()
            except Exception:
                entry["body_head"] = r.text[:200]
                out[name] = entry
                continue
            series = payload.get("dataSets", [{}])[0].get("series", {})
            entry["series_count"] = len(series)
            if params.get("detail") == "serieskeysonly":
                dims = payload["structure"]["dimensions"]["series"]
                entry["dimensions"] = {
                    d["id"]: [v["id"] for v in d["values"]][:40] for d in dims
                }
            else:
                obs = _parse_obs(payload)
                entry["observations"] = obs
                try:
                    names = [
                        d["values"][0]["name"]
                        for d in payload["structure"]["dimensions"]["series"]
                    ]
                    entry["series_labels"] = names
                except (KeyError, IndexError, TypeError):
                    pass
        else:
            entry["body_head"] = r.text[:200]
        out[name] = entry
    return out


# --- 6. payload ---------------------------------------------------------------


def measure_payload() -> dict[str, Any]:
    """Taille d'un payload candidat contre le plafond MCP de 204 800 octets.

    Deux formes : la courbe à une séance (comme `/macro/us/curve`), et la
    courbe plus un historique par maturité, qui est la forme qui peut heurter
    le plafond.
    """
    histories: dict[str, list[tuple[str, float]]] = {}
    for label, data_type, _ in CANDIDATE_TENORS:
        r = _get(
            _series_url("G_N_A", data_type),
            {"lastNObservations": 260, "format": "jsondata"},
        )
        histories[label] = _parse_obs(r.json()) if r.status_code == 200 else []

    as_of = histories["10Y"][-1][0] if histories["10Y"] else None
    curve_points = []
    for label, _, years in CANDIDATE_TENORS:
        value = dict(histories[label]).get(as_of) if as_of else None
        curve_points.append({"tenor": label, "years": years, "value": value})

    single = {
        "as_of": as_of,
        "unit": "percent",
        "reference_tenor": "10Y",
        "curves": {"as_of": {"date": as_of, "nominal": curve_points}},
        "spreads": {"10Y_2Y": None, "10Y_3M": None},
    }
    with_history = dict(single)
    with_history["history"] = {
        k: [{"date": d, "value": v} for d, v in obs]
        for k, obs in histories.items()
    }

    def _size(o: Any) -> int:
        return len(json.dumps(o, ensure_ascii=False).encode("utf-8"))

    cap = 204_800
    return {
        "mcp_cap_bytes": cap,
        "single_session_bytes": _size(single),
        "with_1y_history_bytes": _size(with_history),
        "with_1y_history_fits": _size(with_history) <= cap,
        "observations_per_tenor": {k: len(v) for k, v in histories.items()},
        "bytes_per_observation": round(
            (_size(with_history) - _size(single))
            / max(1, sum(len(v) for v in histories.values())),
            1,
        ),
    }


# --- 7. conventions -----------------------------------------------------------


def measure_conventions() -> dict[str, Any]:
    """`SR_` (taux zéro-coupon, capitalisation CONTINUE) contre `PY_` (par yield).

    Le jeu `YC` est un modèle de Svensson (`PROVIDER_FM_ID = SV_C_YM`) et
    publie trois familles de taux pour chaque maturité. `/macro/us/curve`
    sert des rendements au pair COTÉS (FRED `DGS*`) : la famille comparable
    est `PY_`, pas `SR_`. L'écart est mesuré ici plutôt que supposé.
    """
    out: dict[str, Any] = {"by_tenor": {}}
    for label, data_type, _ in CANDIDATE_TENORS:
        maturity = data_type[3:]
        entry: dict[str, Any] = {}
        for family in ("SR", "PY", "IF"):
            r = _get(
                _series_url("G_N_A", f"{family}_{maturity}"),
                {"lastNObservations": 1, "format": "jsondata"},
            )
            if r.status_code != 200:
                entry[family] = {"http_status": r.status_code}
                continue
            obs = _parse_obs(r.json())
            entry[family] = (
                {"date": obs[-1][0], "value": obs[-1][1]} if obs else None
            )
            if family == "SR":
                try:
                    attrs = r.json()["structure"]["attributes"]["series"]
                    entry["unit"] = next(
                        (
                            a["values"][0]["name"]
                            for a in attrs
                            if a["id"] == "UNIT" and a["values"]
                        ),
                        None,
                    )
                    entry["model"] = r.json()["structure"]["dimensions"][
                        "series"
                    ][5]["values"][0]["name"]
                except (KeyError, IndexError, TypeError):
                    pass
        sr, py = entry.get("SR"), entry.get("PY")
        if (
            isinstance(sr, dict)
            and isinstance(py, dict)
            and sr.get("value") is not None
            and py.get("value") is not None
        ):
            entry["par_minus_spot_bp"] = round(
                (py["value"] - sr["value"]) * 100, 2
            )
            entry["same_date"] = sr["date"] == py["date"]
        out["by_tenor"][label] = entry
    return out


# --- 8. calendar --------------------------------------------------------------


def measure_calendar() -> dict[str, Any]:
    """Trous de publication et SYNCHRONISME entre variantes de notation.

    Deux questions distinctes : la série a-t-elle des trous en jours ouvrés
    (jours fériés TARGET), et les trois variantes sont-elles publiées le
    même jour. Si elles ne le sont pas, prendre « la dernière valeur de
    chaque série » fabriquerait une courbe faite de deux séances.
    """
    import datetime as _dt

    out: dict[str, Any] = {}
    histories: dict[str, list[str]] = {}
    for instrument in RATING_VARIANTS:
        data_type = "SR_3M" if instrument == "G_N_W" else "SR_10Y"
        r = _get(
            _series_url(instrument, data_type),
            {"lastNObservations": 520, "format": "jsondata"},
        )
        obs = _parse_obs(r.json()) if r.status_code == 200 else []
        histories[instrument] = [d for d, _ in obs]
        out[instrument] = {
            "data_type": data_type,
            "observations": len(obs),
            "window": [obs[0][0], obs[-1][0]] if obs else None,
            "last_date": obs[-1][0] if obs else None,
        }

    for instrument, dates in histories.items():
        if not dates:
            continue
        present = set(dates)
        start = _dt.date.fromisoformat(dates[0])
        end = _dt.date.fromisoformat(dates[-1])
        missing: list[str] = []
        cur = start
        while cur <= end:
            if cur.weekday() < 5 and cur.isoformat() not in present:
                missing.append(cur.isoformat())
            cur += _dt.timedelta(days=1)
        out[instrument]["business_days_missing"] = missing
        out[instrument]["business_days_missing_count"] = len(missing)

    aaa, allr = set(histories.get("G_N_A", [])), set(histories.get("G_N_C", []))
    out["aaa_vs_all_ratings"] = {
        "dates_only_in_aaa": sorted(aaa - allr)[-10:],
        "dates_only_in_all_ratings": sorted(allr - aaa)[-10:],
        "same_last_date": out.get("G_N_A", {}).get("last_date")
        == out.get("G_N_C", {}).get("last_date"),
    }
    out["aaa_vs_aaa_aa_last_date"] = {
        "G_N_A": out.get("G_N_A", {}).get("last_date"),
        "G_N_W": out.get("G_N_W", {}).get("last_date"),
        "same": out.get("G_N_A", {}).get("last_date")
        == out.get("G_N_W", {}).get("last_date"),
    }
    return out


# --- 9. bund_detail -----------------------------------------------------------


def measure_bund_detail() -> dict[str, Any]:
    """Le Bund 10 ans : fréquence, format et NATURE de chaque candidat.

    Trois choses à trancher, et aucune n'est un détail : la BCE ne publie
    le 10 ans allemand qu'en MENSUEL, la Bundesbank le publie en quotidien
    mais ne sert **pas de JSON**, et sa série est elle aussi un ajustement
    de Svensson — donc pas un point coté.
    """
    out: dict[str, Any] = {}

    # Inventaire du flux IRS pour l'Allemagne : 9 dimensions, donc 8 points.
    r = _get(
        f"{ECB_BASE}/IRS/.DE.......",
        {"detail": "serieskeysonly", "format": "jsondata"},
    )
    entry: dict[str, Any] = {"http_status": r.status_code, "bytes": len(r.content)}
    if r.status_code == 200:
        payload = r.json()
        entry["series_count"] = len(payload["dataSets"][0].get("series", {}))
        entry["dimensions"] = {
            d["id"]: [v["id"] for v in d["values"]]
            for d in payload["structure"]["dimensions"]["series"]
        }
    else:
        entry["body_head"] = r.text[:200]
    out["ecb_irs_de_inventory"] = entry

    # Profondeur et fraîcheur de la série mensuelle de la BCE.
    r = _get(
        f"{ECB_BASE}/IRS/M.DE.L.L40.CI.0000.EUR.N.Z",
        {"lastNObservations": 6, "format": "jsondata"},
    )
    monthly: dict[str, Any] = {"http_status": r.status_code}
    if r.status_code == 200:
        monthly["last_observations"] = _parse_obs(r.json())
        first = _get(
            f"{ECB_BASE}/IRS/M.DE.L.L40.CI.0000.EUR.N.Z",
            {"firstNObservations": 1, "format": "jsondata"},
        )
        if first.status_code == 200:
            obs = _parse_obs(first.json())
            monthly["first_observation"] = obs[0] if obs else None
        try:
            attrs = r.json()["structure"]["attributes"]["series"]
            monthly["title"] = next(
                (
                    a["values"][0]["name"]
                    for a in attrs
                    if a["id"] == "TITLE_COMPL" and a["values"]
                ),
                None,
            )
        except (KeyError, IndexError, TypeError):
            pass
    out["ecb_irs_de_monthly"] = monthly

    # Bundesbank : quels formats répondent réellement.
    bb_url = (
        "https://api.statistiken.bundesbank.de/rest/data/BBSIS/"
        "D.I.ZST.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A"
    )
    formats: dict[str, Any] = {}
    for name, headers, params in (
        ("json_accept", {"Accept": "application/json"}, {"lastNObservations": 3}),
        ("csv", {}, {"format": "csv", "lastNObservations": 3}),
        ("default_xml", {}, {"lastNObservations": 3}),
    ):
        try:
            with httpx.Client(timeout=TIMEOUT, headers=headers) as c:
                rr = c.get(bb_url, params=params)
            formats[name] = {
                "http_status": rr.status_code,
                "bytes": len(rr.content),
                "content_type": rr.headers.get("content-type"),
                "body_head": rr.text[:300],
            }
        except httpx.RequestError as e:
            formats[name] = {"error": f"{type(e).__name__}: {e}"}
    out["bundesbank_formats"] = formats
    out["bundesbank_url"] = bb_url
    return out


# --- 10. bund_vs_curve --------------------------------------------------------

BUND_URL = (
    "https://api.statistiken.bundesbank.de/rest/data/BBSIS/"
    "D.I.ZST.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A"
)


def _bund_history(params: dict[str, Any]) -> list[tuple[str, float]]:
    """Historique du Bund 10 ans Bundesbank.

    La Bundesbank sert du SDMX-JSON **1.0** : `dataSets` et `structure`
    vivent sous `data`, pas à la racine comme chez la BCE. Un déballage
    suffit — mesuré — pour que le parseur du dépôt l'avale.
    """
    with httpx.Client(timeout=TIMEOUT, headers={"Accept": "application/json"}) as c:
        r = c.get(BUND_URL, params=params)
    if r.status_code != 200:
        return []
    body = r.json()
    return _parse_obs(body.get("data", body))


def measure_bund_vs_curve() -> dict[str, Any]:
    """Le Bund 10 ans contre le composite AAA, à la MÊME séance.

    Deux objets du même libellé : si l'écart était nul, le Bund serait un
    doublon du composite AAA et la feuille n'aurait qu'un objet.
    """
    deep = _bund_history({"startPeriod": "1990-01-01"})
    capped = _bund_history({"lastNObservations": 5000})
    recent = dict(_bund_history({"startPeriod": "2026-09-01"}))

    curves: dict[str, dict[str, float]] = {}
    for instrument in ("G_N_A", "G_N_C"):
        r = _get(
            _series_url(instrument, "SR_10Y"),
            {"startPeriod": "2026-09-01", "format": "jsondata"},
        )
        curves[instrument] = dict(_parse_obs(r.json())) if r.status_code == 200 else {}

    rows = []
    for d in sorted(set(recent) | set(curves["G_N_A"])):
        bund = recent.get(d)
        aaa = curves["G_N_A"].get(d)
        rows.append(
            {
                "date": d,
                "bund_10y": bund,
                "aaa_composite_10y": aaa,
                "all_ratings_10y": curves["G_N_C"].get(d),
                "bund_minus_aaa_bp": (
                    round((bund - aaa) * 100, 2)
                    if bund is not None and aaa is not None
                    else None
                ),
            }
        )
    paired = [r["bund_minus_aaa_bp"] for r in rows if r["bund_minus_aaa_bp"] is not None]
    return {
        "depth_with_start_period": {
            "observations": len(deep),
            "window": [deep[0][0], deep[-1][0]] if deep else None,
        },
        "depth_with_last_n_5000": {
            "observations": len(capped),
            "window": [capped[0][0], capped[-1][0]] if capped else None,
        },
        "rows": rows,
        "bund_minus_aaa_bp": {
            "n": len(paired),
            "min": min(paired) if paired else None,
            "max": max(paired) if paired else None,
            "mean": round(sum(paired) / len(paired), 2) if paired else None,
        },
        "dates_in_bund_without_curve": [
            r["date"] for r in rows if r["aaa_composite_10y"] is None
        ],
    }


# --- 11. payload_ceiling ------------------------------------------------------


def measure_payload_ceiling() -> dict[str, Any]:
    """Où le plafond MCP de 204 800 octets mord vraiment."""
    cap = 204_800
    out: dict[str, Any] = {"mcp_cap_bytes": cap, "by_depth": {}}
    for depth in (130, 260, 390, 520):
        histories: dict[str, list[tuple[str, float]]] = {}
        for label, data_type, _ in CANDIDATE_TENORS:
            r = _get(
                _series_url("G_N_A", data_type),
                {"lastNObservations": depth, "format": "jsondata"},
            )
            histories[label] = _parse_obs(r.json()) if r.status_code == 200 else []
        payload = {
            "as_of": histories["10Y"][-1][0] if histories["10Y"] else None,
            "unit": "percent",
            "history": {
                k: [{"date": d, "value": v} for d, v in obs]
                for k, obs in histories.items()
            },
        }
        size = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        out["by_depth"][str(depth)] = {
            "observations_total": sum(len(v) for v in histories.values()),
            "bytes": size,
            "fits": size <= cap,
        }
    return out


MEASURES = {
    "inventory": measure_inventory,
    "bund_vs_curve": measure_bund_vs_curve,
    "payload_ceiling": measure_payload_ceiling,
    "freshness": measure_freshness,
    "alignment": measure_alignment,
    "ratings": measure_ratings,
    "bund": measure_bund,
    "payload": measure_payload,
    "conventions": measure_conventions,
    "calendar": measure_calendar,
    "bund_detail": measure_bund_detail,
}


def main(argv: list[str]) -> int:
    wanted = argv or list(MEASURES)
    unknown = [w for w in wanted if w not in MEASURES]
    if unknown:
        print(f"sous-mesures inconnues : {unknown}", file=sys.stderr)
        print(f"disponibles : {list(MEASURES)}", file=sys.stderr)
        return 2
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if JSON_OUT.exists():
        with io.open(JSON_OUT, encoding="utf-8") as f:
            results.update(json.load(f))
    for name in wanted:
        print(f"--- {name} ...", flush=True)
        results[name] = MEASURES[name]()
    results["measured_on"] = date.today().isoformat()
    with io.open(JSON_OUT, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2, sort_keys=True)
    print(f"écrit : {JSON_OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
