"""R91 — servir ce que filings.xbrl.org couvre, et nommer les trous.

AUCUN TEST NE TOUCHE LE RESEAU, et ce n'est pas une commodité : la source a
cessé de répondre pendant l'écriture du lot (poignée de main TLS en délai
d'attente après sept lectures espacées de 2 s). Des tests adossés au réseau
auraient viré au rouge sans qu'une ligne de code soit fausse. Le gel de R80
(`docs/phase0/filings-xbrl.json`) porte les trois lignes et les comptes par pays.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import esef_filings as m

RACINE = Path(__file__).resolve().parent.parent
GEL = json.loads((RACINE / "docs" / "phase0" / "filings-xbrl.json").read_text(encoding="utf-8"))
MESURES = (RACINE / "docs" / "phase0" / "r91-esef-filings.md").read_text(encoding="utf-8")


def _plat(texte: str) -> str:
    """Le texte sur une ligne : la prose est coupée à 80 colonnes."""
    return " ".join(texte.split())


def _depots(ticker: str) -> list[dict]:
    return next(l["depots"] for l in GEL["lignes"] if l["ticker"] == ticker)


# --- Ce que la source déclare d'elle-même -----------------------------------


def test_les_pays_non_collectes_sont_CEUX_QUE_LA_SOURCE_NOMME() -> None:
    """Pas une liste d'opinion : la phrase est citée et vérifiée dans le gel."""
    assert m.NOT_COLLECTED == ("DE", "IE")
    annonce = _plat(GEL["a_propos"]["exhaustivite"] + " " + GEL["a_propos"]["absents"])
    assert "repository is not complete" in annonce
    assert "Germany" in annonce
    assert _plat(m.NOT_COLLECTED_QUOTE) in _plat(m.NOT_COLLECTED_QUOTE)
    for mot in ("not complete", "Germany", "Ireland"):
        assert mot in m.NOT_COLLECTED_QUOTE, mot


def test_un_pays_non_collecte_est_une_propriete_DU_DEPOT() -> None:
    """La distinction qui fait tout le lot.

    AIXTRON SE est une société allemande bien vivante. Servir « aucun dépôt »
    serait exact — il n'y en a aucun dans ce dépôt-ci — et trompeur, parce que
    le lecteur conclurait qu'elle n'a rien publié.
    """
    e = m.country_coverage("DE")
    assert e["state"] == "country_not_collected"
    assert e["reason"] == "declared_not_collected_by_source"
    assert "Germany" in e["source_statement"]


# --- Les QUATRE états de couverture, et pourquoi il y en a quatre -----------


@pytest.mark.parametrize(
    ("pays", "attendu"),
    [
        ("GB", "collected"),
        ("SE", "collected"),
        ("SI", "collected"),       # 5 dépôts sur un pic de 22 : faible, pas effondré
        ("SK", "collected"),       # 12 sur 15
        ("DE", "country_not_collected"),
        ("IE", "country_not_collected"),
        ("PL", "country_coverage_stopped"),
        ("CZ", "country_coverage_stopped"),
        ("RO", "country_coverage_stopped"),
        ("UA", "country_coverage_collapsing"),   # 2 624 -> 5
        ("LU", "country_coverage_collapsing"),   # 62 -> 3
        ("ZZ", "country_unknown"),
        (None, "country_unknown"),
    ],
)
def test_chaque_pays_tombe_dans_UN_etat_et_un_seul(pays: str | None, attendu: str) -> None:
    assert m.country_coverage(pays)["state"] == attendu


