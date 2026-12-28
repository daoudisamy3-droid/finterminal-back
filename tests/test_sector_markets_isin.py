"""P30 : domicile absent, ISIN du pays de la place = la société compte (`attached_by_isin`).

Fixtures réelles :

- `germany/domicile_missing_ger_2026-12-28.json` : les 58 lignes de l'écran
  Yahoo GER du 28/12 dont `universe` ne porte aucun domicile, lues en
  production (lecture seule) après la ré-ingestion de `universe`, avec leurs
  cotations Yahoo ;
- `france/universe_par_2026-12-28.json` et `screener_par_2026-12-28.json` : les
  20 lignes Paris sans domicile y sont déjà.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

from app.services import sector_markets as M

ROOT = Path(__file__).resolve().parent / "fixtures" / "p30_sectors"
DAY = date(2026, 12, 28)


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _pages(screen: dict[str, Any]) -> list[tuple[str, list[dict[str, Any]]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for p in screen["pages"]:
        out.setdefault(p["sector"], []).extend(p["quotes"])
    return list(out.items())


DE = _load(ROOT / "germany" / "domicile_missing_ger_2026-12-28.json")
FR_SCREEN = _load(ROOT / "france" / "screener_par_2026-12-28.json")
FR_UNIVERSE = _load(ROOT / "france" / "universe_par_2026-12-28.json")["rows"]


def _de_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    return M.capture_rows(_pages(DE), DE["universe"], session_date=DAY,
                          captured_at=datetime.fromisoformat(DE["captured_at"]),
                          market="de", listings={})


def _fr_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    return M.capture_rows(_pages(FR_SCREEN), FR_UNIVERSE, session_date=DAY,
                          captured_at=datetime.fromisoformat(FR_SCREEN["captured_at"]))


def test_xetra_keeps_the_35_german_isins_among_the_58_lines_without_domicile() -> None:
    assert len(DE["universe"]) == 58
    assert all(u["country"] is None for u in DE["universe"].values())
    rows, report = _de_rows()
    assert report["retained"] == 35
    assert report["excluded"] == {M.EXCLUDED_DOMICILE_MISSING: 23}
    assert report["attached"] == {M.ATTACHED_BY_ISIN: 35, "named_exception": 0,
                                  M.EXCLUDED_ATTACHED_PRIMARY: 0}
    by = {r["symbol"]: r for r in rows}
    for symbol in ("OBCK.DE", "TKCC.DE", "BKC.DE", "V1NC.DE", "1INN.DE"):
        assert by[symbol]["excluded_reason"] is None, symbol
        assert by[symbol]["isin"].startswith("DE") and by[symbol]["domicile"] is None
    # Le domicile reste absent dans la ligne écrite : rien n'est inventé.
    assert all(r["domicile"] is None for r in rows)


def test_an_isin_of_another_country_stays_domicile_missing_on_xetra() -> None:
    rows, _ = _de_rows()
    left = [r for r in rows if r["excluded_reason"] is not None]
    assert len(left) == 23
    assert all(r["excluded_reason"] == M.EXCLUDED_DOMICILE_MISSING for r in left)
    assert {r["isin"][:2] for r in left} == {"AT", "BG", "CH", "GB", "IE", "IT", "LI",
                                              "NL", "US"}


def test_paris_keeps_the_12_french_isins_and_leaves_8_foreign_ones_missing() -> None:
    rows, report = _fr_rows()
    missing = {s for s, u in FR_UNIVERSE.items() if not u["country"]}
    assert len(missing) == 20
    by = {r["symbol"]: r for r in rows}
    kept = {s for s in missing if by[s]["excluded_reason"] is None}
    assert len(kept) == 12 and all(by[s]["isin"].startswith("FR") for s in kept)
    for symbol in ("ALN4.PA", "YOUNI.PA", "ALHYF.PA", "ALRIS.PA", "ALIEV.PA"):
        assert symbol in kept, symbol
    assert {s for s in missing - kept} == {
        "ALKLN.PA", "ALPET.PA", "ALUAV.PA", "ALVIR.PA",
        "MLAPX.PA", "MLBON.PA", "MLHBP.PA", "MLMTP.PA"}
    assert report["attached"] == {M.ATTACHED_BY_ISIN: 12, "named_exception": 1}
    # Les autres motifs ne bougent pas (route du 28/12 avant la règle : 39, 6, 0, 2).
    assert report["excluded"] == {M.EXCLUDED_FOREIGN: 39, M.EXCLUDED_DOMICILE_MISSING: 8,
                                  M.EXCLUDED_UNKNOWN: 6, M.EXCLUDED_SHARE_CLASS: 2}
    assert report["retained"] == 535 + 12


def test_the_prefix_is_the_place_country_and_nothing_else() -> None:
    german = DE["universe"]["OBCK.DE"]
    french = FR_UNIVERSE["ALN4.PA"]
    assert M.attachment_reason(german, "de") is None
    assert M.attachment_reason(german, "fr") == M.EXCLUDED_DOMICILE_MISSING
    assert M.attachment_reason(german, "uk") == M.EXCLUDED_DOMICILE_MISSING
    assert M.attachment_reason(french, "fr") is None
    assert M.attachment_reason(french, "de") == M.EXCLUDED_DOMICILE_MISSING
    assert M.attachment_reason({**german, "isin": "GB00B03MLX29"}, "uk") is None
    for isin in (None, "", "D", "de000BCK2223"):
        assert M.attachment_reason({**german, "isin": isin}, "de") == (
            M.EXCLUDED_DOMICILE_MISSING), isin
    # Un domicile ÉTRANGER renseigné l'emporte sur l'ISIN du pays.
    assert M.attachment_reason({**german, "country": "Austria"}, "de") == M.EXCLUDED_FOREIGN
