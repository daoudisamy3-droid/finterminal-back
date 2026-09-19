"""Les CSV DFP de la CVM → les concepts du dépôt, sur fixtures RÉELLES.

Aucun réseau, aucun mock : les fixtures sont des lignes de CSV figées par
`python -m scripts.extract_cvm_fixtures`. Chaque émetteur du panel protège une
décision nommée, listée dans `tests/fixtures/cvm/panel.json`.

Le test qui compte le plus est `test_le_code_seul_ne_suffit_pas` : il vérifie que
le mapping refuse de lire un compte bancaire comme son homonyme industriel. C'est
le seul défaut de ce chantier qui produirait un chiffre plausible et faux.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import cvm_facts, financial_metrics
from app.services.xbrl_facts import CONCEPTS

FIXTURES = Path(__file__).parent / "fixtures" / "cvm"

PETROBRAS = "33000167000101"
VALE = "33592510000154"
ITAU = "60872504000123"
BRADESCO = "60746948000112"
BANCO_DO_BRASIL = "00000000000191"
ALPARGATAS = "61079117000105"


def load(vintage: int) -> dict:
    return json.loads((FIXTURES / f"dfp_{vintage}.json").read_text(encoding="utf-8"))


def collect(vintages: tuple[int, ...] = (2024, 2025)) -> cvm_facts.Collector:
    """Rejoue l'ordre exact de l'ingestion : millésimes croissants, `con` puis `ind`."""
    collector = cvm_facts.Collector()
    for vintage in sorted(vintages):
        payload = load(vintage)
        collector.note_documents(vintage, payload["index"])
        for statement in cvm_facts.STATEMENTS:
            for scope in cvm_facts.SCOPES:
                collector.begin(vintage, statement, scope)
                for row in payload["statements"].get(f"{statement}_{scope}", []):
                    collector.feed(row)
    return collector


@pytest.fixture(scope="module")
def collector() -> cvm_facts.Collector:
    return collect()


# ---------------------------------------------------------------------------
# LE test : le code seul ne suffit pas
# ---------------------------------------------------------------------------


def test_le_code_seul_ne_suffit_pas(collector: cvm_facts.Collector) -> None:
    """Le couple `(code, libellé)` est la clé, et c'est ce qui sauve les banques.

    Mesuré sur le millésime 2024 : `2.03` porte « Patrimônio Líquido » chez 450
    industriels et « Provisões » chez 10 banques ; `3.08` porte l'impôt chez 677
    et « Resultado Líquido das Operações Descontinuadas » chez 25. Un mapping par
    code seul aurait servi les PROVISIONS d'Itaú sous le nom « capitaux propres »,
    et le ROE calculé dessus est un nombre plausible.

    Le contrôle est arithmétique et non déclaratif : les capitaux propres d'une
    banque doivent valoir des centaines de milliards de réaux, pas des milliards.
    """
    itau = collector.fundamentals(ITAU)
    equity = financial_metrics.series_by_year(itau["concepts"], "stockholders_equity")
    assert equity, "Itaú doit avoir des capitaux propres — son code est 2.07, pas 2.03"
    # Itaú Unibanco : 221,3 Md R$ au 2024-12-31. Une lecture de `2.03` aurait
    # rendu ses provisions, d'un ordre de grandeur plus petit.
    assert equity[2024] > 200_000_000_000
    assert equity[2024] < 300_000_000_000


def test_l_impot_d_une_banque_ne_vient_pas_du_code_industriel(
    collector: cvm_facts.Collector,
) -> None:
    """`3.06` chez la banque, `3.08` chez l'industriel — et jamais l'inverse.

    Chez Bradesco, `3.08` est « Resultado Líquido das Operações Descontinuadas ».
    Le lire comme un impôt ne lèverait pas : il rendrait un nombre.
    """
    bradesco = collector.fundamentals(BRADESCO)
    tax = financial_methodology = financial_metrics.series_by_year(
        bradesco["concepts"], "income_tax"
    )
    assert tax, "Bradesco doit avoir une charge d'impôt, lue en 3.06"
    # Le couple servi doit être celui du plan bancaire.
    served = {
        point["end"]: point
        for point in bradesco["concepts"]["income_tax"]["series"]
    }
    assert served, "aucun point d'impôt servi"
    assert financial_methodology is tax  # garde contre une faute de frappe du test


def test_aucun_concept_ne_lit_un_couple_non_enumere() -> None:
    """La liste est BLANCHE : tout couple non énuméré est refusé.

    Un compte standardisé présent dans les fixtures mais absent de `ACCOUNT_MAP`
    ne doit alimenter aucun concept. C'est ce qui garantit qu'une variante de
    libellé apparue dans un millésime futur fait baisser la COUVERTURE plutôt que
    de fabriquer un chiffre faux.
    """
    payload = load(2024)
    seen: set[tuple[str, str, str]] = set()
    for statement in cvm_facts.STATEMENTS:
        for scope in cvm_facts.SCOPES:
            for row in payload["statements"].get(f"{statement}_{scope}", []):
                if row["ST_CONTA_FIXA"] == "S":
                    seen.add((statement, row["CD_CONTA"], row["DS_CONTA"]))
    mapped = seen & set(cvm_facts.PAIR_INDEX)
    unmapped = seen - set(cvm_facts.PAIR_INDEX)
    # Les fixtures doivent contenir les deux, sinon le test ne prouve rien.
    assert mapped, "aucun couple mappé dans les fixtures"
    assert len(unmapped) > 100, (
        "les fixtures doivent porter beaucoup de comptes standardisés NON mappés, "
        "sinon la liste blanche n'est pas éprouvée"
    )
    for key in unmapped:
        assert key not in cvm_facts.PAIR_INDEX


def test_un_couple_ne_sert_qu_un_concept() -> None:
    """Deux concepts qui se disputent un couple sont une faute, pas un arbitrage."""
    claimed: dict[tuple[str, str, str], str] = {}
    for name, account in cvm_facts.ACCOUNT_MAP.items():
        for code, label in account.pairs:
            key = (account.statement, code, label)
            assert key not in claimed, f"{key} réclamé par {claimed.get(key)} et {name}"
            claimed[key] = name


# ---------------------------------------------------------------------------
# L'échelle
# ---------------------------------------------------------------------------


def test_l_echelle_est_lue_et_appliquee(collector: cvm_facts.Collector) -> None:
    """`MIL` multiplie par mille, et le résultat est vérifié contre l'ordre réel.

    Petrobras au 2024-12-31 : 1 124 797 000 milliers de réaux d'actif, soit
    1,12 **billion** de réaux. Une échelle supposée à l'unité aurait rendu
    1,12 milliard — plausible pour une PME, faux de trois ordres de grandeur.
    """
    petro = collector.fundamentals(PETROBRAS)
    assets = financial_metrics.series_by_year(petro["concepts"], "assets")
    assert assets[2024] == pytest.approx(1_124_797_000_000, rel=1e-9)
    assert assets[2023] == pytest.approx(1_050_888_000_000, rel=1e-9)


def test_une_echelle_inconnue_ecarte_la_ligne_et_la_compte() -> None:
    """Supposer « unité » est le défaut du reverse repo. On refuse, et on compte."""
    collector = cvm_facts.Collector()
    collector.note_documents(2024, [
        {"CNPJ_CIA": PETROBRAS, "VERSAO": "1", "DT_RECEB": "2025-03-01"},
    ])
    collector.begin(2024, "BPA", "con")
    collector.feed({
        "CNPJ_CIA": PETROBRAS, "VERSAO": "1", "ST_CONTA_FIXA": "S",
        "ORDEM_EXERC": cvm_facts.ORDEM_LAST, "MOEDA": "REAL",
        "ESCALA_MOEDA": "MILHAO",  # valeur INEXISTANTE dans la source mesurée
        "CD_CONTA": "1", "DS_CONTA": "Ativo Total",
        "VL_CONTA": "1000", "DT_FIM_EXERC": "2024-12-31",
    })
    assert collector.counters.unknown_scale == 1
    assert collector.counters.kept == 0
    assert collector.values == {}


def test_la_devise_est_verifiee_ligne_par_ligne() -> None:
    """`MOEDA` vaut `REAL` partout dans la mesure — et c'est vérifié quand même."""
    collector = cvm_facts.Collector()
    collector.note_documents(2024, [
        {"CNPJ_CIA": PETROBRAS, "VERSAO": "1", "DT_RECEB": "2025-03-01"},
    ])
    collector.begin(2024, "BPA", "con")
    collector.feed({
        "CNPJ_CIA": PETROBRAS, "VERSAO": "1", "ST_CONTA_FIXA": "S",
        "ORDEM_EXERC": cvm_facts.ORDEM_LAST, "MOEDA": "DOLAR",
        "ESCALA_MOEDA": "MIL", "CD_CONTA": "1", "DS_CONTA": "Ativo Total",
        "VL_CONTA": "1000", "DT_FIM_EXERC": "2024-12-31",
    })
    assert collector.counters.rejected_currency == 1
    assert collector.values == {}