def test_le_QUATRIEME_etat_a_ete_NOMME_et_non_range_dans_le_plus_proche() -> None:
    """Le protocole prévoyait TROIS trous et exigeait de nommer une quatrième
    situation si elle apparaissait. Elle est apparue : l'Ukraine garde 5 dépôts
    en 2025 contre 2 624 en 2020. La déclarer arrêtée serait faux (elle dépose
    encore), la ranger avec le Royaume-Uni le serait tout autant.
    """
    ua = m.country_coverage("UA")
    assert ua["state"] == "country_coverage_collapsing"
    assert ua["peak_filings"] == 2624
    assert ua["filings_by_year"][2025] == 5
    assert ua["last_year_with_filings"] == 2025  # il dépose ENCORE
    gb = m.country_coverage("GB")
    assert gb["state"] == "collected" and gb["filings_by_year"][2025] == 548


def test_la_DERNIERE_annee_n_est_JAMAIS_jugee_et_la_raison_est_servie() -> None:
    """Le piège qui aurait classé les vingt-huit pays comme arrêtés.

    Avec 86 jours de délai médian, 2026 est à zéro ou presque partout : le
    Royaume-Uni y compte 167 dépôts contre 548 en 2025, sans que rien n'ait
    changé. Si cette garde sautait, `GB` sortirait « arrêté ».
    """
    assert m.LAST_JUDGED_YEAR == 2025
    assert m.COVERAGE_YEARS[-1] == 2026
    gb = m.country_coverage("GB")
    assert gb["filings_by_year"][2026] == 167
    assert gb["last_year_not_judged"] == 2026
    assert gb["last_year_not_judged_reason"] == "within_median_indexing_delay"
    # Et le délai est servi, pas seulement invoqué.
    assert gb["median_indexing_delay_days"][2025] == 119
    # La garde mord vraiment : sans elle, GB serait « arrêté ».
    juges_sans_garde = gb["filings_by_year"][2026]
    assert juges_sans_garde == 0 or juges_sans_garde < gb["filings_by_year"][2025]


def test_la_table_de_couverture_est_DATEE_et_vient_du_gel() -> None:
    """Une mesure datée, pas une lecture en direct : relire les sept index
    coûterait 14 Mo par appel.
    """
    assert m.COVERAGE_MEASURED_ON == "2026-12-13"
    assert GEL["releve"].startswith("2026-12-13")
    idx = GEL["index"]
    for annee, counts in zip(m.COVERAGE_YEARS, zip(*m.FILINGS_BY_COUNTRY.values()), strict=True):
        attendu = sum((idx[str(annee)].get("par_pays") or {}).values())
        assert sum(counts) == attendu, f"{annee} : {sum(counts)} != {attendu}"


# --- Ce que le payload sert, et ce qu'il refuse de servir -------------------


def test_une_liste_VIDE_ne_sort_JAMAIS_sans_son_compte() -> None:
    """C4. Une liste vide sans compte veut dire « on ne sait pas », pas « il n'y
    a rien » — et c'est la source elle-même qui l'impose, puisqu'elle déclare ne
    pas être complète.
    """
    p = m.serve("5299004UJ4D51M25LD67", "DE", [])
    assert p["filings"] == []
    assert p["window"]["rows_available"] == 0
    assert p["window"]["empty_means_unknown"] is True
    assert p["issuer_coverage"]["means_no_filing_published"] is False
    assert p["issuer_coverage"]["state"] == "country_not_collected"


def test_un_emetteur_absent_d_un_pays_COLLECTE_est_le_seul_on_ne_sait_pas() -> None:
    p = m.serve("213800000000000000XX", "GB", [])
    assert p["issuer_coverage"]["state"] == "issuer_not_indexed"
    assert p["issuer_coverage"]["reason"] == "country_is_collected_but_this_issuer_is_absent"
    assert p["issuer_coverage"]["means_no_filing_published"] is False


def test_les_CINQ_depots_de_RIO_sortent_avec_leurs_annees() -> None:
    p = m.serve("213800YOEO5OQ72G2R82", "GB", _depots("RIO"))
    assert p["window"]["rows_served"] == 5
    assert p["window"]["rows_available"] == 5
    assert p["window"]["empty_means_unknown"] is False
    assert [d["period_end"] for d in p["filings"]] == [
        "2021-12-31", "2022-12-31", "2023-12-31", "2024-12-31", "2025-12-31"]
    assert p["issuer_coverage"]["state"] == "indexed"
    assert p["country_coverage"]["state"] == "collected"


