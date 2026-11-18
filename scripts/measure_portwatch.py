"""Phase 0 — R60-0 : le trafic des détroits et des ports (FMI PortWatch) se sert-il à la requête ?

Protocole : `docs/phase0/portwatch.md`, poussé avant toute lecture de trafic
(`72ef971`). Lit les passages quotidiens des 28 détroits sur 400 jours, les
bornes de date de chaque détroit, et les escales d'un panel de huit ports, puis
tranche la forme de R60-1.

    python -m scripts.measure_portwatch            # relit le gel
    python -m scripts.measure_portwatch --freeze   # relit PortWatch

`--freeze` lit E1, E2 puis chaque port de E3 trois fois (latence), garde la
dernière réponse et écrit `docs/phase0/portwatch-gel.json`. Le calcul ne lit
que le gel. Sortie : `docs/phase0/portwatch.json`.
Codes : 0 mesure faite, 3 gel absent ou source muette (rien d'écrit).
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "portwatch-gel.json"
OUT = ROOT / "docs" / "phase0" / "portwatch.json"

BASE = "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services"
CHOKE = BASE + "/Daily_Chokepoints_Data/FeatureServer/0/query"
PORTS = BASE + "/Daily_Ports_Data/FeatureServer/0/query"
TRIALS = 3
WINDOW_DAYS = 400
CHOKE_PAGE = 10_000  # plafond déclaré par le service (`maxRecordCount`)

PANEL = {
    "port1114": "Rotterdam",
    "port1188": "Shanghai",
    "port1201": "Singapore",
    "port664": "Los Angeles-Long Beach",
    "port276": "Dampier",
    "port264": "Corpus Christi",
    "port481": "Houston (US-TX)",
    "port1091": "Ras Tanura",
}

CATS = ["container", "dry_bulk", "general_cargo", "roro"]
CHOKE_FIELDS = (
    ["date", "portid", "portname"]
    + [f"n_{c}" for c in CATS] + ["n_tanker", "n_cargo", "n_total"]
    + [f"capacity_{c}" for c in CATS] + ["capacity_tanker", "capacity_cargo", "capacity"]
)
PORT_FIELDS = (
    ["date", "portid", "portname"]
    + [f"{k}_{c}" for k in ("portcalls", "import", "export") for c in [*CATS, "tanker", "cargo"]]
    + ["portcalls", "import", "export"]
)
CHOKE_NUM = [f for f in CHOKE_FIELDS if f not in ("date", "portid", "portname")]
PORT_NUM = [f for f in PORT_FIELDS if f not in ("date", "portid", "portname")]

LAT_E1_MAX_S = 4.0       # C1
LAT_ONE_MAX_S = 2.0      # C1 (E2 et chaque port)
N_CHOKEPOINTS = 28       # C2
DEPTH_MIN = 26           # C2
DEPTH_BY = "2019-12-31"  # C2
PRESENT_MIN = 0.98       # C3
PRESENT_MIN_N = 26       # C3
FRESH_MAX_DAYS = 14      # C4 et C7
IDENTITY_MIN = 0.99      # C5
NON_NUMERIC_MAX = 0.01   # C6
PORTS_MIN = 7            # C7
PORT_PRESENT_MIN = 0.90  # C7
SIZE_CHOKE_MAX = 60_000  # C8
SIZE_PORT_MAX = 10_000   # C8
WEEKS = 52               # C8


# --------------------------------------------------------------------- gel
def _day(v: Any) -> str | None:
    """`date` du service → AAAA-MM-JJ (champ DateOnly : chaîne, ou époque en ms)."""
    if isinstance(v, str):
        return v[:10]
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
    return None


def _query(client: Any, url: str, params: dict[str, Any]) -> tuple[int, Any, int]:
    r = client.get(url, params={**params, "f": "json"})
    body = r.json() if r.status_code == 200 else None
    if isinstance(body, dict) and "error" in body:
        return 599, body["error"], len(r.content)  # 200 portant une erreur ArcGIS : compté en échec
    return r.status_code, body, len(r.content)


def _read_all(client: Any, url: str, where: str, fields: list[str], page: int) -> dict[str, Any]:
    """Une lecture entière (toutes les pages) : statuts, octets, lignes."""
    rows: list[dict[str, Any]] = []
    status: list[int] = []
    size = 0
    offset = 0
    while True:
        code, body, n = _query(client, url, {
            "where": where, "outFields": ",".join(fields), "orderByFields": "date,portid",
            "returnGeometry": "false", "resultOffset": offset, "resultRecordCount": page,
        })
        status.append(code)
        size += n
        if code != 200:
            return {"status": status, "bytes": size, "rows": None}
        feats = body.get("features", [])
        rows.extend(f["attributes"] for f in feats)
        if not body.get("exceededTransferLimit") or not feats:
            break
        offset += len(feats)
    return {"status": status, "bytes": size, "rows": rows}


def _timed(fn: Any) -> tuple[list[float], list[list[int]], Any]:
    import httpx

    lat: list[float] = []
    st: list[list[int]] = []
    last: Any = None
    for _ in range(TRIALS):
        t0 = time.perf_counter()
        try:
            res = fn()
        except httpx.HTTPError as exc:
            sys.stdout.write(f"source muette : {type(exc).__name__}\n")
            return lat, st, None
        lat.append(round(time.perf_counter() - t0, 3))
        st.append(res["status"])
        last = res
    return lat, st, last


def freeze() -> int:
    import httpx

    read_at = datetime.now(timezone.utc)
    since = (read_at.date() - timedelta(days=WINDOW_DAYS)).isoformat()
    where = f"date >= DATE '{since}'"
    stats = json.dumps([
        {"statisticType": "min", "onStatisticField": "date", "outStatisticFieldName": "first_date"},
        {"statisticType": "max", "onStatisticField": "date", "outStatisticFieldName": "last_date"},
        {"statisticType": "count", "onStatisticField": "ObjectId", "outStatisticFieldName": "rows"},
    ])
    with httpx.Client(timeout=60.0, headers={"Accept": "application/json"}) as client:
        e1_lat, e1_st, e1 = _timed(lambda: _read_all(client, CHOKE, where, CHOKE_FIELDS, CHOKE_PAGE))

        def e2_read() -> dict[str, Any]:
            code, body, n = _query(client, CHOKE, {
                "where": "1=1", "outStatistics": stats, "groupByFieldsForStatistics": "portid,portname",
                "returnGeometry": "false",
            })
            rows = [f["attributes"] for f in body.get("features", [])] if code == 200 else None
            return {"status": [code], "bytes": n, "rows": rows}

        e2_lat, e2_st, e2 = _timed(e2_read)
        e3: dict[str, Any] = {}
        for pid in PANEL:
            w = f"portid = '{pid}' AND date >= DATE '{since}'"
            lat, st, res = _timed(lambda w=w: _read_all(client, PORTS, w, PORT_FIELDS, 1000))
            e3[pid] = {"latency_s": lat, "http_status": st, "bytes": res["bytes"] if res else None,
                       "rows": res["rows"] if res else None}
    if e1 is None or e1["rows"] is None or e2 is None or e2["rows"] is None:
        sys.stdout.write(f"source muette : E1 {e1_st}, E2 {e2_st}\n")
        return 3

    def pack(rows: list[dict[str, Any]] | None, fields: list[str]) -> list[list[Any]] | None:
        if rows is None:
            return None
        return [[_day(r.get(f)) if f == "date" else r.get(f) for f in fields] for r in rows]

    payload = {
        "read_at": read_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "since": since,
        "source": "FMI PortWatch, services9.arcgis.com/weJ1QsnbMYJlCHdG (Daily_Chokepoints_Data, Daily_Ports_Data)",
        "E1": {"latency_s": e1_lat, "http_status": e1_st, "bytes": e1["bytes"], "fields": CHOKE_FIELDS,
               "rows": pack(e1["rows"], CHOKE_FIELDS)},
        "E2": {"latency_s": e2_lat, "http_status": e2_st, "bytes": e2["bytes"],
               "rows": [{**r, "first_date": _day(r.get("first_date")), "last_date": _day(r.get("last_date"))}
                        for r in e2["rows"]]},
        "E3": {pid: {**v, "fields": PORT_FIELDS, "rows": pack(v["rows"], PORT_FIELDS)} for pid, v in e3.items()},
    }
    FROZEN.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    sys.stdout.write(f"gel ecrit : {len(e1['rows'])} lignes detroits, {len(e2['rows'])} detroits, "
                     f"{sum(len(v['rows'] or []) for v in e3.values())} lignes ports\n")
    return 0


# ------------------------------------------------------------------ mesure
def _num(v: Any) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    return None


def _dicts(block: dict[str, Any]) -> list[dict[str, Any]]:
    return [dict(zip(block["fields"], r)) for r in block["rows"] or []]


def _days(a: str, b: str) -> list[str]:
    d0, d1 = date.fromisoformat(a), date.fromisoformat(b)
    return [(d0 + timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]


def _sum_window(by_day: dict[str, dict[str, Any]], end: str, field: str, n: int = 7) -> float | None:
    """Somme de `field` sur les `n` jours finissant à `end` ; un jour absent ou vide → None."""
    total = 0.0
    for i in range(n):
        d = (date.fromisoformat(end) - timedelta(days=i)).isoformat()
        v = _num(by_day.get(d, {}).get(field))
        if v is None:
            return None
        total += v
    return total


def _summary(by_day: dict[str, dict[str, Any]], last: str, fields: list[str]) -> dict[str, Any]:
    ya_end = (date.fromisoformat(last) - timedelta(days=364)).isoformat()
    out: dict[str, Any] = {"last_date": last}
    for f in fields:
        now, ago = _sum_window(by_day, last, f), _sum_window(by_day, ya_end, f)
        out[f] = {
            "last_7d": now,
            "same_7d_year_ago": ago,
            "change_pct": round((now - ago) / ago * 100, 2) if now is not None and ago else None,
        }
    return out


def _weekly(by_day: dict[str, dict[str, Any]], last: str, field: str) -> list[list[Any]]:
    out = []
    for w in range(WEEKS - 1, -1, -1):
        end = (date.fromisoformat(last) - timedelta(days=7 * w)).isoformat()
        out.append([end, _sum_window(by_day, end, field)])
    return out


def _identity(rows: list[dict[str, Any]], total: str, parts: list[str]) -> dict[str, Any]:
    held = checked = 0
    diffs: list[float] = []
    for r in rows:
        vals = [_num(r.get(p)) for p in [total, *parts]]
        if any(v is None for v in vals):
            continue
        checked += 1
        held += vals[0] == sum(vals[1:])
        diffs.append(abs(vals[0] - sum(vals[1:])))
    # Hors protocole (§5.1) : l'ampleur de l'écart quand l'égalité exacte tombe.
    return {"rows": len(rows), "checked": checked, "held": held,
            "share": round(held / len(rows), 4) if rows else None,
            "max_abs_diff": max(diffs, default=None)}


def _bytes(obj: Any) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    read_day = date.fromisoformat(frozen["read_at"][:10])
    since = frozen["since"]
    e1 = _dicts(frozen["E1"])
    by_cp: dict[str, dict[str, dict[str, Any]]] = {}
    names: dict[str, str] = {}
    for r in e1:
        by_cp.setdefault(r["portid"], {})[r["date"]] = r
        names[r["portid"]] = r["portname"]

    # C2 : bornes par détroit (E2, tout l'historique).
    e2 = {r["portid"]: r for r in frozen["E2"]["rows"]}
    deep = sorted(p for p, r in e2.items() if r["first_date"] and r["first_date"] <= DEPTH_BY)

    # C3 : jours présents dans la fenêtre, par détroit ; jours à zéro, à part.
    presence: dict[str, Any] = {}
    for pid, days in by_cp.items():
        last = max(days)
        span = _days(since, last)
        presence[pid] = {
            "name": names[pid],
            "last_date": last,
            "days": len(span),
            "present": sum(d in days for d in span),
            "share": round(sum(d in days for d in span) / len(span), 4),
            "zero_total_days": sum(_num(days[d].get("n_total")) == 0 for d in days),
            "missing_weekdays": sorted({date.fromisoformat(d).strftime("%A") for d in span if d not in days}),
        }
    n_present_ok = sum(v["share"] >= PRESENT_MIN for v in presence.values())

    # C4 : fraîcheur.
    last_global = max((v["last_date"] for v in presence.values()), default=None)
    age = (read_day - date.fromisoformat(last_global)).days if last_global else None

    # C5 : identités.
    cn = [f"n_{c}" for c in CATS]
    cc = [f"capacity_{c}" for c in CATS]
    ids_cp = {
        "I1": _identity(e1, "n_cargo", cn),
        "I2": _identity(e1, "n_total", ["n_cargo", "n_tanker"]),
        "I3": _identity(e1, "capacity_cargo", cc),
        "I4": _identity(e1, "capacity", ["capacity_cargo", "capacity_tanker"]),
    }

    # C6 : valeurs vides ou non numériques.
    nn_by = {f: sum(_num(r.get(f)) is None for r in e1) for f in CHOKE_NUM}
    nn, vals = sum(nn_by.values()), len(e1) * len(CHOKE_NUM)

    # C7 : ports du panel.
    ports: dict[str, Any] = {}
    port_rows_all: list[dict[str, Any]] = []
    port_blocks: dict[str, int] = {}
    for pid, blk in frozen["E3"].items():
        rows = _dicts(blk)
        port_rows_all.extend(rows)
        days = {r["date"]: r for r in rows}
        st_ok = bool(blk["http_status"]) and all(all(c == 200 for c in t) for t in blk["http_status"])
        entry: dict[str, Any] = {"name": PANEL.get(pid), "rows": len(rows), "http_ok": st_ok,
                                 "latency_median_s": statistics.median(blk["latency_s"]) if blk["latency_s"] else None,
                                 "bytes_raw": blk["bytes"]}
        if days:
            last = max(days)
            span = _days(since, last)
            entry.update({
                "last_date": last,
                "age_days": (read_day - date.fromisoformat(last)).days,
                "present_share": round(sum(d in days for d in span) / len(span), 4),
                "zero_portcalls_days": sum(_num(r.get("portcalls")) == 0 for r in rows),
            })
            block = {"portid": pid, "name": PANEL.get(pid), **_summary(days, last, ["portcalls", "import", "export"]),
                     "weekly_portcalls": _weekly(days, last, "portcalls")}
            port_blocks[pid] = _bytes(block)
            entry["block_bytes_compact"] = port_blocks[pid]
            entry["summary"] = {k: v for k, v in block.items() if k in ("portcalls", "import", "export")}
        ports[pid] = entry
    ports_ok = sorted(
        p for p, v in ports.items()
        if v["http_ok"] and v.get("age_days") is not None and v["age_days"] <= FRESH_MAX_DAYS
        and v["present_share"] >= PORT_PRESENT_MIN
    )
    ids_port = {
        "I5": _identity(port_rows_all, "portcalls", [f"portcalls_{c}" for c in [*CATS, "tanker"]]),
        "I6": _identity(port_rows_all, "import", [f"import_{c}" for c in [*CATS, "tanker"]]),
        "I7": _identity(port_rows_all, "export", [f"export_{c}" for c in [*CATS, "tanker"]]),
    }

    # C8 : le bloc type des détroits, au format servi.
    choke_block = []
    for pid, days in sorted(by_cp.items()):
        last = max(days)
        choke_block.append({"portid": pid, "name": names[pid], **_summary(days, last, ["n_total", "capacity"]),
                            "weekly_n_total": _weekly(days, last, "n_total")})
    size_choke = _bytes(choke_block)

    lat = {
        "E1": statistics.median(frozen["E1"]["latency_s"]) if frozen["E1"]["latency_s"] else None,
        "E2": statistics.median(frozen["E2"]["latency_s"]) if frozen["E2"]["latency_s"] else None,
    }
    status_ok = all(all(c == 200 for c in t) and len(t) > 0 for t in frozen["E1"]["http_status"] + frozen["E2"]["http_status"]) \
        and len(frozen["E1"]["http_status"]) == TRIALS and len(frozen["E2"]["http_status"]) == TRIALS
    ports_status_ok = all(v["http_ok"] and len(frozen["E3"][p]["http_status"]) == TRIALS for p, v in ports.items())
    port_lat_ok = all(v["latency_median_s"] is not None and v["latency_median_s"] <= LAT_ONE_MAX_S for v in ports.values())
    c = {
        "C1_on_request": status_ok and ports_status_ok and lat["E1"] is not None and lat["E1"] <= LAT_E1_MAX_S
        and lat["E2"] is not None and lat["E2"] <= LAT_ONE_MAX_S and port_lat_ok,
        "C2_coverage": len(e2) == N_CHOKEPOINTS and len(deep) >= DEPTH_MIN,
        "C3_days_present": n_present_ok >= PRESENT_MIN_N,
        "C4_fresh": age is not None and age <= FRESH_MAX_DAYS,
        "C5_identities": {
            "chokepoints": all((v["share"] or 0) >= IDENTITY_MIN for v in ids_cp.values()),
            "ports": all((v["share"] or 0) >= IDENTITY_MIN for v in ids_port.values()),
        },
        "C6_values": vals > 0 and nn / vals <= NON_NUMERIC_MAX,
        "C7_ports": len(ports_ok) >= PORTS_MIN,
        "C8_size": size_choke <= SIZE_CHOKE_MAX and bool(port_blocks) and max(port_blocks.values()) <= SIZE_PORT_MAX,
    }
    gate = all(c[k] for k in ("C1_on_request", "C2_coverage", "C3_days_present", "C4_fresh", "C6_values", "C8_size"))
    if gate:
        decision = "R60-1_on_request_route" + ("_with_ports" if c["C7_ports"] else "_chokepoints_only")
    elif not (c["C2_coverage"] and c["C3_days_present"] and c["C4_fresh"] and c["C6_values"]):
        decision = "R60_blocked_on_source"
    elif not c["C1_on_request"]:
        decision = "R60-1_rebuilt_dataset_with_cron"
    else:
        decision = "undecided_see_criteria"

    top = sorted(
        ((b["n_total"]["last_7d"] or 0, b["name"], b["n_total"]["change_pct"]) for b in choke_block),
        reverse=True,
    )[:5]
    return {
        "read_at": frozen["read_at"],
        "window_since": since,
        "latency_median_s": {**lat, "ports": {p: v["latency_median_s"] for p, v in ports.items()}},
        "E1_pages_per_read": [len(t) for t in frozen["E1"]["http_status"]],
        "E1_bytes_raw": frozen["E1"]["bytes"],
        "E1_rows": len(e1),
        "chokepoints_in_E1": len(by_cp),
        "chokepoints_in_E2": len(e2),
        "first_date_global": min((r["first_date"] for r in e2.values() if r["first_date"]), default=None),
        "first_date_by_chokepoint": {r["portname"]: r["first_date"] for r in e2.values()},
        "deep_by_2019": len(deep),
        "presence": presence,
        "present_ok": n_present_ok,
        "last_date": last_global,
        "freshness_days": age,
        "identities_chokepoints": ids_cp,
        "identities_ports": ids_port,
        "non_numeric": {"count": nn, "values": vals, "by_field": {k: v for k, v in nn_by.items() if v}},
        "ports": ports,
        "ports_ok": ports_ok,
        "block_bytes_compact": {"chokepoints": size_choke, "ports_max": max(port_blocks.values()) if port_blocks else None},
        "descriptive": {
            "top5_last_7d": [{"name": n, "n_total_7d": v, "change_pct_1y": ch} for v, n, ch in top],
            "chokepoints": {b["name"]: {"n_total": b["n_total"], "capacity": b["capacity"]} for b in choke_block},
        },
        "criteria": c,
        "decision": decision,
    }


def main(argv: list[str]) -> int:
    if "--freeze" in argv:
        code = freeze()
        if code:
            return code
    if not FROZEN.exists():
        sys.stdout.write("gel absent : lancer avec --freeze\n")
        return 3
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps({k: result[k] for k in ("criteria", "decision", "freshness_days", "present_ok",
                                                        "deep_by_2019", "block_bytes_compact", "latency_median_s")},
                                ensure_ascii=True, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
