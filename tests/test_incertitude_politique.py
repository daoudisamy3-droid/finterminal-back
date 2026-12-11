"""Incertitude de politique economique (chantier Parallele, P19).

Fixtures REELLES : les 17 series sont dans
`tests/fixtures/macro_extended/fred_observations.json.gz`, relevees le
11/12/2026 sur l'export public FRED sans cle, a la meme profondeur par
frequence que les 66 series deja figees.

Ce fichier ne verifie pas que le registre « contient » les series -- les
compteurs de `test_macro_extended.py` le font. Il verrouille les TROIS pieges
mesures, chacun capable de produire un chiffre faux et plausible, et le choix
de structure qui en decoule.

Mesures : `docs/phase0/parallele-incertitude-politique.md`.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from app.services import macro_extended as mx  # noqa: E402
from app.services.fred import FredClient  # noqa: E402
from test_macro_extended import FredReplay, make_app, make_client, run  # noqa: E402

TOPICS = mx.GROUPS["uncertainty_topics"]
OVERALL = mx.GROUPS["uncertainty"]


@pytest.fixture(scope="module")
def groupes() -> dict:
    client = make_client(FredReplay())
    return {
        "uncertainty": run(client.get_extended_group("uncertainty")),
        "uncertainty_topics": run(client.get_extended_group("uncertainty_topics")),
    }


# --- Le choix de structure ---------------------------------------------------


def test_two_groups_because_a_group_is_a_LOADING_unit():
    """Six appels pour « ca monte ? », onze de plus pour « de quoi ? ».

    C'est l'argument qui a cree le groupe `profits` a deux series, applique une
    seconde fois : un groupe unique de dix-sept ferait payer dix-sept appels
    FRED a qui ne veut que l'indice principal.
    """
    assert len(OVERALL) == 6
    assert len(TOPICS) == 11
    assert set(OVERALL) & set(TOPICS) == set()
    # Et le cout se verifie, il ne se raconte pas.
    replay = FredReplay()
    client = make_client(replay)
    run(client.get_extended_group("uncertainty"))
    assert len(replay.requests) == 6
    avant = len(replay.requests)
    run(client.get_extended_group("uncertainty_topics"))
    assert len(replay.requests) - avant == 11


def test_both_groups_are_served_ok_and_labelled():
    client = make_client(FredReplay())
    for g in ("uncertainty", "uncertainty_topics"):
        p = run(client.get_extended_group(g))
        assert p["status"] == "ok", (g, [k for k, v in p["indicators"].items() if v is None])
        assert p["label"] == mx.GROUP_LABELS[g]
        assert "ncertitude" in p["label"]


# --- Piege 1 : les sujets ne s'additionnent pas ------------------------------


def test_the_topics_do_NOT_sum_to_the_overall_and_the_note_says_so(groupes):
    """Mesure : somme / ensemble = 10,68 en mediane, et > 1 sur 502 mois / 502.

    Le test ne refait pas la mesure sur 502 mois -- la fixture n'en porte que
    25. Il verifie ce qui compte pour un consommateur : sur la DERNIERE date
    servie, la somme depasse largement l'ensemble, donc tout empilement est
    faux ; et l'avertissement est bien dans le payload.
    """
    topics = groupes["uncertainty_topics"]["indicators"]
    overall = groupes["uncertainty"]["indicators"]["policy_uncertainty_categorical"]
    somme = sum(i["value"] for i in topics.values() if i.get("value") is not None)
    assert somme > 3 * overall["value"], (somme, overall["value"])
    for cle, ind in topics.items():
        assert ind["note"], cle
        assert "s'additionnent PAS" in ind["note"] or "zeros REELS" in ind["note"]


def test_a_single_topic_can_exceed_the_overall_on_its_own(groupes):
    """Mesure : cinq sujets depassent SEULS l'ensemble la majorite du temps.

    `EPUHEALTHCARE` le fait sur 310 mois sur 502 -- avec une popularite FRED de
    7 sur 100. La popularite ne dit rien de l'information portee, et c'est
    pourquoi l'ordre de service du groupe la suit sans s'y fier.
    """
    topics = groupes["uncertainty_topics"]["indicators"]
    overall = groupes["uncertainty"]["indicators"]["policy_uncertainty_categorical"]["value"]
    seuls = [k for k, i in topics.items() if (i.get("value") or 0) > overall]
    assert seuls, "aucun sujet ne depasse l'ensemble : la fixture a change"


# --- Piege 2 : DEUX series portent le mot « ensemble » -----------------------


def test_the_two_overall_series_are_distinct_and_differently_fresh(groupes):
    ind = groupes["uncertainty"]["indicators"]
    principal = ind["policy_uncertainty"]
    categoriel = ind["policy_uncertainty_categorical"]
    assert principal["series_id"] == "USEPUINDXM"
    assert categoriel["series_id"] == "CATEPUINDXM"
    assert principal["value"] != categoriel["value"]
    # Un mois d'ecart de fraicheur, mesure : le categoriel est en retard.
    assert categoriel["date"] < principal["date"]
    # Les libelles doivent les distinguer, sinon l'appelant croit lire la meme
    # chose : le mot CATEGORIEL est dans l'un et pas dans l'autre.
    assert "CATEGORIEL" in categoriel["label"]
    assert "CATEGORIEL" not in principal["label"]
    assert "+234,40" in categoriel["note"]


# --- Piege 3 : la quotidienne n'est pas une moyenne mobile -------------------


def test_the_daily_series_runs_seven_days_a_week(groupes):
    """15 318 points pour 15 318 jours civils : aucun trou de week-end.

    L'inverse exact de la doctrine du volume short FINRA, ou les jours ouvres
    manquants se nomment. Ici un filtre « jours ouvres » supprimerait deux
    septiemes de la serie.
    """
    d = groupes["uncertainty"]["indicators"]["policy_uncertainty_daily"]
    assert d["frequency"] == "daily"
    assert d["history_sampling"] == mx.DAILY_HISTORY_SAMPLING
    assert "SEPT JOURS SUR SEPT" in d["note"]
    assert "moyenne mobile" in d["note"]


def test_the_monthly_point_is_not_the_mean_of_the_days(groupes):
    """Mesure : 17,30 % d'ecart median, jusqu'a 172,28 %.

    Donc `frequency=m` sur la quotidienne fabriquerait un TROISIEME chiffre,
    different des deux que la source publie. Les deux series coexistent et ne
    se substituent pas -- c'est pourquoi les deux sont au registre.
    """
    ind = groupes["uncertainty"]["indicators"]
    assert ind["policy_uncertainty_daily"]["series_id"] == "USEPUINDXD"
    assert ind["policy_uncertainty"]["series_id"] == "USEPUINDXM"
    assert "17,30 %" in ind["policy_uncertainty_daily"]["note"]


# --- Les deux ponderations mondiales, et les zeros reels ---------------------


def test_both_global_weightings_are_served_because_neither_summarises_the_other(groupes):
    ind = groupes["uncertainty"]["indicators"]
    pib = ind["global_uncertainty_gdp"]
    ppa = ind["global_uncertainty_ppp"]
    assert (pib["series_id"], ppa["series_id"]) == ("GEPUCURRENT", "GEPUPPP")
    assert pib["value"] != ppa["value"]
    # La ponderation est NOMMEE dans les deux libelles, sinon le choix est cache.
    assert "prix courants" in pib["label"]
    assert "parite de pouvoir d'achat" in ppa["label"]
    assert "156 fois sur 359" in pib["note"]


def test_real_zeros_are_announced_on_the_two_series_that_carry_them():
    """38 mois a 0,0 sur la dette souveraine, 4 sur la reglementation
    financiere. `null != 0` joue ici dans le sens qu'on oublie : il faut les
    CONSERVER, pas les convertir."""
    for cle in ("EPU_SOVEREIGN_DEBT", "EPU_FINREG"):
        note = mx.spec_for(cle).note
        assert "zeros REELS" in note, cle
        assert "conserves" in note, cle


# --- Le verdict, qui n'existe pas --------------------------------------------


def test_no_verdict_and_no_threshold_anywhere_in_the_two_groups(groupes):
    """Un indice d'incertitude eleve n'est ni un signal ni une prevision.

    Les quatre vocabulaires du depot ne sont pas etendus, et le mot
    « extreme » n'entre pas plus ici qu'au positionnement CFTC.

    LE TEST PORTE SUR LA STRUCTURE, PAS SUR DES SOUS-CHAINES, et c'est une
    lecon payee deux fois dans la meme session : la premiere version cherchait
    « achat » et « vente » dans tout le payload, et attrapait « parite de
    pouvoir d'ACHAT » -- le libelle exact qui existe pour nommer une
    ponderation. Le lot P7 avait deja produit le meme faux positif en cherchant
    « baissier » dans une note qui disait « ni un pari baissier ». Un mot
    francais court est presque toujours contenu dans un autre : on verifie donc
    qu'AUCUN CHAMP de verdict n'existe, puis on ne cherche en sous-chaine que
    des expressions sans homonyme.
    """
    import json

    cles_interdites = {
        "signal", "verdict", "rating", "score", "zone", "regime", "label_risk",
        "threshold", "seuil", "alert", "recommendation", "position",
    }
    for groupe, payload in groupes.items():
        for cle, ind in payload["indicators"].items():
            if not isinstance(ind, dict):
                continue
            trouvees = cles_interdites & set(ind)
            assert not trouvees, (groupe, cle, trouvees)

    # Puis seulement des expressions qui n'ont pas d'homonyme en francais.
    texte = json.dumps(groupes, ensure_ascii=False).lower()
    for expr in ("surchauffe", "risque eleve", "risque élevé",
                 "signal d'achat", "signal de vente", "il faut acheter",
                 "il faut vendre", "zone de detresse", "zone de détresse"):
        assert expr not in texte, expr


def test_the_series_ids_are_the_ones_measured():
    """Un identifiant FRED mal recopie servirait une autre serie en silence."""
    attendu = {
        "POLICY_UNCERTAINTY_DAILY": "USEPUINDXD",
        "POLICY_UNCERTAINTY": "USEPUINDXM",
        "POLICY_UNCERTAINTY_NEWS": "USEPUNEWSINDXM",
        "POLICY_UNCERTAINTY_CATEGORICAL": "CATEPUINDXM",
        "GLOBAL_UNCERTAINTY_GDP": "GEPUCURRENT",
        "GLOBAL_UNCERTAINTY_PPP": "GEPUPPP",
        "EPU_TRADE": "EPUTRADE",
        "EPU_MONETARY": "EPUMONETARY",
        "EPU_FISCAL": "EPUFISCAL",
        "EPU_TAXES": "EPUTAXES",
        "EPU_GOVT_SPENDING": "EPUGOVTSPEND",
        "EPU_REGULATION": "EPUREG",
        "EPU_FINREG": "EPUFINREG",
        "EPU_SOVEREIGN_DEBT": "EPUSOVDEBT",
        "EPU_NATIONAL_SECURITY": "EPUNATSEC",
        "EPU_HEALTHCARE": "EPUHEALTHCARE",
        "EPU_ENTITLEMENTS": "EPUENTITLE",
    }
    for cle, sid in attendu.items():
        assert FredClient.SERIES[cle] == sid, cle
    assert len(attendu) == len(OVERALL) + len(TOPICS) == 17


def test_the_news_series_is_the_deepest_of_the_registry():
    """1 523 points mensuels depuis JANVIER 1900, et le payload le dit."""
    note = mx.spec_for("POLICY_UNCERTAINTY_NEWS").note
    assert "1900" in note
    assert "presse" in note


# --- Le plafond de transport -------------------------------------------------


def test_the_heaviest_three_groups_stay_far_from_the_ceiling():
    """`uncertainty_topics` est le TROISIEME groupe le plus lourd du depot.

    Mesure : 17 366 octets, derriere `rates` (43 845) et `credit` (25 116).
    Les trois ensemble pesent 86 244 octets, soit 43 % du plafond de 200 Ko --
    et c'est le pire cas que l'outil MCP puisse produire, puisqu'il exige 1 a
    3 groupes.
    """
    tc = make_app(FredReplay())
    trois = tc.get(
        "/api/v1/macro/us/extended",
        params={"groups": "rates,credit,uncertainty_topics"},
    ).content
    assert len(trois) < 120_000
    seul = tc.get(
        "/api/v1/macro/us/extended", params={"groups": "uncertainty_topics"}
    ).content
    assert len(seul) < 25_000