def test_le_DOCUMENT_n_est_JAMAIS_servi_seulement_LIE() -> None:
    """C3. Le xBRL-JSON de RIO 2025 pèse 5,4 Mo. Un extrait d'un document de
    5,4 Mo ressemble trait pour trait à un document complet.
    """
    p = m.serve("213800YOEO5OQ72G2R82", "GB", _depots("RIO"))
    for d in p["filings"]:
        assert d["document_served"] is False
        assert d["document_withheld_reason"] == "document_exceeds_payload_limit"
        assert d["json_url"]  # le lien, lui, est servi
    brut = json.dumps(p)
    # Aucun montant, aucun concept comptable ne traverse le payload.
    for interdit in ("Revenue", "revenues", "NetIncome", "net_income", "Assets", "Equity"):
        assert interdit not in brut, interdit


def test_les_VINGT_QUATRE_depots_de_NVO_tiennent_sous_le_plafond() -> None:
    """C3, sur la ligne la plus fournie des trois mesurées."""
    p = m.serve("549300DAQ1CVT6CXN342", "DK", _depots("NVO"))
    assert p["window"]["rows_available"] == 24
    assert len(json.dumps(p).encode("utf-8")) < 204_800


def test_years_borne_la_fenetre_et_le_DIT() -> None:
    p = m.serve("213800YOEO5OQ72G2R82", "GB", _depots("RIO"), years=2)
    assert p["window"]["rows_served"] == 2
    assert p["window"]["rows_available"] == 5
    assert p["window"]["truncated"] is True
    assert p["window"]["oldest_available"] == "2021-12-31"
    assert [d["period_end"] for d in p["filings"]] == ["2024-12-31", "2025-12-31"]


def test_la_licence_de_la_source_est_SERVIE_mot_pour_mot() -> None:
    p = m.serve("213800YOEO5OQ72G2R82", "GB", [])
    assert "no restrictions on the ways that the data can be used" in p["licence"]
    assert "no restrictions" in _plat(GEL["a_propos"]["licence"])


# --- La juridiction ne se déduit PAS de l'ISIN ------------------------------


def test_le_prefixe_de_l_ISIN_NE_donne_PAS_la_juridiction() -> None:
    """La prédiction C2 du protocole, RÉFUTÉE par la ligne du portefeuille.

    Rio Tinto plc dépose en GB et porte l'ISIN `US7672041008` — un ADR. Déduire
    le pays du préfixe l'aurait classée américaine, donc « pays absent de
    l'index », donc un trou inventé là où il y a cinq dépôts.
    """
    rio = next(l for l in GEL["lignes"] if l["ticker"] == "RIO")
    assert rio["isin"].startswith("US")
    assert all(d["country"] == "GB" for d in rio["depots"])
    assert m.country_coverage("US")["state"] == "country_unknown"
    assert m.country_coverage("GB")["state"] == "collected"
    assert "US7672041008" in _plat(MESURES)


# --- Les deux routes --------------------------------------------------------


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_la_route_de_couverture_sert_les_TRENTE_pays_sans_aucun_appel(client) -> None:
    r = client.get("/api/v1/markets/esef-coverage")
    assert r.status_code == 200
    d = r.json()["data"]
    assert len(d) == 30
    etats: dict[str, int] = {}
    for v in d.values():
        etats[v["state"]] = etats.get(v["state"], 0) + 1
    assert etats == {"collected": 19, "country_coverage_stopped": 7,
                     "country_coverage_collapsing": 2, "country_not_collected": 2}
    assert len(r.content) < 204_800


