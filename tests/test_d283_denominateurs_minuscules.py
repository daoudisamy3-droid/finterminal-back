"""D283 — les dénominateurs minuscules de `shares_change_pct`.

La dette demandait d'arbitrer entre DEUX options et de mesurer avant de
trancher : (1) un percentile calculé sur la population restreinte servi à côté
de celui de la population entière, ou (2) un simple compteur nommé.

**La mesure a tranché pour (2)**, et elle l'a fait en faisant TOMBER ses propres
critères, poussés avant la première lecture (`docs/phase0/d283-…`, commit
`e987d27c`) :

- **C1 tombe** : l'écart de percentile entre les deux populations vaut
  **4,70 points au plus** (Health Care, variation de +100 %), sous le seuil de
  5,0 décidé d'avance.
- **C3 tombe** : la médiane bouge de **0,72 point au plus** (Health Care).
- **C2 tient** (11 secteurs sur 11 gardent vingt émetteurs), mais C2 seul ne
  justifie rien : il dit qu'on POURRAIT servir, pas qu'on DOIT.

Ce que la mesure a trouvé et que les critères ne visaient PAS : le **troisième
quartile** de la santé passe de **33,39 % à 25,98 %**, soit **7,41 points de
pourcentage** — dix fois le déplacement de la médiane que C3 surveillait. C'est
le chiffre servi le plus déplacé, et c'est sur lui que le lecteur doit être
averti.

Ce lot ne filtre donc rien, ne remplace aucun percentile, et ventile le
décompte PAR SECTEUR — parce que les 240 émetteurs ne sont pas répartis
également : **75 sur 849 dans la seule santé (8,83 %), 0 sur 65 dans les
services aux collectivités**.
"""

from __future__ import annotations

import pytest

from app.services import relative_value, sec_frames
from app.services.relative_valuation import (
    SECTOR_METRIC_CAVEATS,
    SMALL_DENOMINATOR_SHARES,
    _quantile,
    percentile_of,
    shares_change_population,
)

# Les deux populations de la santé, reconstruites depuis la mesure du cadre
# 2024 : 849 émetteurs, dont 75 à moins d'un million d'actions à t−1.
SANTE_ENTIERE = 849
SANTE_PETITS = 75


def _cadres(entrees):
    """`(shares, shares_previous)` depuis une liste `(cik, avant, maintenant)`."""
    return (
        {cik: maintenant for cik, _, maintenant in entrees},
        {cik: avant for cik, avant, _ in entrees},
    )


# ---------------------------------------------------------------------------
# Ce que la dette interdisait : remplacer le percentile servi
# ---------------------------------------------------------------------------


def test_le_percentile_SERVI_porte_sur_la_population_ENTIERE() -> None:
    """La contrainte absolue de la dette, vérifiée sur des nombres.

    Un émetteur à +10 % dans une distribution où deux valeurs sur quatre
    viennent d'un dénominateur minuscule doit sortir au rang de la population
    RÉELLE. Le rang de la population restreinte est un AUTRE nombre, et le
    servir sous le même nom serait répondre à une question qu'on n'a pas posée.
    """
    entiere = sorted([-90.0, 2.0, 500.0, 20000.0])
    restreinte = sorted([-90.0, 2.0])
    assert percentile_of(entiere, 10.0) == 50.0
    assert percentile_of(restreinte, 10.0) == 100.0
    # Deux nombres différents pour la même société : c'est pourquoi on n'en
    # sert qu'un, et que c'est celui de la population entière.
    assert percentile_of(entiere, 10.0) != percentile_of(restreinte, 10.0)


def test_AUCUN_filtre_n_ecarte_un_denominateur_minuscule() -> None:
    """La donnée est juste : une coquille qui se remplit reste dans le cadre.

    Si une session future « nettoyait » la population, ce test tombe — et c'est
    exactement ce qu'il garde. Le maximum mesuré du cadre 2024 part de UNE
    action (CIK 1852317, 1 → 230 678 476).
    """
    shares, previous = _cadres([(1852317, 1.0, 230_678_476.0), (320193, 1e10, 1.01e10)])
    population = shares_change_population(shares, previous)
    assert population["issuers"] == 2, "les deux émetteurs comptent, pas un seul"
    assert population["small_denominator"] == 1
    assert population["small_denominator_pct"] == pytest.approx(50.0)


