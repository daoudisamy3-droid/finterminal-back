"""D276 — les quatre points a mesurer, et un seul etait un defaut.

La dette demandait quatre MESURES avant toute correction. Verdicts :

1. cotation en pence / comptes en livres sur `/ratios` : **JUSTE**, rien a faire.
2. annualisation par racine(252) d'observations fusionnees : **CONFIRME**,
   +1,95 % sur la volatilite, inscrit en D281 — l'approximation est DEJA
   declaree dans le payload, donc elle se nomme avant de se corriger.
3. `market_weight` d'une industrie : **CONFIRME ET CORRIGE ICI**.
4. fenetre de l'indice contre celle du titre : **PAS UN DEFAUT**.

Mesures : `docs/phase0/d276-quatre-mesures.md`.
"""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from typing import Any

import pandas as pd
import pytest

from app.cache import Cache
from app.services import yahoo_discovery
from app.services.risk_metrics import _benchmark_trailing


def frame(rows: list[dict[str, Any]], index: str) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    return df.set_index(index)


# ---------------------------------------------------------------------------
# Point 3 — LE SEUL DEFAUT, et il valait jusqu'a 50 fois trop
# ---------------------------------------------------------------------------
#
# Yahoo appelle `market weight` TROIS grandeurs, et `overview["market_weight"]`
# en est une QUATRIEME selon l'objet qui la porte : part du MARCHE sur un
# secteur, part de son SECTEUR sur une industrie. Mesure du 2026-12-25 :
# `yf.Industry("semiconductors").overview["market_weight"]` vaut 0,31260067 et
# la ligne `semiconductors` de la table `industries` de `yf.Sector("technology")`
# vaut 0,31260067 — ecart 0,00e+00 sur trois industries.
#
# Elle etait passee comme `sector_weight` a `shape_top_companies`, donc
# `weight_in_market` valait une part du SECTEUR sous le nom du MARCHE.

POIDS_INDUSTRIE_DANS_SECTEUR = 0.31260067   # semiconductors dans technology
POIDS_SECTEUR_DANS_MARCHE = 0.32038435      # technology dans le marche US

SOCIETES = [
    {"symbol": "NVDA", "name": "NVIDIA Corporation", "market weight": 0.36296633},
    {"symbol": "AVGO", "name": "Broadcom Inc.", "market weight": 0.20322332},
]


def test_le_champ_dit_DANS_QUOI_le_poids_est_une_part() -> None:
    """`weight_in_sector` sur la page d'une INDUSTRIE designait le mauvais ensemble.

    La colonne somme a 1,0 sur l'industrie (mesure : 1,000000014 sur les 45
    lignes de `semiconductors`), pas sur le secteur.
    """
    secteur = yahoo_discovery.shape_top_companies(
        frame(SOCIETES, "symbol"), POIDS_SECTEUR_DANS_MARCHE, scope="sector"
    )
    industrie = yahoo_discovery.shape_top_companies(
        frame(SOCIETES, "symbol"),
        POIDS_INDUSTRIE_DANS_SECTEUR * POIDS_SECTEUR_DANS_MARCHE,
        scope="industry",
    )
    assert secteur["weight_key"] == "weight_in_sector"
    assert industrie["weight_key"] == "weight_in_industry"
    assert secteur["weight_basis"] == "share_of_sector_market_cap"
    assert industrie["weight_basis"] == "share_of_industry_market_cap"
    assert "weight_in_sector" in secteur["companies"][0]
    assert "weight_in_industry" in industrie["companies"][0]
    # Et le nom qui mentait n'est PLUS la sur l'industrie.
    assert "weight_in_sector" not in industrie["companies"][0]


def test_le_facteur_va_jusqu_au_MARCHE_pas_jusqu_au_PARENT() -> None:
    """Le defaut chiffre : NVDA servie a 11,35 % du marche au lieu de 3,64 %."""
    industrie = yahoo_discovery.shape_top_companies(
        frame(SOCIETES, "symbol"),
        POIDS_INDUSTRIE_DANS_SECTEUR * POIDS_SECTEUR_DANS_MARCHE,
        scope="industry",
    )
    nvda = industrie["companies"][0]
    assert nvda["symbol"] == "NVDA"
    assert nvda["weight_in_industry"] == pytest.approx(0.36296633)
    assert nvda["weight_in_market"] == pytest.approx(0.03635194, abs=1e-8)
    # Ce qui etait servi avant : un seul facteur, donc une part du SECTEUR.
    avant = 0.36296633 * POIDS_INDUSTRIE_DANS_SECTEUR
    assert avant == pytest.approx(0.11346352, abs=1e-8)
    assert avant / nvda["weight_in_market"] == pytest.approx(
        1 / POIDS_SECTEUR_DANS_MARCHE, rel=1e-6
    ), "le facteur d'erreur est l'INVERSE du poids du secteur"