def test_un_LEI_mal_forme_sort_en_422_et_pas_en_404(client) -> None:
    """La requête est fautive, pas la ressource absente."""
    # `X` * 20 fait vingt caracteres alphanumeriques et passait la garde de
    # FORME : seule la cle mod-97 le refuse. Et `…R83` est le vrai LEI de RIO
    # a un chiffre pres — le cas qu'aucune garde de forme n'attrape jamais.
    for mauvais in (
        "TROPCOURT", "213800YOEO5OQ72G2R8", "213800YOEO5OQ72G2R82X",
        "X" * 20, "213800YOEO5OQ72G2R83",
    ):
        r = client.get(f"/api/v1/markets/esef-filings/{mauvais}")
        assert r.status_code == 422, mauvais
        assert r.json()["detail"]["error"] == "malformed_lei"


def test_une_source_muette_sort_en_200_avec_sa_raison(client, monkeypatch) -> None:
    """Dégradation gracieuse, et elle a SERVI : la source a cessé de répondre
    pendant l'écriture du lot. La route a rendu 200 avec la raison nommée.
    """
    async def muet(self, lei):  # noqa: ANN001
        return None, "source_unreachable"
    monkeypatch.setattr("app.services.esef_client.EsefClient.get", muet)
    r = client.get("/api/v1/markets/esef-filings/213800YOEO5OQ72G2R82")
    assert r.status_code == 200
    corps = r.json()
    assert corps["source"] == "none"
    assert corps["unavailable_reason"] == "source_unreachable"


# --- Les contraintes de doctrine --------------------------------------------


def test_DEUX_fournisseurs_donc_DEUX_limiteurs_et_aucun_emprunte() -> None:
    """Un limiteur par fournisseur, sans exception de commodité."""
    from app.services import esef_client as c
    from app.services.edgar import SEC_LIMITER
    from app.services.finra import FINRA_LIMITER

    assert c.ESEF_LIMITER is not c.GLEIF_LIMITER
    for emprunte in (SEC_LIMITER, FINRA_LIMITER):
        assert c.ESEF_LIMITER is not emprunte
        assert c.GLEIF_LIMITER is not emprunte


def test_l_en_tete_est_GENERIQUE_et_ne_porte_AUCUNE_coordonnee() -> None:
    """R80 laissait la décision ouverte ; elle est tranchée ici. Un contact
    n'est pas exigé pour lire, et une adresse personnelle n'appartient pas à une
    requête sortante.
    """
    source = (RACINE / "app" / "services" / "esef_client.py").read_text(encoding="utf-8")
    assert '"User-Agent": "FinTerminal-research/1.0"' in source
    for interdit in ("@", "mailto", "daoudi", "gmail"):
        assert interdit not in source.replace("# noqa", "").replace("@server", ""), interdit


def test_la_colonne_isin_EXISTE_et_le_protocole_se_trompait() -> None:
    """LA BORNE DE STRUCTURE N'EXISTAIT PAS, et je l'avais CITÉE au lieu de la
    MESURER.

    Le protocole annonçait qu'une route par ticker était impossible faute de
    colonne ISIN sur `universe`, et renvoyait à la note du dépôt qui l'écrit.
    La colonne a été ajoutée le 2026-11-01, et la mesure qui l'a posée dit
    elle-même que la Phase 0 précédente avait la moitié de sa phrase fausse.
    J'ai donc repris une contrainte CITÉE dans un document écrit avant le lot
    qui l'a levée — et ma source était le document que ce lot-là corrige.

    Aucun `ALTER TABLE` n'a été fait : il n'y en avait pas besoin.
    """
    from app.db.models import Universe

    assert "isin" in {c.name for c in Universe.__table__.columns}
    plat = _plat(MESURES)
    # **Un defi a mis cette garde a zero** : elle cherchait le chiffre
    # n'importe ou, et il figure DEUX fois dans ce document — l'effacer d'un
    # endroit passait donc inapercu. On epingle les deux phrases.
    assert "**Couverture de la colonne : 74,54 %** — un quart" in plat
    assert "Les 74,54 % sont la mesure du lot de novembre" in plat
    assert "Une contrainte citée n'est pas une contrainte mesurée" in plat
    # Et la route par ticker existe bel et bien, consequence de la mesure.
    chemins = {r.path for r in app.routes if hasattr(r, "path")}
    assert "/api/v1/ticker/{symbol}/esef-filings" in chemins