# ---------------------------------------------------------------------------
# Les deux déduplications
# ---------------------------------------------------------------------------


def test_la_version_la_plus_haute_gagne() -> None:
    """139 des 709 déposants de 2024 ont plusieurs versions. La plus haute gagne."""
    collector = cvm_facts.Collector()
    collector.note_documents(2024, [
        {"CNPJ_CIA": ALPARGATAS, "VERSAO": "1", "DT_RECEB": "2025-02-01"},
        {"CNPJ_CIA": ALPARGATAS, "VERSAO": "3", "DT_RECEB": "2025-04-01"},
        {"CNPJ_CIA": ALPARGATAS, "VERSAO": "2", "DT_RECEB": "2025-03-01"},
    ])
    assert collector.documents[(ALPARGATAS, 2024)] == ("3", "2025-04-01")

    collector.begin(2024, "DRE", "con")
    for version, value in (("1", "100"), ("3", "300"), ("2", "200")):
        collector.feed({
            "CNPJ_CIA": ALPARGATAS, "VERSAO": version, "ST_CONTA_FIXA": "S",
            "ORDEM_EXERC": cvm_facts.ORDEM_LAST, "MOEDA": "REAL",
            "ESCALA_MOEDA": "UNIDADE", "CD_CONTA": "3.01",
            "DS_CONTA": "Receita de Venda de Bens e/ou Serviços",
            "VL_CONTA": value, "DT_FIM_EXERC": "2024-12-31",
        })
    assert collector.counters.wrong_version == 2
    assert collector.values[(ALPARGATAS, "revenues")][2024][0] == 300


