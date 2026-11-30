"""Lot 28-0 — Phase 0 : les dividendes par pays pour la 2047.

Le résumé du lot 28 dit : « pays tiré de l'ISIN, crédit = min(retenue, taux
conventionnel × brut), excédent affiché ». Cette sonde confronte ces deux
phrases aux documents publiés (`docs/sources/impots-notice-2047-2026.md`,
`impots-formulaire-2047-2026.md`, `impots-brochure-ir-2026-etranger.md`) et
aux titres du compte, avant qu'une ligne n'entre dans `app/` :

1. **Le pays.** Les deux premières lettres de l'ISIN donnent le pays de
   l'ÉMETTEUR DU TITRE. Pour un certificat américain (ADR), c'est la banque
   dépositaire américaine, pas la société qui verse le dividende. Le pays
   d'origine du dividende est comparé, titre par titre, à deux témoins servis
   par le MCP : le pays du profil et l'État d'immatriculation déclaré à la SEC
   (codes EDGAR : `X0` = Royaume-Uni, `A6` = Ontario). Gel :
   `docs/phase0/dividendes-pays-profils.json`.

2. **Le crédit.** Le formulaire 2047 (page 2, lignes 203 à 207) calcule
   min(net encaissé × taux de la notice, impôt supporté) ; la notice dit que
   ses taux sont exprimés sur le NET (page 1, NOTA), la convention sur le BRUT.
   Les deux calculs sont rejoués sur chaque dividende reçu du gel 22-0.

3. **La retenue.** Le gel ne porte que le NET reçu (`dividend_amount`) ; le brut
   y est reconstitué (quantité × montant par action) et la « retenue » déduite
   = brut − net. Cette sonde mesure ce que vaut cette déduction.

Gels : `docs/phase0/contrat-transactions-served.json` (lot 22-0) et
`docs/phase0/dividendes-pays-profils.json`. Aucun réseau.

Usage :

    python -m scripts.measure_dividendes_pays

Codes de sortie : 0 mesuré ; 2 gel ou source déposée incohérents (rien d'écrit).
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Mapping

from scripts.measure_contrat_transactions import EXPECTED_ROWS, SERVED, dividends

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "docs" / "sources"
PROFILES = ROOT / "docs" / "phase0" / "dividendes-pays-profils.json"
RESULTS = ROOT / "docs" / "phase0" / "dividendes-pays.json"

# Empreintes relevées au dépôt, le 2026-11-30.
DEPOSITED = {
    "impots-notice-2047-2026.pdf": "830c563d1d2a89716263ae24e57c2232769543c9a43c37dd186606cf6f0ed6fc",
    "impots-formulaire-2047-2026.pdf": "16cad61d93c00365d91f21b839b2cff714327e4ea7c2ea34aaf56b3449560f88",
    "impots-brochure-ir-2026-etranger.pdf": "a7448fb3fb26c70e974de3cf7df050d12edd993f9079fd3cc0f42523503552f6",
}

# Notice 2047-NOT « Revenus 2025 », taux « div. » sur le NET, transcrits ligne
# à ligne (`impots-notice-2047-2026.md`). Seuls les pays des titres du compte.
NOTICE = "impots-notice-2047-2026.md"
NET_RATES: dict[str, dict[str, Any]] = {
    "DE": {"net_rate": 0.176, "source": f"{NOTICE} page 5, ALLEMAGNE"},
    "CA": {"net_rate": 0.176, "source": f"{NOTICE} page 5, CANADA (QUÉBEC COMPRIS)"},
    "DK": {"net_rate": 0.176, "source": f"{NOTICE} page 5, DANEMARK"},
    "US": {"net_rate": 0.176, "source": f"{NOTICE} page 5, ÉTATS-UNIS"},
    "GB": {"net_rate": 0.176, "source": f"{NOTICE} page 6, ROYAUME-UNI"},
}
# Le seul taux sur le BRUT que les documents déposés écrivent en toutes
# lettres : « dans la limite de 15 % du montant brut » (notice page 5, É.-U.).
# Pour les quatre autres, le taux brut n'est pas cité : il n'est PAS déduit de
# 17,6 % ici, il est `null`.
GROSS_RATES: dict[str, float | None] = {"US": 0.15, "DE": None, "CA": None, "DK": None, "GB": None}

# Codes d'État EDGAR rencontrés (liste publiée par la SEC, « EDGAR State and
# Country Codes ») : un État américain se lit tel quel, `A6` est l'Ontario.
EDGAR_COUNTRY = {"X0": "GB", "A6": "CA", "DE": "US"}
YAHOO_COUNTRY = {"Germany": "DE"}


def check_deposited(sources: Path = SOURCES) -> list[str]:
    """Noms des documents déposés absents ou dont l'empreinte a changé."""
    bad = []
    for name, expected in DEPOSITED.items():
        path = sources / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            bad.append(name)
    return bad


