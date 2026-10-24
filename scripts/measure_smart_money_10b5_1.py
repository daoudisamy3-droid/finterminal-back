"""Phase 0 du lot « plans de cession 10b5-1 » — les sept sondes, rejouables.

    python -m scripts.measure_smart_money_10b5_1 ordre        --out <f> [--json <f>]
    python -m scripts.measure_smart_money_10b5_1 form4        --out <f> [--json <f>]
    python -m scripts.measure_smart_money_10b5_1 attribution  --out <f> --from-json <f>
    python -m scripts.measure_smart_money_10b5_1 impact       --out <f> [--json <f>]
    python -m scripts.measure_smart_money_10b5_1 verdicts     --out <f> --from-json <f>
    python -m scripts.measure_smart_money_10b5_1 forms35      --out <f> [--json <f>]
    python -m scripts.measure_smart_money_10b5_1 yahoo        --out <f> [--json <f>]
    python -m scripts.measure_smart_money_10b5_1 all          --out <f> [--json <f>]

**LECTURE SEULE.** Aucune écriture hors `--out` et `--json`. Aucun fichier de
`app/` ni de `tests/` n'est touché. Sources interrogées : SEC EDGAR via
edgartools (`EDGAR_IDENTITY` requise) et Yahoo via `yfinance`, sans clé.

**La sortie va dans un FICHIER, jamais sur la sortie standard** : la console de
ce poste est en cp1252 et un `print()` accentué y lève `UnicodeEncodeError`.

Deux sous-mesures sont **rejouables sans réseau** — `attribution` et
`verdicts` — parce qu'elles relisent le dump JSON de `form4` et d'`impact`.
C'est ce qui permet de refaire l'arbitrage du verdict sans retélécharger 276
dépôts.

Les mesures rejouées sont celles de `docs/phase0/smart-money-10b5-1.md`.

Ce qu'il faut savoir avant de relire ces chiffres
--------------------------------------------------
**Une fenêtre GLISSANTE ne se rejoue pas à l'identique.** Les sondes
`form4`, `impact` et `forms35` sélectionnent les dépôts des N derniers jours :
les rejouer un autre jour rend d'autres comptes. Les sous-mesures sont
indépendantes — verser la neuve, laisser les autres telles qu'elles ont été
mesurées et servies.

**`max_filings` tronque, et le dit.** Sur les émetteurs très déposants (CRWD
138, DDOG 91, MSFT 76 sur 180 j), le cap de 40 ne lit que les plus récents :
les comptes par émetteur sont donc des PLANCHERS, jamais des totaux. Le biais
joue vers le sous-comptage.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from collections import Counter
from datetime import date, timedelta

MESURES = ("ordre", "form4", "attribution", "impact", "verdicts", "forms35", "yahoo")

# Panel de base : 8 émetteurs US à activité d'initiés contrastée. EOG et MPWR
# sont au portefeuille ; MSFT et NVDA sont de très grosses capitalisations très
# déposantes ; CRWD, PLTR et DDOG ont un profil de ventes programmées lourdes ;
# OXY est le contre-exemple à ACHATS open-market.
PANEL = ["EOG", "MPWR", "CRWD", "MSFT", "NVDA", "PLTR", "DDOG", "OXY"]

# Panel élargi pour l'impact sur le verdict : il faut couvrir les émetteurs qui
# sortent DISTRIBUTION aujourd'hui, sinon la mesure ne peut pas voir un verdict
# changer. TWLO, SNOW, ROKU et NET sont ceux que la calibration de 2026-09 cite
# nommément comme le profil « vente anormale ».
PANEL_IMPACT = PANEL + ["TWLO", "SNOW", "ROKU", "NET", "AAPL", "GOOGL", "META", "AMZN"]

PANEL_YAHOO_US = ["EOG", "MPWR", "CRWD"]
PANEL_YAHOO_HORS_US = ["AIXA.DE", "RIO.L", "NVO", "6525.T", "VOXR.DE", "MC.PA", "SAP.DE"]

MAX_FILINGS = 40
MAX_READ_FORMS_35 = 15


# ---------------------------------------------------------------------------
# Outillage
# ---------------------------------------------------------------------------


class Trace:
    """Accumule le rapport texte ; rien ne part sur la sortie standard."""

    def __init__(self) -> None:
        self.lines: list[str] = []

    def __call__(self, *parts: object) -> None:
        self.lines.append(" ".join(str(p) for p in parts))

    def write(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(self.lines) + "\n")


def _iso(d: object) -> str | None:
    if d is None:
        return None
    if hasattr(d, "isoformat"):
        try:
            return d.isoformat()[:10]  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            return str(d)[:10]
    return str(d)[:10] or None


def _stats(t: Trace, name: str, values: list[float]) -> None:
    if not values:
        t(f"  {name}: aucune valeur")
        return
    s = sorted(values)
    t(
        f"  {name}: n={len(s)} min={s[0]:.6f} med={statistics.median(s):.6f} "
        f"p90={s[int(len(s) * 0.9)]:.6f} max={s[-1]:.6f} SOMME={sum(s):.4f}"
    )


def _require_identity() -> None:
    if not os.environ.get("EDGAR_IDENTITY"):
        raise SystemExit(
            "EDGAR_IDENTITY absente. edgartools ouvre sinon un prompt interactif "
            "qui bloque en headless (cf. doctrine EDGAR du dépôt)."
        )


# ---------------------------------------------------------------------------
# M1 — ordre : `EntityFilings` sait-il trier ?
# ---------------------------------------------------------------------------


def mesure_ordre(t: Trace) -> dict:
    """Le code appelait `filings.sort_by(...)` dans un try/except muet.

    Cette sonde répond à deux questions distinctes : la méthode existe-t-elle
    (non), et l'ordre natif compense-t-il (oui, aujourd'hui). La seconde ne
    rachète pas la première : un ordre natif n'est pas une garantie.
    """
    _require_identity()
    from edgar import Company

    t("M1 — ORDRE DES DÉPÔTS")
    t("")
    out: dict = {}
    cutoff = (date.today() - timedelta(days=180)).isoformat()
    company = Company("CRWD")
    filings = company.get_filings(form="4", filing_date=f"{cutoff}:")

    out["type"] = type(filings).__name__
    out["has_sort_by"] = hasattr(filings, "sort_by")
    out["sort_methods"] = [m for m in dir(filings) if "sort" in m.lower()]
    out["total"] = len(filings)

    dates = [_iso(getattr(f, "filing_date", None)) for f in list(filings)]
    dates = [d for d in dates if d]
    descending = all(dates[i] >= dates[i + 1] for i in range(len(dates) - 1))
    out["native_order_descending"] = descending
    out["first"], out["last"] = (dates[0], dates[-1]) if dates else (None, None)

    t(f"  type de la collection      : {out['type']}")
    t(f"  expose `sort_by`           : {out['has_sort_by']}")
    t(f"  méthodes contenant 'sort'  : {out['sort_methods'] or 'AUCUNE'}")
    t(f"  dépôts dans la fenêtre     : {out['total']}")
    t(f"  ordre natif DÉCROISSANT    : {out['native_order_descending']}")
    t(f"  première / dernière date   : {out['first']} … {out['last']}")
    t("")
    t("  LECTURE : l'appel `sort_by` levait `AttributeError` à CHAQUE requête,")
    t("  avalé en `logger.debug`. Le cap gardait les dépôts récents par la")
    t("  seule grâce de l'ordre natif — par chance, pas par garantie.")
    return out


# ---------------------------------------------------------------------------
# M2 — form4 : la case `<aff10b5One>` est-elle renseignée ?
# ---------------------------------------------------------------------------


def _lire_form4(symbol: str, window_days: int) -> dict:
    from edgar import Company
    from edgar.ownership.core import detect_10b5_1_plan

    out: dict = {"symbol": symbol, "filings": [], "error": None, "total_in_window": 0}
    cutoff = (date.today() - timedelta(days=window_days)).isoformat()
    try:
        company = Company(symbol)
        filings = company.get_filings(form="4", filing_date=f"{cutoff}:")
        out["total_in_window"] = len(filings)
        filings_list = list(filings)[:MAX_FILINGS]
    except Exception as e:  # noqa: BLE001
        out["error"] = f"{type(e).__name__}: {e}"
        return out

    for filing in filings_list:
        rec: dict = {"accession": getattr(filing, "accession_no", None)}
        try:
            t0 = time.perf_counter()
            form4 = filing.obj()
            rec["parse_seconds"] = round(time.perf_counter() - t0, 4)
            if form4 is None:
                rec["error"] = "obj() is None"
                out["filings"].append(rec)
                continue

            # Le drapeau, chronométré SEUL : c'est le surcoût réel du lot.
            t1 = time.perf_counter()
            aff = getattr(form4, "aff10b5_one", None)
            rec["flag_seconds"] = round(time.perf_counter() - t1, 6)
            rec["aff10b5_one"] = aff

            fn = getattr(form4, "footnotes", None)
            fn_text = getattr(fn, "text", "") if fn is not None else ""
            rec["has_footnotes"] = bool(fn_text and fn_text.strip())
            rec["footnote_scan"] = detect_10b5_1_plan(fn_text)

            mt = getattr(form4, "market_trades", None)
            n, codes = 0, []
            if mt is not None:
                try:
                    if not mt.empty:
                        n = int(len(mt))
                        if "Code" in mt.columns:
                            codes = [str(c) for c in mt["Code"].tolist()]
                except Exception:  # noqa: BLE001
                    pass
            rec["n_market_trades"] = n
            rec["market_codes"] = codes
            rec["insider"] = getattr(form4, "insider_name", None)
        except Exception as e:  # noqa: BLE001
            rec["error"] = f"{type(e).__name__}: {e}"
        out["filings"].append(rec)
        time.sleep(0.15)  # courtoisie SEC
    return out


def mesure_form4(t: Trace, window_days: int = 180) -> dict:
    _require_identity()
    t("M2 — LA CASE `<aff10b5One>` DU FORM 4")
    t("")
    results = [_lire_form4(s, window_days) for s in PANEL]
    out = {"window_days": window_days, "max_filings": MAX_FILINGS, "results": results}

    t(
        f"  {'sym':7s} {'fen.':>5s} {'lus':>4s} {'err':>3s} | "
        f"{'True':>5s} {'False':>5s} {'None':>5s} | {'open-mkt':>8s} "
        f"{'omT':>4s} {'omF':>4s} {'omN':>4s}"
    )
    T = Counter()
    flag_t: list[float] = []
    parse_t: list[float] = []
    desaccords = []
    for r in results:
        fl = r["filings"]
        at = sum(1 for f in fl if f.get("aff10b5_one") is True)
        af = sum(1 for f in fl if f.get("aff10b5_one") is False)
        an = sum(1 for f in fl if "aff10b5_one" in f and f.get("aff10b5_one") is None)
        er = sum(1 for f in fl if f.get("error"))
        om = [f for f in fl if (f.get("n_market_trades") or 0) > 0]
        omt = sum(1 for f in om if f.get("aff10b5_one") is True)
        omf = sum(1 for f in om if f.get("aff10b5_one") is False)
        omn = sum(1 for f in om if f.get("aff10b5_one") is None)
        t(
            f"  {r['symbol']:7s} {r['total_in_window']:5d} {len(fl):4d} {er:3d} | "
            f"{at:5d} {af:5d} {an:5d} | {len(om):8d} {omt:4d} {omf:4d} {omn:4d}"
        )
        T.update(
            n=len(fl), at=at, af=af, an=an, err=er,
            om=len(om), omt=omt, omf=omf, omn=omn,
        )
        for f in fl:
            if f.get("flag_seconds") is not None:
                flag_t.append(f["flag_seconds"])
            if f.get("parse_seconds") is not None:
                parse_t.append(f["parse_seconds"])
            aff, fs = f.get("aff10b5_one"), f.get("footnote_scan")
            if aff is not None and fs is not None and aff != fs:
                desaccords.append((r["symbol"], f.get("accession"), aff, fs))

    base = T["n"] - T["err"]
    renseignee = T["at"] + T["af"]
    t("")
    t(f"  dépôts lus : {T['n']}  erreurs : {T['err']}")
    t(
        f"  case RENSEIGNÉE : {renseignee}/{base} = "
        f"{renseignee / max(1, base) * 100:.2f}%  (True {T['at']} / False {T['af']})"
    )
    t(
        f"  sur le PÉRIMÈTRE DU SIGNAL (dépôts à transactions open-market) : "
        f"{T['omt'] + T['omf']}/{T['om']} = "
        f"{(T['omt'] + T['omf']) / max(1, T['om']) * 100:.2f}%"
    )
    t("")
    _stats(t, "lecture du drapeau (surcoût du lot)", flag_t)
    _stats(t, "filing.obj() — DÉJÀ payé par le signal", parse_t)
    t("")
    t(f"  DÉSACCORD case officielle vs scan des footnotes : {len(desaccords)}")
    for d in desaccords[:5]:
        t(f"    {d}")
    t("  LECTURE : le scan de footnotes SOUS-détecte (case=True, scan=False).")
    t("  La case officielle prime, et edgartools la fait primer aussi.")
    out["totaux"] = dict(T)
    out["desaccords"] = desaccords
    return out


# ---------------------------------------------------------------------------
# M3 — attribution : document ou transaction ? (REJOUABLE SANS RÉSEAU)
# ---------------------------------------------------------------------------


def mesure_attribution(t: Trace, dump: dict) -> dict:
    """La case est au niveau du DOCUMENT. Combien de transactions hérite-t-elle ?

    C'est la mesure qui autorise — ou non — à recopier le drapeau sur chaque
    transaction du dépôt.
    """
    t("M3 — NIVEAU D'ATTRIBUTION DU DRAPEAU  (rejouable sans réseau)")
    t("")
    mono = multi = multi_true = mixed = 0
    dist: Counter = Counter()
    codes_true: Counter = Counter()
    for r in dump["results"]:
        for f in r["filings"]:
            n = f.get("n_market_trades") or 0
            if n == 0:
                continue
            aff = f.get("aff10b5_one")
            cs = set(f.get("market_codes") or [])
            dist[n] += 1
            if n == 1:
                mono += 1
            else:
                multi += 1
                if aff is True:
                    multi_true += 1
            if len(cs) > 1:
                mixed += 1
            if aff is True:
                for c in cs:
                    codes_true[c] += 1
    tot = mono + multi
    t(f"  dépôts à transactions open-market : {tot}")
    t(f"    UNE seule transaction  : {mono} ({mono / max(1, tot) * 100:.1f}%)")
    t(
        f"    PLUSIEURS              : {multi} ({multi / max(1, tot) * 100:.1f}%)"
        f"  dont case=True : {multi_true}"
    )
    t(f"    codes MÉLANGÉS (P et S dans le même dépôt) : {mixed}")
    t("")
    t(f"  codes présents quand la case est True : {dict(codes_true)}")
    t("")
    t("  LECTURE, et c'est ce qui rend la recopie légitime :")
    t("  — aucun dépôt ne mélange achats et ventes, donc la case n'a jamais à")
    t("    arbitrer entre une vente programmée et un achat dans le même dépôt ;")
    t("  — quand elle est cochée, le code est TOUJOURS `S` : le drapeau ne")
    t("    tombe jamais sur un achat.")
    t("  Le champ servi s'appelle quand même `filing_10b5_1_plan` : la case est")
    t("  connue au niveau du DÉPÔT, et un nom servi est une affirmation.")
    return {
        "mono": mono, "multi": multi, "multi_true": multi_true,
        "mixed": mixed, "distribution": dict(dist), "codes_when_true": dict(codes_true),
    }


# ---------------------------------------------------------------------------
# M4 — impact : dump des transactions AVEC le drapeau
# ---------------------------------------------------------------------------


def mesure_impact(t: Trace, window_days: int = 180) -> dict:
    _require_identity()
    from edgar import Company

    from app.services.edgar_smart_money import extract_market_transactions

    t("M4 — PART PROGRAMMÉE DES CESSIONS")
    t("")
    results = []
    cutoff = (date.today() - timedelta(days=window_days)).isoformat()
    for symbol in PANEL_IMPACT:
        rec: dict = {"symbol": symbol, "transactions": [], "error": None}
        try:
            company = Company(symbol)
            filings = company.get_filings(form="4", filing_date=f"{cutoff}:")
            rec["total_in_window"] = len(filings)
            filings_list = list(filings)[:MAX_FILINGS]
        except Exception as e:  # noqa: BLE001
            rec["error"] = f"{type(e).__name__}: {e}"
            results.append(rec)
            continue
        rec["filings_count"] = len(filings_list)
        failed = 0
        for filing in filings_list:
            try:
                form4 = filing.obj()
                if form4 is None:
                    failed += 1
                    continue
                insider = getattr(form4, "insider_name", None) or None
                rec["transactions"].extend(
                    extract_market_transactions(form4, insider)
                )
            except Exception:  # noqa: BLE001
                failed += 1
            time.sleep(0.12)
        rec["filings_failed"] = failed
        results.append(rec)

    out = {"window_days": window_days, "results": results}
    t(
        f"  {'sym':7s} {'ventes':>6s} {'progr':>6s} {'%tx':>6s} | "
        f"{'valeur ventes':>16s} {'dont programmée':>16s} {'%val':>6s} | achats progr"
    )
    ts = tp = 0
    vs = vp = 0.0
    for r in results:
        txs = r["transactions"]
        sales = [x for x in txs if x["type"] == "sale"]
        prog = [x for x in sales if x.get("filing_10b5_1_plan") is True]
        buys = [x for x in txs if x["type"] == "purchase"]
        bprog = [x for x in buys if x.get("filing_10b5_1_plan") is True]
        v_s = sum(x["value"] for x in sales if x["value"] is not None)
        v_p = sum(x["value"] for x in prog if x["value"] is not None)
        t(
            f"  {r['symbol']:7s} {len(sales):6d} {len(prog):6d} "
            f"{len(prog) / len(sales) * 100 if sales else 0:5.1f}% | "
            f"{v_s:16,.0f} {v_p:16,.0f} {v_p / v_s * 100 if v_s else 0:5.1f}% | "
            f"{len(bprog)}/{len(buys)}"
        )
        ts += len(sales)
        tp += len(prog)
        vs += v_s
        vp += v_p
    t("")
    t(f"  TOTAL transactions de vente : {ts}  programmées : {tp} ({tp / max(1, ts) * 100:.1f}%)")
    t(f"  TOTAL valeur vendue : {vs:,.0f} $  programmée : {vp:,.0f} $ ({vp / max(1, vs) * 100:.1f}%)")
    t("")
    t("  LECTURE : les deux comptes NE SE DÉDUISENT PAS l'un de l'autre —")
    t("  90 % des transactions pour 50 % de la valeur. Les grosses cessions")
    t("  discrétionnaires dominent la valeur (NVDA : 31 % des transactions,")
    t("  1,5 % de la valeur). D'où deux séries servies et non une.")
    out["totaux"] = {
        "n_sales": ts, "n_planned": tp, "value_sales": vs, "value_planned": vp,
    }
    return out


# ---------------------------------------------------------------------------
# M5 — verdicts : ce que le drapeau déplacerait (REJOUABLE SANS RÉSEAU)
# ---------------------------------------------------------------------------


def mesure_verdicts(t: Trace, dump: dict) -> dict:
    """L'arbitrage du lot, chiffré.

    A = le signal tel qu'il est servi. B = les ventes programmées retirées du
    périmètre. On compte les verdicts qui changent.
    """
    import yfinance as yf

    from app.services.edgar_smart_money import compute_smart_money_signal

    t("M6 — CE QUE LE DRAPEAU DÉPLACERAIT DANS LE VERDICT  (rejouable sans réseau SEC)")
    t("")
    rows = []
    changed = 0
    for r in dump["results"]:
        sym = r["symbol"]
        try:
            cap = yf.Ticker(sym).info.get("marketCap")
        except Exception:  # noqa: BLE001
            cap = None
        txs = r["transactions"]
        A = compute_smart_money_signal(
            txs, r.get("filings_count", 0), r.get("filings_failed", 0), market_cap=cap
        )
        disc = [
            x for x in txs
            if not (x["type"] == "sale" and x.get("filing_10b5_1_plan") is True)
        ]
        B = compute_smart_money_signal(
            disc, r.get("filings_count", 0), r.get("filings_failed", 0), market_cap=cap
        )
        chg = (A["verdict"], A["verdict_reason"]) != (B["verdict"], B["verdict_reason"])
        changed += bool(chg)
        rows.append({
            "symbol": sym, "market_cap": cap,
            "A": [A["verdict"], A["verdict_reason"], A["selling_intensity_bps"]],
            "B": [B["verdict"], B["verdict_reason"], B["selling_intensity_bps"]],
            "changed": chg,
        })
        fa = lambda s: f"{s:8.2f}" if s is not None else "    None"  # noqa: E731
        t(
            f"  {sym:7s} | A {A['verdict']:<13s}{A['verdict_reason']:<21s}"
            f"{fa(A['selling_intensity_bps'])} | B {B['verdict']:<13s}"
            f"{B['verdict_reason']:<21s}{fa(B['selling_intensity_bps'])}"
            f" | {'CHANGE' if chg else ''}"
        )
    fabricated = [r["symbol"] for r in rows if r["B"][1] == "no_market_trades"]
    t("")
    t(f"  VERDICTS CHANGÉS : {changed}/{len(rows)}")
    t(
        f"  émetteurs dont le signal annoncerait `no_market_trades` alors que "
        f"leurs initiés ont VENDU : {fabricated}"
    )
    t("")
    t("  LECTURE — les deux raisons du refus :")
    t("  1. les seuils (10 bps, 9 vendeurs) sont calibrés sur 61 tickers dont")
    t("     les ventes programmées étaient COMPTÉES ; changer le numérateur")
    t("     sans recalibrer le seuil déplace le verdict en silence ;")
    t("  2. sur les émetteurs à 100 % programmé, retirer ces ventes FABRIQUE")
    t("     une absence — pire qu'un verdict discutable.")
    return {"changed": changed, "total": len(rows), "rows": rows,
            "fabricated_absence": fabricated}


# ---------------------------------------------------------------------------
# M6 — forms35 : ce que coûtent les Forms 3 et 5, et ce qu'ils apprennent
# ---------------------------------------------------------------------------


def mesure_forms35(t: Trace, window_days: int = 730) -> dict:
    _require_identity()
    from edgar import Company

    t(f"M5 — FORMS 3 ET 5, FENÊTRE {window_days} j")
    t("")
    results = []
    cutoff = (date.today() - timedelta(days=window_days)).isoformat()
    for symbol in PANEL:
        rec: dict = {"symbol": symbol, "forms": {}}
        try:
            company = Company(symbol)
        except Exception as e:  # noqa: BLE001
            rec["error"] = f"{type(e).__name__}: {e}"
            results.append(rec)
            continue
        for form in ("3", "5"):
            fr: dict = {"total_in_window": 0, "read": []}
            try:
                filings = company.get_filings(form=form, filing_date=f"{cutoff}:")
                fr["total_in_window"] = len(filings)
                for filing in list(filings)[:MAX_READ_FORMS_35]:
                    item: dict = {
                        "accession": getattr(filing, "accession_no", None),
                        "filing_date": _iso(getattr(filing, "filing_date", None)),
                    }
                    try:
                        t0 = time.perf_counter()
                        obj = filing.obj()
                        item["parse_seconds"] = round(time.perf_counter() - t0, 4)
                        item["insider"] = getattr(obj, "insider_name", None)
                        item["no_securities"] = getattr(obj, "no_securities", None)
                        mt = getattr(obj, "market_trades", None)
                        n = 0
                        if mt is not None:
                            try:
                                if not mt.empty:
                                    n = int(len(mt))
                            except Exception:  # noqa: BLE001
                                pass
                        item["n_market_trades"] = n
                    except Exception as e:  # noqa: BLE001
                        item["error"] = f"{type(e).__name__}: {e}"
                    fr["read"].append(item)
                    time.sleep(0.12)
            except Exception as e:  # noqa: BLE001
                fr["error"] = f"{type(e).__name__}: {e}"
            rec["forms"][form] = fr
        try:
            rec["form4_total"] = len(
                company.get_filings(form="4", filing_date=f"{cutoff}:")
            )
        except Exception:  # noqa: BLE001
            rec["form4_total"] = None
        results.append(rec)

    t(f"  {'sym':7s} {'F3':>4s} {'F3 tx':>6s} {'F5':>4s} {'F5 tx':>6s} {'F4':>6s}")
    n3 = n5 = tx3 = tx5 = n4 = 0
    for r in results:
        f3 = r["forms"].get("3", {})
        f5 = r["forms"].get("5", {})
        a = sum(x.get("n_market_trades") or 0 for x in f3.get("read", []))
        b = sum(x.get("n_market_trades") or 0 for x in f5.get("read", []))
        t(
            f"  {r['symbol']:7s} {f3.get('total_in_window', 0):4d} {a:6d} "
            f"{f5.get('total_in_window', 0):4d} {b:6d} {r.get('form4_total') or 0:6d}"
        )
        n3 += f3.get("total_in_window", 0)
        n5 += f5.get("total_in_window", 0)
        tx3 += a
        tx5 += b
        n4 += r.get("form4_total") or 0
    t("")
    t(f"  TOTAL Form 3 = {n3} (transactions open-market : {tx3})")
    t(f"  TOTAL Form 5 = {n5} (transactions open-market : {tx5})")
    t(f"  TOTAL Form 4 = {n4}  →  les Form 5 pèsent {n5 / max(1, n4) * 100:.2f}% du flux")
    t("")
    t("  CHAMPS D'ANOMALIE DU SCHÉMA XML, cherchés dans edgartools :")
    import edgar  # noqa: PLC0415

    base = os.path.dirname(edgar.__file__)
    champs = [
        "form3HoldingsReported", "form4TransactionsReported",
        "notSubjectToSection16", "deemedExecutionDate", "dateOfOriginalSubmission",
    ]
    trouve = {c: 0 for c in champs}
    for root, _dirs, files in os.walk(base):
        for fn in files:
            if not fn.endswith(".py"):
                continue
            try:
                src = open(os.path.join(root, fn), encoding="utf-8").read()
            except Exception:  # noqa: BLE001
                continue
            for c in champs:
                trouve[c] += src.count(c)
    for c, n in trouve.items():
        t(f"    {c:28s} : {n} occurrence(s)")
    t("")
    t("  LECTURE : aucun des champs d'anomalie officiels n'est exposé, le Form 3")
    t("  ne porte aucune transaction par construction, et le Form 5 est trop")
    t("  rare pour fonder une feuille.")
    return {"window_days": window_days, "results": results,
            "totaux": {"form3": n3, "form5": n5, "form4": n4,
                       "tx_form3": tx3, "tx_form5": tx5},
            "champs_anomalie": trouve}


# ---------------------------------------------------------------------------
# M7 — yahoo : `netSharePurchaseActivity` tient-il sa promesse hors US ?
# ---------------------------------------------------------------------------


def mesure_yahoo(t: Trace) -> dict:
    """La fiche annonce « Synthèse prête à l'emploi, utile hors US ».

    Deux questions : sert-elle quelque chose hors US, et que vaut-elle sur US
    à côté de ce que le signal Form 4 calcule déjà ?
    """
    import yfinance as yf

    t("M7 — YAHOO `netSharePurchaseActivity` (yfinance.insider_purchases)")
    t(f"  yfinance {yf.__version__}")
    t("")
    rows = []
    for groupe, panel in (("HORS US", PANEL_YAHOO_HORS_US), ("US", PANEL_YAHOO_US)):
        t(f"  --- {groupe} ---")
        for sym in panel:
            rec: dict = {"symbol": sym, "groupe": groupe}
            try:
                df = yf.Ticker(sym).insider_purchases
                if df is None or getattr(df, "empty", True):
                    rec["statut"] = "VIDE"
                else:
                    d = {
                        str(r.iloc[0]): (r.iloc[1], r.iloc[2])
                        for _, r in df.iterrows()
                    }
                    pur = d.get("Purchases", (None, None))
                    sal = d.get("Sales", (None, None))
                    net = d.get("Net Shares Purchased (Sold)", (None, None))
                    rec["purchases_shares"] = _num(pur[0])
                    rec["purchases_trans"] = _num(pur[1])
                    rec["sales_shares"] = _num(sal[0])
                    rec["sales_trans"] = _num(sal[1])
                    rec["net_shares"] = _num(net[0])
                    rec["statut"] = (
                        "RIEN" if not rec["purchases_trans"] and not rec["sales_trans"]
                        else "SERVI"
                    )
            except Exception as e:  # noqa: BLE001
                rec["statut"] = "LÈVE"
                rec["error"] = f"{type(e).__name__}: {e}"
            rows.append(rec)
            t(
                f"    {sym:9s} {rec['statut']:6s} "
                f"achats={rec.get('purchases_shares')}/{rec.get('purchases_trans')} tx  "
                f"ventes={rec.get('sales_shares')}/{rec.get('sales_trans')} tx  "
                f"{rec.get('error', '')}"
            )
    hors = [r for r in rows if r["groupe"] == "HORS US"]
    muets = [r for r in hors if r["statut"] in ("RIEN", "VIDE", "LÈVE")]
    t("")
    t(f"  HORS US : {len(muets)}/{len(hors)} ne servent RIEN (dont "
      f"{sum(1 for r in hors if r['statut'] == 'LÈVE')} qui lèvent).")
    t("")
    t("  LECTURE : la promesse de la fiche (« utile hors US ») est FAUSSE.")
    t("  Yahoo dérive cette synthèse des Form 4 de la SEC : hors US il n'y a")
    t("  pas de Form 4, donc il n'y a rien. Et les zéros servis sont des")
    t("  ABSENCES (`Trans` = 0, `Sales` = <NA>), pas des mesures : les servir")
    t("  dirait « aucun initié n'a acheté » là où la vérité est « on ne sait")
    t("  pas ». Sur US, c'est un DOUBLON de ce que /insiders calcule — et un")
    t("  doublon QUI COMPTE AUTRE CHOSE : Yahoo range les attributions et les")
    t("  exercices d'options dans ses « achats », que la doctrine open-market")
    t("  exclut.")
    return {"rows": rows, "hors_us_muets": len(muets), "hors_us_total": len(hors)}


def _num(v: object) -> float | int | None:
    try:
        if v is None or v != v:  # NaN
            return None
        return int(v) if float(v).is_integer() else float(v)
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------------------
# Entrée
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mesure", choices=(*MESURES, "all"))
    parser.add_argument("--out", required=True, help="fichier de trace (obligatoire)")
    parser.add_argument("--json", dest="json_out", help="résultats structurés")
    parser.add_argument(
        "--from-json",
        help="dump d'une mesure précédente, pour les sous-mesures sans réseau",
    )
    parser.add_argument("--window-days", type=int, default=None)
    args = parser.parse_args(argv)

    t = Trace()
    t(f"# Sonde 10b5-1 — {args.mesure} — {date.today().isoformat()}")
    import edgar  # noqa: PLC0415

    t(f"# edgartools {edgar.__version__}")
    t("")

    payload: dict = {}
    which = MESURES if args.mesure == "all" else (args.mesure,)

    form4_dump: dict | None = None
    impact_dump: dict | None = None
    if args.from_json:
        with open(args.from_json, encoding="utf-8") as fh:
            loaded = json.load(fh)
        form4_dump = loaded.get("form4", loaded)
        impact_dump = loaded.get("impact", loaded)

    for m in which:
        if m == "ordre":
            payload["ordre"] = mesure_ordre(t)
        elif m == "form4":
            form4_dump = mesure_form4(t, args.window_days or 180)
            payload["form4"] = form4_dump
        elif m == "attribution":
            if not form4_dump or "results" not in form4_dump:
                raise SystemExit("`attribution` exige --from-json (dump de `form4`).")
            payload["attribution"] = mesure_attribution(t, form4_dump)
        elif m == "impact":
            impact_dump = mesure_impact(t, args.window_days or 180)
            payload["impact"] = impact_dump
        elif m == "verdicts":
            if not impact_dump or "results" not in impact_dump:
                raise SystemExit("`verdicts` exige --from-json (dump d'`impact`).")
            payload["verdicts"] = mesure_verdicts(t, impact_dump)
        elif m == "forms35":
            payload["forms35"] = mesure_forms35(t, args.window_days or 730)
        elif m == "yahoo":
            payload["yahoo"] = mesure_yahoo(t)
        t("")

    t.write(args.out)
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