def test_le_facteur_d_erreur_atteint_CINQUANTE_sur_un_petit_secteur() -> None:
    """3,12 sur la technologie, 50,3 sur les services aux collectivites.

    Mesure du 2026-12-25 sur les onze secteurs : le facteur vaut 1 / poids du
    secteur, donc il est d'autant plus grand que le secteur est petit — et
    c'est l'inverse de l'intuition, qui chercherait l'erreur sur les gros.
    """
    for poids, attendu in [(0.320384, 3.1), (0.019893, 50.3), (0.023800, 42.0)]:
        assert 1 / poids == pytest.approx(attendu, abs=0.05)


def test_un_maillon_absent_rend_null_et_NOMME_la_raison() -> None:
    """Un poids de marche faux serait pire qu'absent : il l'etait 50 fois trop."""
    sans = yahoo_discovery.shape_top_companies(
        frame(SOCIETES, "symbol"),
        None,
        scope="industry",
        unavailable_reason="sector_weight_not_yet_read",
    )
    assert sans["companies"][0]["weight_in_market"] is None
    assert sans["weight_in_market_basis"] is None
    assert sans["weight_in_market_unavailable_reason"] == "sector_weight_not_yet_read"
    # Mais la part DANS L'INDUSTRIE reste servie : elle, on la connait.
    assert sans["companies"][0]["weight_in_industry"] == pytest.approx(0.36296633)


def test_le_produit_n_est_JAMAIS_servi_sans_son_nom() -> None:
    """Un produit anonyme est ce qu'un test de `test_sectors_discovery` interdit.

    La premiere version de ce correctif mettait le nom a la charge de
    l'appelant — et au premier essai, l'appelant l'a oublie : le test de
    doctrine est tombe. Le nom DECOULE donc de la portee.
    """
    for scope in ("sector", "industry"):
        out = yahoo_discovery.shape_top_companies(
            frame(SOCIETES, "symbol"), 0.1, scope=scope
        )
        assert out["weight_in_market_basis"], scope
        assert "calcule, non publie" in out["weight_in_market_basis"], scope
        assert out["companies"][0]["weight_in_market"] is not None


class _C(Cache):
    def __init__(self) -> None:
        super().__init__()
        self.d: dict[str, Any] = {}

    async def get(self, k: str) -> Any:
        return self.d.get(k)

    async def set(self, k: str, v: Any, ttl: int) -> None:
        self.d[k] = v


class _Svc(yahoo_discovery.YahooDiscoveryService):
    """Le service, avec les deux lectures Yahoo remplacees par des faits mesures."""

    def __init__(self, poids_secteur: float | None = POIDS_SECTEUR_DANS_MARCHE) -> None:
        super().__init__(_C())
        self.poids_secteur = poids_secteur
        self.appels_secteur = 0

    def _fetch_industry_sync(self, key: str) -> dict[str, Any]:
        return {
            "key": key,
            "name": "Semiconductors",
            "sector_key": "technology",
            "sector_name": "Technology",
            "yahoo_index_symbol": "^YH31130020",
            "weight_in_sector": POIDS_INDUSTRIE_DANS_SECTEUR,
            "weight_in_sector_basis": "share_of_sector_market_cap",
            "weight_in_market": None,
            "weight_in_market_basis": None,
            "weight_in_market_unavailable_reason": "sector_weight_not_yet_read",
            "overview": {"market_weight": POIDS_INDUSTRIE_DANS_SECTEUR},
            "top_companies": yahoo_discovery.shape_top_companies(
                frame(SOCIETES, "symbol"),
                None,
                scope="industry",
                unavailable_reason="sector_weight_not_yet_read",
            ),
        }

    async def get_sector(self, key: str) -> dict[str, Any] | None:
        self.appels_secteur += 1
        if self.poids_secteur is None:
            return None
        return {"overview": {"market_weight": self.poids_secteur}}


def test_la_chaine_industrie_secteur_marche_se_FERME() -> None:
    """La somme des parts de marche des societes = la part de l'industrie.

    Controle d'integrite gratuit, et c'est lui qui prouve que la chaine est
    complete : mesure en reel sur les 45 lignes de `semiconductors`, somme
    0,10015236 contre 0,10015236 pour l'industriE entiere, a l'exces de
    1,4e-8 pres que Yahoo publie lui-meme sur ses poids d'industrie.
    """
    out = asyncio.run(_Svc().get_industry("semiconductors"))
    assert out["weight_in_market"] == pytest.approx(
        POIDS_INDUSTRIE_DANS_SECTEUR * POIDS_SECTEUR_DANS_MARCHE
    )
    tc = out["top_companies"]
    assert tc["weight_in_market_unavailable_reason"] is None
    somme = sum(l["weight_in_market"] for l in tc["companies"])
    assert somme == pytest.approx(
        out["weight_in_market"] * tc["weights_sum"], rel=1e-9
    )
    for l in tc["companies"]:
        assert l["weight_in_market"] == pytest.approx(
            l["weight_in_industry"] * out["weight_in_market"]
        )