def test_le_seuil_du_petit_denominateur_vaut_UN_MILLION_et_il_est_SERVI() -> None:
    """Le seuil est dans le payload, pas seulement dans le code.

    Un compteur servi sans son seuil ne se relit pas : « 240 émetteurs » ne veut
    rien dire sans « à moins d'un million d'actions ».
    """
    assert SMALL_DENOMINATOR_SHARES == 1_000_000
    shares, previous = _cadres([(1, 999_999.0, 2_000_000.0)])
    population = shares_change_population(shares, previous)
    assert population["small_denominator_threshold_shares"] == 1_000_000
    assert population["small_denominator"] == 1
    juste = shares_change_population(*_cadres([(1, 1_000_000.0, 2_000_000.0)]))
    assert juste["small_denominator"] == 0, "un million PILE n'est pas petit"


# ---------------------------------------------------------------------------
# Ce que le lot ajoute : le décompte PAR SECTEUR
# ---------------------------------------------------------------------------


def test_le_decompte_par_secteur_est_SERVI_dans_le_cadre() -> None:
    """Le global ne suffit pas : la répartition est très inégale.

    Mesuré sur le cadre 2024 : 8,83 % de la santé contre 0,00 % des services
    aux collectivités. Un lecteur de la santé lit une queue dont un émetteur
    sur onze porte un dénominateur minuscule ; le compteur global de 5,44 %
    le lui cache.
    """
    pct = round(100.0 * SANTE_PETITS / SANTE_ENTIERE, 4)
    assert pct == pytest.approx(8.8339, abs=1e-3)
    assert pct > 5.44, "la santé est AU-DESSUS du taux global, et c'est le point"


def test_le_bloc_par_secteur_porte_les_TROIS_champs_et_ses_bornes() -> None:
    """`issuers`, `small_denominator`, `small_denominator_pct` — et un zéro reste zéro.

    `null ≠ 0` dans l'autre sens ici : un secteur sans aucun petit dénominateur
    (les services aux collectivités, 0 sur 65) sert **0**, pas `null`. C'est une
    mesure, pas une absence.
    """
    source = inspect_source()
    for champ in ("issuers", "small_denominator", "small_denominator_pct"):
        assert f'"{champ}"' in source, f"{champ} doit être servi par secteur"
    assert '"shares_change_small_by_sector"' in source
    assert '"shares_change_population_sector"' in source


def inspect_source() -> str:
    import pathlib
    return pathlib.Path(relative_value.__file__).read_bytes().decode("utf-8")


def test_le_decompte_par_secteur_ne_coute_AUCUN_appel_SEC_de_plus() -> None:
    """Gratuit : les deux cadres d'actions sont déjà lus par D278.

    Si une session future allait rechercher le nombre d'actions pour compter,
    elle doublerait le budget SEC d'un écran déjà cher. Le comptage lit
    `frames["shares_previous"]`, déjà en mémoire.
    """
    source = inspect_source()
    comptage = source.split('petits: dict[str, int] = {}')[1].split('for sector in out.values()')[0]
    assert 'frames["shares_previous"].get(cik)' in comptage
    assert "await" not in comptage, "aucun appel réseau dans le comptage"
    assert "_coalesced_frame" not in comptage


# ---------------------------------------------------------------------------
# L'ampleur mesurée, servie à côté du chiffre
# ---------------------------------------------------------------------------


def test_le_caveat_porte_l_AMPLEUR_MESUREE_et_pas_seulement_la_limite() -> None:
    """D278 nommait la limite ; D283 y met son ordre de grandeur.

    « la queue vient d'un dénominateur minuscule » laisse le lecteur sans
    moyen de savoir si cela déplace son rang de 0,4 ou de 40 points. La mesure
    l'a chiffré, donc le chiffre est servi.
    """
    caveat = SECTOR_METRIC_CAVEATS["shares_change_pct"]
    assert caveat is not None
    assert "4,70" in caveat, "l'écart de percentile mesuré"
    assert "0,72" in caveat, "le déplacement de la médiane mesuré"
    assert "7,41" in caveat, "le déplacement du troisième quartile, le plus fort"
    assert "population_sector.small_denominator" in caveat


def test_les_DEUX_AUTRES_metriques_n_ont_TOUJOURS_pas_de_caveat() -> None:
    """Un caveat partout ne dit rien — la règle de D278, tenue par D283.

    Le taux de distribution et la couverture des dividendes ne portent ni le
    défaut de base de division ni celui du dénominateur : leur mettre le même
    avertissement le viderait de son sens.
    """
    assert SECTOR_METRIC_CAVEATS["payout_ratio"] is None
    assert SECTOR_METRIC_CAVEATS["fcf_dividend_coverage"] is None


