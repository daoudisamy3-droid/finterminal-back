"""Phase 0 — R49-0 : expositions Fama-French du portefeuille, fenêtre et stabilité.

Protocole : `docs/phase0/fama-french-expositions.md`, écrit avant toute lecture
des résultats (critères C1 à C3 et règle de décision).

    python -m scripts.measure_fama_french_expositions --fetch   # relit les sources
    python -m scripts.measure_fama_french_expositions           # rejoue sur le gel

`--fetch` télécharge les quatre fichiers quotidiens de la Kenneth R. French Data
Library et les clôtures ajustées des cinq sous-jacents, puis écrit
`docs/phase0/fama-french-expositions-gel.json` (empreintes, date de lecture,
lignes utiles). Le calcul ne lit QUE le gel : la mesure se rejoue sans réseau.
Sortie : `docs/phase0/fama-french-expositions.json`.

Codes : 0 mesure faite, 3 gel absent ou source muette (rien d'écrit).
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
import time
import urllib.request
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "fama-french-expositions-gel.json"
OUT = ROOT / "docs" / "phase0" / "fama-french-expositions.json"

BASE = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp"
FILES = {
    "us_ff5": "F-F_Research_Data_5_Factors_2x3_daily_CSV.zip",
    "us_mom": "F-F_Momentum_Factor_daily_CSV.zip",
    "dev_ff5": "Developed_5_Factors_Daily_CSV.zip",
    "dev_mom": "Developed_Mom_Factor_Daily_CSV.zip",
}
FAMILIES = {"us": ("us_ff5", "us_mom"), "dev": ("dev_ff5", "dev_mom")}
FACTORS = ["Mkt-RF", "SMB", "HML", "RMW", "CMA", "Mom"]
USER_AGENT = "FinTerminal/1.0 (measurement script; contact via repository)"
PAUSE_SECONDS = 2.0

# Poids de `portfolio_risk` (MCP, as_of 2026-11-19, bloc USD, clôture) ; AIXA et
# AIXA.DE réunies : même sous-jacent, `lines_sharing_a_quote_ticker`.
WEIGHTS_AS_OF = "2026-11-19"
WEIGHTS = {
    "TMDX": 0.2682233884018647,
    "TTAN": 0.25389827335703785,
    "AIXA.DE": 0.10013136829375043 + 0.09999532365596324,
    "EOG": 0.16203351889321094,
    "RIO": 0.11571812739817289,
}
PRICES_FROM = "2024-12-01"
FACTORS_FROM = "2024-12-01"
FIRST_CUTOFF = "2025-12-31"
WINDOWS = {"W126": 126, "W252": 252, "TOUT": None}

SEUILS = {"C1_demi_largeur_moyenne_max": 0.30, "C2_part_ecarts_hors_ic_max": 0.10, "C3_bascules_max": 0}


def _parse_french(raw: bytes) -> dict[str, dict[str, float]]:
    """Premier bloc quotidien d'un fichier French : {date ISO: {colonne: décimal}}."""
    z = zipfile.ZipFile(io.BytesIO(raw))
    lines = z.read(z.namelist()[0]).decode("latin-1").splitlines()
    head = next(i for i, l in enumerate(lines) if l.strip().startswith(",") and len(l.split(",")) > 1)
    cols = [c.strip() for c in lines[head].split(",")][1:]
    out: dict[str, dict[str, float]] = {}
    for l in lines[head + 1:]:
        p = [x.strip() for x in l.split(",")]
        if len(p) < 2 or not (p[0].isdigit() and len(p[0]) == 8):
            if out:
                break
            continue
        d = f"{p[0][:4]}-{p[0][4:6]}-{p[0][6:]}"
        # La bibliothèque publie en pour cent ; -99.99 / -999 marquent une absence.
        out[d] = {c: (None if float(v) <= -99.99 else float(v) / 100) for c, v in zip(cols, p[1:])}
    return out


