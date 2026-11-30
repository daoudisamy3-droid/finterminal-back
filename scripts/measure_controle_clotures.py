"""Phase 0 du lot 20 : les clôtures de yfinance, recoupées par TwelveData.

Le contrôle indépendant du lot 20 doit recouper les clôtures qui valorisent le
livre fictif et le portefeuille par une seconde source. Avant d'en écrire une
ligne, trois questions que rien dans le dépôt ne tranche
(`docs/phase0/source-resilience.md` §2 : « la couverture hors US reste à
mesurer avec une vraie clé ») :

1. **Couverture** — TwelveData sert-il une série pour chaque ligne du panel, et
   sous quel symbole ? L'application lui passe le symbole Yahoo tel quel
   (`AIXA.DE`, `ISDW.L`) ; la sonde essaie aussi la racine plus le `mic_code`.
2. **Accord** — sur les séances communes, de combien les deux clôtures
   s'écartent-elles ? C'est ce qui fixera le seuil de signalement.
3. **Calendrier** — les deux sources ont-elles les mêmes séances ?

Critères ÉCRITS AVANT LA LECTURE (`docs/phase0/controle-clotures.md` §2) :
`CRITERIA` ci-dessous, jamais retouchés après le premier passage.

    python -m scripts.measure_controle_clotures --fetch

Lit `TWELVEDATA_API_KEY` dans l'environnement (ou le `.env` du poste, comme
l'application), ne l'imprime jamais. Coût : un crédit par appel, au plus
`len(PANEL) + 3` sur les 800 du jour, cadencés à 8 par minute.

Sorties : 0 mesure écrite ; 3 clé absente, ou source muette (rien d'écrit) ;
2 appel sans `--fetch` (rien n'est lu).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import statistics
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

OUT = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "controle-clotures.json"

#: Panel tiré par une RÈGLE, relevé au MCP le 2026-11-30 vers 05:35 UTC :
#: les lignes ouvertes de `portfolio_summary` (symbole de cotation Yahoo ;
#: `AIXA` détenue cote sous `AIXA.DE`, donc un seul symbole pour les deux
#: lignes), les sept titres de `watchlist`, et la référence du livre.
#: Le livre fictif est vide (`fund_book` : 0 ligne), il n'ajoute rien.
PANEL: tuple[tuple[str, str], ...] = (
    ("RIO", "held"),
    ("EOG", "held"),
    ("TMDX", "held"),
    ("TTAN", "held"),
    ("AIXA.DE", "held"),
    ("NAVN", "watch"),
    ("6525.T", "watch"),
    ("RS", "watch"),
    ("MPWR", "watch"),
    ("KEX", "watch"),
    ("ARDX", "watch"),
    ("ISDW.L", "benchmark"),
)

#: Suffixe Yahoo -> code MIC de la place, pour la seconde forme essayée.
#: Seules les places du panel : une table plus large serait une supposition.
SUFFIX_MIC: dict[str, str] = {"DE": "XETR", "T": "XJPX", "L": "XLON"}

#: Séances comparées : les 60 dernières clôtures yfinance du panel.
WINDOW = 60
OUTPUTSIZE = 90  # marge pour les jours fériés propres à une source

CRITERIA: dict[str, Any] = {
    # C1 : chaque symbole DÉTENU a une série TwelveData sous une des deux formes.
    "c1_held_roles": ["held"],
    # C2 : par symbole couvert, au moins 99 % des séances communes à 0,1 % près.
    "c2_tolerance": 0.001,
    "c2_min_share": 0.99,
    # C3 : par symbole couvert, au plus 2 séances d'un seul côté sur la fenêtre.
    "c3_max_one_sided": 2,
}

#: Cadence : 8 requêtes par minute au plan gratuit (`source-resilience.md` §4).
PAUSE_SECONDS = 8.0


def td_forms(symbol: str) -> list[tuple[str, dict[str, str]]]:
    """Les formes de symbole essayées chez TwelveData, dans l'ordre.

    `yahoo_as_is` est ce que l'application envoie aujourd'hui
    (`routes/ticker.py`, repli OHLCV) ; `root_mic` n'existe que pour un
    suffixe connu.
    """
    forms: list[tuple[str, dict[str, str]]] = [("yahoo_as_is", {"symbol": symbol})]
    if "." in symbol:
        root, suffix = symbol.rsplit(".", 1)
        mic = SUFFIX_MIC.get(suffix)
        if mic:
            forms.append(("root_mic", {"symbol": root, "mic_code": mic}))
    return forms


def td_closes(payload: Mapping[str, Any], until: date) -> dict[date, float]:
    """`values` de `/time_series` en `{date: close}` croissant, borné à `until`.

    Valeurs en chaînes, ordre DESCENDANT (`source-resilience.md` §2) : l'ordre
    ne compte pas ici, le dictionnaire est trié à la lecture. Une clôture
    illisible ou non positive est une séance absente, comme `parse_closes`.
    """
    out: dict[date, float] = {}
    for row in payload.get("values") or []:
        try:
            day = date.fromisoformat(str(row.get("datetime"))[:10])
            close = float(row.get("close"))
        except (TypeError, ValueError):
            continue
        if math.isfinite(close) and close > 0 and day <= until:
            out[day] = close
    return dict(sorted(out.items()))


def compare(
    yf: Mapping[date, float], td: Mapping[date, float], *, window: int = WINDOW
) -> dict[str, Any]:
    """Accord et calendrier sur les `window` dernières séances yfinance.

    La fenêtre est celle de yfinance, la source servie : une séance que
    TwelveData n'a pas est un trou du contrôle ; une séance que TwelveData a
    seul, dans la même plage de dates, est un trou de la source servie.
    """
    yf_days = sorted(yf)[-window:]
    if not yf_days:
        return {"sessions_yf": 0, "common": 0}
    lo, hi = yf_days[0], yf_days[-1]
    td_days = [d for d in td if lo <= d <= hi]
    common = [d for d in yf_days if d in td]
    rel = [td[d] / yf[d] - 1.0 for d in common]
    absrel = sorted(abs(x) for x in rel)

    def q(p: float) -> float | None:
        if not absrel:
            return None
        return absrel[min(len(absrel) - 1, math.ceil(p * len(absrel)) - 1)]

    worst = max(common, key=lambda d: abs(td[d] / yf[d] - 1.0)) if common else None
    tol = CRITERIA["c2_tolerance"]
    return {
        "window": [lo.isoformat(), hi.isoformat()],
        "sessions_yf": len(yf_days),
        "sessions_td": len(td_days),
        "common": len(common),
        "only_yf": [d.isoformat() for d in yf_days if d not in td],
        "only_td": [d.isoformat() for d in sorted(td_days) if d not in yf],
        "abs_rel_median": statistics.median(absrel) if absrel else None,
        "abs_rel_p99": q(0.99),
        "abs_rel_max": absrel[-1] if absrel else None,
        "within_tolerance": sum(1 for x in absrel if x <= tol),
        "share_within_tolerance": (sum(1 for x in absrel if x <= tol) / len(absrel))
        if absrel
        else None,
        "worst_session": None
        if worst is None
        else {"date": worst.isoformat(), "yf": yf[worst], "td": td[worst]},
    }


def evaluate(per_symbol: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """Les trois critères, sur la meilleure forme couverte de chaque symbole."""
    held = [s for s, r in PANEL if r in CRITERIA["c1_held_roles"]]
    uncovered = [s for s in held if per_symbol.get(s, {}).get("covered_by") is None]
    c2_fail, c3_fail = [], []
    for symbol, row in per_symbol.items():
        cmp = row.get("comparison")
        if not cmp:
            continue
        share = cmp.get("share_within_tolerance")
        if share is None or share < CRITERIA["c2_min_share"]:
            c2_fail.append(symbol)
        if max(len(cmp["only_yf"]), len(cmp["only_td"])) > CRITERIA["c3_max_one_sided"]:
            c3_fail.append(symbol)
    return {
        "c1_held_covered": not uncovered,
        "c1_held_uncovered": uncovered,
        "c2_agreement": not c2_fail,
        "c2_failing": sorted(c2_fail),
        "c3_calendar": not c3_fail,
        "c3_failing": sorted(c3_fail),
    }


async def _yf_closes(symbol: str, until: date) -> tuple[dict[date, float], str | None]:
    from app.services.risk import parse_closes
    from app.services.yfinance_service import YFinanceService

    class _NoCache:
        async def get(self, key):
            return None

        async def set(self, key, value, ttl):
            return None

    service = YFinanceService(cache=_NoCache())
    rows = await service.get_history(symbol, period="1y", interval="1d", auto_adjust=False)
    info = await service.get_info(symbol)
    return parse_closes(rows or [], until), (info or {}).get("currency")


def _td_get(params: Mapping[str, str], key: str) -> tuple[int | None, dict | None, str | None]:
    """Un appel `/time_series`. Rend (statut HTTP, corps, erreur réseau)."""
    import httpx

    from app.config import TWELVEDATA_BASE_URL

    query = {**params, "interval": "1day", "outputsize": str(OUTPUTSIZE), "apikey": key}
    try:
        resp = httpx.get(f"{TWELVEDATA_BASE_URL}/time_series", params=query, timeout=20.0)
    except httpx.RequestError as e:
        return None, None, type(e).__name__
    try:
        body = resp.json()
    except ValueError:
        body = None
    return resp.status_code, body, None


def run(key: str) -> tuple[int, dict[str, Any] | None]:
    from app.services.risk import last_closed_session_date

    until = last_closed_session_date()
    per_symbol: dict[str, Any] = {}
    calls = 0
    network_errors = 0
    for symbol, role in PANEL:
        yf, yf_currency = asyncio.run(_yf_closes(symbol, until))
        row: dict[str, Any] = {
            "role": role,
            "yf_sessions": len(yf),
            "yf_currency": yf_currency,
            "forms": {},
            "covered_by": None,
            "comparison": None,
        }
        for name, params in td_forms(symbol):
            if calls:
                time.sleep(PAUSE_SECONDS)
            calls += 1
            status, body, err = _td_get(params, key)
            if err:
                network_errors += 1
            body = body or {}
            closes = td_closes(body, until) if body.get("status") == "ok" else {}
            meta = body.get("meta") or {}
            row["forms"][name] = {
                "params": dict(params),
                "http_status": status,
                "network_error": err,
                "td_status": body.get("status"),
                "td_code": body.get("code"),
                "td_message": body.get("message"),
                "meta_symbol": meta.get("symbol"),
                "meta_exchange": meta.get("exchange"),
                "meta_mic": meta.get("mic_code"),
                "meta_currency": meta.get("currency"),
                "sessions": len(closes),
            }
            if closes and row["covered_by"] is None and yf:
                row["covered_by"] = name
                row["comparison"] = compare(yf, closes)
        per_symbol[symbol] = row
    # Une source muette partout est une panne du poste, pas une mesure : rien
    # ne s'écrit, sinon le gel dirait « TwelveData ne couvre rien ».
    if network_errors == calls or not any(r["yf_sessions"] for r in per_symbol.values()):
        return 3, None
    return 0, {
        "measured_at": datetime.now(tz=timezone.utc).isoformat(timespec="seconds"),
        "until": until.isoformat(),
        "window": WINDOW,
        "credits_used": calls,
        "network_errors": network_errors,
        "criteria": CRITERIA,
        "per_symbol": per_symbol,
        "verdict": evaluate(per_symbol),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true", help="lire les deux sources")
    args = parser.parse_args(argv)
    if not args.fetch:
        sys.stdout.write("rien lu : relancer avec --fetch\n")
        return 2
    from app.config import TWELVEDATA_API_KEY

    if not TWELVEDATA_API_KEY:
        sys.stdout.write("TWELVEDATA_API_KEY absente : rien lu, rien ecrit\n")
        return 3
    code, result = run(TWELVEDATA_API_KEY)
    if result is None:
        sys.stdout.write("TwelveData injoignable sur chaque appel : rien ecrit\n")
        return code
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    v = result["verdict"]
    sys.stdout.write(
        f"ecrit {OUT.name} ; credits {result['credits_used']} ; "
        f"C1 {v['c1_held_covered']} C2 {v['c2_agreement']} C3 {v['c3_calendar']}\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
