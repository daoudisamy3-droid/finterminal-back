"""D248 — le symbole non vérifié, aux deux endroits où l'audit l'a trouvé.

`app/utils/symbol_guard.py` porte deux gardes de natures OPPOSÉES, et ces tests
vérifient surtout qu'elles ne sont pas confondues :

- bâtir une URL exige de **refuser** ce qu'on ne reconnaît pas (F7, HIGH) ;
- journaliser exige de **ne jamais refuser** (F60 + 9 variantes, LOW) — un
  journal qui lève sur une entrée hostile perd la trace de l'attaque qu'il
  devait enregistrer.

Aucun réseau : la route est exercée avec `relay_get` remplacé par un espion.
"""

from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient

from app import routing
from app.utils.symbol_guard import SYMBOL_MAX_LENGTH, est_un_symbole_sur, pour_journal

# Des symboles RÉELLEMENT servis par le dépôt, pris dans le portefeuille, la
# table des matières premières et les mesures de `CLAUDE.md`. Si la garde en
# refusait un seul, elle casserait une page qui marche aujourd'hui.
SYMBOLES_REELS = [
    "RIO", "EOG", "VOXR", "CRWD", "NVO",      # portefeuille
    "AIXA.DE", "ISDW.L", "NESN.SW", "6525.T", "VUSA.L",  # places étrangères
    "BRK.B", "BC-PC",                          # catégories d'actions
    "GC=F", "CL=F", "BZ=F", "NG=F", "HG=F",    # PORTFOLIO_COMMODITY_MAPPING
    "^GSPC",                                   # indices
]


@pytest.mark.parametrize("symbole", SYMBOLES_REELS)
def test_la_garde_n_ecarte_AUCUN_symbole_reellement_servi(symbole: str) -> None:
    assert est_un_symbole_sur(symbole), (
        f"{symbole} est servi par le dépôt : le refuser casserait une page qui marche"
    )


# Chacun change le SENS d'un chemin d'URL, et c'est par là que F7 passe.
@pytest.mark.parametrize("hostile", [
    "RIO?x=1",            # ouvre une query string
    "RIO#frag",           # tronque le chemin
    "RIO/tear-sheet",     # change de route — l'auto-relais
    "RIO%2Fquote",        # la même chose, déjà encodée
    "RIO QUOTE",          # espace
    "RIO\nquote",         # saut de ligne
    "RIO\r\nquote",
    "RIO\x00",            # octet nul
    "..",                 # remontée de chemin
    "",                   # vide
])
def test_la_garde_refuse_ce_qui_change_le_sens_d_un_chemin(hostile: str) -> None:
    assert not est_un_symbole_sur(hostile)


def test_la_garde_borne_la_longueur_sur_celle_de_la_watchlist() -> None:
    """Deux bornes différentes pour la même notion finiraient par diverger."""
    from app.routes.watchlist import SYMBOL_MAX_LENGTH as borne_watchlist

    assert SYMBOL_MAX_LENGTH == borne_watchlist
    assert est_un_symbole_sur("A" * SYMBOL_MAX_LENGTH)
    assert not est_un_symbole_sur("A" * (SYMBOL_MAX_LENGTH + 1))


def test_la_barre_oblique_est_refusee_et_ce_n_est_pas_un_oubli() -> None:
    """C'est elle que F7 exploite. L'admettre un jour demandera de l'encoder."""
    assert not est_un_symbole_sur("BRK/B")


# ---------------------------------------------------------------- le journal

@pytest.mark.parametrize("coupure", ["\n", "\r", "\r\n", "\v", "\f", "\x85",
                                     " ", " "])
def test_aucune_coupure_de_ligne_ne_survit_au_passage_au_journal(coupure: str) -> None:
    rendu = pour_journal(f"RIO{coupure}INFO faux message")
    assert coupure not in rendu
    assert "⏎" in rendu, "la tentative doit LAISSER UNE TRACE, pas disparaître"