def test_un_secteur_MUET_laisse_vivre_la_page() -> None:
    """Secteur injoignable : le poids de marche manque, le reste est servi."""
    out = asyncio.run(_Svc(poids_secteur=None).get_industry("semiconductors"))
    assert out["weight_in_market"] is None
    assert out["weight_in_market_unavailable_reason"] == "sector_market_weight_unavailable"
    assert out["weight_in_sector"] == pytest.approx(POIDS_INDUSTRIE_DANS_SECTEUR)
    tc = out["top_companies"]
    assert tc["weight_in_market_unavailable_reason"] == "sector_market_weight_unavailable"
    assert all(l["weight_in_market"] is None for l in tc["companies"])
    assert all(l["weight_in_industry"] is not None for l in tc["companies"])


def test_le_poids_du_secteur_passe_par_SON_CACHE() -> None:
    """Un appel sortant de plus par industrie serait le prix a ne pas payer.

    `get_sector` est appele, donc son cache (TTL `yahoo_sectors`, le meme que
    celui de l'industrie) sert sur un secteur deja consulte. Ce test verifie
    qu'on passe bien par lui et non par un second `yf.Sector` en direct.
    """
    svc = _Svc()
    asyncio.run(svc.get_industry("semiconductors"))
    assert svc.appels_secteur == 1


def test_la_version_de_cache_a_BOUGE_avec_la_forme() -> None:
    """Sans le bump, une industrie deja en cache servirait l'ancien nom ET
    l'ancien poids de marche — faux jusqu'a 50 fois — pendant tout le TTL."""
    assert yahoo_discovery.DISCOVERY_CACHE_VERSION == "v2"


# ---------------------------------------------------------------------------
# Point 4 — PAS un defaut : la fenetre est SERVIE
# ---------------------------------------------------------------------------


def test_la_fenetre_de_l_indice_est_SERVIE_quand_elle_differe() -> None:
    """Le report recule chaque borne, et les deux dates sont dans le payload.

    Effet mesure sur un decalage de 3 jours au debut et 1 a la fin d'une
    fenetre de 365 jours : **0,067 point** sur le taux annualise. Et le choix
    du denominateur du TITRE est DELIBERE — les deux taux doivent partager
    leur denominateur pour se comparer. Le cumul, lui, porte bien sur la
    fenetre reelle de l'indice. Ce n'est donc pas un defaut, c'est un
    arbitrage, et il est lisible.
    """
    closes = {}
    j, v = date(2021, 1, 1), 100.0
    while j <= date(2026, 12, 31):
        chome = (date(2025, 12, 22) <= j <= date(2025, 12, 24)) or j == date(2026, 12, 24)
        if not chome:
            closes[j] = v
        v *= 1.0003
        j += timedelta(days=1)

    out = _benchmark_trailing(closes, {"start_date": "2025-12-24", "end_date": "2026-12-24"})
    assert out["start_date"] == "2025-12-21", "jamais une cloture POSTERIEURE"
    assert out["end_date"] == "2026-12-23"
    assert out["unavailable_reason"] is None
    # Le cumul porte sur la fenetre REELLE, l'annualisation sur celle du titre.
    jours_indice = (date(2026, 12, 23) - date(2025, 12, 21)).days
    propre = ((1 + out["cumulative_pct"] / 100) ** (365.0 / jours_indice) - 1) * 100
    assert abs(out["annualized_pct"] - propre) == pytest.approx(0.067, abs=0.005)


def test_sur_un_meme_calendrier_il_n_y_a_AUCUN_decalage() -> None:
    """Et c'est le cas de production : EOG contre ^GSPC, 0 jour d'ecart sur
    les trois horizons (1a, 3a, 5a), mesure le 2026-12-25."""
    closes = {}
    j, v = date(2021, 1, 1), 100.0
    while j <= date(2026, 12, 31):
        closes[j] = v
        v *= 1.0003
        j += timedelta(days=1)
    out = _benchmark_trailing(closes, {"start_date": "2025-12-24", "end_date": "2026-12-24"})
    assert out["start_date"] == "2025-12-24"
    assert out["end_date"] == "2026-12-24"