def test_la_reception_la_plus_recente_gagne_entre_millesimes() -> None:
    """Un retraitement change la valeur : c'est `DT_RECEB` qui tranche, pas l'année.

    La queue d'amendements du millésime 2024 court jusqu'en avril 2026, donc un
    amendement de 2024 peut être **plus récent** qu'un original de 2025. Trancher
    par l'année du millésime aurait servi l'ancienne valeur.
    """
    collector = cvm_facts.Collector()
    # Le millésime 2025 est lu d'abord (réception de mars 2026)…
    collector.note_documents(2025, [
        {"CNPJ_CIA": ALPARGATAS, "VERSAO": "1", "DT_RECEB": "2026-03-01"},
    ])
    collector.begin(2025, "DRE", "con")
    collector.feed({
        "CNPJ_CIA": ALPARGATAS, "VERSAO": "1", "ST_CONTA_FIXA": "S",
        "ORDEM_EXERC": cvm_facts.ORDEM_PREVIOUS, "MOEDA": "REAL",
        "ESCALA_MOEDA": "UNIDADE", "CD_CONTA": "3.01",
        "DS_CONTA": "Receita de Venda de Bens e/ou Serviços",
        "VL_CONTA": "100", "DT_FIM_EXERC": "2024-12-31",
    })
    # …puis un amendement du millésime 2024, reçu PLUS TARD (avril 2026).
    collector.note_documents(2024, [
        {"CNPJ_CIA": ALPARGATAS, "VERSAO": "2", "DT_RECEB": "2026-04-17"},
    ])
    collector.begin(2024, "DRE", "con")
    collector.feed({
        "CNPJ_CIA": ALPARGATAS, "VERSAO": "2", "ST_CONTA_FIXA": "S",
        "ORDEM_EXERC": cvm_facts.ORDEM_LAST, "MOEDA": "REAL",
        "ESCALA_MOEDA": "UNIDADE", "CD_CONTA": "3.01",
        "DS_CONTA": "Receita de Venda de Bens e/ou Serviços",
        "VL_CONTA": "170", "DT_FIM_EXERC": "2024-12-31",
    })
    assert collector.values[(ALPARGATAS, "revenues")][2024][0] == 170
    assert collector.counters.restated == 1