def test_le_journal_ne_leve_JAMAIS_quoi_qu_on_lui_donne() -> None:
    """Un journal qui lève sur une entrée hostile perd ce qu'il devait écrire."""
    for valeur in (None, 0, b"\xff", object(), "\x00" * 10, "é" * 500, []):
        assert isinstance(pour_journal(valeur), str)


def test_le_journal_borne_la_longueur_et_le_dit() -> None:
    rendu = pour_journal("A" * 5000)
    assert len(rendu) == SYMBOL_MAX_LENGTH + 1
    assert rendu.endswith("…")


def test_un_symbole_propre_traverse_le_journal_INCHANGE() -> None:
    """Sinon la garde rendrait les journaux plus difficiles à lire qu'avant."""
    for symbole in SYMBOLES_REELS:
        assert pour_journal(symbole) == symbole


# ------------------------------------------------- les deux points d'emploi

def test_routing_journalise_le_symbole_ASSAINI_et_appelle_la_source_avec_le_BRUT(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """La garde ne doit toucher QUE le journal, jamais ce qui part aux sources.

    Les deux fonctions sont exercées parce qu'elles ne passent PAS le symbole de
    la même façon : `try_sources` le transmet à chaque source (`func(symbol)`),
    `try_sources_chain` ne le prend que pour journaliser. Les signatures sont
    relues dans le code — `try_sources_chain(sources, symbol)`, sources d'abord.
    """
    import asyncio

    hostile = "RIO\nINFO:ligne forgée par l'appelant"

    # a) try_sources : la source DOIT recevoir le symbole brut, intact.
    vus: list[str] = []

    async def source_avec_symbole(symbole: str):
        vus.append(symbole)
        return {"ok": True}

    with caplog.at_level(logging.INFO, logger="app.routing"):
        asyncio.run(routing.try_sources(
            hostile, "quote", {"faux": source_avec_symbole}, plan=["faux"]
        ))
    assert vus == [hostile], "la source doit recevoir le symbole BRUT, intact"

    # b) try_sources_chain : ses sources ne prennent aucun argument.
    async def source_sans_argument():
        return None

    with caplog.at_level(logging.INFO, logger="app.routing"):
        asyncio.run(routing.try_sources_chain([("faux", source_sans_argument)], hostile))

    assert caplog.records, "les deux fonctions journalisent, le test serait vide sinon"
    for enregistrement in caplog.records:
        message = enregistrement.getMessage()
        # LE point : pas que le texte hostile disparaisse — il doit RESTER
        # visible — mais qu'il ne puisse pas commencer une ligne. Une ligne de
        # journal forgée se reconnaît à ce qu'elle a son propre début de ligne.
        assert "\n" not in message, (
            "aucune ligne de journal ne doit porter un saut de ligne de l'appelant"
        )
        if "ligne forgée" in message:
            assert not message.startswith("INFO:"), "ligne de journal forgée"
            assert "⏎INFO:ligne forgée" in message, (
                "le texte hostile doit rester visible, précédé de la marque de "
                "coupure neutralisée — une tentative effacée proprement ne laisse "
                "rien à relire"
            )


def test_tear_sheet_refuse_AVANT_de_relayer_quoi_que_ce_soit(monkeypatch) -> None:
    """Le point de F7 : l'auto-relais ne doit même pas être tenté.

    Un 404 rendu APRÈS huit relais aurait déjà payé l'amplification — et
    l'appel de boucle porte la clé partagée.
    """
    from app.routes import ticker as module_ticker

    appels: list[str] = []

    async def espion(chemin, *a, **k):
        appels.append(chemin)
        return {"http_status": 200, "body": {}}

    monkeypatch.setattr(module_ticker, "relay_get", espion)

    from app.main import app

    with TestClient(app) as client:
        reponse = client.get("/api/v1/ticker/RIO%3Fx=1/tear-sheet")

    assert reponse.status_code == 404
    assert appels == [], f"aucun relais ne devait partir, vu {appels}"