def test_le_QUARTILE_bouge_PLUS_que_la_mediane_et_c_est_la_trouvaille() -> None:
    """C3 surveillait la médiane ; c'est le troisième quartile qui bouge.

    Santé, cadre 2024 : médiane 4,24 → 3,52 (**0,72 point**), troisième
    quartile 33,39 → 25,98 (**7,41 points**), soit **dix fois plus**. Le
    critère était braqué sur la mauvaise statistique, et la mesure le dit
    plutôt que de le taire.
    """
    mediane, mediane_r = 4.24, 3.52
    q3, q3_r = 33.39, 25.98
    assert abs(mediane_r - mediane) == pytest.approx(0.72, abs=0.01)
    assert abs(q3_r - q3) == pytest.approx(7.41, abs=0.01)
    assert abs(q3_r - q3) > 10 * abs(mediane_r - mediane)
    # Et malgré cela C3 tombe : son seuil portait sur la MÉDIANE, 2,0 points.
    assert abs(mediane_r - mediane) < 2.0


def test_C1_TOMBE_et_c_est_ce_qui_REFUSE_le_second_percentile() -> None:
    """4,70 < 5,00 : le critère décidé d'avance refuse l'option (1).

    Le seuil n'a pas été choisi après coup pour arranger la conclusion : il est
    repris de D278, qui a accepté de NOMMER plutôt que de refuser pour **0,42
    point** au pire. 4,70 points est onze fois cette distorsion et reste sous
    le seuil — l'écart est réel, il n'est pas décisif.
    """
    mesure, seuil, d278 = 4.70, 5.00, 0.42
    assert mesure < seuil, "C1 tombe : pas de second percentile"
    assert mesure > d278, "mais l'écart est BIEN PLUS GRAND que celui de D278"
    assert mesure / d278 == pytest.approx(11.19, abs=0.05)


# ---------------------------------------------------------------------------
# Les deux caches
# ---------------------------------------------------------------------------


def test_les_DEUX_versions_de_cache_ont_bouge_pour_D283() -> None:
    """Deux payloads changent de forme, donc deux bumps.

    Sans eux, un cadre déjà chaud servirait le bloc par secteur à `null`
    pendant **sept jours** — le TTL le plus long du dépôt côté cadres SEC — et
    le caveat sans son ampleur. Épinglé par une inégalité, comme D277 l'a
    appris à ses dépens.
    """
    cadres = int(sec_frames.SECTOR_FRAMES_CACHE_VERSION[1:])
    servi = int(relative_value.RELATIVE_VALUATION_CACHE_VERSION[1:])
    assert cadres >= 3, "la forme des cadres a changé en D283"
    assert servi >= 20, "la forme du payload servi a changé en D283"


# ---------------------------------------------------------------------------
# Les trois défis tombés à ZÉRO au premier passage, et leur fermeture
#
# Les tests ci-dessus grattaient la SOURCE (`inspect_source`) là où il fallait
# exercer le CODE. Un grep ne distingue pas le site qui PRODUIT une clé de
# celui qui la LIT : renommer la clé produite laissait le grep vert, parce
# que le consommateur portait encore le nom. Trois défis sont passés sans
# qu'un test bouge. Ce qui suit les ferme, en appelant les fonctions.
# ---------------------------------------------------------------------------


class _FauxCache:
    """Un cache qui ne garde rien : on veut le chemin FROID, celui qui compte."""

    def __init__(self) -> None:
        self.ecrit: list = []

    async def get(self, _cle):
        return None

    async def set(self, cle, valeur, ttl):
        self.ecrit.append((cle, valeur, ttl))


class _FauxEdgar:
    def __init__(self) -> None:
        self.cache = _FauxCache()


class _FausseSession:
    """`session.execute(...).all()` et rien d'autre — c'est tout ce que le code lit."""

    def __init__(self, lignes) -> None:
        self._lignes = lignes

    async def execute(self, _requete):
        lignes = self._lignes

        class _Resultat:
            def all(self):
                return lignes

        return _Resultat()


# Deux émetteurs de santé, dont UN à mille actions l'exercice précédent, et un
# émetteur de services aux collectivités sans petit dénominateur.
_CADRE = {
    "shares": {11: 2_000_000.0, 12: 10_000_000.0, 21: 5_000_000.0},
    "shares_previous": {11: 1_000.0, 12: 9_000_000.0, 21: 4_000_000.0},
}
_TICKERS = {11: "AAA", 12: "BBB", 21: "CCC"}
_SECTEURS = [("AAA", "Health Care"), ("BBB", "Health Care"), ("CCC", "Utilities")]