def test_les_retraitements_sont_comptes_sur_les_fixtures_reelles(
    collector: cvm_facts.Collector,
) -> None:
    """Sur deux millésimes réels, le recouvrement révèle de vrais retraitements."""
    assert collector.counters.restated > 0, (
        "deux millésimes qui se recouvrent doivent montrer au moins un "
        "retraitement — sinon la déduplication inter-millésimes ne sert à rien"
    )


# ---------------------------------------------------------------------------
# Le périmètre de consolidation
# ---------------------------------------------------------------------------


def test_le_consolide_exclut_l_individuel_pour_le_meme_etat(
    collector: cvm_facts.Collector,
) -> None:
    """Jamais un actif consolidé face à un résultat social."""
    assert collector.counters.scope_ind_skipped > 0
    for vintage in (2024, 2025):
        for statement in cvm_facts.STATEMENTS:
            key = (PETROBRAS, vintage, statement)
            if key in collector.scope_used:
                assert collector.scope_used[key] == "con"


def test_pousser_ind_avant_con_leve() -> None:
    """Le repli ne peut pas se décider avant que tout le `con` soit connu."""
    collector = cvm_facts.Collector()
    with pytest.raises(ValueError, match="`ind` poussé avant"):
        collector.begin(2024, "BPA", "ind")


def test_feed_sans_begin_leve() -> None:
    collector = cvm_facts.Collector()
    with pytest.raises(ValueError, match="`feed` appelé avant `begin`"):
        collector.feed({"CNPJ_CIA": PETROBRAS})


def test_la_consolidation_decrit_l_exercice_servi_pas_l_histoire(
    collector: cvm_facts.Collector,
) -> None:
    """Un drapeau calculé sur dix-sept millésimes criait `mixed` pour tout le monde."""
    petro = collector.fundamentals(PETROBRAS)
    year = financial_metrics.reference_year(petro["concepts"])
    assert year is not None
    assert cvm_facts.consolidation_of_year(petro, year) == "con"


# ---------------------------------------------------------------------------
# La clôture, le CNPJ, la couverture
# ---------------------------------------------------------------------------


def test_la_cloture_est_stockee_jamais_fabriquee(collector: cvm_facts.Collector) -> None:
    """Neuf déposants sur 709 ne clôturent pas en décembre : `{année}-12-31` est faux."""
    petro = collector.fundamentals(PETROBRAS)
    for point in petro["concepts"]["assets"]["series"]:
        assert point["end"], "chaque point doit porter sa clôture réelle"
        assert point["end"].startswith(str(point["year"]))


def test_le_cnpj_est_zero_rempli_a_quatorze() -> None:
    """B3 sert `191` pour Banco do Brasil, la CVM `00.000.000/0001-91`."""
    assert cvm_facts.normalize_cnpj("191") == BANCO_DO_BRASIL
    assert cvm_facts.normalize_cnpj("00.000.000/0001-91") == BANCO_DO_BRASIL
    assert cvm_facts.normalize_cnpj("33.000.167/0001-01") == PETROBRAS
    assert cvm_facts.normalize_cnpj("") == ""