def fetch() -> int:
    gel: dict[str, Any] = {"fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                           "weights_as_of": WEIGHTS_AS_OF, "weights": WEIGHTS, "factors": {}, "prices": {}}
    for key, name in FILES.items():
        req = urllib.request.Request(f"{BASE}/{name}", headers={"User-Agent": USER_AGENT})
        try:
            raw = urllib.request.urlopen(req, timeout=60).read()
        except Exception as exc:  # source muette : rien d'écrit
            sys.stdout.write(f"source muette {name}: {exc!r}\n")
            return 3
        rows = _parse_french(raw)
        dates = sorted(rows)
        gel["factors"][key] = {"file": name, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
                               "first_date": dates[0], "last_date": dates[-1], "rows_total": len(rows),
                               "rows": {d: rows[d] for d in dates if d >= FACTORS_FROM}}
        time.sleep(PAUSE_SECONDS)

    import yfinance as yf  # même source et même règle d'ajustement que le dépôt

    px = yf.download(list(WEIGHTS) + ["EURUSD=X"], start=PRICES_FROM, auto_adjust=True, progress=False)["Close"]
    if px.empty:
        sys.stdout.write("source muette: yfinance\n")
        return 3
    for col in px.columns:
        s = px[col].dropna()
        gel["prices"][col] = {d.strftime("%Y-%m-%d"): round(float(v), 6) for d, v in s.items()}
    FROZEN.write_text(json.dumps(gel, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    sys.stdout.write(f"gel ecrit: {FROZEN.name}\n")
    return 0


def _portfolio_returns(prices: dict[str, dict[str, float]]) -> dict[str, float]:
    fx = prices["EURUSD=X"]
    fx_dates = sorted(fx)
    usd: dict[str, dict[str, float]] = {}
    for t in WEIGHTS:
        s = prices[t]
        if t.endswith(".DE"):
            # EUR -> USD au dernier cours EUR/USD connu à cette date (report avant).
            conv, j, last = {}, 0, None
            for d in sorted(s):
                while j < len(fx_dates) and fx_dates[j] <= d:
                    last = fx[fx_dates[j]]
                    j += 1
                if last is not None:
                    conv[d] = s[d] * last
            s = conv
        usd[t] = s
    common = sorted(set.intersection(*(set(v) for v in usd.values())))
    out = {}
    for a, b in zip(common, common[1:]):
        out[b] = (a, sum(w * (usd[t][b] / usd[t][a] - 1) for t, w in WEIGHTS.items()))
    return out


def _span(rows: dict[str, dict[str, float]], dates: list[str], a: str, b: str, col: str) -> float | None:
    """Facteur cumulé sur les séances (a, b] — la même période que le rendement du
    portefeuille, qui enjambe les jours où une seule des deux places est ouverte.
    Somme et non produit : les facteurs sont des écarts de rendements (Mkt-RF,
    long-short), que la composition ne rend pas plus justes sur deux séances."""
    span = [d for d in dates if a < d <= b]
    if not span or b not in rows or any(rows[d].get(col) is None for d in span):
        return None
    return float(sum(rows[d][col] for d in span))


def _ols_hc1(y: np.ndarray, X: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    A = np.column_stack([np.ones(len(y)), X])
    b, *_ = np.linalg.lstsq(A, y, rcond=None)
    e = y - A @ b
    n, k = A.shape
    xtxi = np.linalg.inv(A.T @ A)
    meat = (A * e[:, None]).T @ (A * e[:, None]) * n / (n - k)
    se = np.sqrt(np.diag(xtxi @ meat @ xtxi))
    r2 = 1 - (e @ e) / ((y - y.mean()) @ (y - y.mean()))
    return b[1:], se[1:], float(r2)  # la constante (alpha) n'est jamais rapportée


def _month_ends(dates: list[str]) -> list[str]:
    ends = [d for d, nxt in zip(dates, dates[1:]) if d[:7] != nxt[:7]]
    if _is_month_end(dates[-1]):  # le dernier mois publié n'entre que s'il est complet
        ends.append(dates[-1])
    # Comparé au MOIS : Francfort est fermée le 31 décembre, la dernière séance
    # commune de 2025 est le 30 (mesuré au premier passage, qui l'avait perdue).
    return [d for d in ends if d[:7] >= FIRST_CUTOFF[:7]]


def _is_month_end(d: str) -> bool:
    y, m, day = map(int, d.split("-"))
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    return (nxt - date(y, m, day)).days <= 3  # dernière séance du mois (week-end compris)


def measure() -> int:
    if not FROZEN.exists():
        sys.stdout.write("gel absent: lancer --fetch\n")
        return 3
    result = compute(json.loads(FROZEN.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for fam, fo in result["families"].items():
        for w, wo in fo["windows"].items():
            sys.stdout.write(f"{fam} {w}: points={wo['points']} C1={wo['C1_demi_largeur_moyenne']} "
                             f"C2={wo['C2_part_ecarts_hors_ic']} C3={wo['C3_bascules']} passe={wo['passe']}\n")
    sys.stdout.write(f"fenetre retenue: {result['decision']['fenetre_retenue']}\n")
    return 0


def compute(gel: dict[str, Any]) -> dict[str, Any]:
    rp = _portfolio_returns(gel["prices"])
    fetched = gel["fetched_at"][:10]
    result: dict[str, Any] = {
        "protocole": "docs/phase0/fama-french-expositions.md", "seuils": SEUILS,
        "fetched_at": gel["fetched_at"], "weights_as_of": gel["weights_as_of"],
        "portfolio_sessions": {"returns": len(rp), "first": min(rp), "last": max(rp)},
        "sources": {k: {kk: v[kk] for kk in ("file", "sha256", "bytes", "first_date", "last_date", "rows_total")}
                    | {"lag_days": (date.fromisoformat(fetched) - date.fromisoformat(v["last_date"])).days}
                    for k, v in gel["factors"].items()},
        "families": {},
    }
    for fam, (k5, km) in FAMILIES.items():
        f5, fm = gel["factors"][k5]["rows"], gel["factors"][km]["rows"]
        mom_col = next(iter(next(iter(fm.values()))))  # « Mom » (US) ou « WML » (Développés)
        d5, dm = sorted(f5), sorted(fm)
        rows, multi = [], 0
        for b, (a, r) in sorted(rp.items()):
            vals = [_span(f5, d5, a, b, c) for c in FACTORS[:5] + ["RF"]] + [_span(fm, dm, a, b, mom_col)]
            if any(v is None for v in vals):
                continue
            multi += len([d for d in d5 if a < d <= b]) > 1
            rows.append((b, r - vals[5], vals[:5] + vals[6:]))
        dates = [b for b, _, _ in rows]
        y_all = np.array([y for _, y, _ in rows])
        X_all = np.array([x for _, _, x in rows])
        cutoffs = _month_ends(dates)
        fam_out: dict[str, Any] = {"momentum_column": mom_col, "sessions": len(dates),
                                   "sessions_spanning_several_factor_days": multi,
                                   "first": dates[0], "last": dates[-1], "cutoffs": cutoffs, "windows": {}}
        for wname, wlen in WINDOWS.items():
            series = []
            for c in cutoffs:
                i = dates.index(c) + 1
                j = 0 if wlen is None else i - wlen
                if j < 0:
                    series.append(None)
                    continue
                b, se, r2 = _ols_hc1(y_all[j:i], X_all[j:i])
                series.append({"cutoff": c, "n": i - j, "r2": round(r2, 3),
                               "exposures": {f: {"beta": round(float(bb), 3), "ci_half": round(float(1.96 * s), 3),
                                                 "t": round(float(bb / s), 2)} for f, bb, s in zip(FACTORS, b, se)}})
            pts = [s for s in series if s is not None]
            ecarts = hors = bascules = 0
            for a, b2 in zip(pts, pts[1:]):
                for f in FACTORS:
                    ea, eb = a["exposures"][f], b2["exposures"][f]
                    ecarts += 1
                    hors += abs(eb["beta"] - ea["beta"]) > ea["ci_half"]
                    bascules += abs(ea["t"]) > 1.96 and abs(eb["t"]) > 1.96 and ea["beta"] * eb["beta"] < 0
            last = pts[-1] if pts else None
            c1 = round(float(np.mean([e["ci_half"] for e in last["exposures"].values()])), 3) if last else None
            c2 = round(hors / ecarts, 3) if ecarts else None
            # Annexe, sans critère : séances qu'il faudrait pour que C1 passe, si la
            # demi-largeur suit 1/sqrt(n) — une projection, pas une mesure.
            n_req = (int(np.ceil(last["n"] * (c1 / SEUILS["C1_demi_largeur_moyenne_max"]) ** 2))
                     if last and c1 is not None else None)
            fam_out["windows"][wname] = {
                "C1_seances_requises_projection": n_req,
                "points": len(pts), "series": series,
                "C1_demi_largeur_moyenne": c1, "C2_part_ecarts_hors_ic": c2, "C2_ecarts": ecarts,
                "C3_bascules": bascules,
                "passe": {"C1": c1 is not None and c1 <= SEUILS["C1_demi_largeur_moyenne_max"],
                          "C2": c2 is not None and len(pts) >= 2 and c2 <= SEUILS["C2_part_ecarts_hors_ic_max"],
                          "C3": len(pts) >= 2 and bascules <= SEUILS["C3_bascules_max"]},
            }
        result["families"][fam] = fam_out

    retenue = next((w for w in WINDOWS if all(all(result["families"][f]["windows"][w]["passe"].values())
                                               for f in FAMILIES)), None)
    result["decision"] = {"fenetre_retenue": retenue,
                          "regle": "la plus courte qui passe C1, C2 et C3 dans les deux familles ; aucune -> rien servi"}
    if retenue:
        lu = result["families"]["us"]["windows"][retenue]["series"][-1]["exposures"]
        ld = result["families"]["dev"]["windows"][retenue]["series"][-1]["exposures"]
        result["decision"]["us_contre_dev_significativite_differente"] = [
            f for f in FACTORS if (abs(lu[f]["t"]) > 1.96) != (abs(ld[f]["t"]) > 1.96)]
    return result


if __name__ == "__main__":
    sys.exit(fetch() if "--fetch" in sys.argv else measure())