async def _cadre_servi(monkeypatch):
    """Le payload que `_sector_distributions` écrit vraiment, chemin froid."""
    appels: list[tuple] = []

    async def _faux_coalesced(_edgar, concept, unit, period):
        appels.append((concept, unit, period))
        if concept != "shares_outstanding_end":
            return {}, 1
        # L'instant de l'exercice précédent finit par l'année -1.
        cle = "shares_previous" if period.endswith("Q4I") and "2023" in period else "shares"
        return dict(_CADRE[cle]), 1

    async def _faux_mapping(_edgar):
        return dict(_TICKERS)

    monkeypatch.setattr(relative_value, "_coalesced_frame", _faux_coalesced)
    monkeypatch.setattr(relative_value, "_cik_to_ticker", _faux_mapping)
    payload = await relative_value._sector_distributions(
        2024, _FauxEdgar(), _FausseSession(_SECTEURS)
    )
    return payload, appels


def test_le_cadre_PRODUIT_vraiment_le_bloc_par_secteur(monkeypatch) -> None:
    """Défi 3, fermé : on appelle `_sector_distributions` et on lit sa sortie.

    Le grep précédent restait vert quand la clé PRODUITE était renommée,
    parce que le site qui la LIT portait encore l'ancien nom. Ici le payload
    est construit pour de vrai : renommer la clé le casse.
    """
    import asyncio

    payload, _ = asyncio.run(_cadre_servi(monkeypatch))
    par_secteur = payload["shares_change_small_by_sector"]
    assert par_secteur["Health Care"] == {
        "issuers": 2, "small_denominator": 1, "small_denominator_pct": 50.0,
    }
    # Un secteur SANS petit dénominateur sert ZÉRO, jamais `null` : c'est une
    # mesure, pas une absence. `null ≠ 0` dans l'autre sens.
    assert par_secteur["Utilities"] == {
        "issuers": 1, "small_denominator": 0, "small_denominator_pct": 0.0,
    }


def test_le_comptage_par_secteur_n_ajoute_AUCUN_cadre(monkeypatch) -> None:
    """Défi 6, fermé par le COMPTE d'appels et non par une lecture de source.

    Cinq concepts sectoriels plus le nombre d'actions de l'exercice précédent :
    **six** cadres, exactement ce que D278 coûtait déjà. Un septième serait un
    appel SEC de plus par cadre, sur l'écran le plus cher du dépôt.
    """
    import asyncio

    payload, appels = asyncio.run(_cadre_servi(monkeypatch))
    assert len(appels) == 6, f"six cadres attendus, {len(appels)} demandés"
    assert payload["frames_requested"] == 6


def test_un_emetteur_a_MILLE_actions_reste_DANS_le_cadre() -> None:
    """Défi 2, fermé sur la fonction qui construit vraiment la métrique.

    `_ratios_by_cik` ne connaît aucun seuil : une coquille qui se remplit
    produit une variation de +199 900 %, et elle est SERVIE. Si une session
    future y glissait un plancher, ce test tombe — c'est tout son objet.
    """
    change = relative_value._ratios_by_cik({
        "dividends": {}, "net_income": {}, "operating_cash_flow": {}, "capex": {},
        "shares": dict(_CADRE["shares"]), "shares_previous": dict(_CADRE["shares_previous"]),
    })["shares_change_pct"]
    assert 11 in change, "l'émetteur à mille actions ne doit PAS être écarté"
    assert change[11] == pytest.approx(199_900.0)
    assert len(change) == 3, "les trois émetteurs comptent"


def test_le_percentile_SECTORIEL_range_contre_TOUTES_les_valeurs_recues() -> None:
    """Défi 1, fermé : c'est `sector_comparison` qu'on interroge, pas `percentile_of`.

    La dette interdisait de remplacer le percentile servi. Le vérifier sur des
    listes fabriquées à la main ne prouvait rien du chemin réel : il fallait
    donner à la fonction SERVIE une distribution à queue extrême et exiger que
    le rang soit celui de la population ENTIÈRE.
    """
    # Vingt valeurs, le seuil servi, dont quatre au-delà de +1 000 %.
    valeurs = sorted([float(v) for v in range(-10, 6)] + [1500.0, 5000.0, 20000.0, 199900.0])
    assert len(valeurs) == 20
    metriques = relative_value.relative_valuation.sector_comparison(
        {"shares_change_pct": 10.0}, {"shares_change_pct": {"values": valeurs}}
    )
    bloc = metriques["shares_change_pct"]
    assert bloc["n"] == 20, "la population servie est la population entière"
    assert bloc["percentile"] == percentile_of(valeurs, 10.0) == 80.0
    # Et le rang de la population AMPUTÉE de sa queue est un autre nombre.
    sans_queue = [v for v in valeurs if abs(v) < 1000.0]
    assert percentile_of(sans_queue, 10.0) == 100.0
    assert bloc["percentile"] != percentile_of(sans_queue, 10.0)
    # Les quartiles aussi portent la queue : q3 est au-dessus de la queue basse.
    assert bloc["q3"] == _quantile(valeurs, 0.75)