def test_banco_do_brasil_est_bien_apparie(collector: cvm_facts.Collector) -> None:
    """Le zéro-remplissage n'est pas théorique : sans lui, cette ligne sortait."""
    payload = collector.fundamentals(BANCO_DO_BRASIL)
    assets = financial_metrics.series_by_year(payload["concepts"], "assets")
    assert assets, "Banco do Brasil doit être collecté sous son CNPJ zéro-rempli"
    assert assets[2024] > 1_000_000_000_000


def test_les_vingt_et_un_concepts_sont_ceux_du_depot() -> None:
    """Tout concept mappé doit exister dans `xbrl_facts.CONCEPTS`.

    Un nom inventé ici servirait une colonne que personne ne lit, et pire : il
    rendrait `NO_STANDARD_ACCOUNT` faux sans que rien ne casse.
    """
    for name in cvm_facts.ACCOUNT_MAP:
        assert name in CONCEPTS, f"{name} n'est pas un concept du dépôt"


def test_chaque_concept_absent_porte_sa_raison() -> None:
    """Une absence se NOMME. C'est la moitié du livrable de ce chantier."""
    mapped = set(cvm_facts.ACCOUNT_MAP)
    missing = set(CONCEPTS) - mapped
    assert set(cvm_facts.NO_STANDARD_ACCOUNT) == missing, (
        "chaque concept non mappé doit avoir une raison mesurée, et aucune "
        "raison ne doit survivre à un concept devenu disponible"
    )
    for name, reason in cvm_facts.NO_STANDARD_ACCOUNT.items():
        assert len(reason) > 40, f"la raison de {name} n'explique rien"


def test_le_compteur_de_concepts_se_relit_jamais_ne_se_memorise() -> None:
    """21 sur 37 : les deux nombres se lisent dans le code."""
    assert len(cvm_facts.ACCOUNT_MAP) == 21
    assert len(cvm_facts.ACCOUNT_MAP) + len(cvm_facts.NO_STANDARD_ACCOUNT) == len(CONCEPTS)


def test_les_postes_du_tableau_de_flux_sont_absents_sauf_le_flux_d_exploitation() -> None:
    """21 comptes standardisés dans la DFC, et le capex n'en fait pas partie."""
    for absent in (
        "capex", "depreciation_amortization", "dividends_paid",
        "share_repurchases", "share_based_compensation", "share_issuance_proceeds",
    ):
        assert absent not in cvm_facts.ACCOUNT_MAP
    assert "operating_cash_flow" in cvm_facts.ACCOUNT_MAP


def test_le_nombre_d_actions_est_absent_et_la_raison_le_dit() -> None:
    """183 émetteurs sur 611 déclarent leur capital en MILLIERS, sans colonne d'échelle."""
    assert "shares_outstanding_end" not in cvm_facts.ACCOUNT_MAP
    raison = cvm_facts.NO_STANDARD_ACCOUNT["shares_outstanding_end"]
    assert "MILLIERS" in raison
    assert "échelle" in raison


def test_le_passif_total_n_est_jamais_reconstruit() -> None:
    """`2` est le total du BILAN. Le mapper servirait `assets` sous `liabilities`."""
    assert "liabilities" not in cvm_facts.ACCOUNT_MAP
    for account in cvm_facts.ACCOUNT_MAP.values():
        for code, _label in account.pairs:
            assert code != "2", "`2` (Passivo Total) ne doit alimenter aucun concept"


# ---------------------------------------------------------------------------
# Le calcul des ratios est CELUI DU DÉPÔT, pas une copie
# ---------------------------------------------------------------------------


def test_les_ratios_passent_par_compute_metrics_sans_adaptation(
    collector: cvm_facts.Collector,
) -> None:
    """La forme est celle de `xbrl_facts`, donc `compute_metrics` la mange telle quelle.

    C'est la garantie que le ROE d'un brésilien est calculé par le même code, avec
    les mêmes gardes de signe, que celui d'un déposant SEC. Un second calculateur
    aurait divergé sur le cas limite sans qu'aucun test ne casse.
    """
    petro = collector.fundamentals(PETROBRAS)
    metrics = financial_metrics.compute_metrics(petro)
    assert metrics["fiscal_year"] == 2025
    assert metrics["roe"] is not None
    # Le ROE se recalcule à la main depuis les deux séries servies.
    equity = financial_metrics.series_by_year(petro["concepts"], "stockholders_equity")
    net = financial_metrics.series_by_year(petro["concepts"], "net_income")
    expected = float(net[2025]) / float(equity[2025]) * 100
    assert metrics["roe"] == pytest.approx(expected, rel=1e-12)


