"""Lot 22-0 : la sonde du contrat de `transactions`, hors réseau, sur son gel."""

import copy
import json
import sqlite3

import pytest

from scripts import measure_contrat_transactions as m

COLUMNS = (
    "id", "date", "transaction_type", "ticker", "company", "isin", "quantity",
    "unit_price", "currency", "fees", "net_cash_flow", "fx_rate_to_eur",
    "fx_rate_source", "dividend_amount", "notes",
)


@pytest.fixture(scope="module")
def spec():
    return json.loads(m.SERVED.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def result(spec):
    return m.measure(spec)


def _sql_violations(rows, sql):
    """Les lignes qu'un CHECK refuserait : celles où l'expression est FAUSSE.

    `WHERE NOT (expr)` écarte l'inconnu comme un CHECK l'accepte : c'est la
    sémantique exacte du DDL que 22-1 posera, rejouée sur le moteur SQL.
    """
    con = sqlite3.connect(":memory:")
    con.execute(f"CREATE TABLE transactions ({', '.join(COLUMNS)})")
    con.executemany(
        f"INSERT INTO transactions VALUES ({', '.join('?' for _ in COLUMNS)})",
        [tuple(r[c] for c in COLUMNS) for r in rows],
    )
    found = con.execute(f"SELECT id FROM transactions WHERE NOT ({sql})").fetchall()
    return sorted(i for (i,) in found)


# Chaque ligne servie, abîmée champ par champ : de quoi faire sortir FAUX chaque
# règle au moins une fois, et vérifier que SQL et Python refusent les mêmes.
BAD_VALUES = (
    ("transaction_type", "DEPOT"), ("currency", "GBP"),
    ("fx_rate_source", "devine"), ("fees", -1), ("quantity", 0),
    ("unit_price", -1), ("fx_rate_to_eur", 0), ("fx_rate_to_eur", 0.9),
    ("dividend_amount", -1), ("dividend_amount", None), ("dividend_amount", 9),
    ("unit_price", None), ("quantity", None), ("quantity", 1),
    ("net_cash_flow", 5), ("net_cash_flow", -5), ("net_cash_flow", None),
    ("isin", "US0000000000"), ("isin", None), ("ticker", "CASH"),
    ("ticker", "NVO"), ("fees", None),
)


@pytest.fixture(scope="module")
def probes(spec):
    out = []
    for r in spec["transactions"]:
        for field, bad in BAD_VALUES:
            probe = dict(r)
            probe[field] = bad
            probe["id"] = len(out) + 1000
            out.append(probe)
    return out


@pytest.mark.parametrize("rule", m.RULES, ids=lambda r: r.name)
def test_le_sql_et_le_predicat_disent_la_meme_chose(spec, probes, rule):
    rows = spec["transactions"] + probes
    expected = sorted(r["id"] for r in rows if not rule.holds(r))
    assert _sql_violations(rows, rule.sql) == expected


@pytest.mark.parametrize("rule", m.RULES, ids=lambda r: r.name)
def test_chaque_regle_refuse_une_ligne_qui_la_viole(probes, rule):
    # Une règle qui ne refuse rien ne garde rien.
    assert any(not rule.holds(p) for p in probes)


def test_les_regles_retenues_tiennent_sur_les_46_lignes(result):
    broken = {x["name"]: x["violations"] for x in result["rules"] if x["violations"]}
    # La seule candidate refusée est le témoin : la vente VOXR #22 rend
    # -1,12 $ (0,03 $ de brut pour 1,15 $ de frais), une ligne réelle.
    assert broken == {"vente_encaisse": [22]}


def test_aucun_doublon_sur_la_cle_naturelle(result):
    assert result["unique"]["duplicate_groups"] == []


def test_un_doublon_fabrique_est_trouve(spec):
    rows = copy.deepcopy(spec["transactions"])
    twin = dict(rows[1])
    twin["id"] = 999
    rows.append(twin)
    assert m.duplicates(rows) == [[rows[1]["id"], 999]]


def test_un_isin_porte_deux_tickers(result):
    assert result["isin_with_several_tickers"] == {"DE000A0WMPJ6": ["AIXA", "AIXA.DE"]}
    assert result["ticker_with_several_isins"] == {}


def test_les_dividendes_saisis_sont_nets_de_retenue(result):
    ratios = {
        x["isin"]: x["received_over_gross"]
        for x in result["dividends"]["lines"]
        if x["received_id"] is not None
    }
    # Allemagne 26,375 %, États-Unis 15 %, Canada 25 %, au centime tronqué
    # près ; Royaume-Uni sans retenue (ADR RIO, frais de dépositaire seuls).
    assert ratios["DE000A0WMPJ6"] == pytest.approx(1 - 0.26375, abs=0.01)
    assert ratios["US26875P1012"] == pytest.approx(0.85, abs=0.03)
    assert ratios["CA92919F1036"] == pytest.approx(0.75, abs=0.03)
    assert ratios["US7672041008"] == pytest.approx(1.0, abs=0.03)


def test_deux_detachements_sans_dividende_saisi(result):
    assert result["dividends"]["ex_dates_without_receipt"] == [
        "US26875P1012 2026-10-16",
        "US7672041008 2026-08-14",
    ]
    assert result["dividends"]["received_unmatched"] == []


def test_un_gel_incomplet_sort_en_2(spec, monkeypatch, tmp_path):
    broken = copy.deepcopy(spec)
    broken["transactions"].pop()
    path = tmp_path / "gel.json"
    path.write_text(json.dumps(broken), encoding="utf-8")
    out = tmp_path / "out.json"
    monkeypatch.setattr(m, "SERVED", path)
    monkeypatch.setattr(m, "RESULTS", out)
    assert m.main() == 2
    assert not out.exists()
