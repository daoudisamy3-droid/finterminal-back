"""Phase 0 — équipe du fonds (lots 1 à 7 du bloc « Priorité absolue »).

Mesure en une passe ce que les sept lots exigent de savoir avant d'écrire une
ligne dans `app/` :

1. `committee`   — nombre d'appels et POIDS SERVI d'un comité sur 10 titres,
                   outil par outil, contre le plafond MCP de 204 800 octets
                   (`PAYLOAD_LIMIT_BYTES`). Mesuré sur l'API de PRODUCTION,
                   jamais sur un payload local dégradé par les clés absentes.
2. `var`         — faisabilité d'une VaR sur les POIDS ACTUELS avec
                   l'historique long de chaque ligne : séances par ligne,
                   intersection, confrontées aux seuils du dépôt
                   (`MIN_SESSIONS_*`), jamais à un seuil réinventé ici.
3. `identifiers` — quels identifiants la base porte RÉELLEMENT. C'est la
                   mesure qui conditionne les lots 2 et 3 : un rapprochement
                   par ISIN suppose une colonne ISIN.
4. `exclusion`   — taux de rapprochement du fichier AFSC (ISIN et ticker) avec
                   l'univers, puis des listes à noms seuls, et ce que la chaîne
                   GLEIF ISIN↔LEI permet ou non d'y ajouter.
5. `industry`    — couverture du champ industrie sur l'univers suivi, PAR
                   TAXONOMIE SERVIE : FinanceDatabase (`universe.industry`),
                   FMP et Yahoo (`/profile`). Condition du filtre sectoriel.
6. `write`       — le MCP est-il en lecture seule, et par quel mécanisme.
                   Point à trancher du lot 1 (écriture des propositions).

Sous-mesures POSITIONNELLES : `python -m scripts.measure_equipe_fonds
committee var`. Sans argument, tout tourne sauf `exclusion`, qui télécharge
~90 Mo et se demande explicitement.

Variables d'environnement lues (aucune valeur n'est écrite dans le dépôt) :
`FINTERMINAL_API_BASE`, `FINTERMINAL_API_KEY`, `DATABASE_URL`. `PHASE0_DL_DIR`
choisit où `exclusion` écrit ses téléchargements — hors du dépôt par défaut.

Dépendances : tout vient de `requirements-dev.txt`. `pypdf` et `rapidfuzz` y ont
été AJOUTÉS pour cette passe — le premier n'était pas installé, le second ne
l'était que comme dépendance transitive d'edgartools. Une mesure dont une
dépendance n'est déclarée nulle part n'est pas rejouable.

**NE PAS LANCER `pytest` DANS LE SHELL QUI PORTE CES VARIABLES.**
`FINTERMINAL_API_KEY` exportée ACTIVE `SharedKeyMiddleware` pendant la suite, et
`tests/conftest.py` ne la neutralise pas — contrairement à `DATABASE_URL`, qu'il
réécrit explicitement (`docs/test-db-guard.md`). Chaque appel `TestClient` sans
en-tête sort alors en **401**, et la suite rend des dizaines d'échecs qui n'ont
rien à voir avec le code. Rencontré pendant cette Phase 0, sur un run abandonné
à 74 %. Lancer la suite dans un shell propre :

    env -u FINTERMINAL_API_KEY -u FINTERMINAL_API_BASE -u DATABASE_URL pytest -q

Sorties écrites en UTF-8 explicite : la console Windows est en cp1252 et
rediriger un `print` ne suffit pas.
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import time
import zipfile
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import httpx
from scripts._acces_api import en_tete_proprietaire

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "docs" / "phase0"
JSON_OUT = OUT_DIR / "equipe-fonds-mesures.json"

# Plafond de transport du serveur MCP. Importé plus bas depuis le module pour
# que la mesure ne puisse pas diverger du code ; la valeur n'est jamais
# recopiée en dur.
sys.path.insert(0, str(ROOT))

TIMEOUT = httpx.Timeout(90.0, connect=20.0)

# Les 10 titres du comité : le banc réel (watchlist) plus les lignes du
# portefeuille, choisis pour couvrir les deux côtés de la gate US — `6525.T`
# et `AIXA.DE` ne passent pas `is_us_ticker`, donc 9 outils leur répondent 404
# `out_of_coverage`. Un panel tout-US aurait mesuré un comité qui n'existe pas :
# le portefeuille porte déjà deux lignes hors US.
COMMITTEE_TICKERS: tuple[str, ...] = (
    "MPWR",
    "ARDX",
    "KEX",
    "RS",
    "TTAN",
    "RIO",
    "EOG",
    "CRWD",
    "6525.T",
    "AIXA.DE",
)

# Les 37 outils MCP à portée d'un seul titre, dans l'ordre du circuit de
# l'artefact « Équipe du fonds ». `ticker_filings_search` est EXCLU : il exige
# un terme de recherche, donc il n'a pas de lecture par défaut sur un titre, et
# le compter gonflerait le comité d'un appel que personne ne passe.
#
# (outil MCP, chemin de la route, paramètres par défaut de l'outil, poste)
COMMITTEE_TOOLS: tuple[tuple[str, str, dict[str, Any], str], ...] = (
    ("ticker_profile", "/api/v1/ticker/{s}/profile", {}, "analyste"),
    ("ticker_ratios", "/api/v1/ticker/{s}/ratios", {}, "analyste"),
    ("ticker_fundamentals", "/api/v1/ticker/{s}/fundamentals", {"period": "annual"}, "analyste"),
    ("ticker_fundamentals_long", "/api/v1/ticker/{s}/fundamentals/long", {}, "analyste"),
    ("ticker_quality", "/api/v1/ticker/{s}/quality", {}, "analyste"),
    ("ticker_shareholder_returns", "/api/v1/ticker/{s}/shareholder-returns", {}, "analyste"),
    ("ticker_dcf", "/api/v1/ticker/{s}/dcf", {}, "analyste"),
    ("ticker_cost_of_capital", "/api/v1/ticker/{s}/cost-of-capital", {}, "analyste"),
    ("ticker_valuation_bands", "/api/v1/ticker/{s}/valuation-bands", {}, "analyste"),
    ("ticker_relative_valuation", "/api/v1/ticker/{s}/relative-valuation", {}, "analyste"),
    ("ticker_peers", "/api/v1/ticker/{s}/peers", {}, "analyste"),
    ("ticker_analyst_estimates", "/api/v1/ticker/{s}/analyst-estimates", {}, "analyste"),
    ("ticker_estimate_revisions", "/api/v1/ticker/{s}/estimate-revisions", {"days": 30}, "analyste"),
    ("ticker_growth_estimates", "/api/v1/ticker/{s}/growth-estimates", {}, "analyste"),
    ("ticker_analyst_actions", "/api/v1/ticker/{s}/analyst-actions", {"months": 24, "limit": 200}, "analyste"),
    ("ticker_recommendations", "/api/v1/ticker/{s}/recommendations", {}, "analyste"),
    ("ticker_analyst_grades", "/api/v1/ticker/{s}/analyst-grades", {}, "analyste"),
    ("ticker_price_target", "/api/v1/ticker/{s}/price-target", {}, "analyste"),
    ("ticker_earnings_surprises", "/api/v1/ticker/{s}/earnings-surprises", {}, "analyste"),
    ("ticker_earnings_calendar", "/api/v1/ticker/{s}/earnings-calendar", {}, "analyste"),
    ("ticker_calendar_dates", "/api/v1/ticker/{s}/calendar-dates", {}, "analyste"),
    ("ticker_filings", "/api/v1/ticker/{s}/filings", {}, "analyste"),
    ("ticker_filing_alerts", "/api/v1/ticker/{s}/filing-alerts", {}, "analyste"),
    ("ticker_governance", "/api/v1/ticker/{s}/governance", {}, "analyste"),
    ("ticker_news", "/api/v1/ticker/{s}/news", {"limit": 20}, "analyste"),
    ("ticker_insiders", "/api/v1/ticker/{s}/insiders", {"window_days": 180}, "smart_money"),
    ("ticker_holders", "/api/v1/ticker/{s}/holders", {}, "smart_money"),
    ("ticker_ownership_filings", "/api/v1/ticker/{s}/ownership-filings", {}, "smart_money"),
    ("ticker_short_interest", "/api/v1/ticker/{s}/short-interest", {"years": 2}, "smart_money"),
    ("ticker_ohlcv", "/api/v1/ticker/{s}/ohlcv", {}, "quant"),
    ("ticker_volatility", "/api/v1/ticker/{s}/volatility", {}, "quant"),
    ("ticker_volatility_cones", "/api/v1/ticker/{s}/volatility-cones", {}, "quant"),
    ("ticker_implied_volatility", "/api/v1/ticker/{s}/implied-volatility", {}, "quant"),
    ("ticker_risk_metrics", "/api/v1/ticker/{s}/risk-metrics", {}, "risque"),
    ("ticker_quote", "/api/v1/ticker/{s}/quote", {}, "trader"),
    ("ticker_dividends_splits", "/api/v1/ticker/{s}/dividends-splits", {}, "conformite"),
    ("ticker_halal_status", "/api/v1/ticker/{s}/halal", {}, "conformite"),
)

# Sources du lot 2, URL mesurée le 2026-10-25. `afsc` est le pivot (ISIN ET
# ticker dans le fichier), les autres sont à noms seuls.
SOURCES: dict[str, dict[str, Any]] = {
    "afsc": {
        "url": "https://afsc.org/sites/default/files/2025-07/investigate-dataset-july-2025.xlsx",
        "kind": "xlsx",
        "identifiers": ["isin", "ticker"],
    },
    "ofac_ns_cmic": {
        "url": "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/CONS_PRIM.CSV",
        "kind": "csv",
        "identifiers": ["name"],
    },
    "un_sc_consolidated": {
        "url": "https://scsanctions.un.org/resources/xml/en/consolidated.xml",
        "kind": "xml",
        "identifiers": ["name"],
    },
    "eu_fsf": {
        "url": "https://webgate.ec.europa.eu/fsd/fsf/public/files/xmlFullSanctionsList_1_1/content?token=dG9rZW4tMjAxNw",
        "kind": "xml",
        "identifiers": ["name"],
    },
    # L'URL de gov.uk CHANGE à chaque mise à jour de la liste. Celle-ci est
    # l'adresse stable du service FCDO, mesurée le 2026-10-25 ; la pièce
    # jointe gov.uk ne doit pas être codée en dur.
    "uk_fcdo": {
        "url": "https://sanctionslist.fcdo.gov.uk/docs/UK-Sanctions-List.xml",
        "kind": "xml",
        "identifiers": ["name"],
    },
    "gleif_isin_lei": {
        "url": "https://mapping.gleif.org/api/v2/isin-lei/dd26207b-a9f7-4f4d-931a-506f893d8442/download",
        "kind": "zip_csv",
        "identifiers": ["isin", "lei"],
    },
}

# Les deux fonds publics ne publient QUE des pages HTML : aucune liste
# structurée n'a été trouvée. On mesure donc l'extractibilité, pas un fichier.
PAGES_HTML = {
    "nbim": "https://nbim.no/en/responsibility/exclusion-of-companies",
    "nz_super_fund": "https://nzsuperfund.nz/how-we-invest/sustainable-investment/exclusions/",
}

results: dict[str, Any] = {"as_of": date.today().isoformat()}


def _write(text: str) -> None:
    """Écrit sur stdout en UTF-8, quelle que soit la page de code."""
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


def _api() -> tuple[str, dict[str, str]]:
    base = os.environ.get("FINTERMINAL_API_BASE", "").rstrip("/")
    key = os.environ.get("FINTERMINAL_API_KEY", "")
    if not base:
        raise SystemExit("FINTERMINAL_API_BASE absente : la mesure du comité porte sur la PROD.")
    headers = {"Accept": "application/json"}
    if key:
        headers["X-FinTerminal-Key"] = key
    headers.update(en_tete_proprietaire())
    return base, headers


# ----------------------------------------------------------------- committee


def measure_committee() -> None:
    """Appels et poids d'un comité sur 10 titres, outil par outil.

    Le poids mesuré est celui du CORPS SERVI par la route, en octets, tel que
    `relay_get` le pèse avant de le confronter au plafond. Une réponse de
    refus de plafond est comptée comme un refus, jamais comme un payload.
    """
    from app.mcp_server import PAYLOAD_LIMIT_BYTES

    base, headers = _api()
    rows: list[dict[str, Any]] = []
    with httpx.Client(timeout=TIMEOUT, headers=headers, follow_redirects=True) as client:
        for symbol in COMMITTEE_TICKERS:
            for tool, path, params, role in COMMITTEE_TOOLS:
                url = base + path.format(s=symbol)
                t0 = time.perf_counter()
                try:
                    r = client.get(url, params=params or None)
                    elapsed = time.perf_counter() - t0
                    body = r.content
                    err = None
                    status = r.status_code
                except Exception as exc:  # panne réseau : mesurée, pas masquée
                    elapsed = time.perf_counter() - t0
                    body, status, err = b"", None, f"{type(exc).__name__}: {exc}"
                rows.append(
                    {
                        "symbol": symbol,
                        "tool": tool,
                        "role": role,
                        "http_status": status,
                        "bytes": len(body),
                        "seconds": round(elapsed, 3),
                        "over_limit": len(body) > PAYLOAD_LIMIT_BYTES,
                        "error": err,
                    }
                )
                _write(f"  {symbol:8s} {tool:28s} {status} {len(body):>8d} o  {elapsed:6.2f}s")

    # SECONDE PASSE sur le seul outil hors gabarit. Le refus de `ticker_ohlcv`
    # au défaut `max` n'est PAS une découverte : sa description d'outil le
    # documente comme assumé et nomme le remède (`period=1y (~48 Ko)`). Mesurer
    # un comité aux arguments par défaut mesure donc un comité que personne ne
    # passerait. On remesure avec la fenêtre que le refus lui-même recommande.
    ohlcv_1y: list[dict[str, Any]] = []
    with httpx.Client(timeout=TIMEOUT, headers=headers, follow_redirects=True) as client:
        for symbol in COMMITTEE_TICKERS:
            t0 = time.perf_counter()
            r = client.get(
                base + f"/api/v1/ticker/{symbol}/ohlcv", params={"period": "1y"}
            )
            ohlcv_1y.append(
                {
                    "symbol": symbol,
                    "http_status": r.status_code,
                    "bytes": len(r.content),
                    "seconds": round(time.perf_counter() - t0, 3),
                    "over_limit": len(r.content) > PAYLOAD_LIMIT_BYTES,
                }
            )
            _write(f"  {symbol:8s} ohlcv?period=1y        {r.status_code} {len(r.content):>8d} o")

    served = [r for r in rows if r["http_status"] == 200]
    refused = [r for r in rows if r["http_status"] not in (200, None)]
    by_tool: dict[str, dict[str, Any]] = {}
    for tool, _p, _q, _role in COMMITTEE_TOOLS:
        sub = [r for r in rows if r["tool"] == tool]
        ok = [r for r in sub if r["http_status"] == 200]
        by_tool[tool] = {
            "appels": len(sub),
            "servis_200": len(ok),
            "octets_total": sum(r["bytes"] for r in ok),
            "octets_max": max((r["bytes"] for r in ok), default=0),
            "secondes_total": round(sum(r["seconds"] for r in sub), 2),
            "secondes_max": max((r["seconds"] for r in sub), default=0.0),
            "statuts": dict(Counter(str(r["http_status"]) for r in sub)),
        }

    per_symbol = {
        s: {
            "appels": sum(1 for r in rows if r["symbol"] == s),
            "octets_servis": sum(r["bytes"] for r in rows if r["symbol"] == s and r["http_status"] == 200),
            "secondes": round(sum(r["seconds"] for r in rows if r["symbol"] == s), 2),
        }
        for s in COMMITTEE_TICKERS
    }

    results["committee"] = {
        "plafond_mcp_octets": PAYLOAD_LIMIT_BYTES,
        "titres": list(COMMITTEE_TICKERS),
        "outils_par_titre": len(COMMITTEE_TOOLS),
        "appels_total": len(rows),
        "servis_200": len(served),
        "refus": len(refused),
        "octets_servis_total": sum(r["bytes"] for r in served),
        "octets_max_une_reponse": max((r["bytes"] for r in served), default=0),
        "reponses_au_dessus_du_plafond": [
            {"symbol": r["symbol"], "tool": r["tool"], "bytes": r["bytes"]}
            for r in rows
            if r["over_limit"]
        ],
        "secondes_sequentielles": round(sum(r["seconds"] for r in rows), 1),
        "par_outil": by_tool,
        "par_titre": per_symbol,
        "ohlcv_period_1y": {
            "detail": ohlcv_1y,
            "octets_total": sum(r["bytes"] for r in ohlcv_1y if r["http_status"] == 200),
            "octets_max": max((r["bytes"] for r in ohlcv_1y if r["http_status"] == 200), default=0),
            "au_dessus_du_plafond": sum(1 for r in ohlcv_1y if r["over_limit"]),
            "servis_200": sum(1 for r in ohlcv_1y if r["http_status"] == 200),
        },
        "detail": rows,
    }
    ohlcv_defaut = by_tool["ticker_ohlcv"]["octets_total"]
    ohlcv_court = results["committee"]["ohlcv_period_1y"]["octets_total"]
    results["committee"]["comite_aux_arguments_reels"] = {
        "note": (
            "Comité dont `ticker_ohlcv` est appelé avec la fenêtre que son "
            "propre refus recommande. C'est le seul comité qu'un agent puisse "
            "réellement lire : aux arguments par défaut, 8 réponses sur 10 ne "
            "sont pas servies."
        ),
        "octets_total": sum(r["bytes"] for r in served) - ohlcv_defaut + ohlcv_court,
        "octets_max_une_reponse": max(
            (r["bytes"] for r in served if r["tool"] != "ticker_ohlcv"),
            default=0,
        ),
        "octets_economises": ohlcv_defaut - ohlcv_court,
    }


def measure_batch() -> None:
    """Que pourrait batcher un outil multi-tickers — dérivé, sans réseau.

    Le lot 4 promet « un appel pour plusieurs titres ». Le plafond ne borne pas
    un endpoint mais une RÉPONSE : un outil qui rend dix titres rend dix fois
    le poids. On calcule donc, outil par outil, le nombre maximal de titres qui
    tient sous le plafond, au lieu de supposer que le batch est gratuit.
    """
    from app.mcp_server import PAYLOAD_LIMIT_BYTES

    if not JSON_OUT.exists():
        raise SystemExit("lancer `committee` d'abord : `batch` dérive de son détail")
    detail = json.loads(JSON_OUT.read_text(encoding="utf-8"))["committee"]["detail"]

    par_outil: dict[str, list[int]] = {}
    for row in detail:
        if row["http_status"] == 200:
            par_outil.setdefault(row["tool"], []).append(row["bytes"])

    lignes: list[dict[str, Any]] = []
    for tool, tailles in par_outil.items():
        pire = max(tailles)
        moyenne = sum(tailles) / len(tailles)
        lignes.append(
            {
                "outil": tool,
                "octets_max_un_titre": pire,
                "octets_moyen_un_titre": round(moyenne),
                # Pire cas : on ne dimensionne pas un plafond sur une moyenne.
                "titres_max_au_pire_cas": max(0, PAYLOAD_LIMIT_BYTES // pire),
                "titres_max_en_moyenne": max(0, int(PAYLOAD_LIMIT_BYTES // moyenne)),
            }
        )
    lignes.sort(key=lambda row: row["titres_max_au_pire_cas"])

    dix = [row for row in lignes if row["titres_max_au_pire_cas"] >= 10]
    jamais = [row for row in lignes if row["titres_max_au_pire_cas"] < 1]
    results["batch"] = {
        "plafond_mcp_octets": PAYLOAD_LIMIT_BYTES,
        "outils_mesures": len(lignes),
        "batchables_a_10_titres_au_pire_cas": [row["outil"] for row in dix],
        "nb_batchables_a_10": len(dix),
        "refuses_meme_a_UN_titre": [row["outil"] for row in jamais],
        "detail": lignes,
    }
    for row in lignes:
        _write(
            f"  {row['outil']:30s} max={row['octets_max_un_titre']:>9,d} o  "
            f"-> {row['titres_max_au_pire_cas']:>3d} titres au pire cas"
        )


# ------------------------------------------------------------------ var


def measure_var() -> None:
    """Séances disponibles par ligne du portefeuille, et intersection.

    Les seuils viennent du dépôt (`risk_metrics`, `risk`), jamais d'ici : une
    Phase 0 qui réinvente le seuil qu'elle doit vérifier ne vérifie rien.
    """
    import yfinance as yf

    from app.services.risk import MIN_SESSIONS_GARCH, MIN_SESSIONS_PORTFOLIO
    from app.services.risk_metrics import (
        MIN_SESSIONS_DISPERSION,
        MIN_SESSIONS_MEAN,
        MIN_SESSIONS_REGRESSION,
        MIN_SESSIONS_TAIL_99,
    )
    from app.services.ticker_mapping import resolve_quote_ticker

    base, headers = _api()
    with httpx.Client(timeout=TIMEOUT, headers=headers, follow_redirects=True) as client:
        r = client.get(base + "/api/v1/portfolio/summary")
        r.raise_for_status()
        summary = r.json()

    # `open_positions`, pas `positions` : c'est le nom servi par `/summary`.
    lines = [p for p in summary.get("open_positions", []) if p.get("weight") is not None]
    per_line: list[dict[str, Any]] = []
    sessions_by_line: dict[str, set[str]] = {}
    for pos in lines:
        ticker = pos["ticker"]
        quote_symbol = resolve_quote_ticker(ticker)
        hist = yf.Ticker(quote_symbol).history(period="max", interval="1d", auto_adjust=False)
        days = [d.date().isoformat() for d in hist.index] if len(hist) else []
        sessions_by_line[ticker] = set(days)
        per_line.append(
            {
                "ticker": ticker,
                "quote_symbol": quote_symbol,
                "isin": pos.get("isin"),
                "currency": pos.get("currency"),
                "weight": pos.get("weight"),
                "quantity": pos.get("quantity"),
                "seances_disponibles": len(days),
                "premiere_seance": days[0] if days else None,
                "derniere_seance": days[-1] if days else None,
            }
        )
        _write(f"  {ticker:10s} -> {quote_symbol:10s} {len(days):>6d} séances")

    # Deux lignes OUVERTES peuvent porter le MÊME titre : `AIXA` et `AIXA.DE`
    # partagent un ISIN. Une VaR sur les poids actuels les traiterait comme
    # deux actifs, donc avec une corrélation estimée au lieu de 1.
    par_isin: dict[str, list[str]] = {}
    for line in per_line:
        if line["isin"]:
            par_isin.setdefault(line["isin"], []).append(line["ticker"])
    doublons = {k: v for k, v in par_isin.items() if len(v) > 1}

    inter: set[str] | None = None
    for s in sessions_by_line.values():
        inter = s if inter is None else (inter & s)
    inter = inter or set()

    # Les trois VaR du lot 5 ne se déduisent pas du nombre de séances : la
    # paramétrique et la Monte Carlo passent par la MATRICE de covariance, qui
    # peut être singulière. On les calcule donc, au lieu de les déclarer
    # faisables. Deux jeux de poids : les lignes telles que `/summary` les
    # sert, puis les lignes FUSIONNÉES par ISIN.
    numerique = _var_numerics(per_line, sessions_by_line, sorted(inter))

    # Séances de l'historique du PORTEFEUILLE, pour chiffrer l'écart avec
    # l'historique long des lignes — c'est tout l'argument du lot 5.
    with httpx.Client(timeout=TIMEOUT, headers=headers, follow_redirects=True) as client:
        rh = client.get(base + "/api/v1/portfolio/history")
        hist_payload = rh.json() if rh.status_code == 200 else {}

    # Le doublon AIXA / AIXA.DE ne déplace pas la VaR (mesuré ci-dessus), mais
    # la CONCENTRATION est une autre grandeur : elle compte des lignes.
    servie = (summary.get("totals") or {}).get("concentration") or {}
    poids_fusionnes: dict[str, float] = {}
    for pos in lines:
        clef = pos.get("isin") or pos["ticker"]
        poids_fusionnes[clef] = poids_fusionnes.get(clef, 0.0) + pos["weight"]
    total = sum(poids_fusionnes.values()) or 1.0
    normalises = [w / total for w in poids_fusionnes.values()]
    hhi_fusionne = sum(w * w for w in normalises)
    concentration = {
        "servie": servie,
        "fusionnee_par_isin": {
            "lines": len(normalises),
            "hhi": hhi_fusionne,
            "effective_lines": 1.0 / hhi_fusionne if hhi_fusionne else None,
            "max_weight": max(normalises) if normalises else None,
        },
    }

    seuils = {
        "var_95_cvar_95": MIN_SESSIONS_DISPERSION,
        "var_99_cvar_99": MIN_SESSIONS_TAIL_99,
        "regression": MIN_SESSIONS_REGRESSION,
        "ratios_moyenne": MIN_SESSIONS_MEAN,
        "garch": MIN_SESSIONS_GARCH,
        "covariance_portefeuille": MIN_SESSIONS_PORTFOLIO,
    }
    results["var"] = {
        "lignes": per_line,
        "nb_lignes": len(per_line),
        "intersection_seances": len(inter),
        "intersection_premiere": min(inter) if inter else None,
        "intersection_derniere": max(inter) if inter else None,
        "ligne_la_plus_courte": min((line["seances_disponibles"] for line in per_line), default=0),
        "lignes_partageant_un_isin": doublons,
        "poids_cumule_des_doublons": {
            isin: round(
                sum(line["weight"] for line in per_line if line["ticker"] in tickers), 6
            )
            for isin, tickers in doublons.items()
        },
        "seuils_du_depot": seuils,
        "seuils_franchis_sur_intersection": {
            k: len(inter) >= v for k, v in seuils.items()
        },
        "historique_portefeuille": {
            "points": len(hist_payload.get("points") or []),
            "sessions": hist_payload.get("sessions"),
            "complete_points": hist_payload.get("complete_points"),
            "from": hist_payload.get("from"),
            "to": hist_payload.get("to"),
        },
        "concentration": concentration,
        "faisabilite_numerique": numerique,
    }


def _var_numerics(
    per_line: list[dict[str, Any]],
    sessions_by_line: dict[str, set[str]],
    inter: list[str],
) -> dict[str, Any]:
    """Calcule les trois VaR sur les poids actuels, et dit laquelle échoue.

    La VaR historique n'a besoin que d'une série de rendements de portefeuille.
    La paramétrique et la Monte Carlo ont besoin de la MATRICE de covariance —
    donc d'une matrice de rang plein pour la seconde (décomposition de
    Cholesky). Deux lignes portant le même titre produisent deux colonnes
    identiques, donc une matrice singulière : on le mesure au lieu de le
    supposer.
    """
    import numpy as np
    import yfinance as yf

    # Rendements alignés sur l'intersection, dans la devise de cotation : ce
    # bloc mesure la FAISABILITÉ numérique, pas un chiffre à servir. La
    # conversion de change est le chantier du lot, pas de la Phase 0.
    closes: dict[str, dict[str, float]] = {}
    for line in per_line:
        hist = yf.Ticker(line["quote_symbol"]).history(
            period="max", interval="1d", auto_adjust=False
        )
        closes[line["ticker"]] = {
            d.date().isoformat(): float(c)
            for d, c in zip(hist.index, hist["Close"], strict=False)
        }

    def matrix(tickers: list[str]) -> np.ndarray:
        cols = []
        for t in tickers:
            série = [closes[t][d] for d in inter]
            arr = np.asarray(série, dtype=float)
            cols.append(arr[1:] / arr[:-1] - 1.0)
        return np.column_stack(cols)

    def bloc(tickers: list[str], poids: list[float]) -> dict[str, Any]:
        w = np.asarray(poids, dtype=float)
        w = w / w.sum()
        R = matrix(tickers)
        rp = R @ w
        cov = np.cov(R, rowvar=False, ddof=1)
        cov = np.atleast_2d(cov)
        eig = np.linalg.eigvalsh(cov)
        rang = int(np.linalg.matrix_rank(cov))
        try:
            np.linalg.cholesky(cov)
            cholesky = True
            cholesky_err = None
        except np.linalg.LinAlgError as exc:
            cholesky = False
            cholesky_err = str(exc)
        # Historique : statistique d'ordre, comme `risk_metrics.historical_var`.
        ordonnes = np.sort(rp)
        k = max(1, int(np.floor(len(ordonnes) * 0.05)))
        var_hist = float(-ordonnes[k - 1] * 100)
        cvar_hist = float(-ordonnes[:k].mean() * 100)
        sigma = float(np.sqrt(w @ cov @ w))
        var_param = float(1.6448536269514722 * sigma * 100)
        if cholesky:
            rng = np.random.default_rng(20261025)
            L = np.linalg.cholesky(cov)
            sim = (rng.standard_normal((100_000, len(tickers))) @ L.T + R.mean(axis=0)) @ w
            var_mc = float(-np.quantile(sim, 0.05) * 100)
        else:
            var_mc = None
        return {
            "lignes": tickers,
            "poids_normalises": [round(float(x), 6) for x in w],
            "observations": int(R.shape[0]),
            "rang_covariance": rang,
            "rang_plein": rang == len(tickers),
            "valeur_propre_min": float(eig.min()),
            "cholesky_reussit": cholesky,
            "cholesky_erreur": cholesky_err,
            "correlation_max_hors_diagonale": float(
                np.max(np.corrcoef(R, rowvar=False) - np.eye(len(tickers)))
            ),
            "var_95_historique_pct": round(var_hist, 4),
            "cvar_95_historique_pct": round(cvar_hist, 4),
            "var_95_parametrique_pct": round(var_param, 4),
            "var_95_monte_carlo_pct": round(var_mc, 4) if var_mc is not None else None,
        }

    telles_quelles = bloc(
        [line["ticker"] for line in per_line], [line["weight"] for line in per_line]
    )

    # Fusion par ISIN : une ligne par titre, poids additionnés.
    fusion: dict[str, list[dict[str, Any]]] = {}
    for line in per_line:
        fusion.setdefault(line["isin"] or line["ticker"], []).append(line)
    repr_tickers = [grp[0]["ticker"] for grp in fusion.values()]
    repr_poids = [sum(line["weight"] for line in grp) for grp in fusion.values()]
    fusionnees = bloc(repr_tickers, repr_poids)

    return {
        "intersection_observations": len(inter) - 1,
        "lignes_telles_que_servies": telles_quelles,
        "lignes_fusionnees_par_isin": fusionnees,
    }


# ----------------------------------------------------------- identifiers


def measure_identifiers() -> None:
    """Quels identifiants la base porte réellement — condition des lots 2 et 3."""
    import asyncpg

    async def run() -> dict[str, Any]:
        url = os.environ["DATABASE_URL"]
        for prefix in ("postgresql+asyncpg://", "postgresql+psycopg://"):
            url = url.replace(prefix, "postgresql://")
        conn = await asyncpg.connect(url)
        try:
            cols = await conn.fetch(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' "
                "AND (lower(column_name) LIKE '%isin%' OR lower(column_name) = 'lei' "
                "     OR lower(column_name) LIKE '%cusip%' OR lower(column_name) LIKE '%figi%') "
                "ORDER BY table_name, column_name"
            )
            universe_cols = await conn.fetch(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema='public' AND table_name='universe' ORDER BY ordinal_position"
            )
            return {
                "colonnes_identifiantes": [
                    f"{c['table_name']}.{c['column_name']}" for c in cols
                ],
                "universe_colonnes": [c["column_name"] for c in universe_cols],
                "universe_total": await conn.fetchval("SELECT count(*) FROM universe"),
                "universe_vivants": await conn.fetchval(
                    "SELECT count(*) FROM universe WHERE delisted = false"
                ),
                "universe_symboles_distincts": await conn.fetchval(
                    "SELECT count(DISTINCT symbol) FROM universe"
                ),
                "universe_noms_non_nuls": await conn.fetchval(
                    "SELECT count(*) FROM universe WHERE name IS NOT NULL AND name <> ''"
                ),
                "transactions_isin_distincts": await conn.fetchval(
                    "SELECT count(DISTINCT isin) FROM transactions WHERE isin IS NOT NULL"
                ),
                "halal_status_lignes": await conn.fetchval("SELECT count(*) FROM halal_status"),
                "watchlist": [
                    r["symbol"] for r in await conn.fetch("SELECT symbol FROM watchlist ORDER BY symbol")
                ],
            }
        finally:
            await conn.close()

    out = asyncio.run(run())
    out["isin_sur_universe"] = any(
        c.startswith("universe.") for c in out["colonnes_identifiantes"]
    )
    results["identifiers"] = out
    _write(json.dumps(out, ensure_ascii=False, indent=2))


# ------------------------------------------------------------------ industry


def _normalise_label(label: str, drop_ampersand: bool = False) -> str:
    """Normalisation naïve — celle qu'on écrit d'instinct, pour la mesurer.

    Deux variantes, parce que le choix sur `&` déplace le résultat : le
    transformer en « and » ou le SUPPRIMER ne rapproche pas les mêmes libellés.
    """
    out = label.casefold().replace("-", " ")
    out = out.replace("&", " " if drop_ampersand else "and")
    return " ".join(out.split())


def _spelling_gaps(
    servis: set[str], yahoo: list[str], vides: list[str]
) -> dict[str, Any]:
    """Compare les libellés servis par `/profile` au vocabulaire du screener.

    Les comparer à la seule liste UTILISABLE ferait conclure « vocabulaires
    incompatibles ». Comparés AUSSI à la liste des industries déclarées mais
    vides, ils disent autre chose : c'est le même vocabulaire Yahoo, et la
    partie utilisable du screener exclut précisément les libellés que les
    fiches portent.
    """
    yahoo_set = set(yahoo)
    yahoo_norm = {_normalise_label(y): y for y in yahoo}
    vides_norm = {_normalise_label(v): v for v in vides}
    vides_norm_sans = {_normalise_label(v, True): v for v in vides}

    exact = sorted(s for s in servis if s in yahoo_set)
    reste = [s for s in servis if s not in yahoo_set]
    par_norm = sorted(s for s in reste if _normalise_label(s) in yahoo_norm)
    reste = [s for s in reste if _normalise_label(s) not in yahoo_norm]
    dans_vides = sorted(s for s in reste if _normalise_label(s) in vides_norm)
    reste = [s for s in reste if _normalise_label(s) not in vides_norm]
    dans_vides_sans_et = sorted(s for s in reste if _normalise_label(s, True) in vides_norm_sans)
    jamais = sorted(s for s in reste if _normalise_label(s, True) not in vides_norm_sans)

    return {
        "egalite_exacte_avec_les_utilisables": exact,
        "rapproches_apres_normalisation": {
            s: yahoo_norm[_normalise_label(s)] for s in par_norm
        },
        "retrouves_dans_les_industries_VIDES": {
            s: vides_norm[_normalise_label(s)] for s in dans_vides
        },
        "retrouves_dans_les_VIDES_seulement_en_supprimant_le_et": {
            s: vides_norm_sans[_normalise_label(s, True)] for s in dans_vides_sans_et
        },
        "introuvables_partout": jamais,
        "comptes": {
            "servis": len(servis),
            "exacts": len(exact),
            "apres_normalisation": len(par_norm),
            "dans_les_vides": len(dans_vides),
            "dans_les_vides_sans_et": len(dans_vides_sans_et),
            "introuvables": len(jamais),
        },
    }


def measure_industry() -> None:
    """Couverture du champ industrie, par TAXONOMIE SERVIE.

    Trois surfaces, trois vocabulaires possibles : `universe.industry`
    (FinanceDatabase), et `/profile` qui rend l'industrie de FMP ou celle de
    Yahoo selon la source qui a répondu. Le filtre sectoriel du lot 3 doit
    couvrir ce que l'API sert, pas ce qu'on suppose qu'elle sert.
    """
    import asyncpg

    base, headers = _api()

    async def db_part() -> dict[str, Any]:
        url = os.environ["DATABASE_URL"]
        for prefix in ("postgresql+asyncpg://", "postgresql+psycopg://"):
            url = url.replace(prefix, "postgresql://")
        conn = await asyncpg.connect(url)
        try:
            total = await conn.fetchval("SELECT count(*) FROM universe")
            renseigne = await conn.fetchval(
                "SELECT count(*) FROM universe WHERE industry IS NOT NULL AND industry <> ''"
            )
            industries = [
                r["industry"]
                for r in await conn.fetch(
                    "SELECT DISTINCT industry FROM universe "
                    "WHERE industry IS NOT NULL AND industry <> '' ORDER BY industry"
                )
            ]
            secteurs = [
                r["sector"]
                for r in await conn.fetch(
                    "SELECT DISTINCT sector FROM universe "
                    "WHERE sector IS NOT NULL AND sector <> '' ORDER BY sector"
                )
            ]
            return {
                "universe_total": total,
                "universe_industry_renseigne": renseigne,
                "universe_industry_taux": round(100 * renseigne / total, 2) if total else None,
                "universe_industries_distinctes": len(industries),
                "universe_industries": industries,
                "universe_secteurs": secteurs,
            }
        finally:
            await conn.close()

    out = asyncio.run(db_part())

    tracked = sorted(set(COMMITTEE_TICKERS) | {"VOXR", "NVO", "TMDX", "AIXA"})
    profils: list[dict[str, Any]] = []
    with httpx.Client(timeout=TIMEOUT, headers=headers, follow_redirects=True) as client:
        for symbol in tracked:
            try:
                r = client.get(base + f"/api/v1/ticker/{symbol}/profile")
                payload = r.json() if r.status_code == 200 else {}
            except Exception as exc:
                profils.append({"symbol": symbol, "error": f"{type(exc).__name__}: {exc}"})
                continue
            data = payload.get("data") or {}
            if isinstance(data, list):
                data = data[0] if data else {}
            profils.append(
                {
                    "symbol": symbol,
                    "http_status": r.status_code,
                    "source": payload.get("source"),
                    "industry": data.get("industry"),
                    "sector": data.get("sector"),
                    "isin": data.get("isin"),
                }
            )
            _write(
                f"  {symbol:8s} source={payload.get('source')!s:12s} "
                f"industry={data.get('industry')!r} isin={data.get('isin')!r}"
            )

    servis = [p for p in profils if p.get("http_status") == 200]
    out["profils"] = profils
    out["profil_industry_renseigne"] = sum(1 for p in servis if p.get("industry"))
    out["profil_isin_renseigne"] = sum(1 for p in servis if p.get("isin"))
    out["profil_servis"] = len(servis)
    out["profil_sources"] = dict(Counter(str(p.get("source")) for p in servis))
    out["profil_isin_par_source"] = {
        src: sum(1 for p in servis if str(p.get("source")) == src and p.get("isin"))
        for src in sorted({str(p.get("source")) for p in servis})
    }

    # --- Les vocabulaires d'industrie, comptés et confrontés
    with httpx.Client(timeout=TIMEOUT, headers=headers, follow_redirects=True) as client:
        go = client.get(base + "/api/v1/screener/global/options")
        global_opts = go.json() if go.status_code == 200 else {}

        # Le filtre du lot 3 doit mordre LÀ OÙ LA RECHERCHE COMMENCE. On
        # compte donc, industrie par industrie, ce que chaque screener rend.
        familles = {
            "banques": ["Banks", "Thrifts & Mortgage Finance", "Capital Markets", "Consumer Finance"],
            "assurances": ["Insurance"],
            "alcool_et_tabac": ["Beverages", "Tobacco"],
            "jeux_et_loisirs": ["Hotels, Restaurants & Leisure"],
            "armement": ["Aerospace & Defense"],
        }
        comptes_us: dict[str, int | None] = {}
        for industries in familles.values():
            for industry in industries:
                r = client.get(
                    base + "/api/v1/screener", params={"industry": industry, "limit": 1}
                )
                comptes_us[industry] = (r.json() or {}).get("total") if r.status_code == 200 else None

    declarees = list(global_opts.get("industries") or [])
    vides = list(global_opts.get("industries_declared_but_empty") or [])
    fd_industries = set(out["universe_industries"])
    servies = {p["industry"] for p in servis if p.get("industry")}

    out["vocabulaires"] = {
        "universe_financedatabase": {
            "libelles": len(fd_industries),
            "secteurs": len(out["universe_secteurs"]),
            "servi_par": ["/screener", "/peers", "items de l'univers"],
        },
        # Les deux listes sont DISJOINTES, et c'est le piège de lecture :
        # `industries` porte les libellés utilisables, `…_declared_but_empty`
        # d'autres libellés, orthographiés autrement. Soustraire les comptes
        # donnerait un nombre qui ne désigne rien.
        "screener_global_yahoo": {
            "libelles_utilisables": len(declarees),
            "libelles_declares_mais_vides": len(vides),
            "intersection_des_deux_listes": sorted(set(declarees) & set(vides)),
            "liste_utilisables": declarees,
            "liste_vides": vides,
            "regions": len(global_opts.get("regions") or []),
            "places": len(global_opts.get("exchanges") or []),
            "secteurs": len(global_opts.get("sectors") or []),
        },
        "profile_fmp_et_yahoo": {
            "libelles_observes": sorted(servies),
            "absents_de_universe_industry": sorted(servies - fd_industries),
            "presents_dans_universe_industry": sorted(servies & fd_industries),
        },
        "recouvrement_global_contre_financedatabase": {
            "communs": sorted(set(declarees) & fd_industries),
            "nb_communs": len(set(declarees) & fd_industries),
        },
        # Les libellés FMP et Yahoo sont PROCHES sans être égaux. Une
        # normalisation « minuscules, tirets, et » rapprocherait les uns et pas
        # les autres — le défaut mesuré sur `YAHOO_TO_GICS` (4 paires sur 11).
        "fmp_contre_yahoo_orthographes": _spelling_gaps(servies, declarees, vides),
    }
    out["filtrage_des_activites_interdites"] = {
        "familles": familles,
        "screener_us_lignes_par_industrie": comptes_us,
        "screener_global_industries_vides": [i for i in vides],
        "note": (
            "Deux screeners, deux réponses à la même question. Le compte par "
            "industrie dit lequel sait écarter, et lequel ne sait pas."
        ),
    }
    results["industry"] = out


# ------------------------------------------------------------------- write


def measure_write() -> None:
    """Le MCP est-il en lecture seule, et par quel mécanisme ?

    Point à trancher du lot 1 : les propositions de l'équipe doivent être
    ÉCRITES quelque part. On mesure donc ce qui existe, pas ce qu'on croit.
    """
    import inspect

    from app import mcp_server, mcp_tools_data, mcp_tools_ticker

    tools = asyncio.run(mcp_server.build_server().list_tools())
    sources = "\n".join(
        inspect.getsource(m) for m in (mcp_server, mcp_tools_ticker, mcp_tools_data)
    )
    results["write"] = {
        "outils_mcp_total": len(tools),
        "noms_en_double": len(tools) - len(({t.name for t in tools})),
        "relais_en_ecriture": {
            verbe: sources.count(f"relay_{verbe}")
            for verbe in ("get", "post", "put", "patch", "delete")
        },
        "outils_nommant_une_ecriture": sorted(
            t.name
            for t in tools
            if any(v in t.name for v in ("set_", "create", "update", "delete", "write", "add_"))
        ),
        "tables_non_reconstructibles": ["transactions"],
        "note": (
            "Un outil d'écriture n'existe pas : le dépôt documente que c'est "
            "l'ABSENCE d'outil MCP, et non un contrôle d'accès, qui empêche un "
            "modèle de poser un verdict (cf. `scripts/set_halal_status.py`)."
        ),
    }
    _write(json.dumps(results["write"], ensure_ascii=False, indent=2))


def measure_freshness() -> None:
    """Où les jeux des lots 1 à 3 se brancheront dans `/health`.

    La règle du dépôt veut que tout jeu reconstruit parte avec sa planification,
    son seuil d'âge dans `/health` et le watchdog qui le lit. On mesure donc le
    bloc existant : c'est le gabarit à remplir, pas une invention à faire.
    """
    base, headers = _api()
    with httpx.Client(timeout=TIMEOUT, headers=headers, follow_redirects=True) as client:
        r = client.get(base + "/api/v1/health")
        payload = r.json() if r.status_code == 200 else {}

    bloc = payload.get("freshness") or {}
    results["freshness"] = {
        "http_status": r.status_code,
        "jeux_suivis": len(bloc),
        "jeux": {
            nom: {
                "age_days": (v or {}).get("age_days"),
                "max_age_days": (v or {}).get("max_age_days"),
            }
            for nom, v in bloc.items()
        },
        "scheduler_runs_lu": "db" in payload,
        "note": (
            "Gabarit à remplir par chaque jeu neuf des lots 1 à 3 : un nom, un "
            "âge, un seuil. Les lots 2 et 3 ajoutent des sources rechargées "
            "(listes d'exclusion, table industrie), donc autant d'entrées ici."
        ),
    }
    _write(json.dumps(results["freshness"], ensure_ascii=False, indent=2))


# --------------------------------------------------------------- exclusion


def _download(url: str, dest: Path) -> dict[str, Any]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    with httpx.Client(timeout=httpx.Timeout(600.0, connect=20.0), follow_redirects=True) as c:
        with c.stream("GET", url, headers={"User-Agent": "finterminal-phase0/1.0"}) as r:
            status = r.status_code
            with dest.open("wb") as fh:
                for chunk in r.iter_bytes(1 << 20):
                    fh.write(chunk)
    return {
        "url": url,
        "http_status": status,
        "octets": dest.stat().st_size,
        "secondes": round(time.perf_counter() - t0, 1),
        "chemin": str(dest),
    }


def measure_exclusion(dl_dir: Path) -> None:
    """Taux de rapprochement des listes d'exclusion avec l'univers.

    Trois questions, dans cet ordre, parce que la réponse à la première
    conditionne les deux autres :
      1. le pivot AFSC porte-t-il bien ISIN et ticker, et combien de lignes ?
      2. que rapproche-t-on par IDENTIFIANT avec l'univers tel qu'il est ?
      3. que rapproche-t-on par NOM, et la chaîne GLEIF y change-t-elle quoi ?
    """
    import asyncpg
    import openpyxl

    out: dict[str, Any] = {"telechargements": {}}

    async def universe() -> tuple[dict[str, str], dict[str, list[str]]]:
        url = os.environ["DATABASE_URL"]
        for prefix in ("postgresql+asyncpg://", "postgresql+psycopg://"):
            url = url.replace(prefix, "postgresql://")
        conn = await asyncpg.connect(url)
        try:
            rows = await conn.fetch("SELECT symbol, name FROM universe")
        finally:
            await conn.close()
        by_symbol = {r["symbol"]: (r["name"] or "") for r in rows}
        by_name: dict[str, list[str]] = {}
        for r in rows:
            if r["name"]:
                by_name.setdefault(r["name"].strip().casefold(), []).append(r["symbol"])
        return by_symbol, by_name

    univ_by_symbol, univ_by_name = asyncio.run(universe())
    out["univers"] = {
        "lignes": len(univ_by_symbol),
        "noms_distincts_normalises": len(univ_by_name),
    }

    # --- 1. AFSC : le pivot
    spec = SOURCES["afsc"]
    meta = _download(spec["url"], dl_dir / "afsc" / "investigate-dataset.xlsx")
    out["telechargements"]["afsc"] = meta
    wb = openpyxl.load_workbook(meta["chemin"], read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows_iter = ws.iter_rows(values_only=True)
    header = [str(h).strip() if h is not None else "" for h in next(rows_iter)]
    idx = {h: i for i, h in enumerate(header)}
    # Un symbole de cotation peut être NUMÉRIQUE (codes de Tokyo, Hong Kong) :
    # openpyxl le rend en `int`, pas en `str`. Ne pas le convertir ferait
    # tomber la mesure sur exactement les lignes hors US qu'elle doit compter.
    def cell(row: tuple[Any, ...], column: str) -> str:
        value = row[idx[column]]
        return "" if value is None else str(value).strip()

    afsc: list[dict[str, Any]] = []
    for row in rows_iter:
        if not any(row):
            continue
        afsc.append(
            {
                "name": cell(row, "Company Standard Name"),
                "short": cell(row, "Company Short Name"),
                "ticker": cell(row, "Primary Symbol"),
                "isin": cell(row, "Primary ISIN"),
                "exchange": cell(row, "Primary Exchange Short"),
                "industry": cell(row, "Industry"),
                "shortlist": bool(row[idx["Divestment Shortlist"]]),
                "occupations": bool(row[idx["Occupations"]]),
                "prisons": bool(row[idx["Prisons"]]),
                "borders": bool(row[idx["Borders"]]),
            }
        )

    isins = {a["isin"] for a in afsc if a["isin"]}
    tickers = {a["ticker"] for a in afsc if a["ticker"]}
    sym_hits = {a["ticker"] for a in afsc if a["ticker"] and a["ticker"] in univ_by_symbol}
    name_hits = {
        a["name"] for a in afsc if a["name"] and a["name"].strip().casefold() in univ_by_name
    }
    out["afsc"] = {
        "colonnes": header,
        "lignes": len(afsc),
        "avec_isin": len(isins),
        "avec_ticker": len(tickers),
        "taux_isin_dans_le_fichier": round(100 * len(isins) / len(afsc), 2) if afsc else None,
        "shortlist": sum(1 for a in afsc if a["shortlist"]),
        "occupations": sum(1 for a in afsc if a["occupations"]),
        "prisons": sum(1 for a in afsc if a["prisons"]),
        "borders": sum(1 for a in afsc if a["borders"]),
        "places": dict(Counter(a["exchange"] for a in afsc).most_common(12)),
        "rapprochement_par_isin": {
            "possible": any(c.startswith("universe.") for c in results.get("identifiers", {}).get("colonnes_identifiantes", [])),
            "note": "l'univers ne porte pas d'ISIN : le taux n'est pas calculable, il est NUL par construction",
        },
        "rapprochement_par_ticker_exact": {
            "rapproches": len(sym_hits),
            "taux": round(100 * len(sym_hits) / len(tickers), 2) if tickers else None,
        },
        "rapprochement_par_nom_exact": {
            "rapproches": len(name_hits),
            "taux": round(100 * len(name_hits) / len(afsc), 2) if afsc else None,
        },
        "non_rapproches_exemples": [
            {"name": a["name"], "ticker": a["ticker"], "isin": a["isin"], "exchange": a["exchange"]}
            for a in afsc
            if a["ticker"] not in univ_by_symbol
        ][:25],
    }

    # --- 2. GLEIF : ce que la chaîne ISIN↔LEI permet
    meta = _download(SOURCES["gleif_isin_lei"]["url"], dl_dir / "gleif" / "isin-lei.zip")
    out["telechargements"]["gleif_isin_lei"] = meta
    with zipfile.ZipFile(meta["chemin"]) as zf:
        inner = zf.namelist()
        with zf.open(inner[0]) as fh:
            head = fh.read(4096).decode("utf-8", "replace").splitlines()[:3]
        with zf.open(inner[0]) as fh:
            lines = 0
            isin_to_lei: dict[str, str] = {}
            wanted = isins
            first = True
            for raw in io.TextIOWrapper(fh, encoding="utf-8", errors="replace"):
                if first:
                    first = False
                    continue
                lines += 1
                lei, _, isin = raw.partition(",")
                isin = isin.strip()
                if isin in wanted:
                    isin_to_lei[isin] = lei.strip()
    out["gleif"] = {
        "fichiers_dans_le_zip": inner,
        "entete_et_premieres_lignes": head,
        "lignes": lines,
        "afsc_isin_resolus_en_lei": len(isin_to_lei),
        "afsc_isin_taux_resolution": round(100 * len(isin_to_lei) / len(isins), 2) if isins else None,
        "note": (
            "Le fichier ne porte QUE (LEI, ISIN). Il ne contient aucun nom : "
            "rapprocher une liste à noms seuls exige en plus le fichier LEI "
            "(Golden Copy), qui n'est pas celui-ci."
        ),
    }

    # --- 3. Listes à noms seuls : noms d'ENTITÉS extraits, puis rapprochés
    noms: dict[str, Any] = {}
    for key in ("ofac_ns_cmic", "un_sc_consolidated", "eu_fsf", "uk_fcdo"):
        spec = SOURCES[key]
        ext = {"csv": "csv", "xml": "xml"}[spec["kind"]]
        meta = _download(spec["url"], dl_dir / key / f"{key}.{ext}")
        out["telechargements"][key] = meta
        bloc = _extract_names(key, Path(meta["chemin"]))
        bloc.update(_match_names(bloc.pop("noms_entites"), univ_by_name))
        noms[key] = bloc
        _write(f"  {key:20s} {bloc['entites']} entités -> {bloc['rapproches_exact']} exacts")
    out["listes_a_noms_seuls"] = noms

    # --- 3 bis. Les deux fonds publics : aucune liste structurée publiée
    pages: dict[str, Any] = {}
    for key, url in PAGES_HTML.items():
        meta = _download(url, dl_dir / key / f"{key}.html")
        out["telechargements"][key] = meta
        html = Path(meta["chemin"]).read_text(encoding="utf-8", errors="replace")
        pages[key] = _measure_html_page(html, univ_by_name)
        _write(
            f"  {key:20s} {pages[key]['candidats_societes']} candidats, "
            f"{pages[key]['rapprochement'].get('rapproches_exact')} exacts"
        )
    out["pages_html_sans_liste_structuree"] = pages

    # --- 4. OHCHR : la seule liste de la famille qui ne porte QUE des sociétés
    meta = _download(OHCHR_PDF_URL, dl_dir / "ohchr" / "a-hrc-63-20.pdf")
    out["telechargements"]["ohchr"] = meta
    out["ohchr"] = _measure_ohchr(Path(meta["chemin"]), univ_by_name, univ_by_symbol)
    _write(
        f"  ohchr {out['ohchr']['societes_extraites']} sociétés extraites, "
        f"{out['ohchr']['rapproches_exact']} rapprochées exactement"
    )

    results["exclusion"] = out


def _extract_names(key: str, path: Path) -> dict[str, Any]:
    """Extrait les noms d'ENTITÉS, en écartant les personnes physiques.

    Une liste de sanctions est d'abord une liste de personnes : les compter
    avec les sociétés gonflerait un dénominateur dont on sait d'avance qu'il
    ne peut rien rapprocher d'un univers d'actions cotées.
    """
    import csv

    from lxml import etree

    if key == "ofac_ns_cmic":
        with path.open(encoding="utf-8", errors="replace", newline="") as fh:
            rows = [r for r in csv.reader(fh) if len(r) >= 4]
        # Le fichier n'a PAS d'en-tête. Colonnes mesurées : 0 id, 1 nom,
        # 2 type, 3 programmes, 11 remarques.
        individus = [r for r in rows if r[2].strip() == "individual"]
        entites = [r for r in rows if r[2].strip() != "individual"]
        ns_cmic = [r for r in rows if "CMIC-EO13959" in r[3]]
        avec_isin = [r for r in ns_cmic if "ISIN" in (r[11] if len(r) > 11 else "")]
        return {
            "lignes": len(rows),
            "individus": len(individus),
            "entites": len(entites),
            "programmes": dict(Counter(r[3] for r in rows).most_common(12)),
            "ns_cmic_lignes": len(ns_cmic),
            "ns_cmic_avec_isin_dans_les_remarques": len(avec_isin),
            "noms_entites": [r[1].strip() for r in entites if r[1].strip()],
        }

    if key == "un_sc_consolidated":
        root = etree.parse(str(path)).getroot()
        individus = root.find("INDIVIDUALS")
        entites = root.find("ENTITIES")
        noms: list[str] = []
        for node in entites if entites is not None else []:
            first = node.findtext("FIRST_NAME")
            if first and first.strip():
                noms.append(first.strip())
        return {
            "lignes": None,
            "individus": len(individus) if individus is not None else 0,
            "entites": len(entites) if entites is not None else 0,
            "noms_entites": noms,
        }

    if key == "uk_fcdo":
        root = etree.parse(str(path)).getroot()
        # `<Designation>` porte `IndividualEntityShip` : Individual | Entity | Ship.
        individus = 0
        entites = 0
        noms = []
        for node in root.iter("Designation"):
            genre = (node.findtext("IndividualEntityShip") or "").strip()
            if genre == "Individual":
                individus += 1
                continue
            entites += 1
            nom = node.findtext("Names/Name/Name6") or node.findtext("Names/Name/Name1")
            if nom and nom.strip():
                noms.append(nom.strip())
        return {
            "lignes": None,
            "individus": individus,
            "entites": entites,
            "noms_entites": noms,
        }

    # EU FSF : `subjectType/@classificationCode` sépare personne et entreprise,
    # et les valeurs sont **`P` et `E`**, pas « person » et « enterprise ».
    # Première mesure fausse de ce bloc : le filtre écrit sur les mots longs ne
    # reconnaissait AUCUNE personne, donc les 4 490 personnes physiques
    # entraient dans le dénominateur des entités et écrasaient le taux de
    # rapprochement par trois.
    root = etree.parse(str(path)).getroot()
    ns = {"ns": etree.QName(root).namespace} if etree.QName(root).namespace else {}
    chemin = "ns:sanctionEntity" if ns else "sanctionEntity"
    individus = 0
    noms = []
    entites = 0
    for node in root.findall(chemin, ns):
        subject = node.find("ns:subjectType" if ns else "subjectType", ns)
        code = (subject.get("classificationCode") if subject is not None else "") or ""
        if code == "P":
            individus += 1
            continue
        entites += 1
        for alias in node.findall("ns:nameAlias" if ns else "nameAlias", ns):
            whole = alias.get("wholeName")
            if whole and whole.strip():
                noms.append(whole.strip())
                break
    return {
        "lignes": None,
        "individus": individus,
        "entites": entites,
        "noms_entites": noms,
    }


_LEGAL_SUFFIXES = (
    " inc", " inc.", " corp", " corp.", " corporation", " co", " co.", " company",
    " ltd", " ltd.", " limited", " plc", " llc", " lp", " nv", " n.v.", " sa",
    " s.a.", " ag", " se", " spa", " s.p.a.", " ab", " as", " a/s", " oyj",
    " bv", " b.v.", " gmbh", " kgaa", " holding", " holdings", " group",
)


def _clean_name(name: str) -> str:
    """Normalisation de nom de société : casse, ponctuation, forme juridique.

    Écrite ici plutôt qu'importée de `cleanco` pour que la Phase 0 mesure sur
    une règle LISIBLE : le choix d'une librairie est l'arbitrage du lot 2, pas
    de la mesure qui doit le nourrir.
    """
    out = name.casefold()
    for ch in ",.;:'\"()[]/&-":
        out = out.replace(ch, " " if ch in "/-&" else "")
    out = " ".join(out.split())
    changed = True
    while changed:
        changed = False
        for suffix in _LEGAL_SUFFIXES:
            token = suffix.strip().replace(".", "")
            if out.endswith(" " + token):
                out = out[: -len(token) - 1].strip()
                changed = True
    return out


def _match_names(noms: list[str], univ_by_name: dict[str, list[str]]) -> dict[str, Any]:
    """Rapproche une liste de noms de l'univers : exact, nettoyé, approché.

    Les trois taux sont servis côte à côte parce qu'ils ne mesurent pas la
    même chose : le troisième PROPOSE des candidats, il n'en valide aucun.
    """
    from rapidfuzz import fuzz, process

    univ_clean: dict[str, list[str]] = {}
    for nom, symbols in univ_by_name.items():
        univ_clean.setdefault(_clean_name(nom), []).extend(symbols)

    exact = [n for n in noms if n.strip().casefold() in univ_by_name]
    reste = [n for n in noms if n.strip().casefold() not in univ_by_name]
    nettoye = [n for n in reste if _clean_name(n) in univ_clean]
    reste = [n for n in reste if _clean_name(n) not in univ_clean]

    # Approché : plafonné à 200 noms, et TROIS scoreurs comparés plutôt qu'un
    # seul choisi d'avance. `WRatio` porte une composante de sous-chaîne qui
    # rend 90 dès qu'un nom COURT de l'univers est contenu dans le nom long de
    # la liste — « Agrifood Marketing Ltd. » contre « d m ». Un candidat de
    # cette qualité ne fait pas gagner du temps à un humain, il lui en coûte.
    choix = list(univ_clean)
    echantillon = reste[:200]
    scoreurs = {
        "WRatio": fuzz.WRatio,
        "token_sort_ratio": fuzz.token_sort_ratio,
        "ratio": fuzz.ratio,
    }
    approche: dict[str, Any] = {}
    for label, scorer in scoreurs.items():
        candidats: list[dict[str, Any]] = []
        for nom in echantillon:
            cle = _clean_name(nom)
            hit = process.extractOne(cle, choix, scorer=scorer, score_cutoff=90)
            if hit:
                candidats.append(
                    {"liste": nom, "univers": hit[0], "score": round(hit[1], 1)}
                )
        # Garde de longueur : un candidat dont le nom retenu est beaucoup plus
        # court que l'interrogation est une sous-chaîne, pas un homonyme.
        garde = [
            c
            for c in candidats
            if len(c["univers"]) >= 0.6 * len(_clean_name(c["liste"]))
        ]
        approche[label] = {
            "candidats_score_90": len(candidats),
            "candidats_apres_garde_de_longueur": len(garde),
            "exemples": candidats[:8],
            "exemples_apres_garde": garde[:8],
        }
    return {
        "noms_a_rapprocher": len(noms),
        "rapproches_exact": len(exact),
        "rapproches_apres_nettoyage": len(nettoye),
        "taux_exact_pct": round(100 * len(exact) / len(noms), 2) if noms else None,
        "taux_apres_nettoyage_pct": (
            round(100 * (len(exact) + len(nettoye)) / len(noms), 2) if noms else None
        ),
        "approche_echantillon": len(echantillon),
        "approche_par_scoreur": approche,
    }


def _measure_html_page(html: str, univ_by_name: dict[str, list[str]]) -> dict[str, Any]:
    """Une page HTML porte-t-elle une liste de sociétés exploitable ?

    Mesure l'extractibilité par la structure la plus probable — cellules de
    tableau et éléments de liste — sans écrire le scraper : le but est de dire
    si le lot 2 peut s'y adosser, et à quel prix.
    """
    import re

    tableaux = len(re.findall(r"<table\b", html, re.I))
    cellules = re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", html, re.I | re.S)
    items = re.findall(r"<li\b[^>]*>(.*?)</li>", html, re.I | re.S)

    def texte(fragment: str) -> str:
        return " ".join(re.sub(r"<[^>]+>", " ", fragment).split())

    brut = [texte(c) for c in cellules] + [texte(i) for i in items]
    # Un candidat « société » : 3 à 90 caractères, au moins une majuscule, pas
    # une phrase. Règle volontairement grossière — elle sert à chiffrer.
    candidats = [
        c
        for c in brut
        if 3 <= len(c) <= 90 and any(ch.isupper() for ch in c) and c.count(" ") <= 8
    ]
    uniques = sorted(set(candidats))
    return {
        "octets_html": len(html),
        "tableaux": tableaux,
        "cellules": len(cellules),
        "items_de_liste": len(items),
        "candidats_societes": len(uniques),
        "exemples": uniques[:12],
        "rapprochement": _match_names(uniques, univ_by_name) if uniques else {},
        "note": (
            "Aucun fichier structuré publié : le lot 2 devrait SCRAPER, donc "
            "porter une source fragile à côté de sources qui servent un fichier."
        ),
    }


OHCHR_PDF_URL = (
    "https://www.ohchr.org/sites/default/files/documents/hrbodies/hrcouncil/"
    "sessions-regular/session63/advance-versions/a-hrc-63-20-aev.pdf"
)


def _measure_ohchr(
    path: Path, univ_by_name: dict[str, list[str]], univ_by_symbol: dict[str, str]
) -> dict[str, Any]:
    """Le PDF OHCHR est-il extractible, et que rapproche-t-il ?

    C'est la liste la plus utile de la famille — elle ne porte QUE des
    sociétés — et la seule sans format structuré. On mesure donc le coût réel
    de l'extraction au lieu de supposer qu'un extracteur marchera.
    """
    import re

    from pypdf import PdfReader

    reader = PdfReader(str(path))
    pages = [p.extract_text() or "" for p in reader.pages]
    texte = "\n".join(pages)
    lignes = [line.strip() for line in texte.splitlines() if line.strip()]

    # PREMIER PIÈGE, et il produit un faux positif silencieux : le rapport
    # numérote ses PARAGRAPHES (« 18. OHCHR continued… »). Un motif
    # « numéro + point » en extrait 48 et les compte comme des sociétés. Les
    # lignes du tableau de l'annexe I n'ont PAS de point après le numéro.
    faux_positifs = len(
        [line for line in lignes if re.match(r"^\d{1,3}\.\s+[A-Z]", line)]
    )

    # SECOND PIÈGE : une ligne sur cinq DÉBORDE sur la suivante (« 9 Airbnb
    # Inc. (e) United States of » / « America … »). Un motif par ligne en
    # rend 166 sur 214 et ne le dit pas. On accumule donc jusqu'au mot-clé
    # d'implication, qui ferme la ligne du tableau.
    fin = r"(Causation|Contribution|Direct\s+linkage)"
    motif = re.compile(
        r"^(\d{1,3})\s+(.+?)\s+((?:\([a-i]\)(?:,\s*)?)+)\s+(.+?)\s+" + fin + r"\s*$"
    )
    une_ligne = sum(1 for line in lignes if motif.match(line))

    societes: dict[int, dict[str, str]] = {}
    tampon = ""
    for line in lignes:
        debut = re.match(r"^\d{1,3}\s+\S", line)
        if debut and not re.search(fin + r"\s*$", tampon or "x"):
            tampon = line
        elif tampon:
            tampon = f"{tampon} {line}"
        else:
            continue
        m = motif.match(" ".join(tampon.split()))
        if m:
            numero = int(m.group(1))
            if 1 <= numero <= 300:
                societes.setdefault(
                    numero,
                    {
                        "nom": m.group(2).strip(),
                        "activites": m.group(3).strip(),
                        "etat": m.group(4).strip(),
                        "implication": " ".join(m.group(5).split()),
                    },
                )
            tampon = ""

    noms = [s["nom"] for s in societes.values()]
    rapproche = _match_names(noms, univ_by_name) if noms else {}
    return {
        "octets": path.stat().st_size,
        "pages": len(reader.pages),
        "caracteres_extraits": len(texte),
        "pages_sans_texte": sum(1 for p in pages if not p.strip()),
        "paragraphes_numerotes_pris_pour_des_societes": faux_positifs,
        "societes_sur_UNE_ligne": une_ligne,
        "societes_extraites": len(societes),
        "numeros_manquants_entre_1_et_214": [
            n for n in range(1, 215) if n not in societes
        ],
        "etats_de_siege": dict(Counter(s["etat"] for s in societes.values()).most_common(15)),
        "types_implication": dict(Counter(s["implication"] for s in societes.values())),
        "rapproches_exact": rapproche.get("rapproches_exact"),
        "rapprochement": rapproche,
        "exemples_extraits": list(societes.values())[:8],
        "note_extraction": (
            "212 sur 214 : les deux manquants sont des lignes dont le libellé "
            "d'activité sort de la classe (a)-(i) mesurée. L'extracteur du lot 2 "
            "doit donc être VÉRIFIÉ sur le compte annoncé par le rapport, jamais "
            "sur le nombre de lignes qu'il réussit à lire."
        ),
    }


# ------------------------------------------------------------------- main

MEASURES = {
    "committee": measure_committee,
    "batch": measure_batch,
    "var": measure_var,
    "identifiers": measure_identifiers,
    "industry": measure_industry,
    "write": measure_write,
    "freshness": measure_freshness,
}
DEFAULT = (
    "identifiers",
    "write",
    "freshness",
    "var",
    "industry",
    "committee",
    "batch",
)


def main(argv: list[str]) -> int:
    dl_dir = Path(os.environ.get("PHASE0_DL_DIR", ROOT.parent / "_phase0_dl"))
    asked = [a for a in argv[1:] if not a.startswith("-")] or list(DEFAULT)
    JSON_OUT.parent.mkdir(parents=True, exist_ok=True)

    for name in asked:
        _write(f"\n=== {name} ===")
        if name == "exclusion":
            measure_exclusion(dl_dir)
        elif name in MEASURES:
            MEASURES[name]()
        else:
            raise SystemExit(f"mesure inconnue : {name} (connues : {', '.join(MEASURES)}, exclusion)")

    # La fusion se fait à l'ÉCRITURE, pas au démarrage : deux sous-mesures
    # lancées en parallèle chargeaient toutes deux l'état d'avant, et la
    # seconde à finir écrasait le bloc de la première. Le défaut ne se voit pas
    # dans la sortie des deux commandes — chacune annonce avoir écrit.
    fusion: dict[str, Any] = {}
    if JSON_OUT.exists():
        fusion.update(json.loads(JSON_OUT.read_text(encoding="utf-8")))
    fusion.update(results)
    fusion["as_of"] = date.today().isoformat()
    fusion["mesures_presentes"] = sorted(
        k for k in fusion if k not in ("as_of", "mesures_presentes")
    )
    JSON_OUT.write_text(
        json.dumps(fusion, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    _write(f"\nÉcrit : {JSON_OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