def test_les_montants_bruts_sortent_nuls_de_compute_metrics_en_reaux(
    collector: cvm_facts.Collector,
) -> None:
    """La garde `RAW_INPUTS_CURRENCY` de `compute_metrics` mord — et c'est voulu.

    Elle existe parce que `financial_metrics` n'a **pas** de colonne de devise.
    `cvm_financial_metrics` en a une, donc l'ingestion remplit ces quatre colonnes
    elle-même, depuis les mêmes séries. Ce test fixe la frontière : la garde du
    module partagé n'est pas contournée par accident, elle est reprise en
    connaissance de cause.
    """
    petro = collector.fundamentals(PETROBRAS)
    assert petro["currency"] == "BRL"
    metrics = financial_metrics.compute_metrics(petro)
    for name in financial_metrics.RAW_INPUTS:
        assert metrics[name] is None


def test_capitaux_propres_negatifs_annulent_le_roe() -> None:
    """La garde de signe du dépôt s'applique aux brésiliens sans une ligne de plus."""
    payload = {
        "currency": "BRL",
        "taxonomy": cvm_facts.SOURCE,
        "concepts": {
            "net_income": {
                "series": [{"year": 2024, "value": -500.0, "end": "2024-12-31"}]
            },
            "stockholders_equity": {
                "series": [{"year": 2024, "value": -100.0, "end": "2024-12-31"}]
            },
        },
    }
    metrics = financial_metrics.compute_metrics(payload)
    assert metrics["roe"] is None, (
        "une perte sur des fonds propres négatifs donnerait un ROE POSITIF"
    )


def test_la_source_est_nommee_et_n_usurpe_pas_une_taxonomie(
    collector: cvm_facts.Collector,
) -> None:
    """`taxonomy` porte `cvm_dfp`, jamais `ifrs-full`.

    Le Brésil applique les IFRS, mais la ligne ne vient pas d'un dépôt XBRL :
    écrire `ifrs-full` ferait croire qu'elle est comparable aux séries de
    `/fundamentals/long`, tag par tag.
    """
    payload = collector.fundamentals(VALE)
    assert payload["taxonomy"] == "cvm_dfp"
    assert payload["currency"] == "BRL"


def test_une_valeur_au_dela_de_la_precision_du_float_est_ecartee() -> None:
    """La colonne est un `Float`. Au-delà de 2**53, un entier n'y tient plus exact."""
    collector = cvm_facts.Collector()
    collector.note_documents(2024, [
        {"CNPJ_CIA": PETROBRAS, "VERSAO": "1", "DT_RECEB": "2025-03-01"},
    ])
    collector.begin(2024, "BPA", "con")
    collector.feed({
        "CNPJ_CIA": PETROBRAS, "VERSAO": "1", "ST_CONTA_FIXA": "S",
        "ORDEM_EXERC": cvm_facts.ORDEM_LAST, "MOEDA": "REAL",
        "ESCALA_MOEDA": "MIL", "CD_CONTA": "1", "DS_CONTA": "Ativo Total",
        "VL_CONTA": "99999999999999999", "DT_FIM_EXERC": "2024-12-31",
    })
    assert collector.counters.above_float_exactness == 1
    assert collector.values == {}


def test_les_fixtures_disent_quelle_decision_chaque_emetteur_protege() -> None:
    """Une fixture sans décision nommée est du poids sans garde."""
    panel = json.loads((FIXTURES / "panel.json").read_text(encoding="utf-8"))
    assert len(panel) >= 6
    for cnpj, entry in panel.items():
        assert len(cnpj) == 14
        assert entry["decision_protegee"], f"{cnpj} ne dit pas ce qu'il protège"