def countries(profiles: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Le pays selon l'ISIN, le profil et la SEC, titre par titre."""
    rows = []
    for p in profiles:
        by_isin = p["isin"][:2]
        by_profile = YAHOO_COUNTRY.get(p["country"], p["country"])
        by_sec = EDGAR_COUNTRY.get(p["sec_state_of_incorporation"] or "")
        # La SEC départage quand elle répond ; sinon le profil seul.
        origin = by_sec or by_profile
        rows.append(
            {
                "symbol": p["symbol"],
                "isin": p["isin"],
                "is_adr": p["is_adr"],
                "by_isin": by_isin,
                "by_profile": by_profile,
                "by_sec_incorporation": by_sec,
                "origin": origin,
                "origin_basis": "sec_incorporation" if by_sec else "profile",
                "isin_agrees": by_isin == origin,
                "profile_agrees_with_sec": None if by_sec is None else by_profile == by_sec,
            }
        )
    return {
        "rows": rows,
        "isin_wrong": [r["symbol"] for r in rows if not r["isin_agrees"]],
        "profile_wrong": [
            r["symbol"] for r in rows if r["profile_agrees_with_sec"] is False
        ],
    }


def credit_lines(
    lines: list[Mapping[str, Any]], origin_of: Mapping[str, str]
) -> list[dict[str, Any]]:
    """Les deux calculs du crédit sur chaque dividende reçu (devise native)."""
    out = []
    for x in lines:
        net = x["received_amount"]
        if net is None:
            continue
        gross = x["gross_expected"]
        country = origin_of[x["isin"]]
        net_rate = NET_RATES[country]["net_rate"]
        gross_rate = GROSS_RATES[country]
        implied = round(gross - net, 4)
        line_205 = round(net * net_rate, 4)
        form_credit = round(min(line_205, implied), 4)
        convention_credit = None if gross_rate is None else round(min(implied, gross * gross_rate), 4)
        out.append(
            {
                "isin": x["isin"],
                "ex_date": x["ex_date"],
                "origin_country": country,
                "gross_reconstructed": gross,
                "net_received": net,
                "implied_withholding": implied,
                "implied_withholding_over_gross": round(implied / gross, 4),
                "line_205_net_times_rate": line_205,
                "form_credit_min_205_206": form_credit,
                "convention_credit_min_withholding_gross_rate": convention_credit,
                "excess_over_form_credit": round(implied - form_credit, 4),
                # Étalon, pas une règle : le seul taux brut cité (15 %, É.-U.)
                # appliqué à chaque ligne, pour chiffrer ce que le calcul sur
                # le net laisse quand la retenue dépasse 15 %.
                "form_credit_over_15pct_gross": round(form_credit / (gross * 0.15), 4),
            }
        )
    return out


def measure(spec: Mapping[str, Any], profiles: Mapping[str, Any]) -> dict[str, Any]:
    c = countries(profiles["profiles"])
    origin_of = {r["isin"]: r["origin"] for r in c["rows"]}
    lines = dividends(spec)["lines"]
    return {
        "read_at": spec["read_at"],
        "profiles_read_at": profiles["read_at"],
        "net_rates": NET_RATES,
        "gross_rates_cited": GROSS_RATES,
        "countries": c,
        "credits": credit_lines(lines, origin_of),
    }


def main() -> int:
    bad = check_deposited()
    if bad:
        sys.stdout.write(f"sources deposees absentes ou changees : {bad}\n")
        return 2
    spec = json.loads(SERVED.read_text(encoding="utf-8"))
    if len(spec["transactions"]) != EXPECTED_ROWS:
        sys.stdout.write(f"gel incomplet : {len(spec['transactions'])} lignes\n")
        return 2
    profiles = json.loads(PROFILES.read_text(encoding="utf-8"))
    result = measure(spec, profiles)
    RESULTS.write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    c = result["countries"]
    sys.stdout.write(f"ISIN faux : {c['isin_wrong']} ; profil faux : {c['profile_wrong']}\n")
    for r in result["credits"]:
        sys.stdout.write(
            f"  {r['isin']} {r['ex_date']} {r['origin_country']} brut {r['gross_reconstructed']} "
            f"net {r['net_received']} retenue deduite {r['implied_withholding']} "
            f"({r['implied_withholding_over_gross']}) l205 {r['line_205_net_times_rate']} "
            f"formulaire {r['form_credit_min_205_206']} convention "
            f"{r['convention_credit_min_withholding_gross_rate']}\n"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