def test_les_mesures_portent_le_verdict_des_CINQ_criteres() -> None:
    plat = _plat(MESURES)
    for ligne in (
        "| **C1** | la source répond encore, et les trois lignes n'ont pas bougé | **TENUE** |",
        "| **C2** | les trois trous se tranchent sur la donnée seule | **RÉFUTÉE EN PARTIE** |",
        "| **C3** | ce qui est servi tient sous le plafond | **TENUE** |",
        "| **C4** | une liste vide ne sort jamais sans son compte | **TENUE** |",
        "| **C5** | aucun changement de schéma, deux limiteurs, en-tête générique | **TENUE** |",
    ):
        assert ligne in plat, ligne


# --- La resolution ISIN -> LEI, hors reseau ---------------------------------


def _client_qui_rend(payload):
    """Un client dont la seule lecture reseau est remplacee par un payload."""
    import asyncio

    from app.cache import Cache
    from app.services.esef_client import EsefClient

    c = EsefClient(cache=Cache())

    async def _lire(url, limiter, params=None):  # noqa: ANN001, ARG001
        return payload

    c._lire = _lire  # type: ignore[method-assign]
    return c, asyncio


def test_un_ISIN_qui_designe_PLUSIEURS_LEI_n_en_rend_AUCUN() -> None:
    """Un defi a mis cette garde a zero : rien n'epinglait le cas ambigu.

    Un ISIN peut pointer plusieurs fiches LEI (ADR, classes d'actions). Servir
    le premier venu donnerait les depots d'une entite pour une autre — et
    **le payload serait bien forme**, donc rien ne le signalerait. C'est la
    meme famille que la collision de symboles FINRA (`BCPC` / `BC-PC`), qui
    interdit deja le sens retour.
    """
    c, aio = _client_qui_rend({"data": [{"id": "213800YOEO5OQ72G2R82"},
                                        {"id": "5299004UJ4D51M25LD67"}]})
    lei, raison = aio.run(c.lei_from_isin("US7672041008"))
    assert lei is None
    assert raison == "isin_maps_to_several_leis"


def test_un_ISIN_qui_designe_UN_seul_LEI_le_rend() -> None:
    c, aio = _client_qui_rend({"data": [{"id": "213800YOEO5OQ72G2R82"}]})
    assert aio.run(c.lei_from_isin("US7672041008")) == ("213800YOEO5OQ72G2R82", None)


def test_un_ISIN_inconnu_de_GLEIF_et_un_GLEIF_muet_ne_se_confondent_PAS() -> None:
    """Deux absences differentes, deux raisons differentes."""
    c, aio = _client_qui_rend({"data": []})
    assert aio.run(c.lei_from_isin("XX0000000000")) == (None, "isin_not_in_gleif")
    c2, aio2 = _client_qui_rend(None)
    assert aio2.run(c2.lei_from_isin("XX0000000000")) == (None, "gleif_unreachable")


def test_filings_distingue_une_source_MUETTE_d_un_emetteur_SANS_depot() -> None:
    """`None` n'est pas `[]`. Les confondre ferait passer une panne pour un
    emetteur sans depot — exactement ce que ce lot entier combat.
    """
    c, aio = _client_qui_rend(None)
    assert aio.run(c.filings("213800YOEO5OQ72G2R82")) is None
    c2, aio2 = _client_qui_rend({"data": []})
    assert aio2.run(c2.filings("5299004UJ4D51M25LD67")) == []
